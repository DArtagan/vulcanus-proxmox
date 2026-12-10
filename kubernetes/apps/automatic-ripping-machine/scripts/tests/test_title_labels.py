"""Tests for arm-title-labels.py.

It is appended to ARM's handbrake.py before arm-duplicate-titles.py.

Run with `python3 -m unittest discover -s .` from this directory.

TheDiscDB's reply is built in its GraphQL shape and answered by a stand-in
for urlopen. The cases are shaped after discs TheDiscDB holds: *Downton Abbey*
(2019)'s featurette play-all, whose parts it names and whose whole it calls
"Play All"; *Spider-Verse*'s film, its feature and credits two
titles; Robin Hood's making-of, one documentary it names whole.
"""

import http.client
import io
import json
import logging
import tempfile
import types
import unittest
from pathlib import Path
from types import MappingProxyType

from test_duplicate_titles import TICK, back_to_back, clip_information, load, title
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
        if isinstance(self.answer, bytes):
            return io.BytesIO(self.answer)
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

    def test_a_disc_it_doesnt_hold_has_none(self) -> None:
        self.answer = reply(content_hash="0" * 32)
        self.assertIsNone(self.labels())

    def test_a_disc_with_no_content_hash_isnt_asked(self) -> None:
        self.assertIsNone(self.labels(None))
        self.assertEqual(self.asked, [])

    def test_unreachable_is_unknown(self) -> None:
        self.answer = OSError("timed out")
        self.assertIsNone(self.labels())

    def test_a_connection_cut_mid_reply_is_unknown(self) -> None:
        self.answer = http.client.IncompleteRead(b"{")
        self.assertIsNone(self.labels())

    def test_a_reply_that_isnt_json_is_unknown(self) -> None:
        self.answer = b"<html>502 Bad Gateway</html>"
        self.assertIsNone(self.labels())

    def test_a_graphql_error_is_unknown(self) -> None:
        self.answer = {"errors": [{"message": "rate limited"}], "data": None}
        self.assertIsNone(self.labels())

    def test_a_reply_shaped_otherwise_is_unknown(self) -> None:
        self.answer = {"data": {"mediaItems": None}}
        self.assertIsNone(self.labels())

    def test_a_fault_of_its_own_is_raised(self) -> None:
        # Only TheDiscDB's failures are taken as a disc it doesn't know; a bug
        # here surfaces, and the caller transcodes every title and logs it.
        self.ns["_arm_agreed_labels"] = lambda *_: 1 / 0
        with self.assertRaises(ZeroDivisionError):
            self.labels()

    def test_records_that_disagree_label_nothing(self) -> None:
        one = reply(("01226.mpls", "Play All", "Extra"))
        other = reply(("01226.mpls", "Cast", "Featurette"))
        one["data"]["mediaItems"]["nodes"] += other["data"]["mediaItems"]["nodes"]
        self.answer = one
        self.assertEqual(self.labels(), {})


def labelled(**by_playlist: tuple[str, str]) -> dict:
    """Labels by playlist number, as `arm_title_labels` returns them."""
    return {f"{k}.mpls": v for k, v in by_playlist.items()}


class Wholes(unittest.TestCase):
    def setUp(self) -> None:
        self.ns = load(self)

    def featurettes(self) -> dict:
        # Downton Abbey (2019)'s 01226.mpls: two featurettes back to back, a
        # chapter at the join, which on a movie disc ARM's own rule keeps
        # whole.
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
        made = title(("00099", 0, length), playlist=playlist)
        return self.ns["arm_too_short"](labels, made, length)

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

        def dvd(number: int) -> dict:
            return {"segments": [], "source": {"disc_title": number}}

        self.assertFalse(self.ns["arm_too_short"](labels, dvd(2), 235))
        self.assertTrue(self.ns["arm_too_short"](labels, dvd(3), 151))


class ByClip(unittest.TestCase):
    """A playlist playing one clip whole takes the label TheDiscDB gives it.

    *Downton Abbey* (2019) labels four short featurettes by clip, each played
    whole and alone by a playlist of its own: The Royal Visit is 00352.m2ts,
    which 01229.mpls plays from its first tick to its last. Its menu loop,
    00010.mpls, plays one 330 s clip five seconds at a time, and its menu
    transitions play 7 s of a 14 s clip: a play item can play any stretch of
    a clip.
    """

    ROYAL_VISIT = MappingProxyType({"00352.m2ts": ("The Royal Visit", "Featurette")})
    START = 600 * TICK

    def setUp(self) -> None:
        self.ns = load(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name)
        (self.raw / "BDMV" / "CLIPINF").mkdir(parents=True)
        (self.raw / "BDMV" / "CLIPINF" / "00352.clpi").write_bytes(
            clip_information(self.START, seconds=195.9)
        )
        self.end = self.START + round(195.9 * TICK)

    def whole_clip(self, *segments: tuple) -> str | None:
        segs = [(clip, a, b, (b - a) / TICK) for clip, a, b in segments]
        return self.ns["_arm_whole_clip"](str(self.raw), segs, {})

    def label(self, clip: str | None, labels: dict | None = None) -> object:
        made = title(("00352", self.START, self.end), playlist="01229.mpls")
        if clip is not None:
            made["clip"] = clip
        return self.ns["arm_label"](dict(labels or self.ROYAL_VISIT), made)

    def test_a_playlist_of_one_clip_from_its_start_to_its_end_plays_it_whole(
        self,
    ) -> None:
        self.assertEqual(self.whole_clip(("00352", self.START, self.end)), "00352")

    def test_a_playlist_a_frame_short_of_the_clip_does_not(self) -> None:
        # The menu transitions' 7.007 s of a 7.049 s clip.
        self.assertIsNone(self.whole_clip(("00352", self.START, self.end - 1876)))

    def test_a_slice_of_the_clip_does_not(self) -> None:
        self.assertIsNone(self.whole_clip(("00352", self.START, self.START + 5 * TICK)))

    def test_two_play_items_do_not(self) -> None:
        half = self.START + 90 * TICK
        self.assertIsNone(
            self.whole_clip(("00352", self.START, half), ("00352", half, self.end))
        )

    def test_a_clip_whose_information_cant_be_read_does_not(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.assertIsNone(self.whole_clip(("00353", self.START, self.end)))

    def test_a_playlist_playing_a_labelled_clip_whole_takes_its_label(self) -> None:
        self.assertEqual(self.label("00352"), ("The Royal Visit", "Featurette"))

    def test_so_the_short_featurette_is_transcoded(self) -> None:
        made = title(("00352", self.START, self.end), playlist="01229.mpls")
        made["clip"] = "00352"
        self.assertFalse(self.ns["arm_too_short"](dict(self.ROYAL_VISIT), made, 195))

    def test_the_playlists_own_label_comes_first(self) -> None:
        labels = {**self.ROYAL_VISIT, "01229.mpls": ("Royal Visit", "Extra")}
        self.assertEqual(self.label("00352", labels), ("Royal Visit", "Extra"))

    def test_a_playlist_not_playing_it_whole_takes_none(self) -> None:
        self.assertIsNone(self.label(None))


class FeaturettePlayAll(unittest.TestCase):
    """*Downton Abbey* (2019)'s featurettes, as its playlists play them.

    Each featurette is offered three ways: alone (01223, 01224), with the
    copyright card (01227, 01228, which TheDiscDB labels), and with its own
    title card (01235; 01236, the copyright card too). Their play-all, 01226,
    plays both title cards, both featurettes and the copyright card once, at
    its end. The cards are text fading in and out of black, so they are moving
    pictures, as `_arm_still` reads them.
    """

    LABELS = MappingProxyType(
        {
            "01226": ("Play All", "Extra"),
            "01227": ("Upstairs Cast", "Featurette"),
            "01228": ("Downstairs Cast", "Featurette"),
        }
    )

    def setUp(self) -> None:
        self.ns = load(self)
        self.ns["_arm_still"] = lambda _src, _piece, _cache: False
        self.ns["_arm_mismatch"] = self.unreadable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.titles = self.disc(upstairs_card=3)

    @staticmethod
    def disc(upstairs_card: int) -> dict:
        up_card, upstairs = ("00347", 0, upstairs_card), ("00349", 0, 442)
        down_card, downstairs = ("00348", 0, 3), ("00350", 0, 562)
        copyright_card = ("00351", 0, 5)
        playlists = {
            72: ("01223", [upstairs]),
            73: ("01224", [downstairs]),
            75: (
                "01226",
                [up_card, upstairs, down_card, downstairs, copyright_card],
            ),
            76: ("01227", [upstairs, copyright_card]),
            77: ("01228", [downstairs, copyright_card]),
            84: ("01235", [up_card, upstairs]),
            85: ("01236", [down_card, downstairs, copyright_card]),
        }
        titles = {}
        for number, (playlist, segments) in playlists.items():
            made = title(*segments, playlist=f"{playlist}.mpls")
            if playlist == "01226":
                # Chapters at the play-all's start and at the second card.
                made["chapters"] = [0.0, float(upstairs_card + 442)]
            titles[number] = made
        return titles

    @staticmethod
    def unreadable(*_: object, **__: object) -> float:
        raise ValueError

    def decide(self, labels: dict | None) -> tuple[dict, list]:
        skip, self.orders = self.ns["_arm_orders"]("/raw", self.titles, labels)
        remaining = {n: t for n, t in self.titles.items() if n not in skip}
        repeats, wholes = self.ns["_arm_duplicates"](
            remaining, series=False, labels=labels
        )
        skip.update(repeats)
        skip, self.orders = self.ns["_arm_settle"](skip, self.orders)
        return skip, wholes

    def kept(self, skip: dict) -> list[str]:
        playlist = {n: t["source"]["playlist"][:5] for n, t in self.titles.items()}
        return sorted(playlist[n] for n in self.titles if n not in skip)

    def test_the_featurettes_thediscdb_names_are_kept(self) -> None:
        skip, wholes = self.decide(labelled(**self.LABELS))
        self.assertEqual(self.kept(skip), ["01227", "01228"])
        self.assertEqual(
            (wholes[0]["kept"], [part["title"] for part in wholes[0]["parts"]]),
            ("parts", [76, 77]),
        )

    def test_each_other_version_is_played_by_a_featurette_kept(self) -> None:
        skip, _ = self.decide(labelled(**self.LABELS))
        played_by = {n: getattr(skip[n], "played_by", None) for n in (72, 73, 84, 85)}
        self.assertEqual(played_by, {72: 76, 73: 77, 84: 76, 85: 77})
        # No choice among copies names a title not transcoded, as its
        # notification would say it is.
        self.assertEqual([o["title"] for o in self.orders if o["title"] in skip], [])

    def test_unknown_the_play_all_is_kept_whole(self) -> None:
        skip, wholes = self.decide(None)
        self.assertEqual(self.kept(skip), ["01226"])
        self.assertEqual(wholes[0]["kept"], "whole")

    def test_named_parts_leaving_out_more_than_one_percent_keep_the_whole(
        self,
    ) -> None:
        # A 30 s title card the labelled featurettes don't play is 3% of the
        # play-all: the labels never cost more than the 1% any skip may.
        self.titles = self.disc(upstairs_card=30)
        skip, wholes = self.decide(labelled(**self.LABELS))
        self.assertEqual(self.kept(skip), ["01226"])
        self.assertEqual(wholes[0]["kept"], "whole")


if __name__ == "__main__":
    unittest.main()
