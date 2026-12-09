"""Tests for arm-title-labels.py.

It is appended to ARM's handbrake.py before arm-duplicate-titles.py.

Run with `python3 -m unittest discover -s .` from this directory.

TheDiscDB's reply is built in its GraphQL shape and answered by a stand-in
for urlopen. The cases are shaped after discs TheDiscDB holds: job 79's
featurette play-all (*Downton Abbey*, 2019), whose parts it names and whose
whole it calls "Play All"; *Spider-Verse*'s film, its feature and credits two
titles; Robin Hood's making-of, one documentary it names whole.
"""

import io
import json
import logging
import types
import unittest

from test_duplicate_titles import back_to_back, load, title
from test_source_patches import load_script

HASH = "6586016A6669180E10B1667F1F636F18"


def reply(
    *titles: tuple[str, str | None, str | None], content_hash: str = HASH
) -> dict:
    """TheDiscDB's reply for one release record of the disc."""
    return {
        "data": {
            "mediaItems": {
                "nodes": [
                    {
                        "releases": [
                            {
                                "discs": [
                                    {
                                        "contentHash": content_hash,
                                        "titles": [
                                            {
                                                "sourceFile": source,
                                                "item": name
                                                and {"title": name, "type": kind},
                                            }
                                            for source, name, kind in titles
                                        ],
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        }
    }


class Asking(unittest.TestCase):
    def setUp(self) -> None:
        self.ns = load(self)
        # load() answers for TheDiscDB; here the module asks it itself.
        exec(  # noqa: S102
            compile(load_script("arm-title-labels.py"), "arm-title-labels.py", "exec"),
            self.ns,
        )
        self.asked: list[dict] = []
        self.answer: dict | Exception = reply()
        self.ns["_arm_labels_request"] = types.SimpleNamespace(
            Request=lambda _url, data, headers: json.loads(data) | {"headers": headers},
            urlopen=self.urlopen,
        )
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def urlopen(self, request: dict, timeout: float) -> io.BytesIO:
        del timeout
        self.asked.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return io.BytesIO(json.dumps(self.answer).encode())

    def labels(self, content_hash: str | None = HASH) -> dict | None:
        job = types.SimpleNamespace(job_id=79)
        if content_hash:
            self.ns["utils"]._arm_save_raw_copy(  # noqa: SLF001
                job, thediscdb_content_hash=content_hash
            )
        return self.ns["arm_title_labels"](job)

    def test_its_labels_by_source(self) -> None:
        self.answer = reply(
            ("01227.MPLS", "Upstairs Cast", "Featurette"),
            ("00800.mpls", None, None),
        )
        self.assertEqual(self.labels(), {"01227.mpls": ("Upstairs Cast", "Featurette")})
        self.assertEqual(self.asked[0]["variables"], {"hash": HASH})
        self.assertEqual(self.asked[0]["headers"], {"Content-Type": "application/json"})

    def test_asked_once_a_job(self) -> None:
        self.labels()
        self.ns["arm_title_labels"](types.SimpleNamespace(job_id=79))
        self.assertEqual(len(self.asked), 1)

    def test_a_disc_it_doesnt_hold_has_none(self) -> None:
        self.answer = reply(content_hash="0" * 32)
        self.assertIsNone(self.labels())

    def test_a_disc_with_no_content_hash_isnt_asked(self) -> None:
        self.assertIsNone(self.labels(None))
        self.assertEqual(self.asked, [])

    def test_unreachable_is_unknown(self) -> None:
        self.answer = OSError("timed out")
        self.assertIsNone(self.labels())

    def test_records_that_disagree_label_nothing(self) -> None:
        one = reply(("01226.mpls", "Play All", "Extra"))
        other = reply(("01226.mpls", "Cast", "Featurette"))
        one["data"]["mediaItems"]["nodes"] += other["data"]["mediaItems"]["nodes"]
        self.answer = one
        self.assertEqual(self.labels(), {})


def labelled(**by_playlist: tuple[str, str]) -> dict:
    return {f"{k}.mpls": v for k, v in by_playlist.items()}


class Wholes(unittest.TestCase):
    def setUp(self) -> None:
        self.ns = load(self)

    def featurettes(self) -> dict:
        # Job 79's 01226.mpls: two featurettes back to back, a chapter at the
        # join, which on a movie disc ARM's own rule keeps whole.
        a = title(("A", 0, 446), playlist="01227.mpls")
        b = title(("B", 0, 567), playlist="01228.mpls")
        whole = back_to_back(a, b)
        whole["source"] = {"playlist": "01226.mpls"}
        return {1: whole, 2: a, 3: b}

    def decide(
        self, titles: dict, labels: dict | None, *, series: bool = False
    ) -> dict:
        skip, _ = self.ns["_arm_duplicates"](titles, series=series, labels=labels)
        return skip

    def test_without_labels_a_movie_disc_keeps_the_whole(self) -> None:
        self.assertEqual(sorted(self.decide(self.featurettes(), None)), [2, 3])

    def test_parts_each_named_beside_a_play_all_are_kept(self) -> None:
        labels = labelled(
            **{
                "01226": ("Play All", "Extra"),
                "01227": ("Upstairs Cast", "Featurette"),
                "01228": ("Downstairs Cast", "Featurette"),
            }
        )
        self.assertEqual(list(self.decide(self.featurettes(), labels)), [1])

    def test_parts_each_named_beside_an_unlabelled_whole_are_kept(self) -> None:
        labels = labelled(
            **{
                "01227": ("Upstairs Cast", "Featurette"),
                "01228": ("Downstairs Cast", "Featurette"),
            }
        )
        self.assertEqual(list(self.decide(self.featurettes(), labels)), [1])

    def test_a_whole_named_and_parts_not_is_kept_whole(self) -> None:
        # Robin Hood's making-of, on a series disc too.
        labels = labelled(**{"01226": ("Rise and Rise Again", "Extra")})
        self.assertEqual(
            sorted(self.decide(self.featurettes(), labels, series=True)), [2, 3]
        )

    def test_the_film_whole_is_kept_whatever_else(self) -> None:
        # Spider-Verse: 00249 is 00001 and 00340, the film and its credits.
        labels = labelled(
            **{
                "01226": ("Spider-Man: Into the Spider-Verse", "MainMovie"),
                "01227": ("x", "Extra"),
                "01228": ("Credits", "Extra"),
            }
        )
        self.assertEqual(
            sorted(self.decide(self.featurettes(), labels, series=True)), [2, 3]
        )

    def test_some_parts_named_leaves_arms_rule(self) -> None:
        labels = labelled(**{"01227": ("Upstairs Cast", "Featurette")})
        self.assertEqual(sorted(self.decide(self.featurettes(), labels)), [2, 3])
        self.assertEqual(
            list(self.decide(self.featurettes(), labels, series=True)), [1]
        )

    def test_named_parts_that_interleave_are_kept_whatever_is_labelled(self) -> None:
        film = title(("A", 0, 1500), ("B", 0, 2400), playlist="00001.mpls")
        extras = title(("x", 0, 120), ("y", 0, 130), playlist="00002.mpls")
        mode = title(
            ("A", 0, 1500),
            ("x", 0, 120),
            ("B", 0, 2400),
            ("y", 0, 130),
            playlist="00003.mpls",
        )
        labels = labelled(**{"00003": ("Extended Mode", "Extra")})
        self.assertEqual(list(self.decide({1: film, 2: extras, 3: mode}, labels)), [3])


class Short(unittest.TestCase):
    """MINLENGTH is a minute.

    On a disc TheDiscDB knows, a title under seven minutes must be labelled
    as something to keep.
    """

    def setUp(self) -> None:
        self.ns = load(self)

    def short(self, labels: dict | None, playlist: str, length: int) -> bool:
        return self.ns["arm_too_short"](labels, {"playlist": playlist}, length)

    def test_a_disc_it_doesnt_know_keeps_every_title_over_a_minute(self) -> None:
        self.assertFalse(self.short(None, "00010.mpls", 61))

    def test_an_unlabelled_short_title_on_a_known_disc_is_skipped(self) -> None:
        self.assertTrue(self.short({}, "00010.mpls", 419))

    def test_seven_minutes_is_long_enough_unlabelled(self) -> None:
        self.assertFalse(self.short({}, "00010.mpls", 420))

    def test_a_labelled_trailer_is_kept(self) -> None:
        labels = labelled(**{"00010": ("Theatrical Trailer", "Trailer")})
        self.assertFalse(self.short(labels, "00010.mpls", 90))

    def test_a_menu_loop_labelled_other_is_skipped(self) -> None:
        labels = labelled(**{"00010": ("Main Menu Loop", "Other")})
        self.assertTrue(self.short(labels, "00010.mpls", 90))

    def test_a_dvds_title_by_its_number(self) -> None:
        labels = {"02": ("Cary Elwes Video Diary", "Extra")}
        self.assertFalse(self.ns["arm_too_short"](labels, {"disc_title": 2}, 235))
        self.assertTrue(self.ns["arm_too_short"](labels, {"disc_title": 3}, 151))


if __name__ == "__main__":
    unittest.main()
