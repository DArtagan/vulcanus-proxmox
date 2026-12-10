"""Tests for arm-duplicate-titles.py, which is appended to ARM's handbrake.py.

Run with `python3 -m unittest discover -s .` from this directory.

The decision is tested on titles built from segments, shaped after discs
ripped here: a TV play-all, a bonus disc's documentary in parts, a film with
featurettes cut into it, a film assembled from clips the disc also offers
singly. Every decision is checked for the property that matters, that no title
is skipped unless the titles kept play it, and each threshold is tested on
both sides of its boundary. Reading a disc is tested against a playlist file
built byte by byte, and against lsdvd's and HandBrake's output as they print
it.
"""

import hashlib
import itertools
import json
import logging
import os
import struct
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from test_source_patches import arm_db, load_script, raw_copy

TICK = 45000


class Tracks(list):
    def filter_by(self, **criteria: object) -> "Tracks":
        return Tracks(
            t for t in self if all(getattr(t, k) == v for k, v in criteria.items())
        )


class FakeSubprocess:
    """subprocess, answering HandBrake's and lsdvd's commands with fixed output.

    lsdvd's output is printed as lsdvd 0.17 prints it, as bytes: libdvdread's
    warnings first, the device path and label copied in unescaped, and each
    track's title set number, `vts`, and frame rate, `fps`, only with -v. With
    `lsdvd_listing` false it prints the warnings alone.
    """

    SubprocessError = subprocess.SubprocessError
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.outputs: dict[str, str] = {}
        self.lsdvd_tracks: list[dict] = []
        self.lsdvd_listing = True
        self.lsdvd_warnings = ""
        self.lsdvd_label = "PINKY_AND_THE_BRAIN_D2"
        self.lsdvd_encoding = "utf-8"

    def run(self, cmd: list[str], **kwargs: object) -> types.SimpleNamespace:
        # As the real one does, before running anything.
        for arg in cmd:
            if not isinstance(arg, str | bytes | os.PathLike):
                kind = type(arg).__name__
                message = f"expected str, bytes or os.PathLike object, not {kind}"
                raise TypeError(message)
        self.commands.append(list(cmd))
        if cmd[0] == "lsdvd":
            stdout = self.lsdvd(cmd).encode(self.lsdvd_encoding)
            if kwargs.get("text"):
                stdout = stdout.decode()
        else:
            stdout = self.outputs[cmd[0]]
        return types.SimpleNamespace(stdout=stdout, returncode=0)

    def lsdvd(self, cmd: list[str]) -> str:
        if not self.lsdvd_listing:
            return self.lsdvd_warnings
        tracks = [
            {k: v for k, v in t.items() if k not in ("vts", "fps") or "-v" in cmd}
            for t in self.lsdvd_tracks
        ]
        return (
            f"{self.lsdvd_warnings}lsdvd = {{\n"
            f"  'device' : '{cmd[-1]}',\n"
            f"  'title' : '{self.lsdvd_label}',\n"
            "  'vmg_id' : 'DVDVIDEO-VMG',\n"
            "  'provider_id' : 'WARNER HOME VIDEO',\n"
            f"  'track' : {tracks!r},\n"
            "}\n"
        )


def load(test: unittest.TestCase, fake: FakeSubprocess | None = None) -> dict:
    """Load the appended code into a namespace standing in for handbrake.py's.

    Its database is the test's own, closed when the test ends.
    """
    ns = {
        "os": __import__("os"),
        "logging": logging,
        "subprocess": fake or FakeSubprocess(),
        "cfg": types.SimpleNamespace(
            # Typed as ARM's own config loads them from arm.yaml.
            arm_config={
                "MINLENGTH": 420,
                "MAXLENGTH": 99999,
                "HANDBRAKE_LOCAL": "HandBrakeCLI",
            }
        ),
        "db": types.SimpleNamespace(session=types.SimpleNamespace(commit=lambda: None)),
        "notices": [],
    }
    ns["utils"] = raw_copy(
        arm_db(test),
        NOTIFY_TITLE="ARM notification",
        notify=lambda _job, _title, body: ns["notices"].append(body),
    )
    # Loaded in the order they are appended to handbrake.py: the labels code
    # first, as the duplicate-titles code calls it.
    for name in ("arm-title-labels.py", "arm-duplicate-titles.py"):
        exec(compile(load_script(name), name, "exec"), ns)  # noqa: S102
    # No test reaches TheDiscDB. A test sets the labels its job's disc has in
    # ns["labels"], by job ID; a job with none set is a disc TheDiscDB
    # doesn't know.
    ns["arm_title_labels"] = lambda job: ns["labels"].get(job.job_id)
    ns["labels"] = {}
    return ns


def title(
    *segments: tuple, chapters: list[float] | None = None, playlist: str = ""
) -> dict:
    """Build a title of segments (source, start, end), one unit a second."""
    segs = [(source, start, end, float(end - start)) for source, start, end in segments]
    if chapters is None:
        chapters, at = [], 0.0
        for _, start, end, _ in segs:
            chapters.append(at)
            at += end - start
    return {
        "segments": segs,
        "chapters": chapters,
        "source": {"playlist": playlist} if playlist else {},
    }


def back_to_back(*parts: dict) -> dict:
    """Build a whole playing `parts` in turn, with a chapter at each join."""
    return title(*(seg[:3] for part in parts for seg in part["segments"]))


class Decision(unittest.TestCase):
    def setUp(self) -> None:
        self.ns = load(self)

    def decide(self, titles: dict, *, series: bool) -> tuple[dict, list]:
        skip, wholes = self.ns["_arm_duplicates"](titles, series=series)
        kept = [t["segments"] for n, t in titles.items() if n not in skip]
        units = self.ns["_arm_units"]
        for number in skip:
            played = self.ns["_arm_covered"](titles[number]["segments"], kept)
            self.assertGreaterEqual(
                played, 0.99 * units(titles[number]["segments"]), f"title {number} lost"
            )
        return skip, wholes

    def episodes(self) -> dict:
        eps = {n: title(("VTS1", n * 2000, n * 2000 + 1300)) for n in range(2, 6)}
        return {1: back_to_back(*eps.values()), **eps}

    def test_a_series_keeps_its_episodes_and_skips_the_play_all(self) -> None:
        skip, wholes = self.decide(self.episodes(), series=True)
        self.assertEqual(list(skip), [1])
        self.assertEqual(wholes[0]["kept"], "parts")
        # Its parts say what plays it.
        self.assertIsNone(getattr(skip[1], "played_by", None))
        self.assertEqual([p["title"] for p in wholes[0]["parts"]], [2, 3, 4, 5])

    def test_a_movie_keeps_the_whole_and_skips_its_parts(self) -> None:
        # Robin Hood's bonus disc: one documentary, and its three parts.
        skip, wholes = self.decide(self.episodes(), series=False)
        self.assertEqual(sorted(skip), [2, 3, 4, 5])
        self.assertEqual(wholes[0]["kept"], "whole")
        self.assertEqual(
            {n: r.played_by for n, r in skip.items()}, dict.fromkeys(skip, 1)
        )
        self.assertEqual(skip[2], "is played whole by title 1")
        self.assertEqual(
            [p["start"] for p in wholes[0]["parts"]], [0, 1300, 2600, 3900]
        )

    def test_a_whole_missing_a_chapter_at_a_join_keeps_its_parts(self) -> None:
        titles = self.episodes()
        titles[1]["chapters"].remove(2600.0)
        skip, _ = self.decide(titles, series=False)
        self.assertEqual(list(skip), [1])

    def test_a_chapter_a_second_from_the_join_marks_it(self) -> None:
        titles = self.episodes()
        titles[1]["chapters"] = [0.0, 1301.0, 2599.0, 3900.0]
        skip, _ = self.decide(titles, series=False)
        self.assertEqual(sorted(skip), [2, 3, 4, 5])

    def test_a_chapter_just_over_a_second_away_does_not(self) -> None:
        titles = self.episodes()
        titles[1]["chapters"] = [0.0, 1301.01, 2600.0, 3900.0]
        skip, _ = self.decide(titles, series=False)
        self.assertEqual(list(skip), [1])

    def test_a_film_with_featurettes_cut_in_is_skipped_and_reported(self) -> None:
        # X-Men: First Class's "X Marks the Spot": the film's clips, each followed
        # by a featurette's.
        film = title(("A", 0, 1500), ("B", 0, 2400), ("C", 0, 3000))
        featurettes = title(("x", 0, 120), ("y", 0, 130), ("z", 0, 240))
        mode = title(
            ("A", 0, 1500),
            ("x", 0, 120),
            ("B", 0, 2400),
            ("y", 0, 130),
            ("C", 0, 3000),
            ("z", 0, 240),
        )
        for series in (False, True):
            skip, wholes = self.decide(
                {1: film, 2: featurettes, 3: mode}, series=series
            )
            self.assertEqual(list(skip), [3])
            self.assertIn("interleaves titles 1 and 2", skip[3])
            self.assertTrue(wholes[0]["interleaved"])

    def test_featurettes_sharing_an_intro_are_not_interleaved(self) -> None:
        # Downton Abbey's: each featurette opens on one intro, which their
        # play-all plays once.
        a = title(("intro", 0, 10), ("A", 0, 440))
        b = title(("intro", 0, 10), ("B", 0, 560))
        whole = title(
            ("intro", 0, 10), ("A", 0, 440), ("B", 0, 560), chapters=[0.0, 450.0]
        )
        skip, wholes = self.decide({1: whole, 2: a, 3: b}, series=False)
        self.assertFalse(wholes[0]["interleaved"])
        self.assertEqual(sorted(skip), [2, 3])
        self.assertEqual([p["start"] for p in wholes[0]["parts"]], [10, 450])

    def test_what_only_a_part_plays(self) -> None:
        own = self.ns["_arm_own"](
            [("A", 0, 100, 10.0), ("B", 0, 50, 5.0)],
            [[("A", 20, 30, 1.0), ("A", 25, 40, 1.5)], [("B", 0, 50, 5.0)]],
        )
        self.assertEqual(own, [("A", 0, 20, 2.0), ("A", 40, 100, 6.0)])

    def test_a_film_built_from_clips_offered_singly_is_kept(self) -> None:
        # Dredd: four clips make the film, three of them titles of their own.
        parts = {
            n: title((f"c{n}", 0, length))
            for n, length in ((2, 2420), (3, 483), (4, 2472))
        }
        film = title(
            ("c2", 0, 2420), ("c3", 0, 483), ("short", 0, 376), ("c4", 0, 2472)
        )
        skip, wholes = self.decide({1: film, **parts}, series=False)
        self.assertEqual(skip, {})
        self.assertEqual(wholes, [])

    def test_parts_playing_exactly_ninety_nine_percent_are_enough(self) -> None:
        a, b = title(("A", 0, 495)), title(("B", 0, 495))
        whole = title(("A", 0, 495), ("B", 0, 495), ("unique", 0, 10))
        skip, _ = self.decide({1: whole, 2: a, 3: b}, series=True)
        self.assertEqual(list(skip), [1])

    def test_parts_playing_less_leave_everything_transcoded(self) -> None:
        # Alien's bonus disc and Scott Pilgrim: a whole holding pieces too short
        # to be titles of their own.
        a, b = title(("A", 0, 495)), title(("B", 0, 494))
        whole = title(("A", 0, 495), ("B", 0, 494), ("unique", 0, 11))
        for series in (True, False):
            skip, _ = self.decide({1: whole, 2: a, 3: b}, series=series)
            self.assertEqual(skip, {})

    def test_a_part_ninety_five_percent_inside_counts(self) -> None:
        a = title(("A", 0, 950), ("own", 0, 50))
        b = title(("B", 0, 1000))
        whole = title(("A", 0, 950), ("B", 0, 1000))
        skip, wholes = self.decide({1: whole, 2: a, 3: b}, series=True)
        self.assertEqual([p["title"] for p in wholes[0]["parts"]], [2, 3])
        # The 5% of title 2 the whole lacks keeps title 2, and the whole is
        # played by the two of them.
        self.assertEqual(list(skip), [1])

    def test_a_part_less_than_ninety_five_percent_inside_does_not(self) -> None:
        a = title(("A", 0, 949), ("own", 0, 51))
        b = title(("B", 0, 1000))
        whole = title(("A", 0, 949), ("B", 0, 1000))
        skip, wholes = self.decide({1: whole, 2: a, 3: b}, series=True)
        self.assertEqual((skip, wholes), ({}, []))

    def test_alternate_cuts_are_not_a_whole_and_parts(self) -> None:
        # Robin Hood's two cuts, and Cowboy Bebop's near-identical playlists, each
        # inside the other.
        theatrical = title(("F", 0, 8000))
        extended = title(("F", 0, 8000), ("E", 0, 1300))
        same = title(("F", 0, 8000))
        skip, _ = self.decide({1: extended, 2: theatrical, 3: same}, series=False)
        self.assertEqual(skip, {})

    def test_episodes_sharing_a_closing_cell_are_still_parts(self) -> None:
        # Pinky and the Brain: each episode ends on one shared cell, which the
        # play-all leaves out.
        eps = {
            n: title(("V", n * 2000, n * 2000 + 1200), ("V", 0, 30))
            for n in range(2, 5)
        }
        play_all = title(*(("V", n * 2000, n * 2000 + 1200) for n in range(2, 5)))
        skip, _ = self.decide({1: play_all, **eps}, series=True)
        self.assertEqual(list(skip), [1])

    def test_a_play_all_within_a_play_all(self) -> None:
        a1, a2, b = title(("a1", 0, 600)), title(("a2", 0, 700)), title(("b", 0, 900))
        a = back_to_back(a1, a2)
        both = back_to_back(a1, a2, b)
        titles = {1: both, 2: a, 3: b, 4: a1, 5: a2}
        skip, _ = self.decide(titles, series=True)
        self.assertEqual(sorted(skip), [1, 2])
        skip, _ = self.decide(titles, series=False)
        self.assertEqual(sorted(skip), [2, 3, 4, 5])

    def test_one_title_inside_another_is_not_enough(self) -> None:
        skip, _ = self.decide(
            {1: title(("A", 0, 3000)), 2: title(("A", 0, 1500))}, series=False
        )
        self.assertEqual(skip, {})

    def test_a_copy_of_the_whole_is_not_taken_for_a_part(self) -> None:
        # Taken first, as the longest inside it, the copy overlapped every
        # episode and left the play-all with one part: job 100's 150 play-alls.
        titles = self.episodes()
        titles[9] = back_to_back(*(titles[n] for n in range(2, 6)))
        skip, wholes = self.decide(titles, series=True)
        self.assertEqual(sorted(skip), [1, 9])
        self.assertEqual([p["title"] for p in wholes[0]["parts"]], [2, 3, 4, 5])


def mpls(items: list[tuple[str, int, int]], marks: list[tuple[int, int, int]]) -> bytes:
    """Build a playlist of (clip, in, out) items and (kind, item, time) marks."""
    body = b""
    for clip, start, end in items:
        item = (
            clip.encode()
            + b"M2TS"
            + b"\x00\x01\x00"
            + struct.pack(">II", start, end)
            + bytes(12)
        )
        body += struct.pack(">H", len(item)) + item
    playlist = struct.pack(">IHHH", 0, 0, len(items), 0) + body
    playlist = struct.pack(">I", len(playlist) - 4) + playlist[4:]
    marks_at = 40 + len(playlist)
    marks_bytes = b"".join(
        struct.pack(">BBHIHI", 0, kind, item, stamp, 0xFFFF, 0)
        for kind, item, stamp in marks
    )
    header = b"MPLS0200" + struct.pack(">II", 40, marks_at) + bytes(24)
    return (
        header
        + playlist
        + struct.pack(">IH", len(marks_bytes) + 2, len(marks))
        + marks_bytes
    )


def handbrake_scan(titles: list[tuple[int, int]]) -> str:
    """Print HandBrake's JSON scan of (index, playlist) titles, the first main."""
    title_set = {
        "MainFeature": titles[0][0],
        "TitleList": [{"Index": i, "Playlist": p} for i, p in titles],
    }
    return (
        'Version: {\n    "Name": "HandBrake"\n}\n'
        'Progress: {"State": "SCANNING"}\n'
        f"JSON Title Set: {json.dumps(title_set, indent=4)}\n"
        "HandBrake has exited.\n"
    )


PLAY_ALL = 6


class Reading(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)
        self.fake = FakeSubprocess()
        self.ns = load(self, self.fake)
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def test_a_playlists_items_and_chapters(self) -> None:
        path = self.raw / "00006.mpls"
        path.write_bytes(
            mpls(
                [("00000", 600 * TICK, 700 * TICK), ("00011", 600 * TICK, 606 * TICK)],
                [
                    (1, 0, 600 * TICK),
                    (2, 0, 650 * TICK),
                    (1, 0, 660 * TICK),
                    (1, 1, 600 * TICK),
                ],
            )
        )
        segments, chapters = self.ns["_arm_mpls"](str(path))
        self.assertEqual(
            segments,
            [
                ("00000", 600 * TICK, 700 * TICK, 100.0),
                ("00011", 600 * TICK, 606 * TICK, 6.0),
            ],
        )
        # The link point is not a chapter.
        self.assertEqual(chapters, [0.0, 60.0, 100.0])

    def test_a_file_that_is_no_playlist_is_refused(self) -> None:
        path = self.raw / "00001.mpls"
        path.write_bytes(b"NOPE" + bytes(60))
        with self.assertRaises(ValueError):
            self.ns["_arm_mpls"](str(path))

    def test_a_blu_rays_titles_are_found_by_their_playlists(self) -> None:
        folder = self.raw / "BDMV" / "PLAYLIST"
        folder.mkdir(parents=True)
        (folder / "00001.MPLS").write_bytes(
            mpls([("00000", 0, 3000 * TICK)], [(1, 0, 0)])
        )
        (folder / "00006.mpls").write_bytes(
            mpls([("00000", 0, 3000 * TICK)], [(1, 0, 0)])
        )
        self.fake.outputs["HandBrakeCLI"] = handbrake_scan([(2, 1), (6, 6), (7, 7)])
        titles = self.ns["_arm_bluray_titles"](str(self.raw), {2: None, 6: None})
        self.assertEqual(sorted(titles), [2, 6])
        self.assertEqual(titles[2]["source"], {"playlist": "00001.MPLS"})
        cmd = self.fake.commands[0]
        self.assertEqual(cmd[cmd.index("--min-duration") + 1], "420")

    def dvd(self, fps: float) -> dict:
        """Read a play-all and its first episode, shaped after Pinky's D2."""
        record = {
            "image": str(self.raw / "disc.iso"),
            "titles": [
                {"disc_title": 1, "handbrake_title": 1},
                {"disc_title": 4, "handbrake_title": 2},
                {"disc_title": 5, "handbrake_title": None},
            ],
        }
        self.fake.lsdvd_tracks = (
            {
                "track": [
                    {
                        "ix": 1,
                        "vts": 1,
                        "fps": fps,
                        "chapter": [{"length": 66.4}, {"length": 454.3}],
                        "cell": [
                            {
                                "first_sector": 8483,
                                "last_sector": 36722,
                                "length": 66.4,
                            },
                            {
                                "first_sector": 36723,
                                "last_sector": 205854,
                                "length": 454.3,
                            },
                        ],
                    },
                    {
                        "ix": 4,
                        "vts": 1,
                        "fps": fps,
                        "chapter": [{"length": 66.4}],
                        "cell": [
                            {"first_sector": 8483, "last_sector": 36722, "length": 66.4}
                        ],
                    },
                ]
            }
        )["track"]
        titles = self.ns["_arm_dvd_titles"](record, {1: None, 2: None})
        cmd = self.fake.commands[-1]
        self.assertEqual(cmd[-1], str(self.raw / "disc.iso"))
        return titles

    def test_a_dvds_titles_are_found_through_the_record(self) -> None:
        titles = self.dvd(25.0)
        self.assertEqual(
            titles[1]["segments"], [(1, 8483, 36723, 66.4), (1, 36723, 205855, 454.3)]
        )
        self.assertEqual(titles[1]["chapters"], [0, 66.4])
        self.assertEqual(titles[2]["source"], {"disc_title": 4})

    def test_an_ntsc_dvds_lengths_are_scaled_to_playback_time(self) -> None:
        # Its IFO counts 30 frames to the second of video running at 30000/1001.
        # Job 76's MKVs and transcodes put chapters where the scaled lengths do,
        # within 0.2 s, and 7.7 s from the unscaled ones by the last.
        titles = self.dvd(29.97)
        cells = [seconds for *_, seconds in titles[1]["segments"]]
        for got, ifo in zip(cells, [66.4, 454.3], strict=True):
            self.assertAlmostEqual(got, ifo * 1001 / 1000)
        self.assertEqual(titles[1]["chapters"][0], 0)
        self.assertAlmostEqual(titles[1]["chapters"][1], 66.4 * 1001 / 1000)

    def test_libdvdreads_warnings_ahead_of_the_listing_are_passed_over(self) -> None:
        # As it printed them for an image built from IFOs alone.
        self.fake.lsdvd_warnings = "".join(
            f"libdvdread: CHECK_VALUE failed in ../src/ifo_read.c:{line} for "
            f"pgc->{field}_offset == 0\n"
            for line, field in [
                (1442, "program_map"),
                (1443, "cell_playback"),
                (1444, "cell_position"),
            ]
        )
        self.assertEqual(sorted(self.dvd(25.0)), [1, 2])

    def test_an_apostrophe_in_the_folder_or_the_label_is_passed_over(self) -> None:
        self.raw = self.raw / "Pinky's Brain"
        self.raw.mkdir()
        self.fake.lsdvd_label = "PINKY'S_BRAIN', 'track' : [], 'x' : '"
        self.assertEqual(sorted(self.dvd(25.0)), [1, 2])

    def test_a_label_that_is_not_utf_8_is_passed_over(self) -> None:
        self.fake.lsdvd_label = "AMÉLIE"
        self.fake.lsdvd_encoding = "latin-1"
        self.assertEqual(sorted(self.dvd(25.0)), [1, 2])

    def test_warnings_with_no_listing_are_refused(self) -> None:
        self.fake.lsdvd_warnings = "libdvdread: Can't open file VIDEO_TS.IFO.\n"
        self.fake.lsdvd_listing = False
        with self.assertRaises(ValueError):
            self.dvd(25.0)

    def test_a_dvd_of_another_frame_rate_is_refused(self) -> None:
        with self.assertRaises(KeyError):
            self.dvd(-1.0)

    def test_a_dvd_without_titles_or_an_image_is_refused(self) -> None:
        mapped = [{"disc_title": 1, "handbrake_title": 1}]
        for record in (
            None,
            {"image": "/root/video/raw/X/X.iso"},
            {
                "image": "/root/video/raw/X/X.iso",
                "titles": [{"disc_title": 5, "handbrake_title": None}],
            },
            {"titles": mapped},
        ):
            with self.assertRaises(ValueError):
                self.ns["_arm_dvd_titles"](record, {1: None})


class EndToEnd(unittest.TestCase):
    """Downton Abbey D1's shape: four episodes and a play-all."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name, "Downton-Abbey_179280640613")
        folder = self.raw / "BDMV" / "PLAYLIST"
        folder.mkdir(parents=True)
        lengths = {1: 3944, 2: 2858, 3: 2854, 4: 2767}
        for playlist, length in lengths.items():
            (folder / f"0000{playlist}.mpls").write_bytes(
                mpls([(f"0000{playlist - 1}", 0, length * TICK)], [(1, 0, 0)])
            )
        clips = [(f"0000{p - 1}", 0, n * TICK) for p, n in lengths.items()] + [
            ("00011", 0, 6 * TICK)
        ]
        (folder / "00006.mpls").write_bytes(mpls(clips, [(1, i, 0) for i in range(4)]))
        self.fake = FakeSubprocess()
        self.fake.outputs["HandBrakeCLI"] = handbrake_scan(
            [(PLAY_ALL, 6), (2, 1), (3, 2), (4, 3), (5, 4), (7, 7)]
        )
        self.ns = load(self, self.fake)
        self.ns["utils"]._arm_save_raw_copy(self.job(), folder=str(self.raw))  # noqa: SLF001
        lengths_by_title = {2: 3944, 3: 2858, 4: 2854, 5: 2767, PLAY_ALL: 12432, 7: 16}
        self.tracks = Tracks(
            types.SimpleNamespace(
                track_number=str(n),
                length=n_len,
                main_feature=n == PLAY_ALL,
                source="HandBrake",
            )
            for n, n_len in lengths_by_title.items()
        )
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def job(self, video_type: str = "series") -> types.SimpleNamespace:
        return types.SimpleNamespace(
            job_id=80,
            tracks=getattr(self, "tracks", None),
            disctype="bluray",
            video_type=video_type,
            title="Downton-Abbey",
        )

    def record(self) -> dict:
        return self.ns["utils"]._arm_raw_copy(self.job())  # noqa: SLF001

    def titles(self) -> dict:
        return {t["handbrake_title"]: t for t in self.record()["titles"]}

    def test_the_play_all_is_skipped_and_recorded(self) -> None:
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertEqual(list(skip), [6])
        play_all = self.titles()[6]
        self.assertEqual(play_all["playlist"], "00006.mpls")
        self.assertEqual(
            (play_all["transcode"], play_all["reason"]), (None, "played_by_kept_titles")
        )
        # Its parts say what plays it, so nothing else does.
        self.assertNotIn("played_by", play_all)
        self.assertFalse(play_all["interleaved"])
        self.assertEqual(
            [(p["playlist"], p["start"]) for p in play_all["parts"]],
            [
                ("00001.mpls", 0),
                ("00002.mpls", 3944),
                ("00003.mpls", 6802),
                ("00004.mpls", 9656),
            ],
        )
        self.assertTrue(self.record()["titles_compared"])
        # What was recorded before the scan stays.
        self.assertEqual(self.record()["folder"], str(self.raw))

    def test_a_movie_discs_whole_kept_says_what_plays_its_parts(self) -> None:
        # A chapter at each join, so a movie disc keeps the whole.
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job("movie"))
        self.assertEqual(sorted(skip), [2, 3, 4, 5])
        titles = self.titles()
        self.assertNotIn("reason", titles[6])
        for number in (2, 3, 4, 5):
            self.assertEqual(titles[number]["reason"], "played_by_kept_titles")
            # The whole's own parts say so, once.
            self.assertNotIn("played_by", titles[number])

    def test_a_blu_rays_titles_are_recorded(self) -> None:
        # Every title HandBrake was given, skipped or not; title 7 is too short.
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertEqual(
            [(t["handbrake_title"], t["playlist"]) for t in self.record()["titles"]],
            [
                (n, f"0000{p}.mpls")
                for n, p in ((2, 1), (3, 2), (4, 3), (5, 4), (PLAY_ALL, 6))
            ],
        )
        # Kept, and not yet transcoded: no transcode recorded, and no reason.
        self.assertEqual(
            self.titles()[2], {"handbrake_title": 2, "playlist": "00001.mpls"}
        )

    def test_the_main_feature_moves_to_the_longest_title_kept(self) -> None:
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertEqual([t.track_number for t in self.tracks if t.main_feature], ["2"])

    def main_feature_on(self, number: int, video_type: str = "movie") -> list[str]:
        for track in self.tracks:
            track.main_feature = track.track_number == str(number)
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job(video_type))
        return [t.track_number for t in self.tracks if t.main_feature]

    def test_a_main_feature_under_minlength_moves_to_the_longest_title_kept(
        self,
    ) -> None:
        # Job 113's shape: HandBrake took a 4-minute clip, never transcoded, and
        # the film was filed under extras/.
        self.assertEqual(self.main_feature_on(7), ["6"])

    def test_a_main_feature_kept_stays_though_another_is_longer(self) -> None:
        # Episodes 2 to 5 kept, 2 the longest; the play-all, 6, skipped.
        self.assertEqual(self.main_feature_on(3, "series"), ["3"])

    def test_a_disc_that_cannot_be_read_still_moves_one_under_minlength(
        self,
    ) -> None:
        (self.raw / "BDMV" / "PLAYLIST" / "00006.mpls").write_bytes(b"garbage")
        self.assertEqual(self.main_feature_on(7), ["6"])

    def test_titles_under_minlength_are_not_compared(self) -> None:
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertNotIn("00007", "".join(map(str, self.fake.commands)))
        compared = {p["playlist"] for p in self.titles()[6]["parts"]}
        self.assertNotIn("00007.mpls", compared)
        self.assertNotIn(7, self.titles())

    def test_an_unreadable_disc_has_every_title_transcoded(self) -> None:
        (self.raw / "BDMV" / "PLAYLIST" / "00006.mpls").write_bytes(b"garbage")
        self.assertEqual(
            self.ns["_arm_duplicate_titles"](str(self.raw), self.job()), {}
        )
        self.assertNotIn("titles_compared", self.record())
        self.assertEqual([t.track_number for t in self.tracks if t.main_feature], ["6"])

    def test_too_few_titles_records_that_none_were_skipped(self) -> None:
        # Nothing to compare, but a Blu-ray is still scanned for its title map.
        self.tracks[:] = self.tracks[:2]
        self.assertEqual(
            self.ns["_arm_duplicate_titles"](str(self.raw), self.job()), {}
        )
        self.assertEqual([c[0] for c in self.fake.commands], ["HandBrakeCLI"])
        self.assertTrue(self.record()["titles_compared"])
        self.assertEqual(self.record()["orders"], [])
        self.assertEqual(list(self.titles()), [2, 3])
        self.assertFalse(any("reason" in t for t in self.titles().values()))

    def interleave(self) -> None:
        # Title 6 now plays title 3 cut into title 2.
        (self.raw / "BDMV" / "PLAYLIST" / "00006.mpls").write_bytes(
            mpls(
                [
                    ("00000", 0, 1000 * TICK),
                    ("00001", 0, 2858 * TICK),
                    ("00000", 1000 * TICK, 3944 * TICK),
                ],
                [(1, 0, 0)],
            )
        )

    def test_an_interleaved_title_on_a_series_disc_is_not_notified(self) -> None:
        # A play-all opening on a recap its episodes share reads as interleaved.
        self.interleave()
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertEqual(list(skip), [6])
        self.assertEqual(self.ns["notices"], [])

    def test_an_interleaved_title_on_a_movie_disc_is_notified(self) -> None:
        self.interleave()
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job("movie"))
        self.assertEqual(list(skip), [6])
        self.assertEqual(len(self.ns["notices"]), 1)
        self.assertIn("title 6", self.ns["notices"][0])

    def test_a_known_discs_unlabelled_short_title_is_skipped_and_recorded(
        self,
    ) -> None:
        # Title 7, 16 s, on a disc TheDiscDB knows and doesn't label it: under
        # MINLENGTH it's never a track; a minute's floor lets it in, and the
        # labels leave it out.
        self.ns["cfg"].arm_config["MINLENGTH"] = 10
        (self.raw / "BDMV" / "PLAYLIST" / "00007.mpls").write_bytes(
            mpls([("00099", 0, 16 * TICK)], [(1, 0, 0)])
        )
        self.ns["labels"][80] = {"00001.mpls": ("Episode 1", "Episode")}
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job())
        self.assertIn(7, skip)
        self.assertIn("TheDiscDB labels it as nothing to keep", skip[7])
        # Nothing plays it, so the record doesn't say something does: the
        # manifest's contract refuses a title played by kept titles that
        # names none.
        self.assertEqual(
            {k: v for k, v in self.titles()[7].items() if k != "handbrake_title"},
            {
                "playlist": "00007.mpls",
                "transcode": None,
                "reason": "short_and_unlabelled",
            },
        )

    def test_a_disc_of_neither_kind_is_left_alone(self) -> None:
        job = self.job()
        job.disctype = "music"
        self.assertEqual(self.ns["_arm_duplicate_titles"](str(self.raw), job), {})
        self.assertEqual(self.fake.commands, [])


WIDTH, HEIGHT = 64, 36


def picture(seed: object) -> bytes:
    """Build a frame of noise, the same for the same seed."""
    return hashlib.shake_256(str(seed).encode()).digest(WIDTH * HEIGHT)


def continuous(*clips: str, stills: tuple[str, ...] = ()) -> object:
    """Stand in for _arm_frame on a film whose clips run in `clips`' order.

    Each clip ends on the frame the next one opens with, as when a shot is cut
    into segments, and every other pairing is a jump. A clip of `stills` shows
    one picture throughout.
    """
    following = dict(itertools.pairwise(clips))
    calls = []

    def frame(
        _srcpath: str, clip: str, _time: int, _cache: dict, *, last: bool
    ) -> bytes:
        calls.append(clip)
        if clip in stills:
            return picture(clip)
        if last:
            return picture((clip, following.get(clip)))
        previous = next((c for c, n in following.items() if n == clip), None)
        return picture((previous, clip))

    frame.calls = calls  # type: ignore[attr-defined]
    return frame


class Orders(unittest.TestCase):
    """Titles playing the same clips: copies, and one title shuffled."""

    def setUp(self) -> None:
        self.ns = load(self)
        self.ns["_arm_frame"] = continuous("A", "B", "C", "D")
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)

    @staticmethod
    def episode(*clips: str) -> dict:
        return title(*((clip, 0, 300) for clip in clips))

    def test_the_title_playing_its_clips_in_order_is_kept(self) -> None:
        titles = {
            1: self.episode("B", "A", "C", "D"),
            2: self.episode("A", "B", "C", "D"),
            3: self.episode("A", "C", "B", "D"),
        }
        skip, orders = self.ns["_arm_orders"]("/raw", titles)
        self.assertEqual(
            skip,
            {
                1: "plays title 2's clips out of order",
                3: "plays title 2's clips out of order",
            },
        )
        self.assertEqual((orders[0]["title"], orders[0]["titles"]), (2, 3))
        self.assertAlmostEqual(orders[0]["mismatch"], 0.0)
        self.assertGreater(orders[0]["runner_up"]["mismatch"], 1.0)

    def test_each_join_is_compared_once(self) -> None:
        # Job 100 offered 15 clips in 151 orders, sharing most of their joins.
        orders = ["BACD", "ABCD", "ACBD", "DCBA", "CABD"]
        titles = {n: self.episode(*order) for n, order in enumerate(orders, start=1)}
        self.ns["_arm_orders"]("/raw", titles)
        joins = {pair for order in orders for pair in itertools.pairwise(order)}
        self.assertEqual(len(self.ns["_arm_frame"].calls), 2 * len(joins))

    def test_copies_keep_the_first_and_read_no_frames(self) -> None:
        titles = {4: self.episode("A", "B"), 2: self.episode("A", "B")}
        skip, orders = self.ns["_arm_orders"]("/raw", titles)
        self.assertEqual(skip, {4: "is a copy of title 2"})
        self.assertEqual(orders, [])
        self.assertEqual(self.ns["_arm_frame"].calls, [])

    def test_a_copy_of_the_kept_order_is_called_a_copy(self) -> None:
        titles = {
            1: self.episode("B", "A", "C", "D"),
            2: self.episode("A", "B", "C", "D"),
            3: self.episode("A", "B", "C", "D"),
        }
        skip, orders = self.ns["_arm_orders"]("/raw", titles)
        self.assertEqual(skip[3], "is a copy of title 2")
        self.assertEqual(orders[0]["runner_up"]["title"], 1)

    def test_titles_playing_ninety_nine_percent_of_each_other_are_one(self) -> None:
        titles = {1: title(("A", 0, 1000)), 2: title(("A", 0, 990))}
        self.assertEqual(self.ns["_arm_same_content"](titles), [[1, 2]])

    def test_titles_playing_less_of_each_other_are_not(self) -> None:
        titles = {1: title(("A", 0, 1000)), 2: title(("A", 0, 989))}
        self.assertEqual(self.ns["_arm_same_content"](titles), [])

    def padded(self, length: int, *, still: bool) -> tuple[dict, dict]:
        """Group a shuffle with `length` seconds of clip S added to it."""
        asked = []

        def is_still(piece: tuple) -> bool:
            asked.append(piece[0])
            return still

        self.ns["_arm_still"] = lambda _src, piece, _cache: is_still(piece)
        titles = {
            1: self.episode("A", "B", "C", "D"),
            2: title(
                *((c, 0, 300) for c in "BA"),
                ("S", 0, length),
                *((c, 0, 300) for c in "CD"),
            ),
        }
        skip, _ = self.ns["_arm_orders"]("/raw", titles)
        return skip, {"asked": asked}

    def test_a_shuffle_with_a_still_picture_added_is_one_title(self) -> None:
        # Job 100's 00625.mpls: episode 1 shuffled, with a 60 s warning card.
        skip, seen = self.padded(60, still=True)
        self.assertEqual(skip, {2: "plays title 1's clips and a still picture"})
        self.assertEqual(seen["asked"], ["S"])

    def test_moving_pictures_added_keep_it_apart(self) -> None:
        skip, _ = self.padded(60, still=False)
        self.assertEqual(skip, {})

    def test_an_addition_of_five_percent_is_looked_at(self) -> None:
        # 1200 s of the episode is 95% of 1263 s.
        skip, seen = self.padded(63, still=True)
        self.assertEqual(list(skip), [2])
        self.assertEqual(seen["asked"], ["S"])

    def test_a_larger_addition_is_not(self) -> None:
        skip, seen = self.padded(64, still=True)
        self.assertEqual((skip, seen["asked"]), ({}, []))

    def test_joins_that_cannot_be_compared_keep_the_first(self) -> None:
        def unreadable(*_: object, **__: object) -> bytes:
            raise ValueError

        self.ns["_arm_frame"] = unreadable
        titles = {5: self.episode("B", "A"), 3: self.episode("A", "B")}
        skip, orders = self.ns["_arm_orders"]("/raw", titles)
        self.assertEqual(skip, {5: "plays title 3's clips out of order"})
        self.assertEqual(
            orders, [{"title": 3, "mismatch": None, "titles": 2, "runner_up": None}]
        )

    def test_a_dvds_shuffled_titles_are_left_alone(self) -> None:
        titles = {
            1: self.episode("B", "A"),
            2: self.episode("A", "B"),
            3: self.episode("A", "B"),
        }
        skip, orders = self.ns["_arm_orders"](None, titles)
        self.assertEqual((skip, orders), ({}, []))

    def test_a_dvds_copies_are_still_skipped(self) -> None:
        titles = {1: self.episode("A", "B"), 2: self.episode("A", "B")}
        skip, _ = self.ns["_arm_orders"](None, titles)
        self.assertEqual(skip, {2: "is a copy of title 1"})


def clip_information(*starts: int, seconds: float = 600) -> bytes:
    """Build a clip's CLIPINF with one STC sequence for each of `starts`."""
    sequences = b"".join(
        struct.pack(">HIII", 0x1011, 0, start, start + round(seconds * TICK))
        for start in starts
    )
    info = struct.pack(">BBIBB", 0, 1, 0, len(starts), 0) + sequences
    return (
        b"HDMV0200"
        + struct.pack(">I", 40)
        + bytes(28)
        + struct.pack(">I", len(info))
        + info
    )


class Frames(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name)
        (self.raw / "BDMV" / "CLIPINF").mkdir(parents=True)
        (self.raw / "BDMV" / "CLIPINF" / "00101.clpi").write_bytes(
            clip_information(600 * TICK)
        )
        self.fake = FakeSubprocess()
        self.ns = load(self, self.fake)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def frame(self, at: float, *, last: bool) -> bytes:
        time = int((600 + at) * TICK)
        return self.ns["_arm_frame"](str(self.raw), "00101", time, {}, last=last)

    def test_the_last_frame_before_a_join(self) -> None:
        self.fake.outputs["ffmpeg"] = picture(1) + picture(2)
        self.assertEqual(self.frame(10, last=True), picture(2))
        cmd = self.fake.commands[0]
        self.assertEqual(
            cmd[cmd.index("-ss") + 1 : cmd.index("-ss") + 4], ["9.000", "-t", "1.000"]
        )
        self.assertNotIn("-frames:v", cmd)
        self.assertTrue(cmd[cmd.index("-i") + 1].endswith("BDMV/STREAM/00101.m2ts"))

    def test_the_first_frame_after_one(self) -> None:
        self.fake.outputs["ffmpeg"] = picture(1) + picture(2)
        self.assertEqual(self.frame(10, last=False), picture(1))
        cmd = self.fake.commands[0]
        self.assertEqual(cmd[cmd.index("-ss") + 1], "10.000")
        self.assertEqual(cmd[cmd.index("-frames:v") + 1], "1")

    def test_a_join_under_a_second_into_its_clip(self) -> None:
        self.fake.outputs["ffmpeg"] = picture(1)
        self.frame(0.5, last=True)
        cmd = self.fake.commands[0]
        self.assertEqual(
            cmd[cmd.index("-ss") + 1 : cmd.index("-ss") + 4], ["0.000", "-t", "0.500"]
        )

    def test_no_frame_is_refused(self) -> None:
        self.fake.outputs["ffmpeg"] = picture(1)[:-1]
        with self.assertRaises(ValueError):
            self.frame(10, last=False)

    def test_a_clip_of_two_time_bases_is_refused(self) -> None:
        (self.raw / "BDMV" / "CLIPINF" / "00101.clpi").write_bytes(
            clip_information(600 * TICK, 2000 * TICK)
        )
        with self.assertRaises(ValueError):
            self.frame(10, last=False)

    def still(self, frames: list[bytes]) -> bool:
        reads = iter(frames)
        self.ns["_arm_frame"] = lambda *_, **__: next(reads)
        return self.ns["_arm_still"]("/raw", ("00107", 0, 60 * TICK, 60.0), {})

    def test_one_picture_throughout_is_still(self) -> None:
        self.assertTrue(self.still([picture(1)] * 5))

    def test_a_change_by_its_end_is_not(self) -> None:
        self.assertFalse(self.still([picture(1)] * 4 + [picture(2)]))

    def test_a_piece_that_cannot_be_read_is_not(self) -> None:
        def unreadable(*_: object, **__: object) -> bytes:
            raise ValueError

        self.ns["_arm_frame"] = unreadable
        logging.disable(logging.CRITICAL)
        try:
            self.assertFalse(self.ns["_arm_still"]("/raw", ("00107", 0, TICK, 1.0), {}))
        finally:
            logging.disable(logging.NOTSET)

    def test_a_frame_matches_itself(self) -> None:
        self.assertAlmostEqual(self.ns["_arm_ssim"](picture(1), picture(1)), 1.0)

    def test_unrelated_frames_do_not_match(self) -> None:
        self.assertLess(self.ns["_arm_ssim"](picture(1), picture(2)), 0.1)


EPISODE = ("00101", "00102", "00103", "00104")
SHUFFLES = {1: (1, 0, 2, 3), 2: (0, 1, 2, 3), 3: (0, 2, 1, 3)}
SHUFFLED_PLAY_ALL = 6


class Obfuscated(unittest.TestCase):
    """Downton Abbey S6 D1's shape: an episode offered in shuffled orders.

    Episode 1 is clips 00101-00104, of which only playlist 00002 plays them in
    order; episodes 2 and 3 are one clip each; the play-alls are episode 1's
    shuffles followed by the other two; and playlist 00008 is a shuffle with
    00107, a still warning card, cut in.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name, "Downton Abbey_179392409480")
        folder = self.raw / "BDMV" / "PLAYLIST"
        folder.mkdir(parents=True)
        playlists = {
            n: [(EPISODE[i], 0, 300 * TICK) for i in order]
            for n, order in SHUFFLES.items()
        }
        playlists[4] = [("00013", 0, 2968 * TICK)]
        playlists[5] = [("00012", 0, 2975 * TICK)]
        playlists[6] = playlists[3] + playlists[4] + playlists[5]
        playlists[7] = playlists[2] + playlists[4] + playlists[5]
        playlists[8] = [*playlists[1][:1], ("00107", 0, 60 * TICK), *playlists[1][1:]]
        for n, items in playlists.items():
            (folder / f"0000{n}.mpls").write_bytes(mpls(items, [(1, 0, 0)]))
        self.fake = FakeSubprocess()
        self.fake.outputs["HandBrakeCLI"] = handbrake_scan([(n, n) for n in playlists])
        self.ns = load(self, self.fake)
        self.ns["_arm_frame"] = continuous(
            *EPISODE, "00013", "00012", stills=("00107",)
        )
        lengths = {
            1: 1200,
            2: 1200,
            3: 1200,
            4: 2968,
            5: 2975,
            6: 7143,
            7: 7143,
            8: 1260,
        }
        self.tracks = Tracks(
            types.SimpleNamespace(
                track_number=str(n),
                length=length,
                main_feature=n == SHUFFLED_PLAY_ALL,
                source="HandBrake",
            )
            for n, length in lengths.items()
        )
        self.job = types.SimpleNamespace(
            job_id=100,
            tracks=self.tracks,
            disctype="bluray",
            video_type="series",
            title="Downton Abbey",
        )
        self.ns["utils"]._arm_save_raw_copy(self.job, folder=str(self.raw))  # noqa: SLF001
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def test_only_the_episodes_in_order_are_transcoded(self) -> None:
        skip = self.ns["_arm_duplicate_titles"](str(self.raw), self.job)
        self.assertEqual(sorted(skip), [1, 3, 6, 7, 8])
        self.assertEqual(skip[8], "plays title 2's clips and a still picture")
        self.assertEqual(skip[6], "plays title 7's clips out of order")
        self.assertTrue(skip[7].startswith("plays titles"))

    def test_the_choices_are_recorded(self) -> None:
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job)
        record = self.ns["utils"]._arm_raw_copy(self.job)  # noqa: SLF001
        titles = {t["playlist"]: t for t in record["titles"]}
        played_by = {
            playlist: (t.get("played_by") or {}).get("playlist")
            for playlist, t in titles.items()
            if t.get("reason")
        }
        # Each shuffle and the decoy by the title kept for it; the play-all by
        # its parts, so by none; and 6, a shuffle of the play-all, by the
        # play-all, which its parts play in turn.
        self.assertEqual(
            played_by,
            {
                "00001.mpls": "00002.mpls",
                "00003.mpls": "00002.mpls",
                "00006.mpls": "00007.mpls",
                "00007.mpls": None,
                "00008.mpls": "00002.mpls",
            },
        )
        self.assertEqual(
            sorted(p["playlist"] for p in titles["00007.mpls"]["parts"]),
            ["00002.mpls", "00004.mpls", "00005.mpls"],
        )
        orders = {o["playlist"]: o for o in record["orders"]}
        self.assertEqual(sorted(orders), ["00002.mpls", "00007.mpls"])
        self.assertEqual(orders["00002.mpls"]["titles"], 4)
        self.assertEqual(orders["00002.mpls"]["mismatch"], 0.0)
        runner_up = orders["00002.mpls"]["runner_up"]
        self.assertIn(runner_up["playlist"], ("00001.mpls", "00003.mpls"))
        self.assertGreater(runner_up["mismatch"], 1.0)

    def test_each_choice_is_notified(self) -> None:
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job)
        notices = self.ns["notices"]
        self.assertEqual(len(notices), 2)
        self.assertIn("Title 2 (00002.mpls) is transcoded", notices[0])
        self.assertIn("4 titles play the same clips", notices[0])

    def test_the_main_feature_moves_off_a_shuffle(self) -> None:
        self.ns["_arm_duplicate_titles"](str(self.raw), self.job)
        self.assertEqual([t.track_number for t in self.tracks if t.main_feature], ["5"])


if __name__ == "__main__":
    unittest.main()
