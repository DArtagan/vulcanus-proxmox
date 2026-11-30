"""Tests for arm-handbrake-version.py, the reminder that HandBrake changed.

Run with `python3 -m unittest discover -s .` from this directory.

The script runs at every container start, so the cases that matter are the
quiet one (the HandBrake the preset was reviewed against), the one it exists
for (another), and every way the comparison can't be made, none of which may
stop ARM. HandBrakeCLI, Apprise and the config are stand-ins; Apprise isn't in
this repository's test environment, and ARM's image has its own.
"""

import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from test_source_patches import load_script

ARM_YAML = "PO_USER_KEY: user\nPO_APP_KEY: app\nARM_NAME: ARM\n"


class FakeApprise:
    sent: list

    def __init__(self) -> None:
        self.urls: list[str] = []

    def add(self, url: str) -> None:
        self.urls.append(url)

    def notify(self, body: str, title: str) -> bool:
        FakeApprise.sent.append({"urls": self.urls, "title": title, "body": body})
        return True


class Version(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.arm_yaml = root / "arm.yaml"
        self.arm_yaml.write_text(ARM_YAML)
        self.preset = root / "preset.json"
        self.log = root / "arm.log"
        self.version_output = "HandBrake 1.11.2\n"
        FakeApprise.sent = []
        # The script imports apprise at its top, so a stand-in has to be
        # importable before it loads; run_script then rebinds it in the
        # script's own namespace.
        sys.modules.setdefault("apprise", types.SimpleNamespace(Apprise=FakeApprise))

    def write_preset(self, reviewed: str | None) -> None:
        preset = {"PresetName": "vulcanus-handbrake-preset"}
        if reviewed is not None:
            preset["ReviewedWithHandBrake"] = reviewed
        self.preset.write_text(json.dumps({"PresetList": [preset]}))

    def run_script(self) -> int:
        ns: dict = {"__name__": "arm_handbrake_version"}
        exec(  # noqa: S102 - the script, as the container runs it
            compile(
                load_script("arm-handbrake-version.py"),
                "arm-handbrake-version.py",
                "exec",
            ),
            ns,
        )
        ns["ARM_YAML"], ns["PRESET"], ns["ARM_LOG"] = (
            self.arm_yaml,
            self.preset,
            self.log,
        )
        output = self.version_output

        def run(cmd: list[str], **_: object) -> types.SimpleNamespace:
            if output is None:
                raise FileNotFoundError(cmd[0])
            return types.SimpleNamespace(stdout=output, returncode=0)

        ns["subprocess"] = types.SimpleNamespace(
            run=run, SubprocessError=subprocess.SubprocessError
        )
        ns["apprise"] = types.SimpleNamespace(Apprise=FakeApprise)
        return ns["main"]()

    def logged(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def test_the_reviewed_version_is_quiet(self) -> None:
        self.write_preset("1.11.2")
        self.assertEqual(self.run_script(), 0)
        self.assertEqual((FakeApprise.sent, self.logged()), ([], ""))

    def test_another_version_notifies_once_and_logs(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = "HandBrake 1.12.0\n"
        self.assertEqual(self.run_script(), 0)
        (sent,) = FakeApprise.sent
        self.assertEqual(sent["urls"], ["pover://user@app"])
        self.assertEqual(sent["title"], "[ARM] - HandBrake changed")
        self.assertIn("HandBrake 1.12.0", sent["body"])
        self.assertIn("reviewed against 1.11.2", sent["body"])
        self.assertIn(
            "handbrake-version: ARM's image now runs HandBrake 1.12.0", self.logged()
        )

    def test_an_older_version_notifies_too(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = "HandBrake 1.10.2\n"
        self.run_script()
        self.assertEqual(len(FakeApprise.sent), 1)

    def test_a_version_line_among_others_is_found(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = "[13:02:18] hb_init: starting\nHandBrake 1.11.2\n"
        self.run_script()
        self.assertEqual(FakeApprise.sent, [])

    def test_no_keys_logs_and_sends_nothing(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = "HandBrake 1.12.0\n"
        self.arm_yaml.write_text('PO_USER_KEY: ""\nPO_APP_KEY: ""\n')
        self.assertEqual(self.run_script(), 0)
        self.assertEqual(FakeApprise.sent, [])
        self.assertIn("notification not sent", self.logged())

    def test_a_failing_notification_is_logged_not_raised(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = "HandBrake 1.12.0\n"

        def fails(*_: object, **__: object) -> bool:
            message = "pushover unreachable"
            raise OSError(message)

        self.addCleanup(setattr, FakeApprise, "notify", FakeApprise.notify)
        FakeApprise.notify = fails  # type: ignore[method-assign]
        self.assertEqual(self.run_script(), 0)
        self.assertIn("notification failed", self.logged())

    def test_no_recorded_review_is_logged(self) -> None:
        self.write_preset(None)
        self.assertEqual(self.run_script(), 1)
        self.assertIn("records no ReviewedWithHandBrake", self.logged())
        self.assertEqual(FakeApprise.sent, [])

    def test_no_handbrake_is_logged(self) -> None:
        self.write_preset("1.11.2")
        self.version_output = None
        self.assertEqual(self.run_script(), 1)
        self.assertIn("reported no version", self.logged())

    def test_an_unreadable_preset_is_logged(self) -> None:
        self.preset.write_text("not json")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("records no ReviewedWithHandBrake", self.logged())


class TheDeployedPreset(unittest.TestCase):
    """The preset in the ConfigMap records the HandBrake it was reviewed with."""

    def test_it_records_a_version(self) -> None:
        cm = (Path(__file__).resolve().parents[2] / "config-map.yaml").read_text()
        block = cm.split("  vulcanus-handbrake-preset.json: |\n", 1)[1]
        text = "\n".join(line[4:] for line in block.splitlines())
        preset = json.loads(text)["PresetList"][0]
        self.assertRegex(preset["ReviewedWithHandBrake"], r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
