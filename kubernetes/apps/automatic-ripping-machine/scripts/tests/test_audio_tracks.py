"""Tests for arm-audio-tracks.py, which is appended to ARM's handbrake.py.

Run with `python3 -m unittest discover -s .` from this directory.

The scans in handbrake-scans.json are HandBrakeCLI 1.11.2's own, of raw copies
here, run as the patch runs them (`--json -i <raw> -t <title> --scan`), kept to
the fields the patch reads and the log's lines about titles and audio:

- dredd: DTS-HD MA 7.1 after its DTS core, a Dolby Surround commentary, a
  Spanish dub.
- new-era: TrueHD and Atmos 7.1 after its AC3 core, two dubs, two stereo
  tracks.
- now-you-see-me: a DTS-HD track HandBrake reads as 5.1 with a real bitrate,
  after its core.
- cabin: DTS-HD MA after its core, then DTS Express, a DTS-HD codec with no
  core.
- cowboy-bebop: two LPCM tracks, nothing linked.
- pinky-dvd: a DVD image's title, which has no linked tracks and no Blu-ray
  ids.
- spider-verse: a 4K UHD film, 2160p, TrueHD and Atmos 7.1 after its AC3 core.

Each title carries its Geometry, which the encoder options read.
"""

import json
import logging
import shlex
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from test_source_patches import load_script

SCANS = json.loads((Path(__file__).parent / "handbrake-scans.json").read_text())


class FakeHandBrake:
    """subprocess, answering a HandBrake scan with a fixture's JSON and log."""

    def __init__(self, scan: dict | None, *, log: list[str] | None = None) -> None:
        self.scan = scan
        self.log = log
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], **_: object) -> types.SimpleNamespace:
        self.commands.append(list(cmd))
        if self.scan is None:
            return types.SimpleNamespace(stdout="No title found.\n", stderr="")
        title_set = {"TitleList": self.scan["titles"]}
        stdout = f"Version: {{}}\nJSON Title Set: {json.dumps(title_set, indent=4)}\n"
        log = self.scan["log"] if self.log is None else self.log
        return types.SimpleNamespace(stdout=stdout, stderr="\n".join(log) + "\n")


OPTIONS = (
    "lp=3:enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1"
    ":qp-scale-compress-strength=1:sharpness=1:keyint=10s"
)


def preset(options: object = OPTIONS) -> str:
    """Write a preset file holding one preset with the SVT-AV1 options given."""
    entry = {"PresetName": "vulcanus-handbrake-preset"}
    if options is not None:
        entry["VideoOptionExtra"] = options
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"PresetList": [entry]}, f)
    return f.name


def load(fake: FakeHandBrake, preset_path: str | None = None) -> dict:
    ns = {
        "logging": logging,
        "subprocess": fake,
        "shlex": shlex,
        "cfg": types.SimpleNamespace(arm_config={"HANDBRAKE_LOCAL": "HandBrakeCLI"}),
    }
    code = load_script("arm-audio-tracks.py")
    exec(compile(code, "arm-audio-tracks.py", "exec"), ns)  # noqa: S102
    ns["_ARM_PRESET"] = preset_path or preset()
    return ns


def options(arguments: str) -> dict[str, list[str]]:
    words = shlex.split(arguments)
    return {
        words[i]: words[i + 1].split(":" if words[i] == "--encopts" else ",")
        for i in range(0, len(words), 2)
    }


class Base(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)

    def arguments(self, name: str, **fake: object) -> dict[str, list[str]]:
        scan = SCANS[name]
        self.fake = FakeHandBrake(scan, **fake)
        title = scan["titles"][0]["Index"]
        return options(load(self.fake)["audio_track_arguments"]("/raw", str(title)))


class Cores(Base):
    def test_a_dts_hd_tracks_core_is_left_out(self) -> None:
        args = self.arguments("dredd")
        self.assertEqual(args["--audio"], ["2", "3", "4"])

    def test_a_truehd_tracks_core_is_left_out(self) -> None:
        args = self.arguments("new-era")
        self.assertEqual(args["--audio"], ["2", "3", "4", "5", "6"])

    def test_a_lossless_track_read_as_lossy_still_loses_its_core(self) -> None:
        # HandBrake reads this DTS-HD track as 5.1 at 1536 kb/s: it is still the
        # stream the core is split from, by its codec and its id.
        args = self.arguments("now-you-see-me")
        self.assertEqual(args["--audio"], ["2", "3", "4", "5"])

    def test_dts_express_after_a_lossless_track_is_kept(self) -> None:
        # Its codec is DTS-HD's, and no track before it shares its stream.
        args = self.arguments("cabin")
        self.assertEqual(args["--audio"], ["2", "3"])

    def test_tracks_with_no_core_are_all_kept(self) -> None:
        self.assertEqual(self.arguments("cowboy-bebop")["--audio"], ["1", "2"])

    def test_a_dvds_tracks_are_all_kept(self) -> None:
        self.assertEqual(self.arguments("pinky-dvd")["--audio"], ["1", "2"])

    def test_the_title_scanned_is_the_one_encoded(self) -> None:
        self.arguments("dredd")
        (cmd,) = self.fake.commands
        self.assertEqual(
            cmd, ["HandBrakeCLI", "--json", "-i", "/raw", "-t", "48", "--scan"]
        )


class Linking(Base):
    """A core is left out only by its id, beside its lossless track."""

    def test_a_core_whose_id_differs_is_kept(self) -> None:
        log = [
            line.replace("id=0x711100,", "id=0x711101,")
            for line in SCANS["dredd"]["log"]
        ]
        self.assertEqual(
            self.arguments("dredd", log=log)["--audio"], ["1", "2", "3", "4"]
        )

    def test_a_lossless_track_whose_core_is_another_language_keeps_it(self) -> None:
        scan = json.loads(json.dumps(SCANS["dredd"]))
        scan["titles"][0]["AudioList"][0]["LanguageCode"] = "fra"
        self.fake = FakeHandBrake(scan)
        args = options(load(self.fake)["audio_track_arguments"]("/raw", "48"))
        self.assertEqual(args["--audio"], ["1", "2", "3", "4"])

    def test_a_track_the_scan_removed_is_not_counted(self) -> None:
        # The log lists the track, then removes it; the JSON never has it.
        scan = json.loads(json.dumps(SCANS["dredd"]))
        log = list(scan["log"])
        log.insert(4, "bd: audio id=0x1105, lang=English (AC3), 3cc=eng")
        log.append("scan: removing audio 0x1105 because no bitrate found")
        self.assertEqual(self.arguments("dredd", log=log)["--audio"], ["2", "3", "4"])


class LeftToThePreset(Base):
    """Whatever can't be read leaves the title's audio as the preset has it."""

    def test_a_log_with_fewer_ids_than_tracks(self) -> None:
        log = [line for line in SCANS["dredd"]["log"] if "0x1102" not in line]
        self.assertEqual(self.arguments("dredd", log=log), {})

    def test_a_log_that_never_scans_the_title(self) -> None:
        self.assertEqual(self.arguments("dredd", log=[]), {})

    def test_no_scan(self) -> None:
        self.fake = FakeHandBrake(None)
        self.assertEqual(load(self.fake)["audio_track_arguments"]("/raw", "48"), "")

    def test_a_scan_of_another_title(self) -> None:
        self.fake = FakeHandBrake(SCANS["dredd"])
        self.assertEqual(load(self.fake)["audio_track_arguments"]("/raw", "47"), "")

    def test_a_scan_that_fails_to_run(self) -> None:
        ns = load(FakeHandBrake(SCANS["dredd"]))

        def fails(*_: object, **__: object) -> None:
            missing = "HandBrakeCLI"
            raise FileNotFoundError(missing)

        ns["subprocess"] = types.SimpleNamespace(run=fails)
        self.assertEqual(ns["audio_track_arguments"]("/raw", "48"), "")


class Encoding(Base):
    def test_bitrates_by_channels(self) -> None:
        args = self.arguments("new-era")
        # 7.1, two 5.1 dubs, two stereo tracks.
        self.assertEqual(args["--ab"], ["384", "320", "320", "192", "192"])

    def test_every_stereo_track_gets_the_same(self) -> None:
        args = self.arguments("dredd")
        self.assertEqual(args["--ab"], ["384", "192", "320"])

    def test_mono_gets_stereos_rate_a_channel(self) -> None:
        scan = json.loads(json.dumps(SCANS["cowboy-bebop"]))
        scan["titles"][0]["AudioList"][1]["ChannelCount"] = 1
        self.fake = FakeHandBrake(scan)
        args = options(load(self.fake)["audio_track_arguments"]("/raw", "1"))
        self.assertEqual(args["--ab"], ["192", "96"])

    def test_more_than_eight_channels_is_encoded_as_7_1(self) -> None:
        scan = json.loads(json.dumps(SCANS["cowboy-bebop"]))
        scan["titles"][0]["AudioList"][0]["ChannelCount"] = 10
        self.fake = FakeHandBrake(scan)
        args = options(load(self.fake)["audio_track_arguments"]("/raw", "1"))
        self.assertEqual((args["--ab"][0], args["--aname"][0]), ("384", "Surround 7.1"))

    def test_every_track_is_opus_up_to_7_1(self) -> None:
        args = self.arguments("dredd")
        self.assertEqual(args["--aencoder"], ["opus"] * 3)
        self.assertEqual(args["--mixdown"], ["7point1"] * 3)

    def test_names_say_the_channels(self) -> None:
        args = self.arguments("dredd")
        self.assertEqual(args["--aname"], ["Surround 7.1", "Stereo", "Surround 5.1"])

    def test_every_list_names_every_track(self) -> None:
        args = self.arguments("new-era")
        self.assertEqual({len(v) for v in args.values()}, {5})


class Encoder(Base):
    """A 2160p title's SVT-AV1 options: the preset's, with lp=2."""

    def encopts(self, name: str, preset_path: str | None = None) -> list[str] | None:
        scan = SCANS[name]
        ns = load(FakeHandBrake(scan), preset_path)
        title = str(scan["titles"][0]["Index"])
        return options(ns["audio_track_arguments"]("/raw", title)).get("--encopts")

    def test_a_2160p_title_takes_the_presets_options_with_lp_2(self) -> None:
        expected = ["lp=2", *OPTIONS.split(":")[1:]]
        self.assertEqual(self.encopts("spider-verse"), expected)

    def test_its_audio_is_still_named(self) -> None:
        self.fake = FakeHandBrake(SCANS["spider-verse"])
        args = options(load(self.fake)["audio_track_arguments"]("/raw", "1"))
        self.assertEqual(args["--audio"], ["2", "3", "4", "5", "6", "7"])

    def test_1080p_and_dvd_titles_are_left_to_the_preset(self) -> None:
        for name in ("dredd", "cowboy-bebop", "pinky-dvd"):
            with self.subTest(name):
                self.assertIsNone(self.encopts(name))

    def test_options_without_lp_gain_it(self) -> None:
        got = self.encopts("spider-verse", preset("enable-qm=1:keyint=10s"))
        self.assertEqual(got, ["lp=2", "enable-qm=1", "keyint=10s"])

    def test_no_options_at_all_gives_lp_alone(self) -> None:
        self.assertEqual(self.encopts("spider-verse", preset("")), ["lp=2"])

    def test_an_option_ending_in_lp_is_not_taken_for_it(self) -> None:
        got = self.encopts("spider-verse", preset("fast-decode-lp=1:lp=4"))
        self.assertEqual(got, ["fast-decode-lp=1", "lp=2"])

    def test_an_unreadable_preset_leaves_the_encoder_and_keeps_the_audio(
        self,
    ) -> None:
        for path in ("/nonexistent.json", preset(None)):
            with self.subTest(path):
                ns = load(FakeHandBrake(SCANS["spider-verse"]), path)
                args = options(ns["audio_track_arguments"]("/raw", "1"))
                self.assertNotIn("--encopts", args)
                self.assertIn("--audio", args)


class Command(unittest.TestCase):
    """The arguments as ARM's command line carries them, through a shell."""

    def test_the_shell_reads_them_back_as_written(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        ns = load(FakeHandBrake(SCANS["dredd"]))
        arguments = ns["audio_track_arguments"]("/raw", "48")
        echoed = subprocess.run(  # noqa: S602 - as ARM runs HandBrake
            f"printf '%s\\n' {arguments}",
            shell=True,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        self.assertEqual(echoed, shlex.split(arguments))


if __name__ == "__main__":
    unittest.main()
