"""Tests for reencode.py's own logic; what it calls of ARM is ARM's.

The log is shaped after job 105's and job 104's: ARM's command line, then
HandBrake's scan of the title and its job as JSON, appended to the same file.
"""

import json
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import reencode

OPTIONS = "lp=3:enable-variance-boost=1:enable-qm=1"
COMPLETED = Path("/root/video/completed")


def command(output: str, audio: str, rates: str, names: str) -> str:
    return (
        "2026-11-30 18:57:48 ARM: DEBUG: handbrake.run_handbrake_command:"
        " Sending command: nice HandBrakeCLI -i /root/video/raw/Disc"
        f" -o '{output}' --preset \"vulcanus-handbrake-preset\" -t 3"
        f" --audio {audio} --aencoder opus,opus --mixdown 7point1,7point1"
        f" --ab {rates} --aname {names}"
        " --preset-import-file /etc/arm/config/vulcanus-handbrake-preset.json"
        " --subtitle-default=none >> /root/logs/DISC.log 2>&1\n"
    )


def scan(*tracks: str) -> str:
    listed = "".join(f"    + {n}, {t}\n" for n, t in enumerate(tracks, 1))
    return (
        "+ title 3:\n"
        "  + chapters:\n"
        "    + 1: duration 00:11:03\n"
        f"  + audio tracks:\n{listed}"
        "  + subtitle tracks:\n"
        "    + 1, English (PGS)\n"
        "[00:09:52] 1 job(s) to process\n"
    )


def job(tracks: list[int], rates: list[int], quality: float = 26.0) -> str:
    body = {
        "Audio": {
            "AudioList": [
                {"Track": t - 1, "Bitrate": r}
                for t, r in zip(tracks, rates, strict=True)
            ]
        },
        "Video": {"Quality": quality, "Tune": "psnr", "Options": OPTIONS},
    }
    return f"[00:09:52] json job:\n{json.dumps(body, indent=4)}\n[00:09:52] OS: Linux\n"


DTS_CORE = "English (DTS, 5.1 ch, 1536 kbps) (iso639-2: eng), 48000Hz"
DTS_HD = "English (DTS-HD MA, 5.1 ch) (iso639-2: eng)"
COMMENTARY = "English (AC3, 2.0 ch, 192 kbps) (iso639-2: eng), 48000Hz"


def stream(channels: int, *, default: bool = False) -> dict:
    return {
        "codec_type": "audio",
        "codec_name": "opus",
        "channels": channels,
        "disposition": {"default": int(default)},
    }


class Log(unittest.TestCase):
    def test_reads_each_encode_with_its_scan_and_job(self) -> None:
        log = (
            command("/t/title_3.mkv", "2,3", "320,192", "'Surround 5.1',Stereo")
            + scan(DTS_CORE, DTS_HD, COMMENTARY)
            + job([2, 3], [320, 192])
            + command("/t/title_8.mkv", "1", "192", "Stereo")
            + scan(COMMENTARY)
            + job([1], [192])
        )
        first, second = reencode.encodes(log)
        self.assertEqual(first["output"], "/t/title_3.mkv")
        self.assertEqual(first["audio"], {"audio": ["2", "3"], "ab": ["320", "192"]})
        self.assertEqual(first["tracks"], {1: DTS_CORE, 2: DTS_HD, 3: COMMENTARY})
        self.assertEqual(first["job"]["Video"]["Quality"], 26.0)
        self.assertEqual(second["tracks"], {1: COMMENTARY})

    def test_the_subtitle_list_is_not_audio(self) -> None:
        self.assertEqual(reencode.scanned_audio(scan(COMMENTARY)), {1: COMMENTARY})

    def test_an_encode_that_never_started_has_no_job(self) -> None:
        log = command("/t/title_3.mkv", "1", "192", "Stereo") + scan(COMMENTARY)
        (only,) = reencode.encodes(log)
        self.assertIsNone(only["job"])
        problems = reencode.encode_problems(only, "bluray", OPTIONS, [])
        self.assertEqual(problems, ["no json job in the log"])


class Encode(unittest.TestCase):
    def encode(
        self, audio: str, rates: str, ran: list[int], quality: float = 26.0
    ) -> dict:
        log = (
            command("/t/title_3.mkv", audio, rates, "x")
            + scan(DTS_CORE, DTS_HD, COMMENTARY)
            + job(ran, [int(r) for r in rates.split(",")], quality)
        )
        return reencode.encodes(log)[0]

    def test_the_lossless_track_first_and_the_core_left_out_passes(self) -> None:
        encode = self.encode("2,3", "320,192", [2, 3])
        streams = [stream(6, default=True), stream(2)]
        self.assertEqual(
            reencode.encode_problems(encode, "bluray", OPTIONS, streams), []
        )

    def test_a_core_kept_is_found(self) -> None:
        encode = self.encode("1,2,3", "320,320,192", [1, 2, 3])
        streams = [stream(6, default=True), stream(6), stream(2)]
        problems = reencode.encode_problems(encode, "bluray", OPTIONS, streams)
        self.assertIn("audio 1 is the core of 2", problems)
        self.assertIn("the first audio is 1, not lossless 2", problems)

    def test_the_old_preset_is_found(self) -> None:
        encode = self.encode("2,3", "320,192", [2, 3], quality=30.0)
        streams = [stream(6, default=True), stream(2)]
        problems = reencode.encode_problems(encode, "bluray", OPTIONS, streams)
        self.assertEqual(problems, ["quality 30.0, not 26.0"])

    def test_a_dvd_wants_its_own_quality(self) -> None:
        encode = self.encode("2,3", "320,192", [2, 3], quality=26.0)
        streams = [stream(6, default=True), stream(2)]
        problems = reencode.encode_problems(encode, "dvd", OPTIONS, streams)
        self.assertEqual(problems, ["quality 26.0, not 24.0"])

    def test_audio_left_to_the_preset_is_found(self) -> None:
        log = (
            "Sending command: nice HandBrakeCLI -i /r -o '/t/title_3.mkv' -t 3"
            " --preset-import-file p.json >> l 2>&1\n"
            + scan(COMMENTARY)
            + job([1], [192])
        )
        problems = reencode.encode_problems(
            reencode.encodes(log)[0], "bluray", OPTIONS, [stream(2, default=True)]
        )
        self.assertIn("the audio was left to the preset", problems)

    def test_a_title_with_no_audio_needs_none_named(self) -> None:
        # A New Era's title 1, a disclaimer card: its scan lists no audio, so
        # the edit names none and HandBrake encodes none.
        log = (
            "Sending command: nice HandBrakeCLI -i /r -o '/t/title_1.mkv' -t 1"
            " --preset-import-file p.json >> l 2>&1\n" + scan() + job([], [])
        )
        problems = reencode.encode_problems(
            reencode.encodes(log)[0], "bluray", OPTIONS, []
        )
        self.assertEqual(problems, [])

    def test_a_downmixed_or_unflagged_first_track_is_found(self) -> None:
        encode = self.encode("2,3", "320,192", [2, 3])
        streams = [stream(2), stream(2, default=True)]
        problems = reencode.encode_problems(encode, "bluray", OPTIONS, streams)
        self.assertIn("audio stream 1 has 2 channels at 320 kb/s", problems)
        self.assertIn("the first audio has 2 channels, its source 6", problems)
        self.assertIn("audio default flags [0, 1], not the first alone", problems)

    def test_a_core_is_only_one_in_its_lossless_tracks_language(self) -> None:
        french = "Francais (AC3, 5.1 ch, 448 kbps) (iso639-2: fra), 48000Hz"
        log = (
            command("/t/title_3.mkv", "1,2", "320,320", "x")
            + scan(DTS_HD, french, "Francais (TrueHD, 5.1 ch) (iso639-2: fra)")
            + job([1, 2], [320, 320])
        )
        problems = reencode.chosen_problems(reencode.encodes(log)[0], [1, 2])
        self.assertIn("audio 2 is the core of 3", problems)
        log = log.replace("Francais (AC3", "English (AC3")
        self.assertEqual(reencode.chosen_problems(reencode.encodes(log)[0], [1, 2]), [])


class Atmos(unittest.TestCase):
    # A New Era's (job 78) title 57, as HandBrake scans it.
    TRACKS = (
        "English (AC3, 5.1 ch, 448 kbps) (iso639-2: eng), 48000Hz, 448000bps",
        "English (Dolby TrueHD + Dolby Atmos, 7.1 ch) (iso639-2: eng)",
        "espa\u00f1ol (AC3, 5.1 ch, 640 kbps) (iso639-2: spa), 48000Hz, 640000bps",
    )

    def encode(self, audio: str, rates: str) -> dict:
        log = (
            command("/t/title_57.mkv", audio, rates, "x")
            + scan(*self.TRACKS)
            + job(
                [int(a) for a in audio.split(",")], [int(r) for r in rates.split(",")]
            )
        )
        return reencode.encodes(log)[0]

    def test_the_atmos_track_first_passes(self) -> None:
        encode = self.encode("2,3", "384,320")
        streams = [stream(8, default=True), stream(6)]
        self.assertEqual(
            reencode.encode_problems(encode, "bluray", OPTIONS, streams), []
        )

    def test_its_core_kept_is_found(self) -> None:
        encode = self.encode("1,2,3", "320,384,320")
        streams = [stream(6, default=True), stream(8), stream(6)]
        problems = reencode.encode_problems(encode, "bluray", OPTIONS, streams)
        self.assertIn("audio 1 is the core of 2", problems)
        self.assertIn("the first audio is 1, not lossless 2", problems)


class Bitrate(unittest.TestCase):
    def test_each_layout_at_its_edge(self) -> None:
        expected = {1: 96, 2: 192, 3: 320, 6: 320, 7: 384, 8: 384, 9: None}
        for channels, rate in expected.items():
            with self.subTest(channels=channels):
                self.assertEqual(reencode.bitrate(channels), rate)

    def test_channels_count_the_lfe(self) -> None:
        self.assertEqual(reencode.channels(DTS_HD), 6)
        self.assertEqual(reencode.channels("English (TrueHD, 7.1 ch)"), 8)
        self.assertIsNone(reencode.channels("English (DTS-HD MA)"))


class Duration(unittest.TestCase):
    def test_a_second_apart_passes_and_more_fails(self) -> None:
        self.assertIsNone(reencode.duration_problem(5561.756, 5562.756))
        self.assertIsNotNone(reencode.duration_problem(5561.756, 5562.766))

    def test_a_title_with_no_old_transcode_needs_only_a_duration(self) -> None:
        self.assertIsNone(reencode.duration_problem(641.0, None))
        self.assertEqual(reencode.duration_problem(None, None), "no duration")


class Record(unittest.TestCase):
    # HandBrake numbers titles/ by name, so its featurettes, B and D, come
    # before the documentary's E parts: 1 and 2 to the disc's 5 and 17.
    DVD: ClassVar[dict] = {
        "folder": "/root/video/raw/Robin Hood",
        "form": "dvd-image",
        "check": {"sizes": "passed", "hashes": "passed"},
        "titles_compared": True,
        "orders": [],
        "titles": [
            {
                "handbrake_title": 3,
                "disc_title": 1,
                "extracted": "/root/video/raw/Robin Hood/titles/E1_t00.mkv",
                "transcode": f"{COMPLETED}/movies/Robin Hood (2010)/title_3.mkv",
                "reason": None,
                "interleaved": False,
                "parts": [{"disc_title": 2, "start": 0.0}],
            },
            {
                "handbrake_title": 4,
                "disc_title": 2,
                "extracted": "/root/video/raw/Robin Hood/titles/E2_t01.mkv",
                "transcode": None,
                "reason": "played_by_kept_titles",
                "played_by": {"disc_title": 1},
            },
            {
                "handbrake_title": 1,
                "disc_title": 5,
                "extracted": "/root/video/raw/Robin Hood/titles/B3_t04.mkv",
                "transcode": f"{COMPLETED}/movies/Robin Hood (2010)/extras/title_1.mkv",
                "reason": None,
            },
            {
                "handbrake_title": 2,
                "disc_title": 17,
                "extracted": "/root/video/raw/Robin Hood/titles/D1_t05.mkv",
                "transcode": None,
                "reason": "played_by_kept_titles",
            },
            {
                "handbrake_title": None,
                "disc_title": 9,
                "transcode": None,
                "reason": "not_extracted",
            },
        ],
    }

    def test_a_reset_keeps_what_the_disc_is_and_drops_what_was_compared(self) -> None:
        reset = reencode.reset_record(self.DVD)
        self.assertNotIn("titles_compared", reset)
        self.assertNotIn("orders", reset)
        self.assertEqual(
            reset["titles"],
            [
                {
                    "handbrake_title": 3,
                    "disc_title": 1,
                    "extracted": "/root/video/raw/Robin Hood/titles/E1_t00.mkv",
                },
                {
                    "handbrake_title": 4,
                    "disc_title": 2,
                    "extracted": "/root/video/raw/Robin Hood/titles/E2_t01.mkv",
                },
                {
                    "handbrake_title": 1,
                    "disc_title": 5,
                    "extracted": "/root/video/raw/Robin Hood/titles/B3_t04.mkv",
                },
                {
                    "handbrake_title": 2,
                    "disc_title": 17,
                    "extracted": "/root/video/raw/Robin Hood/titles/D1_t05.mkv",
                },
                {
                    "handbrake_title": None,
                    "disc_title": 9,
                    "transcode": None,
                    "reason": "not_extracted",
                },
            ],
        )
        self.assertTrue(self.DVD["titles_compared"], "the saved record is unchanged")

    def test_transcodes_are_the_titles_with_one(self) -> None:
        self.assertEqual(
            reencode.transcodes(self.DVD),
            {
                3: f"{COMPLETED}/movies/Robin Hood (2010)/title_3.mkv",
                1: f"{COMPLETED}/movies/Robin Hood (2010)/extras/title_1.mkv",
            },
        )
        self.assertEqual(reencode.transcodes(None), {})

    def test_a_dvd_is_encoded_from_its_image_and_a_bluray_from_its_backup(
        self,
    ) -> None:
        dvd = {**self.DVD, "image": "/root/video/raw/Robin Hood/Robin Hood.iso"}
        self.assertEqual(
            reencode.source(dvd), Path("/root/video/raw/Robin Hood/Robin Hood.iso")
        )
        bluray = {"folder": "/root/video/raw/Downton Abbey", "form": "bluray-backup"}
        self.assertEqual(reencode.source(bluray), Path("/root/video/raw/Downton Abbey"))
        with self.assertRaises(ValueError):
            reencode.source({"folder": "/r", "form": "mkv-titles"})
        with self.assertRaises(ValueError, msg="a DVD image with no image named"):
            reencode.source(self.DVD)

    def test_only_a_dvd_is_extracted_and_beside_its_titles(self) -> None:
        self.assertEqual(
            reencode.extraction("/root/video/raw/Robin Hood/Robin Hood.iso", "17"),
            Path("/root/video/raw/Robin Hood/titles-17"),
        )
        self.assertIsNone(reencode.extraction("/root/video/raw/Downton Abbey", "17"))

    def test_transcodes_are_keyed_by_the_discs_own_names(self) -> None:
        # HandBrake's numbers for a DVD's titles move with what is extracted;
        # the disc's own title numbers don't.
        self.assertEqual(
            reencode.transcodes_by_disc(self.DVD),
            {
                "disc title 1": (
                    3,
                    f"{COMPLETED}/movies/Robin Hood (2010)/title_3.mkv",
                ),
                "disc title 5": (
                    1,
                    f"{COMPLETED}/movies/Robin Hood (2010)/extras/title_1.mkv",
                ),
            },
        )
        bluray = {
            "titles": [
                {"handbrake_title": 57, "playlist": "00612.mpls", "transcode": "/a"},
                {"handbrake_title": 54, "playlist": "00156.mpls", "transcode": None},
            ]
        }
        self.assertEqual(
            reencode.transcodes_by_disc(bluray), {"00612.mpls": (57, "/a")}
        )

    def test_only_a_copy_that_passed_both_checks_is_whole(self) -> None:
        self.assertEqual(reencode.whole(self.DVD), [])
        self.assertEqual(
            reencode.whole({"check": {"sizes": "passed", "hashes": "not_run"}}),
            ["check hashes not_run"],
        )
        self.assertEqual(
            reencode.whole({"check": {"sizes": "passed"}}),
            ["checks ['sizes'], not sizes and hashes"],
        )

    def test_a_check_reads_only_its_own_runs_log(self) -> None:
        first = "x ARM: INFO: reencode.run: Re-encoding job 78 from /r\nold\n"
        second = "y ARM: INFO: reencode.run: Re-encoding job 78 from /r\nnew\n"
        self.assertEqual(reencode.this_run(first + second, 78), second)
        self.assertEqual(reencode.this_run("no run\n", 78), "no run\n")


class OldTranscodes(unittest.TestCase):
    OLD: ClassVar[dict[int, str]] = {
        2: str(COMPLETED / "movies/Promo (2013)/extras/title_2.mkv"),
        6: str(COMPLETED / "movies/Promo (2013)/title_6.mkv"),
        9: "/root/video/raw/Promo/title_9.mkv",
    }

    def test_only_old_files_under_completed_and_named_by_none_are_deleted(
        self,
    ) -> None:
        doomed, shared = reencode.to_delete(self.OLD, {self.OLD[6]}, COMPLETED)
        self.assertEqual(doomed, [Path(self.OLD[2])])
        self.assertEqual(shared, [Path(self.OLD[6])])

    def test_a_movies_folder_empties_after_its_extras(self) -> None:
        self.assertEqual(
            reencode.emptied([Path(self.OLD[2]), Path(self.OLD[6])], COMPLETED),
            [
                COMPLETED / "movies/Promo (2013)/extras",
                COMPLETED / "movies/Promo (2013)",
            ],
        )

    def test_a_series_folder_empties_but_never_its_type_folder(self) -> None:
        episode = COMPLETED / "tv/Show (2010-2015)/title_2.mkv"
        self.assertEqual(
            reencode.emptied([episode], COMPLETED), [COMPLETED / "tv/Show (2010-2015)"]
        )

    def test_a_renamed_folder_moves_its_transcodes(self) -> None:
        self.assertEqual(
            reencode.moved(
                str(COMPLETED / "tv/Show_1/title_2.mkv"),
                COMPLETED / "tv/Show_1",
                COMPLETED / "tv/Show",
            ),
            str(COMPLETED / "tv/Show/title_2.mkv"),
        )
        with self.assertRaises(ValueError):
            reencode.moved("/elsewhere/title_2.mkv", COMPLETED / "tv/Show_1", COMPLETED)


class Status(unittest.TestCase):
    # Shaped after job 78's log: a title too short, the film, HandBrake's
    # progress rewritten in place, and a skip.
    LOG = (
        "2026-12-03 16:02:53 ARM: INFO: handbrake.handbrake_all: Track #2 of 116."
        " Length (14) is less than minimum length (420). Skipping...\n"
        "2026-12-03 16:02:53 ARM: INFO: handbrake.handbrake_all: Processing track"
        " #57 of 116. Length is 7472 seconds.\n"
        "[16:02:54] Skipping subtitle scan.  No suitable subtitle tracks.\n"
        "2026-12-03 16:02:53 ARM: INFO: handbrake.handbrake_all: Track #58 of 116."
        " It is played whole by title 57. Skipping...\n"
        "Encoding: task 2 of 2, 16.02 % (13.66 fps)\r"
        "Encoding: task 2 of 2, 16.04 % (13.66 fps, ETA 03h49m05s)\r"
    )

    def test_titles_taken_and_skipped_are_events_and_short_ones_are_not(
        self,
    ) -> None:
        lines = reencode.progress(self.LOG)
        self.assertEqual(len(lines), 3)
        self.assertIn("Processing track #57", lines[0])
        self.assertIn("played whole by title 57", lines[1])

    def test_the_progress_is_the_latest_rewrite(self) -> None:
        self.assertEqual(
            reencode.progress(self.LOG)[-1],
            "Encoding: task 2 of 2, 16.04 % (13.66 fps, ETA 03h49m05s)",
        )

    def test_a_log_line_run_onto_the_progress_is_left_off(self) -> None:
        log = (
            "Encoding: task 2 of 2, 99.83 % (8.21 fps, ETA 00h00m07s)"
            "[21:23:54] mux: track 0, 13570 frames\n"
        )
        self.assertEqual(
            reencode.progress(log),
            ["Encoding: task 2 of 2, 99.83 % (8.21 fps, ETA 00h00m07s)"],
        )

    def test_a_log_with_no_encode_yet_has_no_progress(self) -> None:
        self.assertEqual(reencode.progress("nothing yet\n"), [])

    def test_how_a_run_ended_is_an_event(self) -> None:
        log = "x ARM: INFO: reencode.run: Re-encode of job 78 complete: {}\n"
        self.assertEqual(reencode.progress(log), [log.strip()])

    def test_the_phase_is_read_from_the_first_line(self) -> None:
        self.assertEqual(reencode.phase_of("phase running\nmore"), "running")
        self.assertEqual(
            reencode.phase_of("phase restored RuntimeError('x')"), "restored"
        )
        self.assertIsNone(reencode.phase_of("error: unable to upgrade connection"))
        self.assertIsNone(reencode.phase_of(""))


class Watch(unittest.TestCase):
    """--watch, with the pod and the clock stood in for."""

    def watch(self, phases: list[object], seconds: int = 3600) -> list[list[str]]:
        calls: list[list[str]] = []
        now = [0.0]
        looks = iter(phases)

        def remote(arguments: list[str], *, capture: bool = False) -> object:
            calls.append(arguments)
            if not capture:
                return subprocess.CompletedProcess(arguments, 0)
            phase = next(looks)
            if isinstance(phase, Exception):
                raise phase
            return subprocess.CompletedProcess(arguments, 0, f"phase {phase}\n")

        def sleep(seconds: float) -> None:
            now[0] += seconds

        def monotonic() -> float:
            return now[0]

        with (
            mock.patch.object(reencode, "remote", remote),
            mock.patch.object(reencode.time, "monotonic", monotonic),
            mock.patch.object(reencode.time, "sleep", sleep),
        ):
            reencode.watch(78, seconds)
        self.elapsed = now[0]
        return calls

    def test_it_stops_when_the_run_leaves_running(self) -> None:
        calls = self.watch(["running", "running", "encoded"])
        self.assertEqual(len(calls), 4, "three looks, then the report")
        self.assertEqual(self.elapsed, 2 * reencode.POLL_SECONDS)

    def test_it_reports_at_its_limit_while_still_running(self) -> None:
        limit = reencode.WATCH_SECONDS
        calls = self.watch(["running"] * 100, seconds=limit)
        self.assertEqual(self.elapsed, limit)
        self.assertLess(limit, 50 * 60, "within the 50 minutes asked for")
        self.assertEqual(calls[-1], ["78", "--status"])

    def test_a_run_not_yet_written_is_given_one_more_look(self) -> None:
        calls = self.watch(["none", "running", "encoded"])
        self.assertEqual(len(calls), 4)

    def test_a_run_that_never_appears_is_reported_after_two_looks(self) -> None:
        calls = self.watch(["none", "none"])
        self.assertEqual(len(calls), 3)

    def test_a_failed_look_is_waited_past(self) -> None:
        calls = self.watch([RuntimeError("not one running ARM pod"), "encoded"])
        self.assertEqual(len(calls), 3)


class Extract(unittest.TestCase):
    """extract(), with ARM's extraction stood in for."""

    def test_the_job_counts_every_title_extracted(self) -> None:
        # Job 92's rip counted 6 titles at seven minutes; extracted again at a
        # minute it has 12, and handbrake_all encodes none numbered above the
        # job's count.
        with tempfile.TemporaryDirectory() as raw:
            fresh = Path(raw, "titles-17973")
            updates: list[dict] = []

            def extract_dvd(_job: object, _iso: str, titles: str, _info: list) -> str:
                for n in range(12):
                    Path(titles, f"D4-A{n:02}_t{n:02}.mkv").write_bytes(b"")
                Path(titles, "not-a-title.txt").write_bytes(b"")
                return titles

            arm = types.SimpleNamespace(
                utils=types.SimpleNamespace(
                    database_updater=lambda fields, _job: updates.append(fields)
                ),
                makemkv=types.SimpleNamespace(
                    _arm_dvd_info=lambda _job, _iso: [],
                    _arm_extract_dvd=extract_dvd,
                ),
            )
            state = {"extracted_to": str(fresh), "source": f"{raw}/d.iso"}
            reencode.extract(arm, types.SimpleNamespace(no_of_titles=6), state)
        self.assertEqual(updates[-1], {"no_of_titles": 12})


class ExtrasOnly(unittest.TestCase):
    """--extras: the titles the rip's MINLENGTH passed over, beside the rest."""

    # Job 113, Into the Spider-Verse, ripped at seven minutes. The rip kept the
    # film as title 1 and two featurettes; today TheDiscDB names the film with
    # its credits, title 117, and labels one short title, 114, of four.
    LENGTHS: ClassVar[dict[int, int]] = {
        1: 6325,
        5: 90,
        112: 100,
        113: 110,
        114: 241,
        115: 684,
        116: 684,
        117: 7010,
        118: 7010,
    }
    TODAY: ClassVar[dict[int, str]] = {
        1: "is played whole by title 117",
        5: "is short, and TheDiscDB labels it as nothing to keep",
        112: "is short, and TheDiscDB labels it as nothing to keep",
        113: "is short, and TheDiscDB labels it as nothing to keep",
        115: "is played whole by title 117",
        118: "plays titles 1, 116 in turn",
    }
    SAVED: ClassVar[dict] = {
        "titles": [
            {
                "handbrake_title": 1,
                "playlist": "00001.mpls",
                "transcode": "/c/s/title_1.mkv",
                "reason": None,
            },
            {
                "handbrake_title": 115,
                "playlist": "00247.mpls",
                "transcode": "/c/s/extras/title_115.mkv",
                "reason": None,
            },
            {
                "handbrake_title": 116,
                "playlist": "00248.mpls",
                "transcode": "/c/s/extras/title_116.mkv",
                "reason": None,
            },
            {
                "handbrake_title": 117,
                "playlist": "00249.mpls",
                "transcode": None,
                "reason": "played_by_kept_titles",
                "played_by": {"playlist": "00001.mpls"},
            },
        ],
        "titles_compared": True,
        "orders": [{"playlist": "00001.mpls", "mismatch": 0.1}],
    }

    def job(self) -> types.SimpleNamespace:
        tracks = [
            types.SimpleNamespace(track_number=str(n), length=length)
            for n, length in self.LENGTHS.items()
        ]
        return types.SimpleNamespace(
            tracks=types.SimpleNamespace(filter_by=lambda **_: tracks)
        )

    def test_only_titles_the_rip_passed_over_are_encoded(self) -> None:
        def duplicate_titles(_srcpath: str, _job: object) -> dict[int, str]:
            return dict(self.TODAY)

        skip = reencode.extras_only(duplicate_titles, 420)("/r/s", self.job())
        encoded = set(self.LENGTHS) - set(skip)
        self.assertEqual(encoded, {114}, "not today's film, title 117")
        self.assertEqual(skip[1], self.TODAY[1], "ARM's own reasons stand")
        self.assertIn("the rip chose for it", skip[117])

    def test_a_title_at_the_rips_minlength_was_the_rips_to_choose(self) -> None:
        # ARM passes over a title only when its length is below MINLENGTH.
        self.assertEqual(reencode.shorter_than({1: 419, 2: 420, 3: 421}, 420), {1})

    def test_the_rips_choices_stand_and_todays_short_titles_join_them(self) -> None:
        today = {
            "titles": [
                {
                    "handbrake_title": 1,
                    "playlist": "00001.mpls",
                    "transcode": None,
                    "reason": "played_by_kept_titles",
                    "played_by": {"playlist": "00249.mpls"},
                },
                {
                    "handbrake_title": 5,
                    "playlist": "00005.mpls",
                    "transcode": None,
                    "reason": "short_and_unlabelled",
                },
                {
                    "handbrake_title": 114,
                    "playlist": "00246.mpls",
                    "transcode": "/c/s_17/extras/title_114.mkv",
                    "reason": None,
                },
                {
                    "handbrake_title": 115,
                    "playlist": "00247.mpls",
                    "transcode": None,
                    "reason": "played_by_kept_titles",
                },
                {
                    "handbrake_title": 116,
                    "playlist": "00248.mpls",
                    "transcode": None,
                    "reason": None,
                },
                {
                    "handbrake_title": 117,
                    "playlist": "00249.mpls",
                    "transcode": None,
                    "reason": None,
                },
            ],
            "titles_compared": True,
            "orders": [],
            "thediscdb_content_hash": "28C5",
        }
        short = reencode.shorter_than(self.LENGTHS, 420)
        record = reencode.merge_record(self.SAVED, today, short)
        self.assertEqual(
            reencode.transcodes(record),
            {
                1: "/c/s/title_1.mkv",
                115: "/c/s/extras/title_115.mkv",
                116: "/c/s/extras/title_116.mkv",
                114: "/c/s_17/extras/title_114.mkv",
            },
        )
        by = {t["handbrake_title"]: t for t in record["titles"]}
        self.assertEqual(by[117]["played_by"], {"playlist": "00001.mpls"}, "the rip's")
        self.assertEqual(by[5]["reason"], "short_and_unlabelled")
        self.assertEqual(record["orders"], self.SAVED["orders"])
        self.assertEqual(record["thediscdb_content_hash"], "28C5")
        self.assertIsNone(
            self.SAVED["titles"][3]["transcode"], "the input is unchanged"
        )

    def test_transcodes_another_job_names_need_a_full_run(self) -> None:
        # Job 110's record names job 109's files, which ARM refused to move
        # onto; kept, 110's own episodes would never be encoded.
        with tempfile.TemporaryDirectory() as tmp:
            mine = Path(tmp, "title_8.mkv")
            mine.write_bytes(b"")
            kept = {8: str(mine)}
            self.assertEqual(reencode.kept_problems(kept, set()), [])
            problems = reencode.kept_problems(kept, {str(mine)})
            self.assertEqual(len(problems), 1)
            self.assertIn("needs a full run", problems[0])
            self.assertEqual(
                reencode.kept_problems({8: f"{tmp}/gone.mkv"}, set()),
                [f"{tmp}/gone.mkv is not there"],
            )
        self.assertEqual(
            reencode.kept_problems({}, set()), ["it records no transcodes to keep"]
        )

    def test_a_new_file_meeting_one_already_there_is_found(self) -> None:
        # Jobs 106-108 share one folder; a title of 107's numbered as one of
        # 106's would land on it.
        with tempfile.TemporaryDirectory() as tmp:
            folder, final = Path(tmp, "Downton"), Path(tmp, "Downton_17")
            (folder / "extras").mkdir(parents=True)
            (folder / "title_72.mkv").write_bytes(b"")
            added = {
                "00300.mpls": (72, str(final / "title_72.mkv")),
                "00301.mpls": (60, str(final / "title_60.mkv")),
            }
            self.assertEqual(
                reencode.clashes(added, final, folder), [folder / "title_72.mkv"]
            )

    def test_no_new_file_is_moved_as_the_film(self) -> None:
        # Shrek the Third, a DVD movie: ARM's movie route would take the
        # largest file in the folder for the film, and the folder holds only
        # the new extras.
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            for name in ("title_6.mkv", "title_7.mkv"):
                (scratch / name).write_bytes(b"x" * 10)
            tracks = [
                types.SimpleNamespace(filename="title_6.mkv"),
                types.SimpleNamespace(filename="title_7.mkv"),
                types.SimpleNamespace(filename=""),
                types.SimpleNamespace(filename="title_3.mkv"),
            ]
            moves = []
            job = types.SimpleNamespace(
                tracks=types.SimpleNamespace(filter_by=lambda **_: tracks)
            )
            arm = types.SimpleNamespace(
                utils=types.SimpleNamespace(
                    move_files=lambda _base, name, _job, main: moves.append(
                        (name, main)
                    )
                )
            )
            reencode.move_extras(arm, job, scratch)
        self.assertEqual(moves, [("title_6.mkv", False), ("title_7.mkv", False)])

    def test_only_the_seven_blurays_take_extras_alone_and_only_alone(self) -> None:
        self.assertEqual(reencode.EXTRAS_ONLY, {106, 107, 108, 109, 110, 111, 113})
        self.assertFalse(reencode.EXTRAS_ONLY & reencode.JOBS)
        # Shrek the Third, a DVD: redone in full, never by its extras alone.
        self.assertNotIn(105, reencode.EXTRAS_ONLY)
        self.assertIn(105, reencode.REDONE_IN_FULL)
        self.assertFalse(reencode.REDONE_IN_FULL & reencode.EXTRAS_ONLY)


class Placement(unittest.TestCase):
    def test_the_folder_is_named_for_the_corrected_identity(self) -> None:
        # Job 85: ARM filed it a movie under OMDb's promo title; the run
        # gives it job 103's identity, and its episodes belong in tv/.
        job = types.SimpleNamespace(
            title="Downton-Abbey-Season-4-Promo", year="2013", video_type="movie"
        )

        def prepare(_arm: object, job: object, state: dict) -> None:
            for field, value in state["identity"].items():
                setattr(job, field, value)

        arm = types.SimpleNamespace(
            config={"TRANSCODE_PATH": "/t", "COMPLETED_PATH": "/nonexistent-c"},
            utils=types.SimpleNamespace(
                convert_job_type=lambda kind: "tv" if kind == "series" else "movies",
                fix_job_title=lambda job: f"{job.title} ({job.year})",
            ),
        )
        state = {
            "source": "/r/Downton-Abbey-Season-4-Promo",
            "identity": {
                "title": "Downton Abbey",
                "year": "2010-2015",
                "video_type": "series",
            },
        }
        with mock.patch.object(reencode, "prepare", prepare):
            scratch, final = reencode.prepare_and_place(arm, job, state, "17")
        self.assertEqual(final, Path("/nonexistent-c/tv/Downton Abbey (2010-2015)"))
        self.assertEqual(scratch, Path("/t/tv/Downton Abbey (2010-2015)_reencode_17"))
        self.assertEqual(state["final"], str(final))
        self.assertIsNone(state["extracted_to"], "a Blu-ray extracts nothing")


class Discs(unittest.TestCase):
    def test_the_twenty_one_discs(self) -> None:
        self.assertEqual(len(reencode.JOBS), 21)
        self.assertTrue(set(reencode.IDENTITY_OF) <= reencode.JOBS)
        self.assertTrue(set(reencode.IDENTITY_OF.values()) <= reencode.JOBS)

    def test_a_failed_transcode_is_apart_from_them(self) -> None:
        self.assertFalse(reencode.FAILED_TRANSCODE & reencode.JOBS)


class ReleaseDrive(unittest.TestCase):
    """A finished job lets go of its drive, so ARM takes the next disc."""

    def test_the_drive_holding_the_job_is_released(self) -> None:
        drive = mock.Mock()
        reencode.release_drive(mock.Mock(drive=drive))
        drive.release_current_job.assert_called_once_with()

    def test_a_job_on_no_drive_is_left_alone(self) -> None:
        reencode.release_drive(mock.Mock(drive=None))


class Blockers(unittest.TestCase):
    """Which jobs a run refuses, with ARM and the pod stood in for."""

    def blockers(self, job_id: int, status: str) -> list[str]:
        job = mock.Mock(job_id=job_id, status=status)
        query = mock.Mock()
        query.filter.return_value = []
        arm = mock.Mock(Job=mock.Mock(query=query))
        arm.Job.status.notin_.return_value = None
        with (
            mock.patch.object(reencode, "read_state", return_value=None),
            mock.patch.object(reencode, "busy", return_value=[]),
        ):
            return reencode.blockers(arm, job, None)

    def test_a_disc_of_the_set_needs_a_successful_job(self) -> None:
        self.assertNotIn("the job is fail", self.blockers(78, "success"))
        self.assertIn("the job is fail", self.blockers(78, "fail"))

    def test_a_failed_transcode_is_finished_from_its_failure(self) -> None:
        problems = self.blockers(113, "fail")
        self.assertNotIn("the job is fail", problems)
        self.assertFalse([p for p in problems if "not one of" in p])

    def test_any_other_job_is_refused(self) -> None:
        self.assertIn(
            "job 112 is not one of the discs to re-encode", self.blockers(112, "fail")
        )


class ContentHash(unittest.TestCase):
    """A record without the disc's content hash gets it from the backup."""

    HASH = "6586016A6669180E10B1667F1F636F18"
    BLURAY: ClassVar[dict] = {
        "folder": "/root/video/raw/Downton-Abbey",
        "form": "bluray-backup",
        "titles": [],
    }

    def arm(self) -> mock.Mock:
        arm = mock.Mock()
        arm.utils._arm_content_hash.return_value = self.HASH  # noqa: SLF001
        return arm

    def test_a_bluray_backup_is_hashed_by_arms_code(self) -> None:
        arm = self.arm()
        self.assertEqual(reencode.content_hash(arm, self.BLURAY), self.HASH)
        arm.utils._arm_content_hash.assert_called_once_with(  # noqa: SLF001
            "/root/video/raw/Downton-Abbey"
        )

    def test_a_recorded_hash_is_kept_and_nothing_read(self) -> None:
        arm = self.arm()
        record = {**self.BLURAY, "thediscdb_content_hash": "0" * 32}
        self.assertEqual(reencode.content_hash(arm, record), "0" * 32)
        arm.utils._arm_content_hash.assert_not_called()  # noqa: SLF001

    def test_a_dvd_image_is_not_opened(self) -> None:
        arm = self.arm()
        self.assertIsNone(reencode.content_hash(arm, Record.DVD))
        arm.utils._arm_content_hash.assert_not_called()  # noqa: SLF001

    def test_the_run_starts_from_a_record_holding_it(self) -> None:
        state = {"saved": {"record": self.BLURAY}, "content_hash": self.HASH}
        fresh = reencode.fresh_record(state)
        self.assertEqual(fresh["thediscdb_content_hash"], self.HASH)
        self.assertNotIn("thediscdb_content_hash", self.BLURAY)

    def test_a_run_planned_before_it_was_read_starts_as_before(self) -> None:
        fresh = reencode.fresh_record({"saved": {"record": self.BLURAY}})
        self.assertNotIn("thediscdb_content_hash", fresh)


class Encopts(unittest.TestCase):
    """--encopts replaces the preset's SVT-AV1 options in the job's HB_ARGS."""

    def plan(self, disctype: str, encopts: str | None) -> dict:
        config = mock.Mock(
            HB_ARGS_BD="--preset-import-file p.json", HB_ARGS_DVD="-q 24"
        )
        job = mock.Mock(job_id=113, disctype=disctype, path="/p", config=config)
        record = {"folder": "/root/video/raw/X", "form": "bluray-backup"}
        arm = mock.Mock(config={})
        with (
            mock.patch.object(reencode, "record_of", return_value=record),
            mock.patch.object(reencode, "blockers", return_value=[]),
            mock.patch.object(reencode, "config_columns", return_value=[]),
            mock.patch.object(reencode, "content_hash", return_value=None),
        ):
            steps, _ = reencode.plan(arm, job, encopts)
        return steps

    def test_it_is_added_to_the_disc_types_arguments_whole(self) -> None:
        steps = self.plan("bluray", "lp=2:enable-qm=1")
        self.assertEqual(
            steps["config"],
            {"HB_ARGS_BD": "--preset-import-file p.json --encopts lp=2:enable-qm=1"},
        )
        self.assertEqual(steps["encopts"], "lp=2:enable-qm=1")

    def test_a_dvd_takes_it_in_its_own_arguments(self) -> None:
        self.assertEqual(
            self.plan("dvd", "lp=2")["config"], {"HB_ARGS_DVD": "-q 24 --encopts lp=2"}
        )

    def test_without_it_nothing_changes(self) -> None:
        steps = self.plan("bluray", None)
        self.assertEqual(steps["config"], {})
        self.assertIsNone(steps["encopts"])


if __name__ == "__main__":
    unittest.main()
