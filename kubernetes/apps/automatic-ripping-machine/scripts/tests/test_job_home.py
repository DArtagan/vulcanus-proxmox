"""Both ways a job starts give it HOME=/root, where MakeMKV's key is.

A disc insert starts a job through arm-disc-wrapper.sh, under udev, and the
web UI's manual start runs one as a child of the UI, which armui.sh starts
under runit. Neither parent sets HOME, and makemkvcon reads its registration
key from $HOME/.MakeMKV: without it an expired MakeMKV refuses every disc.

Each script runs here with HOME removed from its environment and its final
exec stood in for by a program that prints the HOME it was given.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).parents[1]


def home_given_by(script: str, exec_line: str) -> str:
    """Run the script up to its exec, which instead prints HOME."""
    text = (SCRIPTS / script).read_text()
    head, found, _ = text.partition(exec_line)
    if not found:
        message = f"{script} no longer contains {exec_line!r}; update this test."
        raise AssertionError(message)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, script)
        path.write_text(head + 'printf "%s" "${HOME-<unset>}"\n')
        env = {k: v for k, v in os.environ.items() if k != "HOME"}
        return subprocess.run(
            ["bash", str(path)], env=env, capture_output=True, text=True, check=True
        ).stdout.splitlines()[-1]


class JobHome(unittest.TestCase):
    def test_the_web_ui_and_its_manual_starts_have_root_home(self) -> None:
        self.assertEqual(
            home_given_by("armui.sh", "exec /bin/python3 /opt/arm/arm/runui.py"),
            "/root",
        )

    def test_a_disc_insert_has_root_home(self) -> None:
        # The wrapper's gates run first; HOME is set before its final exec.
        text = (SCRIPTS / "arm-disc-wrapper.sh").read_text()
        head = text.partition("exec taskset")[0]
        self.assertIn("\nexport HOME=/root\n", head)


if __name__ == "__main__":
    unittest.main()
