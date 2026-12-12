# --- _arm_source_patch identify-code, appended by arm-source-patches.py -------
"""A video disc's name, from what is known of it, or none.

ARM 2.25.0 names a disc from OMDb's first search result and takes its type
from the same result, compared with nothing. This asks, in order, each step
only if the one before named nothing:

- TheDiscDB, by the disc's content hash, which identifies the pressing.
- ARM's CRC64 database, for a DVD: its answer stands, where ARM would search
  OMDb anyway and overwrite it.
- OMDb as a series, when the disc's text carries a series marker; a disc so
  marked is never searched as a film, which named PIXAR_SHORT_FILMS_VOL_1 as
  the wrong film.
- OMDb's search, ARM's loop with additions, taking a result only when it
  matches the disc's own words.

Unnamed is cheaper than wrong: an unnamed disc waits in the manual-wait window
under its own name, while a wrong one files a season as a movie and is
transcoded as one long file. So a film's title must match the disc's words
exactly; over the 225 discs it was measured on, a cut-short or looser match
named more discs wrongly than it named rightly.

Appended to identify.py, whose os, logging, utils, cfg and metadata_selector
it uses as module globals. The `arm_` functions are what the edits to ARM's
functions call; the `_arm_` ones are this module's own.
"""

import ast as _arm_ast
import datetime as _arm_datetime
import http.client as _arm_http
import json as _arm_json
import re as _arm_re
import urllib.parse as _arm_urlparse
import urllib.request as _arm_urlrequest

_ARM_THEDISCDB = "https://thediscdb.com/graphql"
# Every media item with a release holding a disc of the hash. reelbarrow's
# query, trimmed to what naming reads.
_ARM_THEDISCDB_QUERY = """
query ByHash($hash: String!) {
  mediaItems(
    where: { releases: { some: { discs: { some: { contentHash: { eq: $hash } } } } } }
  ) {
    nodes { title year type externalids { imdb } }
  }
}
"""
_ARM_THEDISCDB_TYPES = {"Movie": "movie", "Series": "series"}
_ARM_OMDB = "https://www.omdbapi.com/"
_ARM_TIMEOUT = 20

# A search's outcome: nothing found, or results of which one was or none was
# taken. A refused search goes on shortening as if it had found nothing.
_ARM_NAMED = "named"
_ARM_REFUSED = "refused"

# Relations of a result's title to the disc's words, best first.
_ARM_RELATIONS = ("exact", "title_extends", "none")
# A label's cut-short name of a series ("GHOST_IN_THE_SHELL_V2") is taken only
# from the series search, and only when one show fits it ("LUCY_S1D2" fits
# several); a film's title must match exactly.
_ARM_FILM_ACCEPTS = ("exact",)
_ARM_SERIES_ACCEPTS = ("exact", "title_extends")

_ARM_STOP_WORDS = frozenset(
    ("the", "a", "an", "and", "of", "in", "on", "to", "for", "with")
)
# A disc, volume or season marker ends the title: D2, DISC_1, S1D2, V3.
_ARM_MARKER_WORD = _arm_re.compile(r"^(d|disc|disk|v|vol|volume|season|s\d+d)\d+$")
_ARM_MARKER_BEFORE_NUMBER = frozenset(
    ("disc", "disk", "vol", "volume", "season", "d", "v")
)
# Packaging trailing the title: numbered discs, aspect ratios, region and
# edition codes, a bonus disc.
_ARM_PACKAGING = _arm_re.compile(
    r"^(d|disc|disk|dvd|v|vol|volume|s|season|cd|side)?\d+$|^s\d+d\d+$|^\d+x\d+\w*$"
    r"|^(ws|fs|lb|ps|ff|na|se|usa|dolby|dd|n|america|bluray|blu|ray|bonus|disc)$"
)
# What makes a disc's text a series': the show's name is what precedes it.
_ARM_SERIES_MARKER = _arm_re.compile(
    r"\bseason\b|(^|[_ \-])(s\d+d\d+|v\d+|vol(ume)?[_ \-]?\d+)($|[_ \-])",
    _arm_re.IGNORECASE,
)
_ARM_LABEL_YEAR = _arm_re.compile(r"[_ ]((?:19|20)\d\d)$")
_ARM_GLUED_NUMBER = _arm_re.compile(r"([A-Za-z]{3,})(\d{1,2})")

# A DVD title of these minutes may be an episode. Three or more within a tenth
# of one another make a disc episodic.
_ARM_EPISODE_MINUTES = (18, 65)
_ARM_EPISODES = 3
_ARM_SHORTEST_TITLE = 420

_arm_identities: dict[int, dict] = {}


def _arm_identity(job: "Job") -> dict:
    """Return what this module knows of the job's disc, kept for the job."""
    state = _arm_identities.get(job.job_id)
    if state is None:
        state = _arm_identities[job.job_id] = {
            "disc": None,
            "lengths": [],
            "settled": None,
            "named": False,
            "label_year": None,
            "split_tried": False,
            "possessive_tried": False,
            "runtimes": {},
        }
    return state


# --- the disc ------------------------------------------------------------------


def _arm_disc(job: "Job") -> dict:
    """Return the disc's own text and year, read before anything renames the job.

    A Blu-ray's text is the title identify_bluray read from bdmt_eng.xml, and
    its year that file's modification time, the disc's mastering year; a DVD's
    are its label and the earliest time on its VIDEO_TS files.
    """
    state = _arm_identity(job)
    if state["disc"] is None:
        label = str(job.label or "")
        bdmt = os.path.join(job.mountpoint or "", "BDMV", "META", "DL", "bdmt_eng.xml")
        if job.disctype == "bluray" and job.mountpoint and os.path.isfile(bdmt):
            title = str(job.title or label)
            match = _arm_re.fullmatch(r"\d{4}", str(job.year or ""))
            texts, year = [title, label], int(match.group()) if match else None
        else:
            texts = [label]
            year = _arm_dvd_year(job.mountpoint) if job.disctype == "dvd" else None
        state["disc"] = {
            "texts": texts,
            "words": _arm_variants(_arm_words(texts[0], packaging=True)),
            "year": year,
        }
    return state["disc"]


def _arm_dvd_year(mountpoint: str | None) -> int | None:
    """Return the year of the earliest VIDEO_TS file time, as pydvdid reads them."""
    if not mountpoint or not os.path.isdir(mountpoint):
        return None
    folder = next((e for e in os.listdir(mountpoint) if e.upper() == "VIDEO_TS"), None)
    if folder is None:
        return None
    path = os.path.join(mountpoint, folder)
    times = [
        os.path.getctime(os.path.join(path, name))
        for name in os.listdir(path)
        if os.path.isfile(os.path.join(path, name))
    ]
    if not times:
        return None
    return _arm_datetime.datetime.fromtimestamp(
        min(times), _arm_datetime.timezone.utc
    ).year


def _arm_note_lengths(job: "Job", lsdvd_output: str | None) -> None:
    """Keep a DVD's title lengths from `lsdvd -Oy`, in whole minutes, 7 and over."""
    try:
        listing = _arm_ast.literal_eval(_arm_re.sub(r"^.*\{", "{", lsdvd_output or ""))
        tracks = listing.get("track", [])
        seconds = [float(t.get("length") or 0) for t in tracks]
    except (SyntaxError, ValueError, AttributeError, TypeError):
        logging.warning("No title lengths from lsdvd: an episodic disc goes unseen")
        return
    _arm_identity(job)["lengths"] = sorted(
        (round(s / 60) for s in seconds if s >= _ARM_SHORTEST_TITLE), reverse=True
    )


def _arm_episodes(job: "Job") -> list[int]:
    """Return the episode-length titles of an episodic disc, or none."""
    low, high = _ARM_EPISODE_MINUTES
    lengths = [m for m in _arm_identity(job)["lengths"] if low <= m <= high]
    # The +1 is the rounding to whole minutes.
    if any(
        sum(abs(m - c) <= 0.1 * c + 1 for m in lengths) >= _ARM_EPISODES
        for c in lengths
    ):
        return sorted(lengths)
    return []


# --- words -----------------------------------------------------------------------


def _arm_words(text: str, *, packaging: bool = False) -> list[str]:
    """Return a title's words, lower case, its stop words out.

    With `packaging`, a disc's text loses everything from a disc, volume or
    season marker on, and the packaging codes that trail its title. A bare
    trailing number is kept; _arm_variants offers the reading without it.
    """
    text = text.lower().replace("&", " and ")
    # Ocean's reads as OCEANS, as a label spells it.
    text = _arm_re.sub(r"['\u2019`]", "", text)
    text = _arm_re.sub(r"([a-z]{3,})(\d)$", r"\1 \2", text)
    words = [w for w in _arm_re.split(r"[^a-z0-9]+", text) if w]
    if packaging:
        for i, word in enumerate(words):
            after = words[i + 1] if i + 1 < len(words) else ""
            if i > 0 and (
                _ARM_MARKER_WORD.match(word)
                or (word in _ARM_MARKER_BEFORE_NUMBER and after.isdigit())
            ):
                words = words[:i]
                break
        while (
            len(words) > 1
            and _ARM_PACKAGING.match(words[-1])
            and not words[-1].isdigit()
        ):
            words.pop()
    return [w for w in words if w not in _ARM_STOP_WORDS]


def _arm_variants(words: list[str]) -> list[list[str]]:
    """Return the disc's words, and them without a trailing number (ANIMUSIC1)."""
    if len(words) > 1 and words[-1].isdigit():
        return [words, words[:-1]]
    return [words]


def _arm_stem(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if word.endswith("s") and len(word) > 3 else word  # noqa: PLR2004


def _arm_relation(disc_words: list[str], title: str) -> str:
    """How a result's title relates to the disc's words."""
    disc = [_arm_stem(w) for w in disc_words]
    titled = [_arm_stem(w) for w in _arm_words(title)]
    if not disc or not titled:
        return "none"
    if disc == titled or "".join(disc) == "".join(titled):  # SPIRITEDAWAY
        return "exact"
    if titled[: len(disc)] == disc:
        return "title_extends"
    if "".join(titled).startswith("".join(disc)) and len("".join(disc)) >= 6:  # noqa: PLR2004
        return "title_extends"
    return "none"


def _arm_best_relation(job: "Job", title: str) -> str:
    return min(
        (_arm_relation(words, title) for words in _arm_disc(job)["words"]),
        key=_ARM_RELATIONS.index,
    )


# --- choosing a result --------------------------------------------------------------


def _arm_start_year(year: object) -> int | None:
    match = _arm_re.match(r"(\d{4})", str(year or ""))
    return int(match.group(1)) if match else None


def _arm_choose(job: "Job", results: dict, *, series: bool) -> dict | None:
    """Return the result of a search that names the disc, or None."""
    accepts = _ARM_SERIES_ACCEPTS if series else _ARM_FILM_ACCEPTS
    kinds = ("series",) if series else ("movie", "series")
    disc_year = _arm_disc(job)["year"]
    related = []
    for result in results.get("Search") or []:
        if result.get("Type") not in kinds:
            continue
        # A disc can't hold a work begun after it was made.
        if disc_year and (_arm_start_year(result.get("Year")) or 0) > disc_year:
            continue
        relation = _arm_best_relation(job, str(result.get("Title") or ""))
        if relation in accepts and _arm_fits_episodes(job, result):
            related.append((relation, result))
    for accept in accepts:
        pool = [result for relation, result in related if relation == accept]
        if not pool:
            continue
        if accept != "exact" and len({r.get("imdbID") for r in pool}) > 1:
            return None
        # Among equal matches, OMDb's order decides.
        return pool[0]
    return None


def _arm_fits_episodes(job: "Job", result: dict) -> bool:
    """Whether a series' episodes can be an episodic disc's.

    Sherlock (2010) runs 88 minutes; a disc of 20-minute episodes is another
    Sherlock. A series OMDb gives no runtime is kept.
    """
    if result.get("Type") != "series":
        return True
    episodes = _arm_episodes(job)
    if not episodes:
        return True
    median = episodes[len(episodes) // 2]
    runtime = _arm_runtime(job, str(result.get("imdbID") or ""))
    return runtime is None or abs(runtime - median) <= 0.5 * median


def _arm_runtime(job: "Job", imdb_id: str) -> int | None:
    runtimes = _arm_identity(job)["runtimes"]
    if imdb_id not in runtimes:
        try:
            details = _arm_omdb({"i": imdb_id})
        except Exception:  # noqa: BLE001 - a runtime unread vetoes nothing
            logging.warning("Could not read %s's runtime from OMDb", imdb_id)
            details = {}
        match = _arm_re.match(r"(\d+)", str(details.get("Runtime") or ""))
        runtimes[imdb_id] = int(match.group(1)) if match else None
    return runtimes[imdb_id]


def _arm_name(  # noqa: PLR0913 - ARM's update_job's fields
    job: "Job",
    title: str,
    year: object,
    video_type: str,
    *,
    imdb_id: str,
    poster_url: str | None,
) -> bool:
    """Name the job as ARM's update_job does."""
    title = utils.clean_for_filename(title)
    poster_url = _arm_poster(poster_url)
    logging.info(
        "Disc named %s (%s), %s, %s", title, year, video_type, imdb_id or "no IMDb id"
    )
    args = {
        "year_auto": str(year),
        "year": str(year),
        "title_auto": title,
        "title": title,
        "video_type_auto": video_type,
        "video_type": video_type,
        "imdb_id_auto": imdb_id,
        "imdb_id": imdb_id,
        "poster_url_auto": poster_url,
        "poster_url": poster_url,
        "hasnicetitle": True,
    }
    return utils.database_updater(args, job)


def _arm_name_from_omdb(job: "Job", result: dict) -> bool:
    return _arm_name(
        job,
        str(result.get("Title") or ""),
        result.get("Year"),
        str(result.get("Type") or ""),
        imdb_id=str(result.get("imdbID") or ""),
        poster_url=result.get("Poster"),
    )


def arm_update_job(job: "Job", search_results: dict) -> bool | None:
    """ARM's update_job: name the job from a search's results, if one fits."""
    state = _arm_identity(job)
    state["named"] = False
    if "Search" not in search_results:
        return None
    result = _arm_choose(job, search_results, series=False)
    if result is None:
        logging.info(
            "No OMDb result is the disc %s: %s",
            _arm_disc(job)["words"][0],
            [(r.get("Title"), r.get("Year")) for r in search_results["Search"]],
        )
        return None
    state["named"] = True
    return _arm_name_from_omdb(job, result)


# --- before OMDb's search -------------------------------------------------------------


def arm_identified_before_search(job: "Job") -> bool:
    """Whether the disc is settled before OMDb's search: named, or left unnamed.

    TheDiscDB by content hash, a DVD's CRC64 database answer, and the series
    search for a disc whose text has a series marker. Asked once; identify_dvd
    asks first, after its CRC64 lookup, and identify() again.
    """
    state = _arm_identity(job)
    if state["settled"] is None:
        try:
            _arm_disc(job)
            state["settled"] = (
                _arm_from_thediscdb(job)
                or (job.disctype == "dvd" and _arm_from_crc64(job))
                or _arm_from_series_search(job)
            )
        except Exception:
            logging.exception("Identification before OMDb's search failed")
            state["settled"] = False
    return state["settled"]


def _arm_from_thediscdb(job: "Job") -> bool:
    try:
        content_hash = utils.arm_disc_identity(job).get("thediscdb_content_hash")
        if not content_hash:
            return False
        item = _arm_thediscdb_item(content_hash)
    except Exception:
        logging.warning("TheDiscDB could not be asked", exc_info=True)
        return False
    if item is None:
        logging.info("TheDiscDB names no one item for %s", content_hash)
        return False
    logging.info("TheDiscDB names the disc by its content hash %s", content_hash)
    details = _arm_omdb_details(item["imdb_id"])
    _arm_name(
        job,
        details.get("title") or item["title"],
        details.get("year") or item["year"],
        item["type"],
        imdb_id=item["imdb_id"],
        poster_url=details.get("poster_url"),
    )
    return True


def _arm_omdb_details(imdb_id: str) -> dict:
    """Return OMDb's title, year and poster for an IMDb id a disc database gave.

    TheDiscDB gives a series only the year it began and no artwork, and the
    CRC64 database no artwork, where OMDb gives the years a series ran
    ("1998-1999") and the poster ARM's UI shows: what a title picked in ARM's
    search would have. Returns only what OMDb answered; an empty dict, for the
    caller to keep its database's, when there is no IMDb id, OMDb can't be
    asked, or it doesn't know the id.
    """
    if not imdb_id:
        return {}
    try:
        reply = _arm_omdb({"i": imdb_id})
    except (OSError, _arm_http.HTTPException, ValueError) as error:
        # Unreachable, timed out, an HTTP error status (URLError and HTTPError
        # are OSErrors), a connection cut mid-reply, or a body that isn't JSON.
        logging.warning("OMDb could not be asked about %s: %r", imdb_id, error)
        return {}
    if reply.get("Response") != "True" or reply.get("imdbID") != imdb_id:
        logging.info("OMDb doesn't know %s: %s", imdb_id, reply.get("Error"))
        return {}
    return {
        "title": reply.get("Title"),
        "year": reply.get("Year"),
        "poster_url": _arm_poster(reply.get("Poster")),
    }


def _arm_poster(url: object) -> str | None:
    """Return a poster URL, or None for the placeholders sources give for none.

    OMDb answers "N/A", and the CRC64 database the string "None"; ARM's job
    list shows either as a broken image, where None shows its blank card.
    """
    return url if isinstance(url, str) and url not in ("", "N/A", "None") else None


def _arm_thediscdb_item(content_hash: str) -> dict | None:
    """Return the one media item TheDiscDB's records of the hash name, or None."""
    request = _arm_urlrequest.Request(
        _ARM_THEDISCDB,
        data=_arm_json.dumps(
            {"query": _ARM_THEDISCDB_QUERY, "variables": {"hash": content_hash}}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with _arm_urlrequest.urlopen(request, timeout=_ARM_TIMEOUT) as response:  # noqa: S310
        reply = _arm_json.load(response)
    nodes = reply["data"]["mediaItems"]["nodes"]
    items = {
        (
            node.get("title"),
            node.get("year"),
            node.get("type"),
            (node.get("externalids") or {}).get("imdb"),
        )
        for node in nodes
    }
    if len(items) != 1:
        return None
    title, year, kind, imdb_id = items.pop()
    if not title or kind not in _ARM_THEDISCDB_TYPES:
        return None
    # A record may lack an IMDb id (Casino Royale's does): the rest still names.
    return {
        "title": title,
        "year": year or "",
        "type": _ARM_THEDISCDB_TYPES[kind],
        "imdb_id": imdb_id or "",
    }


def _arm_from_crc64(job: "Job") -> bool:
    # identify_dvd has asked the CRC64 database, which named the job if it knew
    # the disc. Nothing else names it before this. Its title is stored as
    # users typed it, and the share refuses a folder whose name ends in a
    # space: Field of Dreams' entry, "Field of Dreams ", failed job 119's raw
    # folder. Stripped first, as clean_for_filename turns an outer space into
    # a hyphen. The database holds no posters, so the poster is OMDb's for its
    # IMDb id. Its title and year stand: they carry the disc's part, which
    # OMDb's drop (Around the World in 80 Days - Part 1).
    if job.hasnicetitle:
        title = utils.clean_for_filename(str(job.title).strip())
        poster = _arm_omdb_details(str(job.imdb_id or "")).get("poster_url")
        utils.database_updater(
            {
                "title": title,
                "title_auto": title,
                "poster_url": poster,
                "poster_url_auto": poster,
            },
            job,
        )
        logging.info("The CRC64 database's answer stands: %s", title)
        return True
    return False


def _arm_marker_show(text: str) -> str | None:
    """Return the show's name, from a disc text with a series marker, or None."""
    text = text.replace("_", " ")
    match = _ARM_SERIES_MARKER.search(text)
    if match is None:
        return None
    return _arm_re.sub(r"[\-+]", " ", text[: match.start()]).strip() or None


def _arm_from_series_search(job: "Job") -> bool:
    for text in _arm_disc(job)["texts"]:
        show = _arm_marker_show(text)
        if show is None:
            continue
        logging.info(
            "%s is marked a series; searching OMDb's series for %s", text, show
        )
        try:
            results = _arm_omdb({"s": show, "type": "series"})
        except Exception:
            logging.warning("OMDb's series search failed", exc_info=True)
            return True
        result = None
        if results.get("Response") == "True":
            result = _arm_choose(job, results, series=True)
        if result is None:
            logging.info("No series is the disc %s", _arm_disc(job)["words"][0])
        else:
            _arm_name_from_omdb(job, result)
        return True
    return False


def _arm_omdb(params: dict) -> dict:
    query = _arm_urlparse.urlencode(
        {**params, "apikey": cfg.arm_config["OMDB_API_KEY"]}
    )
    with _arm_urlrequest.urlopen(  # noqa: S310 - a constant https URL
        f"{_ARM_OMDB}?{query}", timeout=_ARM_TIMEOUT
    ) as response:
        return _arm_json.load(response)


# --- OMDb's search -------------------------------------------------------------


def arm_identify_dvd_title(
    job: "Job", dvd_title: str, year: str | None, lsdvd_output: str | None
) -> None:
    """identify_dvd's search, after its CRC64 lookup and lsdvd's run."""
    _arm_note_lengths(job, lsdvd_output)
    if arm_identified_before_search(job):
        return
    # A label ending in a year (OCEANS_ELEVEN_2001) searches with it as the year.
    match = _ARM_LABEL_YEAR.search(dvd_title)
    if not year and match:
        year = _arm_identity(job)["label_year"] = match.group(1)
        dvd_title = dvd_title[: match.start()]
    try:
        arm_identify_loop(job, None, dvd_title, year)
    except Exception as error:  # noqa: BLE001 - as ARM's own search, unnamed
        logging.info("Identification failed with the error: %s. Continuing...", error)


def arm_label_year(job: "Job", title: str, year: str) -> tuple[str, str]:
    """get_video_details' search terms, a DVD label's year as the year."""
    label_year = _arm_identity(job)["label_year"]
    if label_year and not year:
        return _arm_re.sub(rf"\+{label_year}$", "", title), label_year
    return title, year


def arm_identify_loop(job: "Job", response: object, title: str, year: object) -> None:
    """ARM's identify_loop, going on past a result that isn't the disc.

    ARM's '-' loop, which a Blu-ray title takes, also tries each shortening
    without the year, as its '+' loop does: otherwise Cowboy-Bebop-Disc-1
    (2014) reaches Cowboy before ever searching Cowboy-Bebop yearless.
    """
    if response is not None:
        return
    outcome = None
    if year:
        outcome = _arm_search(job, title, year)
        if outcome != _ARM_NAMED:
            outcome = _arm_search(job, title, str(int(str(year)) - 1))
    if outcome != _ARM_NAMED:
        outcome = _arm_search(job, title, None)
    while outcome != _ARM_NAMED and title.find("-") > 0:
        title = title.rsplit("-", 1)[0]
        outcome = _arm_search(job, title, year)
        if outcome != _ARM_NAMED and year:
            outcome = _arm_search(job, title, None)
    while outcome != _ARM_NAMED and title.count("+") > 0:
        title = title.rsplit("+", 1)[0]
        outcome = _arm_search(job, title, year)
        if outcome != _ARM_NAMED and year:
            outcome = _arm_search(job, title, None)


def _arm_search(job: "Job", title: str, year: object) -> str | None:
    """One of the loop's searches, and the retries a search finding nothing earns.

    A single word with a number glued on (ANIMUSIC1) is tried as two words,
    then as the word alone, since ARM splits only on '-' and '+'. Once a disc,
    the first yearless search of two or more words finding nothing is retried
    with an apostrophe before the s of its first word ending in one: OMDb
    doesn't match Oceans to Ocean's, and no label carries an apostrophe.
    """
    state = _arm_identity(job)
    outcome = _arm_search_once(job, title, year)
    glued = _ARM_GLUED_NUMBER.fullmatch(str(title))
    if outcome is None and glued and not state["split_tried"]:
        state["split_tried"] = True
        word, number = glued.groups()
        outcome = _arm_search_once(job, f"{word}+{number}", year)
        if outcome is None:
            outcome = _arm_search_once(job, word, year)
    if (
        outcome is None
        and not year
        and not state["possessive_tried"]
        and len(_arm_re.split(r"[+\-_ ]", str(title))) >= 2  # noqa: PLR2004
    ):
        state["possessive_tried"] = True
        possessive = _arm_possessive(str(title))
        if possessive:
            outcome = _arm_search_once(job, possessive, year)
    return outcome


def _arm_possessive(title: str) -> str | None:
    parts = _arm_re.split(r"([+\-_ ])", title)
    for i, part in enumerate(parts):
        if (
            len(part) > 3  # noqa: PLR2004
            and part[-1] in "sS"
            and part[-2] not in "sS'"
            and part.isalpha()
        ):
            parts[i] = f"{part[:-1]}'{part[-1]}"
            return "".join(parts)
    return None


def _arm_search_once(job: "Job", title: str, year: object) -> str | None:
    state = _arm_identity(job)
    state["named"] = False
    # ARM's metadata_selector: its provider, then update_job. No year is "":
    # ARM's OMDb call sends None as y=None.
    results = metadata_selector(job, title, str(year) if year else "")
    if results is None:
        return None
    return _ARM_NAMED if state["named"] else _ARM_REFUSED
