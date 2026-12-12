"""Tests for arm-identify.py, the code naming a video disc, and its edits.

Run with `python3 -m unittest discover -s .` from this directory.

The module is loaded as it is appended to ARM's identify.py, and driven the way
ARM's identify(), identify_dvd() and get_video_details() drive it once edited,
which `Arm` below restates. OMDb and TheDiscDB answer from fixtures, their
results as the services gave them for the discs named (2026-12-02 to 12-04).
Over the whole corpus, the module was checked against the design it implements
outside these tests, disc by disc, before it was deployed.
"""

import datetime
import json
import logging
import os
import re
import tempfile
import types
import unittest
import urllib.parse
from pathlib import Path
from typing import Self

SCRIPTS = Path(__file__).resolve().parent.parent
RIPPER = "/opt/arm/arm/ripper"


def result(title: str, year: str, kind: str, imdb_id: str) -> dict:
    """Return a search result, a series' years run with OMDb's en dash."""
    year = year.replace("-", "\N{EN DASH}")
    return {"Title": title, "Year": year, "Type": kind, "imdbID": imdb_id}


DOWNTON = result("Downton Abbey", "2010-2015", "series", "tt1606375")
SHERLOCK = result("Sherlock", "2010-2017", "series", "tt1475582")
COWBOY_BEBOP = [
    result("Cowboy Bebop", "1998-1999", "series", "tt0213338"),
    result("Cowboy Bebop: The Movie", "2003", "movie", "tt0275277"),
    result("Cowboy Bebop", "2021", "series", "tt1267295"),
]
OCEANS_ELEVEN = [
    result("Ocean's Eleven", "2001", "movie", "tt0240772"),
    result("Ocean's Eleven", "1960", "movie", "tt0054135"),
    result("The Making of 'Ocean's Eleven'", "2001", "movie", "tt0374850"),
]
LUCY = [
    result("I Love Lucy", "1951-1957", "series", "tt0043208"),
    result("The Lucy Show", "1962-1968", "series", "tt0055686"),
    result("Lucy: The Daughter of the Devil", "2005-2007", "series", "tt0491560"),
]


class Arm:
    """ARM's identification of one disc, with the module appended and edited in.

    `omdb` pairs a request's parameters, without the key, with OMDb's reply; a
    request it lacks finds nothing. `discdb` maps a content hash to TheDiscDB's
    media items, or is an exception raised for any.
    """

    def __init__(
        self,
        test: unittest.TestCase,
        *omdb: tuple[dict, dict],
        discdb: dict | Exception | None = None,
        content_hash: str | None = None,
        crc: dict | None = None,
    ) -> None:
        self.omdb = {self.key(params): reply for params, reply in omdb}
        self.discdb = discdb if discdb is not None else {}
        self.crc = crc
        self.requests: list[dict] = []
        self.updates: list[dict] = []
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.mnt = Path(tmp.name)
        self.utils = types.SimpleNamespace(
            arm_disc_identity=lambda _job: (
                {"thediscdb_content_hash": content_hash} if content_hash else {}
            ),
            database_updater=self.database_updater,
            clean_for_filename=clean_for_filename,
        )
        self.ns: dict = {
            "os": os,
            "logging": logging,
            "utils": self.utils,
            "cfg": types.SimpleNamespace(arm_config={"OMDB_API_KEY": "key"}),
            "metadata_selector": self.metadata_selector,
        }
        code = (SCRIPTS / "arm-identify.py").read_text()
        exec(compile(code, "arm-identify.py", "exec"), self.ns)  # noqa: S102
        self.ns["_arm_urlrequest"] = types.SimpleNamespace(
            Request=Request, urlopen=self.urlopen
        )

    @staticmethod
    def key(params: dict) -> str:
        return urllib.parse.urlencode(sorted(params.items()))

    # --- the services ---------------------------------------------------------

    def urlopen(self, request: "Request | str", timeout: float) -> "Reply":
        del timeout
        if isinstance(request, Request):
            if isinstance(self.discdb, Exception):
                raise self.discdb
            content_hash = json.loads(request.data)["variables"]["hash"]
            nodes = self.discdb.get(content_hash, [])
            return Reply({"data": {"mediaItems": {"nodes": nodes}}})
        query = urllib.parse.parse_qsl(urllib.parse.urlsplit(request).query)
        params = {k: v for k, v in query if k != "apikey"}
        return Reply(self.ask_omdb(params))

    def ask_omdb(self, params: dict) -> dict:
        self.requests.append(params)
        return self.omdb.get(
            self.key(params), {"Response": "False", "Error": "Movie not found!"}
        )

    def metadata_selector(
        self, job: object, title: str, year: str | None = None
    ) -> dict | None:
        """ARM's, with OMDb its provider: its search, then update_job."""
        params = {"s": title}
        if year:
            params["y"] = year
        reply = self.ask_omdb(params)
        if "Error" in reply or reply.get("Response") == "False":
            return None
        self.ns["arm_update_job"](job, reply)
        return reply

    def database_updater(self, args: dict, job: object) -> bool:
        self.updates.append(args)
        for key, value in args.items():
            setattr(job, key, value)
        return True

    # --- ARM's identification, as edited ---------------------------------------------

    def job(self, label: str, disctype: str, **fields: object) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            job_id=1,
            label=label,
            disctype=disctype,
            mountpoint=str(self.mnt),
            title=None,
            year=None,
            video_type="unknown",
            hasnicetitle=False,
            imdb_id=None,
            **fields,
        )

    def bluray(
        self, label: str, bdmt: tuple[str, str] | None = None
    ) -> types.SimpleNamespace:
        """identify() for a Blu-ray: `bdmt` is the title and year it holds."""
        job = self.job(label, "bluray")
        if bdmt is not None:
            path = self.mnt / "BDMV/META/DL"
            path.mkdir(parents=True)
            (path / "bdmt_eng.xml").write_text("<disclib/>")
            job.title, job.year = bdmt
        else:
            job.title, job.year = label.replace("_", " ").title(), ""
        self.get_video_details(job)
        return job

    def dvd(
        self,
        label: str,
        year: int | None = None,
        lengths: list[float] | None = None,
    ) -> types.SimpleNamespace:
        """identify() for a DVD of the given mastering year and title lengths."""
        job = self.job(label, "dvd")
        self.ns["_arm_dvd_year"] = lambda _mountpoint: year
        if self.crc:
            self.database_updater({**self.crc, "hasnicetitle": True}, job)
        output = None
        if lengths is not None:
            tracks = ",\n".join(
                f"    {{'ix': {i}, 'length': {s}}}" for i, s in enumerate(lengths, 1)
            )
            output = f"lsdvd = {{\n  'track' : [\n{tracks}\n  ],\n}}"
        self.ns["arm_identify_dvd_title"](job, label.replace("16x9", ""), None, output)
        if job.title is None:
            job.title, job.year = label, None
        self.get_video_details(job)
        return job

    def get_video_details(self, job: types.SimpleNamespace) -> None:
        if not job.title:
            return
        title = re.sub("[_ ]", "+", job.title.strip())
        year = re.sub(r"\D", "", str(job.year)) if job.year else ""
        if self.ns["arm_identified_before_search"](job):
            return
        title, year = self.ns["arm_label_year"](job, title, year)
        self.ns["arm_identify_loop"](job, None, title, year)

    def searches(self) -> list[tuple]:
        return [(r.get("s"), r.get("y") or r.get("type")) for r in self.requests]


class Request:
    def __init__(self, url: str, data: bytes, headers: dict) -> None:
        self.url, self.data, self.headers = url, data, headers


class Reply:
    def __init__(self, data: dict) -> None:
        self.data = json.dumps(data).encode()

    def read(self) -> bytes:
        return self.data

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def clean_for_filename(text: str) -> str:
    """ARM's utils.clean_for_filename."""
    text = re.sub(r"\[(.*?)]", "", text)
    text = re.sub(r"\s+", "-", text)
    text = text.replace(" : ", " - ").replace(":", "-").replace("&", "and")
    return re.sub(r"[^\w.() -]", "", text.replace("\\", " - ").strip())


def search(*results: dict) -> dict:
    return {"Search": list(results), "Response": "True"}


def named(job: types.SimpleNamespace) -> tuple | None:
    """Return the job's IMDb id, type and title, or None if it is unnamed."""
    if not job.hasnicetitle:
        return None
    return (job.imdb_id, job.video_type, job.title)


def episodes(count: int, minutes: float = 20) -> list[float]:
    return [count * minutes * 60.0] + [minutes * 60.0] * count


# --- TheDiscDB ----------------------------------------------------------------

DOWNTON_HASH = "12E5470F35E4521C4DF6D8AE6FECF6EE"
DOWNTON_ITEM = {
    "title": "Downton Abbey",
    "year": 2010,
    "type": "Series",
    "externalids": {"imdb": "tt1606375"},
}


COWBOY_BEBOP_HASH = "79AD87C22F671FCD4262351E63CACCD6"
COWBOY_BEBOP_ITEM = {
    "title": "Cowboy Bebop",
    "year": 1998,
    "type": "Series",
    "externalids": {"imdb": "tt0213338"},
}
POSTER = "https://m.media-amazon.com/images/M/cowboy-bebop.jpg"


def details(
    title: str, year: str, kind: str, imdb_id: str, poster: str = POSTER
) -> tuple[dict, dict]:
    """Return OMDb's lookup by IMDb id, as a request and its reply."""
    reply = {**result(title, year, kind, imdb_id), "Poster": poster}
    return {"i": imdb_id}, {**reply, "Response": "True"}


class TheDiscDB(unittest.TestCase):
    def test_a_season_disc_is_its_series_by_content_hash(self) -> None:
        arm = Arm(
            self, content_hash=DOWNTON_HASH, discdb={DOWNTON_HASH: [DOWNTON_ITEM]}
        )
        job = arm.bluray("DOWNTON_ABBEY_SEASON_2_D2")
        self.assertEqual(named(job), ("tt1606375", "series", "Downton-Abbey"))
        # OMDb is asked only by the IMDb id TheDiscDB gave, never searched.
        self.assertEqual(arm.requests, [{"i": "tt1606375"}])

    def test_omdb_gives_the_name_and_poster_a_search_would(self) -> None:
        # Job 115, Cowboy Bebop disc 4: TheDiscDB gives 1998 and no artwork,
        # OMDb the years the show ran and its poster, as picked in ARM's UI.
        arm = Arm(
            self,
            details("Cowboy Bebop", "1998-1999", "series", "tt0213338"),
            content_hash=COWBOY_BEBOP_HASH,
            discdb={COWBOY_BEBOP_HASH: [COWBOY_BEBOP_ITEM]},
        )
        job = arm.bluray("Cowboy_Bebop_D4")
        self.assertEqual(named(job), ("tt0213338", "series", "Cowboy-Bebop"))
        self.assertEqual(job.year, "1998\N{EN DASH}1999")
        self.assertEqual(job.poster_url, POSTER)

    def test_the_type_stays_thediscdbs(self) -> None:
        arm = Arm(
            self,
            details("Cowboy Bebop", "1998-1999", "movie", "tt0213338"),
            content_hash=COWBOY_BEBOP_HASH,
            discdb={COWBOY_BEBOP_HASH: [COWBOY_BEBOP_ITEM]},
        )
        self.assertEqual(arm.bluray("Cowboy_Bebop_D4").video_type, "series")

    def test_without_omdb_thediscdbs_name_stands(self) -> None:
        # OMDb not knowing the id, and answering for another id.
        other = details("Other", "1999", "series", "tt0000001")
        for omdb in ([], [({"i": "tt0213338"}, other[1])]):
            with self.subTest(omdb=omdb):
                arm = Arm(
                    self,
                    *omdb,
                    content_hash=COWBOY_BEBOP_HASH,
                    discdb={COWBOY_BEBOP_HASH: [COWBOY_BEBOP_ITEM]},
                )
                job = arm.bluray("Cowboy_Bebop_D4")
                self.assertEqual(named(job), ("tt0213338", "series", "Cowboy-Bebop"))
                self.assertEqual((job.year, job.poster_url), ("1998", None))

    def test_an_unreachable_omdb_leaves_thediscdbs_name(self) -> None:
        arm = Arm(
            self,
            content_hash=COWBOY_BEBOP_HASH,
            discdb={COWBOY_BEBOP_HASH: [COWBOY_BEBOP_ITEM]},
        )
        arm.ns["_arm_omdb"] = lambda _params: (_ for _ in ()).throw(OSError("down"))
        job = arm.bluray("Cowboy_Bebop_D4")
        self.assertEqual(named(job), ("tt0213338", "series", "Cowboy-Bebop"))
        self.assertEqual(job.year, "1998")

    def test_a_poster_omdb_lacks_is_none(self) -> None:
        arm = Arm(
            self,
            details("Cowboy Bebop", "1998-1999", "series", "tt0213338", poster="N/A"),
            content_hash=COWBOY_BEBOP_HASH,
            discdb={COWBOY_BEBOP_HASH: [COWBOY_BEBOP_ITEM]},
        )
        self.assertIsNone(arm.bluray("Cowboy_Bebop_D4").poster_url)

    def test_a_record_without_an_imdb_id_still_names_the_disc(self) -> None:
        content_hash = "16E714FEED2D2FF86423EB4437CE618C"
        item = {"title": "Casino Royale", "year": 2006, "type": "Movie"}
        item["externalids"] = {"imdb": None}
        arm = Arm(self, content_hash=content_hash, discdb={content_hash: [item]})
        job = arm.bluray("CASINO_ROYALE", ("CASINO-ROYALE", ""))
        self.assertEqual(named(job), ("", "movie", "Casino-Royale"))
        # With no id to look up, OMDb isn't asked.
        self.assertEqual(arm.requests, [])

    def test_records_naming_two_items_fall_through(self) -> None:
        other = {**DOWNTON_ITEM, "title": "Downton Abbey: A New Era", "type": "Movie"}
        arm = Arm(
            self,
            ({"s": "DOWNTON ABBEY", "type": "series"}, search(DOWNTON)),
            content_hash=DOWNTON_HASH,
            discdb={DOWNTON_HASH: [DOWNTON_ITEM, other]},
        )
        job = arm.bluray("DOWNTON_ABBEY_SEASON_2_D2")
        self.assertEqual(named(job), ("tt1606375", "series", "Downton-Abbey"))
        self.assertEqual(arm.searches(), [("DOWNTON ABBEY", "series")])

    def test_a_hash_it_does_not_hold_falls_through_to_omdb(self) -> None:
        arm = Arm(
            self,
            ({"s": "DOWNTON ABBEY", "type": "series"}, search(DOWNTON)),
            content_hash="0" * 32,
        )
        job = arm.bluray("DOWNTON_ABBEY_SEASON_2_D2")
        self.assertEqual(named(job), ("tt1606375", "series", "Downton-Abbey"))

    def test_an_unreachable_discdb_falls_through_to_the_crc64_database(self) -> None:
        crc = {"title": "Willy-Wonka", "year": "1971", "video_type": "movie"}
        crc["imdb_id"] = "tt0067992"
        arm = Arm(self, content_hash="0" * 32, discdb=OSError("unreachable"), crc=crc)
        job = arm.dvd("WILLY_WONKA")
        self.assertEqual(named(job), ("tt0067992", "movie", "Willy-Wonka"))
        self.assertEqual(arm.requests, [{"i": "tt0067992"}])

    def test_a_disc_without_a_hash_is_not_asked_of_it(self) -> None:
        arm = Arm(self, discdb=AssertionError("asked"))
        self.assertIsNone(named(arm.dvd("LEMANS")))


# --- the series search --------------------------------------------------------


class SeriesSearch(unittest.TestCase):
    def test_a_season_label_finds_its_show_without_discdb(self) -> None:
        arm = Arm(self, ({"s": "DOWNTON ABBEY", "type": "series"}, search(DOWNTON)))
        job = arm.bluray("DOWNTON_ABBEY_SEASON_2_D2")
        self.assertEqual(named(job), ("tt1606375", "series", "Downton-Abbey"))

    def test_a_blu_ray_title_with_a_season_is_searched_before_its_label(self) -> None:
        arm = Arm(self, ({"s": "Downton Abbey", "type": "series"}, search(DOWNTON)))
        job = arm.bluray(
            "DOWNTON_ABBEY_SEASON_5_D2", ("Downton-Abbey-Season-5-Disc-2", "2014")
        )
        self.assertEqual(named(job), ("tt1606375", "series", "Downton-Abbey"))
        self.assertEqual(arm.searches(), [("Downton Abbey", "series")])

    def test_a_name_cut_short_matches_when_one_show_starts_so(self) -> None:
        stand_alone = result(
            "Ghost in the Shell: Stand Alone Complex",
            "2002-2005",
            "series",
            "tt0346314",
        )
        later = result("The Ghost in the Shell", "2026", "series", "tt36517689")
        arm = Arm(
            self,
            ({"s": "GHOST IN THE SHELL", "type": "series"}, search(stand_alone, later)),
        )
        job = arm.dvd("GHOST_IN_THE_SHELL_V2", year=2004)
        self.assertEqual(named(job)[0], "tt0346314")

    def test_a_name_several_shows_start_with_is_left_unnamed(self) -> None:
        arm = Arm(self, ({"s": "LUCY", "type": "series"}, search(*LUCY)))
        job = arm.dvd("LUCY_S1D2", year=2007)
        self.assertIsNone(named(job))
        self.assertEqual(job.video_type, "unknown")
        # Not passed to the ordinary search: that named PIXAR_SHORT_FILMS_VOL_1
        # as the wrong film.
        self.assertEqual(arm.searches(), [("LUCY", "series")])

    def test_a_failed_series_search_leaves_the_disc_unnamed(self) -> None:
        arm = Arm(self)
        arm.ns["_arm_omdb"] = lambda _params: (_ for _ in ()).throw(OSError("down"))
        self.assertIsNone(named(arm.dvd("LUCY_S1D2")))
        self.assertEqual(arm.requests, [])

    def test_a_marked_disc_no_show_matches_is_left_unnamed(self) -> None:
        arm = Arm(self)
        self.assertIsNone(named(arm.dvd("PIXAR_SHORT_FILMS_VOL_1")))
        self.assertEqual(arm.searches(), [("PIXAR SHORT FILMS", "series")])


# --- the search loop ----------------------------------------------------------


class Searching(unittest.TestCase):
    def test_the_dash_loop_tries_each_shortening_without_the_year(self) -> None:
        # Job 109: Cowboy-Bebop with its year finds nothing, and without it
        # the series, before the loop reaches Cowboy and Perfect Cowboy.
        perfect = result("Perfect Cowboy", "2014", "movie", "tt3529198")
        arm = Arm(
            self,
            ({"s": "Cowboy-Bebop"}, search(*COWBOY_BEBOP)),
            ({"s": "Cowboy", "y": "2014"}, search(perfect)),
        )
        job = arm.bluray("COWBOY_BEBOP_D1", ("Cowboy-Bebop-Disc-1", "2014"))
        self.assertEqual(named(job), ("tt0213338", "series", "Cowboy-Bebop"))

    def test_a_number_glued_to_a_word_is_tried_apart(self) -> None:
        animusic = result("Animusic", "2001", "movie", "tt0436071")
        arm = Arm(
            self,
            (
                {"s": "ANIMUSIC"},
                search(animusic, result("Animusic 2", "2005", "movie", "tt1518189")),
            ),
            ({"s": "Animusic", "y": "2001"}, search(animusic)),
        )
        job = arm.dvd("ANIMUSIC1", year=2009)
        self.assertEqual(named(job)[0], "tt0436071")
        self.assertEqual(
            arm.searches()[:3],
            [("ANIMUSIC1", None), ("ANIMUSIC+1", None), ("ANIMUSIC", None)],
        )

    def test_a_possessive_is_retried_once(self) -> None:
        thirteen = result("Ocean's Thirteen", "2007", "movie", "tt0496806")
        arm = Arm(self, ({"s": "OCEAN'S_THIRTEEN"}, search(thirteen)))
        job = arm.dvd("OCEANS_THIRTEEN", year=2007)
        self.assertEqual(named(job)[0], "tt0496806")

    def test_a_label_ending_in_a_year_searches_with_it(self) -> None:
        arm = Arm(self, ({"s": "OCEAN'S_ELEVEN"}, search(*OCEANS_ELEVEN)))
        job = arm.dvd("OCEANS_ELEVEN_2001", year=2002)
        self.assertEqual(named(job)[0], "tt0240772")
        self.assertEqual(
            arm.searches()[:3],
            [
                ("OCEANS_ELEVEN", "2001"),
                ("OCEANS_ELEVEN", "2000"),
                ("OCEANS_ELEVEN", None),
            ],
        )
        self.assertIn(("OCEAN'S_ELEVEN", None), arm.searches())

    def test_a_refused_result_goes_on_shortening(self) -> None:
        # SYLVESTER+TWEETY finds the series, an exact match once Mysteries loses
        # its plural; one step shorter, Sylvester must not take the 1985 film.
        mysteries = result(
            "The Sylvester & Tweety Mysteries",
            "1995-2002",
            "series",
            "tt0112186",
        )
        arm = Arm(
            self,
            (
                {"s": "SYLVESTER+TWEETY+MYSTERY"},
                search(result("Mystery", "2012", "movie", "tt1")),
            ),
            ({"s": "SYLVESTER+TWEETY"}, search(mysteries)),
            (
                {"s": "SYLVESTER"},
                search(result("Sylvester", "1985", "movie", "tt0090101")),
            ),
        )
        job = arm.dvd("SYLVESTER_TWEETY_MYSTERY_D1")
        self.assertEqual(
            named(job), ("tt0112186", "series", "The-Sylvester-and-Tweety-Mysteries")
        )
        self.assertNotIn(("SYLVESTER", None), arm.searches())

    def test_without_a_match_the_disc_keeps_its_label(self) -> None:
        project = result(
            "Project Lemans: The Race to the Race", "2007", "movie", "tt1179062"
        )
        arm = Arm(self, ({"s": "LEMANS"}, search(project)))
        job = arm.dvd("LEMANS")
        self.assertIsNone(named(job))
        self.assertEqual((job.title, job.video_type), ("LEMANS", "unknown"))


# --- choosing a result --------------------------------------------------------


# The CRC64 database's entry for job 120's Field of Dreams DVD, as identify_dvd
# stores it: poster_img is the string "None".
FIELD_OF_DREAMS_CRC64 = {
    "title": "Field of Dreams ",
    "year": "1989",
    "video_type": "movie",
    "imdb_id": "tt0097351",
    "poster_url": "None",
    "poster_url_auto": "None",
}


class Choosing(unittest.TestCase):
    def test_a_match_is_taken_from_anywhere_in_the_results(self) -> None:
        arm = Arm(
            self,
            (
                {"s": "THE_TRAIN"},
                search(
                    result("The Girl on the Train", "2016", "movie", "tt3631112"),
                    result("Throw Momma from the Train", "1987", "movie", "tt0094142"),
                    result("The Train", "1965", "movie", "tt0059825"),
                ),
            ),
        )
        self.assertEqual(named(arm.dvd("THE_TRAIN"))[0], "tt0059825")

    def test_among_equal_matches_omdbs_order_decides(self) -> None:
        arm = Arm(
            self,
            (
                {"s": "DUEL"},
                search(
                    result("The Last Duel", "2021", "movie", "tt4244994"),
                    result("Duel", "1971", "movie", "tt0067023"),
                    result("The Duel", "2016", "movie", "tt2436682"),
                ),
            ),
        )
        self.assertEqual(named(arm.dvd("DUEL"))[0], "tt0067023")

    def test_a_film_cut_short_by_its_label_is_left_unnamed(self) -> None:
        # A cut-short or looser match for films names more discs wrongly than
        # rightly; SINBAD is this film, but the rule can't tell.
        legend = result(
            "Sinbad: Legend of the Seven Seas", "2003", "movie", "tt0165982"
        )
        arm = Arm(self, ({"s": "SINBAD"}, search(legend)))
        self.assertIsNone(named(arm.dvd("SINBAD", year=2010)))

    def test_a_bonus_disc_is_its_film(self) -> None:
        arm = Arm(
            self,
            (
                {"s": "The-Dark-Knight"},
                search(
                    result("The Dark Knight", "2008", "movie", "tt0468569"),
                    result("The Dark Knight Rises", "2012", "movie", "tt1345836"),
                ),
            ),
        )
        job = arm.bluray(
            "THE_DARK_KNIGHT_BONUS_DISC", ("The-Dark-Knight-Bonus-Disc", "")
        )
        self.assertEqual(named(job)[0], "tt0468569")

    def test_a_result_newer_than_the_disc_is_refused(self) -> None:
        ip_man_2 = result("Ip Man 2", "2025", "movie", "tt1386932")
        arm = Arm(
            self,
            ({"s": "IP_MAN_2"}, search(ip_man_2)),
            ({"s": "IP+MAN+2"}, search(ip_man_2)),
        )
        self.assertIsNone(named(arm.dvd("IP_MAN_2", year=2011)))

    def test_a_search_result_with_no_poster_has_none(self) -> None:
        # OMDb's search gives "N/A" for a work it has no poster for.
        ip_man_2 = {**result("Ip Man 2", "2011", "movie", "tt1386932"), "Poster": "N/A"}
        arm = Arm(self, ({"s": "IP_MAN_2"}, search(ip_man_2)))
        self.assertIsNone(arm.dvd("IP_MAN_2", year=2011).poster_url)

    def test_a_result_of_the_discs_own_year_is_kept(self) -> None:
        ip_man_2 = result("Ip Man 2", "2011", "movie", "tt1386932")
        arm = Arm(self, ({"s": "IP_MAN_2"}, search(ip_man_2)))
        self.assertEqual(named(arm.dvd("IP_MAN_2", year=2011))[0], "tt1386932")

    def test_the_crc64_databases_answer_stands(self) -> None:
        crc = {
            "title": "Willy-Wonka",
            "year": "1971",
            "video_type": "movie",
            "imdb_id": "tt0067992",
        }
        arm = Arm(self, crc=crc)
        self.assertEqual(named(arm.dvd("WILLY_WONKA"))[0], "tt0067992")
        # OMDb is asked only by the IMDb id, never searched.
        self.assertEqual(arm.requests, [{"i": "tt0067992"}])

    def test_the_crc64_databases_title_is_made_a_folder_name(self) -> None:
        # Its entry for Field of Dreams' DVD, as job 119 read it. The share
        # refuses a folder whose name ends in a space.
        crc = {
            "title": "Field of Dreams ",
            "year": "1989",
            "video_type": "movie",
            "imdb_id": "tt0097351",
        }
        arm = Arm(self, crc=crc)
        job = arm.dvd("FIELD")
        self.assertEqual(named(job), ("tt0097351", "movie", "Field-of-Dreams"))
        self.assertEqual(job.title_auto, "Field-of-Dreams")

    def test_the_crc64_databases_disc_takes_omdbs_poster(self) -> None:
        # The database's entry for job 120's disc, poster_img the string
        # "None", as for every DVD ripped here; OMDb has the film's poster.
        crc = FIELD_OF_DREAMS_CRC64
        arm = Arm(
            self, details("Field of Dreams", "1989", "movie", "tt0097351"), crc=crc
        )
        job = arm.dvd("FIELD")
        self.assertEqual(job.poster_url, POSTER)
        self.assertEqual(job.poster_url_auto, POSTER)

    def test_the_crc64_databases_title_and_year_stand_over_omdbs(self) -> None:
        # OMDb's title drops the disc's part, and its year is the US release.
        crc = {
            **FIELD_OF_DREAMS_CRC64,
            "title": "Around the World in 80 Days - Part 1",
            "year": "1956",
            "imdb_id": "tt0048960",
        }
        omdb = details("Around the World in 80 Days", "1957", "movie", "tt0048960")
        job = Arm(self, omdb, crc=crc).dvd("AROUND_THE_WORLD")
        self.assertEqual(job.title, "Around-the-World-in-80-Days---Part-1")
        self.assertEqual(job.year, "1956")
        self.assertEqual(job.poster_url, POSTER)

    def test_without_omdb_the_crc64_disc_has_no_poster(self) -> None:
        # Not the database's placeholder string, which ARM's job list shows as
        # a broken image.
        job = Arm(self, crc=FIELD_OF_DREAMS_CRC64).dvd("FIELD")
        self.assertEqual(named(job), ("tt0097351", "movie", "Field-of-Dreams"))
        self.assertIsNone(job.poster_url)
        self.assertIsNone(job.poster_url_auto)


class Episodes(unittest.TestCase):
    """A series whose episodes can't be an episodic DVD's is refused."""

    def sherlock(self, lengths: list[float], runtime: str = "88 min") -> Arm:
        arm = Arm(
            self,
            ({"s": "Sherlock"}, search(SHERLOCK)),
            ({"i": "tt1475582"}, {"Runtime": runtime, "Response": "True"}),
        )
        arm.job_ = arm.dvd("Sherlock", lengths=lengths)
        return arm

    def test_a_disc_of_twenty_minute_episodes_refuses_sherlock(self) -> None:
        self.assertIsNone(named(self.sherlock(episodes(6)).job_))

    def test_three_episode_length_titles_make_a_disc_episodic(self) -> None:
        self.assertIsNone(named(self.sherlock(episodes(3)).job_))

    def test_two_do_not(self) -> None:
        self.assertEqual(named(self.sherlock(episodes(2)).job_)[0], "tt1475582")

    def test_a_runtime_half_the_episodes_away_is_kept(self) -> None:
        arm = self.sherlock(episodes(3, minutes=40), runtime="60 min")
        self.assertEqual(named(arm.job_)[0], "tt1475582")

    def test_one_minute_more_is_refused(self) -> None:
        arm = self.sherlock(episodes(3, minutes=40), runtime="61 min")
        self.assertIsNone(named(arm.job_))

    def test_a_series_without_a_runtime_is_kept(self) -> None:
        arm = self.sherlock(episodes(6), runtime="N/A")
        self.assertEqual(named(arm.job_)[0], "tt1475582")

    def test_unreadable_lsdvd_output_vetoes_nothing(self) -> None:
        arm = Arm(self, ({"s": "Sherlock"}, search(SHERLOCK)))
        arm.ns["_arm_dvd_year"] = lambda _mountpoint: None
        job = arm.job("Sherlock", "dvd")
        arm.ns["arm_identify_dvd_title"](job, "Sherlock", None, "not a listing")
        self.assertEqual(named(job)[0], "tt1475582")
        self.assertNotIn({"i": "tt1475582"}, arm.requests)


class DiscYear(unittest.TestCase):
    """A DVD's year is its earliest VIDEO_TS file's, as pydvdid reads the times."""

    def year(self, times: dict[str, datetime.datetime]) -> int | None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "VIDEO_TS").mkdir()
            ctimes = {}
            for name, when in times.items():
                Path(tmp, "VIDEO_TS", name).write_bytes(b"")
                ctimes[str(Path(tmp, "VIDEO_TS", name))] = when.timestamp()
            arm = Arm(self)
            # A file's ctime can't be set; pydvdid reads it through os.path.
            path = types.SimpleNamespace(**vars(os.path))
            path.getctime = ctimes.__getitem__
            arm.ns["os"] = types.SimpleNamespace(**vars(os))
            arm.ns["os"].path = path
            return arm.ns["_arm_dvd_year"](tmp)

    def test_the_earliest_file_decides(self) -> None:
        utc = datetime.UTC
        times = {
            "VTS_01_1.VOB": datetime.datetime(2005, 6, 1, tzinfo=utc),
            "VIDEO_TS.IFO": datetime.datetime(2004, 12, 31, 23, 59, tzinfo=utc),
        }
        self.assertEqual(self.year(times), 2004)

    def test_the_year_is_utcs(self) -> None:
        # Five past midnight on New Year's Day in UTC is still the old year to
        # the west, and pydvdid reads the time as UTC.
        ahead = datetime.timezone(datetime.timedelta(hours=-5))
        when = datetime.datetime(2004, 12, 31, 19, 5, tzinfo=ahead)
        self.assertEqual(self.year({"VIDEO_TS.IFO": when}), 2005)

    def test_a_dvd_without_video_ts_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(Arm(self).ns["_arm_dvd_year"](tmp))


# --- ARM's own functions, edited ----------------------------------------------

# Enough of ARM 2.25.0's utils.py for the two edits made to it, verbatim.
UTILS = """\
def notify_entry(job):
    if job.disctype in ["dvd", "bluray"]:
        display_address = "http://arm"
        # Send the notifications
        notify(job, NOTIFY_TITLE,
               f"Found disc: {job.title}. Disc type is {job.disctype}. Main Feature is {job.config.MAINFEATURE}."
               f"Edit entry here: {display_address}/jobdetail?job_id={job.job_id}")


def job_dupe_check(job, results):
    if results:
        if len(results) == 1:
            # This might need some tweaks to because of title/year manual
            title = results[0]['title'] if results[0]['title'] else job.label
            year = results[0]['year'] if results[0]['year'] != "" else ""
            poster_url = results[0]['poster_url'] if results[0]['poster_url'] != "" else None
            hasnicetitle = (str(results[0]['hasnicetitle']).lower() == 'true')
            video_type = results[0]['video_type'] if results[0]['hasnicetitle'] != "" else "unknown"
            active_rip = {
                "title": title, "year": year, "poster_url": poster_url, "hasnicetitle": hasnicetitle,
                "video_type": video_type}
            database_updater(active_rip, job)
            return True
        else:
            return False
    else:
        return False
"""  # noqa: E501 - ARM's lines, as long as ARM wrote them


def edited_utils() -> dict:
    head = (SCRIPTS / "arm-source-patches.py").read_text().split("\ndef log(", 1)[0]
    patcher: dict = {}
    exec(compile(head, "arm-source-patches.py", "exec"), patcher)  # noqa: S102
    source = UTILS
    for name, path, old, new in patcher["EDITS"]:
        if name in ("identify-notify", "identify-afresh"):
            assert path == f"{RIPPER}/utils.py", name  # noqa: S101
            assert source.count(old) == 1, name  # noqa: S101
            source = source.replace(old, new)
    sent: list[str] = []
    ns = {
        "NOTIFY_TITLE": "ARM notification",
        "notify": lambda _job, _title, body: sent.append(body),
        "database_updater": lambda args, job: job.__dict__.update(args),
        "sent": sent,
    }
    exec(compile(source, "utils.py", "exec"), ns)  # noqa: S102
    return ns


class Notification(unittest.TestCase):
    def found(self, video_type: str) -> str:
        utils = edited_utils()
        job = types.SimpleNamespace(
            title="Downton-Abbey",
            video_type=video_type,
            disctype="bluray",
            job_id=1,
            config=types.SimpleNamespace(MAINFEATURE=False),
        )
        utils["notify_entry"](job)
        return utils["sent"][0]

    def test_it_states_a_series(self) -> None:
        self.assertTrue(
            self.found("series").startswith("Found disc: Downton-Abbey, series. ")
        )

    def test_it_states_a_movie(self) -> None:
        self.assertIn(", movie. ", self.found("movie"))

    def test_an_unnamed_disc_is_unidentified(self) -> None:
        self.assertIn(", unidentified. ", self.found("unknown"))


class Afresh(unittest.TestCase):
    def test_a_rerip_is_not_given_an_earlier_jobs_identity(self) -> None:
        utils = edited_utils()
        job = types.SimpleNamespace(
            label="ROBIN_HOOD", title="Robin-Hood", video_type="movie"
        )
        earlier = {
            "title": "Sherlock",
            "year": "2010",
            "poster_url": "",
            "hasnicetitle": "True",
            "video_type": "series",
        }
        have_dupes = utils["job_dupe_check"](job, {0: earlier})
        self.assertTrue(have_dupes)
        self.assertEqual((job.title, job.video_type), ("Robin-Hood", "movie"))

    def test_have_dupes_is_unchanged_otherwise(self) -> None:
        utils = edited_utils()
        job = types.SimpleNamespace(label="X")
        self.assertFalse(utils["job_dupe_check"](job, {}))
        self.assertFalse(utils["job_dupe_check"](job, {0: {}, 1: {}}))


if __name__ == "__main__":
    unittest.main()
