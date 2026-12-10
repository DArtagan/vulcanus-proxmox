# --- _arm_source_patch duplicate-titles-code, appended by arm-source-patches.py -
"""Titles the kept titles already play, which are not transcoded.

A title is not transcoded when the titles that are kept already play it: a
TV disc's play-all, a bonus disc's play-all of its featurettes, a film with
featurettes cut into it. Titles are compared by what they play from the
disc, a Blu-ray playlist's clip times or a DVD title's cell sectors, never by
length alone. Appended to handbrake.py, whose os, logging, subprocess, cfg,
db and utils it uses as module globals.
"""

import ast as _arm_ast
import collections.abc as _arm_abc
import itertools as _arm_itertools
import json as _arm_json
import pathlib as _arm_pathlib
import re as _arm_re
import struct as _arm_struct

_ARM_BD_TICK = 45000
# A whole is played by at least this many parts.
_ARM_MIN_PARTS = 2
# A part is inside a whole when this much of it is. Parts of one whole overlap
# each other by less than _ARM_PARTS_OVERLAP: a DVD's episodes can share a
# closing cell, which its play-all leaves out.
_ARM_PART_INSIDE = 0.95
_ARM_PARTS_OVERLAP = 0.05
# Nothing is skipped unless the titles kept play this much of it. Below it sit
# wholes holding pieces too short to be titles of their own, and films built
# from clips the disc also offers singly.
_ARM_COVERED = 0.99
# Seconds between a part's start and the chapter marking the join.
_ARM_JOIN = 1.0
# What a second of a DVD's IFO plays for, by its frame rate. NTSC timecode
# counts 30 frames to its second while the video runs at 30000/1001, so
# lsdvd's lengths are 0.1% short, and unscaled a part's start lands seconds
# early against the transcode's chapters, which keep playback time.
_ARM_DVD_SECOND = {25.0: 1.0, 29.97: 1001 / 1000}
# lsdvd copies the device path, the label and the IFO's IDs into its -Oy
# literal unescaped, so an apostrophe in either ends its string early. Those
# lines are blanked before the literal is read.
_ARM_LSDVD_FREE_TEXT = _arm_re.compile(
    r"""^(\s*)'(device|title|vmg_id|provider_id|vts_id)' : (['"]).*\3(,?)$""",
    _arm_re.MULTILINE,
)
# The frames compared either side of a join: small and grey, as what tells a
# continuing shot from a jump is the picture's structure, not its detail.
_ARM_FRAME = (64, 36)
# Frames this alike are one picture. A piece of a clip whose frames all match
# its first is a still card, like the anti-ripping warning a disc splices into
# a decoy playlist. A title card fading in and out of black is not: its middle
# frames differ from its first by more than this.
_ARM_STILL = 0.01


# A str holds no nonempty __slots__, and played_by is each instance's own.
class _ArmSkip(str):  # noqa: SLOT000
    """Why a title isn't transcoded, and the title kept that plays it.

    It reads as the reason wherever that is logged or notified. `played_by` is
    set where no whole's parts say what plays the title. `recorded` is the
    record's reason: `played_by_kept_titles` unless nothing plays the title.
    """

    played_by: int | None
    recorded: str

    # ARM's Python is 3.10, which has no typing.Self.
    def __new__(  # noqa: PYI034
        cls,
        reason: str,
        played_by: int | None = None,
        recorded: str = "played_by_kept_titles",
    ) -> "_ArmSkip":
        skip = super().__new__(cls, reason)
        skip.played_by = played_by
        skip.recorded = recorded
        return skip


def _arm_duplicate_titles(srcpath: str, job: "Job") -> dict[int, str]:
    # HandBrake's numbers for the titles not to transcode, each with the reason.
    if job.disctype not in ("bluray", "dvd"):
        return {}
    srcpath = os.path.normpath(srcpath)
    minimum = int(cfg.arm_config["MINLENGTH"])
    maximum = int(cfg.arm_config["MAXLENGTH"])
    tracks = {
        int(track.track_number): track
        for track in job.tracks.filter_by(source="HandBrake")
        if minimum <= track.length <= maximum
    }
    series = job.video_type == "series"
    try:
        titles, skip, wholes, orders = {}, {}, [], []
        labels = arm_title_labels(job)
        # A Blu-ray is scanned whatever its count, as the scan is its title map.
        if job.disctype == "bluray":
            titles = _arm_bluray_titles(srcpath, tracks)
        elif len(tracks) > _ARM_MIN_PARTS:
            titles = _arm_dvd_titles(utils._arm_raw_copy(job), tracks)  # noqa: SLF001
        bluray = srcpath if job.disctype == "bluray" else None
        skip, orders = _arm_orders(bluray, titles, labels)
        remaining = {
            number: title for number, title in titles.items() if number not in skip
        }
        # A whole and two parts, or nothing to compare.
        if len(remaining) > _ARM_MIN_PARTS:
            repeats, wholes = _arm_duplicates(remaining, series=series, labels=labels)
            skip.update(repeats)
        skip.update(_arm_short(titles, tracks, skip, labels))
        skip, orders = _arm_settle(skip, orders)
    except Exception as error:  # noqa: BLE001
        # Skipping is an economy. Whatever it trips on costs encoding time,
        # never the job.
        logging.warning(
            "Transcoding every title, as the disc's structure cannot be read: %r",
            error,
        )
        _arm_move_main_feature(job, tracks, {})
        return {}

    for number, reason in sorted(skip.items()):
        logging.info("Title %s is not transcoded: it %s", number, reason)
    _arm_move_main_feature(job, tracks, skip)
    _arm_record_scan(job, titles, skip, wholes, orders)
    _arm_notify(job, titles, skip, wholes, orders)
    return skip


def _arm_settle(
    skip: dict[int, str], orders: list[dict]
) -> tuple[dict[int, str], list[dict]]:
    """Point each skipped title past a title that is skipped in turn.

    A title kept among copies (`_arm_orders`) can then be skipped as another
    version of a whole's named part (`_arm_versions`). The copies it played
    for are pointed on to the part that plays it, so the record's
    `played_by` names a title transcoded, and its choice is dropped from
    `orders`, whose notification would say it is transcoded. A title skipped
    with no `played_by`, a whole played by its parts, ends the chain there,
    and its choice stands: its parts are what is transcoded of it.
    """
    settled = {}
    for number, reason in skip.items():
        played_by, seen = getattr(reason, "played_by", None), {number}
        while played_by in skip and played_by not in seen:
            seen.add(played_by)
            onward = getattr(skip[played_by], "played_by", None)
            if onward is None:
                break
            played_by = onward
        settled[number] = (
            _ArmSkip(
                str(reason),
                played_by,
                getattr(reason, "recorded", "played_by_kept_titles"),
            )
            if played_by != getattr(reason, "played_by", None)
            else reason
        )
    kept = [
        order
        for order in orders
        if getattr(settled.get(order["title"]), "played_by", None) is None
    ]
    return settled, kept


def _arm_notify(
    job: "Job",
    titles: dict[int, dict],
    skip: dict[int, str],
    wholes: list[dict],
    orders: list[dict],
) -> None:
    # What a person should check: each choice among shuffles, and on a movie
    # disc a title skipped as interleaved, which an extended cut can resemble.
    for order in orders:
        playlist = titles[order["title"]]["source"]["playlist"]
        if order["mismatch"] is None:
            choice = (
                "Their joins could not be compared, so title "
                f"{order['title']} ({playlist}) is transcoded and is likely out "
                "of order."
            )
        else:
            runner_up = order["runner_up"]
            choice = (
                f"Title {order['title']} ({playlist}) is transcoded, as its joins "
                f"match best: {order['mismatch']:.2f}, against "
                f"{runner_up['mismatch']:.2f} for title {runner_up['title']}."
            )
        utils.notify(
            job,
            utils.NOTIFY_TITLE,
            f"{job.title}: {order['titles']} titles play the same clips in different "
            f"orders. {choice} If it plays out of order, transcode another by hand "
            "from the raw copy.",
        )
    for whole in wholes:
        # A series' play-all can open on a recap its episodes share, which
        # reads as interleaved and is no film.
        if (
            whole["interleaved"]
            and whole["title"] in skip
            and job.video_type != "series"
        ):
            utils.notify(
                job,
                utils.NOTIFY_TITLE,
                f"{job.title}: title {whole['title']} is not transcoded, as it "
                f"{skip[whole['title']]}. If it is an extended cut of the film, "
                "transcode it by hand from the raw copy.",
            )


def _arm_orders(
    srcpath: str | None, titles: dict[int, dict], labels: dict | None = None
) -> tuple[dict[int, str], list[dict]]:
    """Keep one title of each group that plays the same content.

    Playlist obfuscation offers an episode or a film as hundreds of playlists
    of its clips in different orders, only one of them in order. A disc also
    offers one featurette as several playlists that differ by a few seconds,
    a title card or an end card, which read as different orders.

    The title kept is, in order of precedence:

    - the one TheDiscDB labels, where it labels exactly one of the group: the
      copy its name belongs to; of a shuffled episode, the copy a contributor
      played.
    - the first, when all play their clips in one order.
    - on a Blu-ray, the one whose joins match best (`_arm_mismatch`). A DVD's
      shuffles are left to `_arm_duplicates`, as reading its frames would mean
      reading cells out of the ISO.

    Returns the titles skipped, each with its reason, and an entry in
    `orders` for each choice made by the joins, for the record and the
    notification.
    """
    skip, orders, cache = {}, [], {}
    still = _arm_stills(srcpath, cache)
    for group in _arm_same_content(titles, still):
        order = {
            number: tuple(segment[:3] for segment in titles[number]["segments"])
            for number in group
        }
        labelled = _arm_labelled(group, titles, labels)
        if labelled is None and len(set(order.values())) > 1 and srcpath is None:
            continue
        mismatch = None
        if labelled is not None:
            kept = labelled
        elif len(set(order.values())) > 1:
            try:
                mismatch = {
                    number: _arm_mismatch(srcpath, titles[number]["segments"], cache)
                    for number in group
                }
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                logging.warning(
                    "The joins of titles %s cannot be compared: %r", group, error
                )
            ranked = (
                sorted(group, key=lambda number: (mismatch[number], number))
                if mismatch
                else group
            )
            kept = ranked[0]
            runner_up = next(
                number for number in ranked if order[number] != order[kept]
            )
            orders.append(
                {
                    "title": kept,
                    "mismatch": mismatch and mismatch[kept],
                    "titles": len(group),
                    "runner_up": mismatch
                    and {"title": runner_up, "mismatch": mismatch[runner_up]},
                }
            )
        else:
            kept = group[0]
        for number in group:
            if number == kept:
                continue
            extra = _arm_own(titles[number]["segments"], [titles[kept]["segments"]])
            if _arm_units(extra) > (1 - _ARM_COVERED) * _arm_units(
                titles[number]["segments"]
            ):
                skip[number] = _ArmSkip(
                    f"plays title {kept}'s clips and a still picture", kept
                )
            elif order[number] == order[kept]:
                skip[number] = _ArmSkip(f"is a copy of title {kept}", kept)
            else:
                skip[number] = _ArmSkip(
                    f"plays title {kept}'s clips out of order", kept
                )
    return skip, orders


def _arm_stills(
    srcpath: str | None, cache: dict | None = None
) -> _arm_abc.Callable[[tuple], bool] | None:
    """Return a test of whether a piece of a Blu-ray clip is a still picture.

    The test takes a piece as the segments hold it, (clip, start, end,
    seconds), and reads each frame once into `cache`. Returns None for a DVD
    (`srcpath` None), whose frames are inside the ISO, so nothing on a DVD is
    taken as still.
    """
    if srcpath is None:
        return None
    frames = {} if cache is None else cache
    return lambda piece: _arm_still(srcpath, piece, frames)


def _arm_labelled(
    group: list[int], titles: dict[int, dict], labels: dict | None
) -> int | None:
    """Return the one title of `group` TheDiscDB labels as worth keeping.

    A label of type `Other` (a menu, a logo) doesn't count. Returns None when
    no title, or more than one, is labelled.
    """
    found = [
        number
        for number in group
        if labels
        and (label := arm_label(labels, titles[number])) is not None
        and label[1] not in _ARM_UNWANTED
    ]
    return found[0] if len(found) == 1 else None


def _arm_same_content(
    titles: dict[int, dict], still: _arm_abc.Callable[[tuple], bool] | None = None
) -> list[list[int]]:
    # Groups of two or more titles, each playing all but 1% of each other. With
    # `still`, what one title inside another plays beyond it counts as played
    # when every piece of it is a still picture.
    units = {number: _arm_units(title["segments"]) for number, title in titles.items()}

    def plays(number: int, other: int) -> bool:
        segments = titles[number]["segments"]
        covered = _arm_covered(segments, [titles[other]["segments"]])
        if covered >= _ARM_COVERED * units[number]:
            return True
        if still is None or covered < _ARM_PART_INSIDE * units[number]:
            return False
        return all(
            still(piece) for piece in _arm_own(segments, [titles[other]["segments"]])
        )

    groups = []
    for number in sorted(number for number in titles if units[number]):
        for group in groups:
            if plays(group[0], number) and plays(number, group[0]):
                group.append(number)
                break
        else:
            groups.append([number])
    return [group for group in groups if len(group) > 1]


def _arm_mismatch(srcpath: str, segments: list[tuple], cache: dict) -> float:
    # 1 - SSIM between the last frame before each join and the first after it,
    # summed. In order, a join cuts within a shot and scores near 0; out of
    # order nearly every join is a jump. A join on a cut between shots is a
    # jump either way, which is why the sum decides and no one join does.
    total = 0.0
    for (clip, _, end, _), (following, start, _, _) in _arm_itertools.pairwise(
        segments
    ):
        pair = ("join", clip, end, following, start)
        if pair not in cache:
            before = _arm_frame(srcpath, clip, end, cache, last=True)
            after = _arm_frame(srcpath, following, start, cache, last=False)
            cache[pair] = 1 - _arm_ssim(before, after)
        total += cache[pair]
    return total


def _arm_frame(srcpath: str, clip: str, time: int, cache: dict, *, last: bool) -> bytes:
    # A clip's frame at `time`, in the ticks its play items count: the last
    # before it, or the first from it. ffmpeg is named, not taken from
    # FFMPEG_LOCAL, whose default "FFMPEG" is no binary.
    key = (clip, time, last)
    if key not in cache:
        stream = os.path.join(srcpath, "BDMV", "STREAM", f"{clip}.m2ts")
        at = (time - _arm_clip_start(srcpath, clip, cache)) / _ARM_BD_TICK
        window = (
            ["-ss", f"{max(at - 1, 0):.3f}", "-t", f"{min(at, 1):.3f}"]
            if last
            else ["-ss", f"{at:.3f}"]
        )
        width, height = _ARM_FRAME
        picture = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                *window,
                "-i",
                stream,
                "-map",
                "0:v:0",
                *([] if last else ["-frames:v", "1"]),
                "-vf",
                f"scale={width}:{height},format=gray",
                "-f",
                "rawvideo",
                "-",
            ],
            capture_output=True,
            check=True,
        ).stdout
        if len(picture) < width * height:
            message = f"{stream} has no frame at {at:.3f}s"
            raise ValueError(message)
        cache[key] = picture[-width * height :] if last else picture[: width * height]
    return cache[key]


def _arm_still(srcpath: str, piece: tuple, cache: dict) -> bool:
    # Whether a piece of a clip shows one picture throughout: its frames at its
    # quarters and its end all match its first. One that can't be read is not,
    # so the title holding it is kept.
    clip, start, end, _ = piece
    key = ("still", clip, start, end)
    if key not in cache:
        try:
            first = _arm_frame(srcpath, clip, start, cache, last=False)
            samples = [
                _arm_frame(
                    srcpath, clip, start + (end - start) * k // 4, cache, last=False
                )
                for k in (1, 2, 3)
            ]
            samples.append(_arm_frame(srcpath, clip, end, cache, last=True))
            cache[key] = all(
                1 - _arm_ssim(first, sample) < _ARM_STILL for sample in samples
            )
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            logging.warning(
                "Taking clip %s for moving pictures, as its frames cannot be read: %r",
                clip,
                error,
            )
            cache[key] = False
    return cache[key]


def _arm_clip_start(srcpath: str, clip: str, cache: dict) -> int:
    # When a clip's first frame is presented, which its play items' times count
    # from.
    return _arm_clip_span(srcpath, clip, cache)[0]


def _arm_clip_span(srcpath: str, clip: str, cache: dict) -> tuple[int, int]:
    """Return when a clip's first frame is presented and its last ends.

    In the 45 kHz ticks its play items' IN and OUT times count: the
    presentation start and end of its CLIPINF's only STC sequence. A clip of
    more than one time base is refused, as no one pair of times spans it.
    """
    key = ("span", clip)
    if key not in cache:
        path = os.path.join(srcpath, "BDMV", "CLIPINF", f"{clip}.clpi")
        data = _arm_pathlib.Path(path).read_bytes()
        if data[:4] != b"HDMV":
            message = f"{path} is not clip information"
            raise ValueError(message)
        sequences = _arm_struct.unpack_from(">I", data, 8)[0]
        if data[sequences + 5] != 1 or data[sequences + 10] != 1:
            message = f"{path} has more than one time base"
            raise ValueError(message)
        cache[key] = _arm_struct.unpack_from(">II", data, sequences + 18)
    return cache[key]


def _arm_ssim(first: bytes, second: bytes) -> float:
    # Structural similarity of two frames: the mean over 8x8 windows half a
    # window apart, with SSIM's constants for 8-bit samples.
    width, height = _ARM_FRAME
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    scores = []
    for top in range(0, height - 7, 4):
        for left in range(0, width - 7, 4):
            cells = [
                row * width + column
                for row in range(top, top + 8)
                for column in range(left, left + 8)
            ]
            xs, ys = [first[cell] for cell in cells], [second[cell] for cell in cells]
            mx, my = sum(xs) / 64, sum(ys) / 64
            vx = sum((x - mx) ** 2 for x in xs) / 63
            vy = sum((y - my) ** 2 for y in ys) / 63
            cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / 63
            scores.append(
                ((2 * mx * my + c1) * (2 * cov + c2))
                / ((mx * mx + my * my + c1) * (vx + vy + c2))
            )
    return sum(scores) / len(scores)


def _arm_short(
    titles: dict[int, dict],
    tracks: dict[int, "Track"],
    skip: dict[int, str],
    labels: dict | None,
) -> dict[int, str]:
    """Skip the titles too short to transcode by TheDiscDB's labels.

    On a disc TheDiscDB knows, a title under seven minutes that it leaves
    unlabelled or labels `Other` is a menu, a logo or a stinger
    (`arm_too_short`). Titles already in `skip` keep their own reason.
    """
    return {
        number: _ArmSkip(
            "is short, and TheDiscDB labels it as nothing to keep",
            recorded="short_and_unlabelled",
        )
        for number, title in titles.items()
        if number not in skip
        and arm_too_short(labels, title, int(tracks[number].length))
    }


def _arm_duplicates(
    titles: dict[int, dict],
    *,
    series: bool,
    labels: dict | None = None,
) -> tuple[dict[int, str], list[dict]]:
    """Find wholes and their parts, and skip one side of each.

    A whole is a title that two or more others, its parts, play between
    them, each part inside it and none overlapping another, together at
    least 99% of it. Where TheDiscDB labels the disc, its labels say which
    side to keep (`arm_keep_parts`). Otherwise a series keeps the parts,
    since each episode is an item of its own in the library, and a movie disc
    keeps the whole when its parts follow one another with a chapter at each
    join: the encode has a keyframe at every chapter, so the parts can be cut
    from it without re-encoding. Parts that interleave, as with featurettes
    cut into a film, are kept apart.

    The parts are looked for among the titles TheDiscDB labels first
    (`_arm_named_parts`), then among all of them (`_arm_parts`). A disc can
    offer each featurette of a play-all in several versions, one with its
    title card, one with an end card; the longest are often the ones not
    labelled, and taken as the parts they would leave the labels nothing to
    say.

    Returns the titles skipped, each with its reason, and each whole found,
    with its parts and which side was kept.
    """
    units = {number: _arm_units(title["segments"]) for number, title in titles.items()}
    titles = {number: title for number, title in titles.items() if units[number]}

    wholes = []
    for whole in sorted(titles, key=lambda number: (-units[number], number)):
        named = _arm_named_parts(titles, units, whole, labels)
        parts = named or _arm_parts(titles, units, whole)
        if len(parts) < _ARM_MIN_PARTS:
            continue
        played = _arm_covered(
            titles[whole]["segments"], [titles[part]["segments"] for part in parts]
        )
        if played >= _ARM_COVERED * units[whole]:
            found = _arm_whole(titles, whole, parts, series=series, labels=labels)
            wholes.append(found | {"named": bool(named)})

    skip = _arm_whole_skips(titles, units, wholes)
    for whole in wholes:
        if whole["named"] and whole["title"] in skip:
            skip.update(_arm_versions(titles, units, whole, skip))
    _arm_unskip(titles, units, skip)
    for whole in wholes:
        del whole["keep_whole"], whole["named"]
        if whole["title"] in skip:
            whole["kept"] = "parts"
        elif all(part["title"] in skip for part in whole["parts"]):
            whole["kept"] = "whole"
        else:
            whole["kept"] = "both"
    return skip, wholes


def _arm_inside(
    titles: dict[int, dict], units: dict[int, float], part: int, whole: int
) -> float:
    # How much of `part` the title `whole` plays.
    covered = _arm_covered(titles[part]["segments"], [titles[whole]["segments"]])
    return covered / units[part]


def _arm_named_parts(
    titles: dict[int, dict],
    units: dict[int, float],
    whole: int,
    labels: dict | None,
) -> list[int]:
    """Return the parts TheDiscDB names of a whole it leaves to them.

    Where the whole is unlabelled or only "Play All" (`arm_names_parts`),
    these are the titles inside it that TheDiscDB labels as worth keeping,
    chosen as `_arm_parts` chooses, when together they play at least 99% of
    it. Returns an empty list otherwise, for the parts to be found by
    structure.
    """
    if not arm_names_parts(labels, titles[whole]):
        return []
    labelled = [
        number
        for number, title in titles.items()
        if (label := arm_label(labels, title)) is not None
        and label[1] not in _ARM_UNWANTED
    ]
    parts = _arm_parts(titles, units, whole, labelled)
    played = _arm_covered(
        titles[whole]["segments"], [titles[part]["segments"] for part in parts]
    )
    if len(parts) < _ARM_MIN_PARTS or played < _ARM_COVERED * units[whole]:
        return []
    return parts


def _arm_parts(
    titles: dict[int, dict],
    units: dict[int, float],
    whole: int,
    among: list[int] | None = None,
) -> list[int]:
    """Return the titles inside `whole`, longest first, none overlapping.

    A title is inside when the whole plays at least 95% of it, and is taken
    unless it overlaps a longer one already taken by 5% or more. With
    `among`, only those titles are considered.
    """
    parts = []
    candidates = titles if among is None else among
    for part in sorted(candidates, key=lambda number: (-units[number], number)):
        # A part playing the whole is the whole again: taken as a part, it
        # would overlap every real one and leave the whole with none.
        if (
            part == whole
            or _arm_inside(titles, units, part, whole) < _ARM_PART_INSIDE
            or _arm_inside(titles, units, whole, part) >= _ARM_COVERED
        ):
            continue
        if all(
            _arm_covered(titles[part]["segments"], [titles[other]["segments"]])
            < _ARM_PARTS_OVERLAP * units[part]
            for other in parts
        ):
            parts.append(part)
    return parts


def _arm_whole(
    titles: dict[int, dict],
    whole: int,
    parts: list[int],
    *,
    series: bool,
    labels: dict | None = None,
) -> dict:
    """Describe a whole: where each part starts, and which side to keep.

    Returns the whole's number, its parts each with the second of the whole
    it starts at, whether the parts interleave, and `keep_whole`, decided by
    TheDiscDB's labels where they say and otherwise by `_arm_keep_whole`.
    """

    def place(part: int) -> tuple:
        # By what only this part plays: featurettes sharing an intro, or
        # episodes a recap, would otherwise all start where it does and
        # read as interleaved.
        others = [titles[other]["segments"] for other in parts if other != part]
        own = _arm_own(titles[part]["segments"], others) or titles[part]["segments"]
        return _arm_span(own, titles[whole]["segments"])

    spans = sorted((place(part), part) for part in parts)
    interleaved = any(
        later[0][0] < earlier[0][1] - _ARM_JOIN
        for earlier, later in _arm_itertools.pairwise(spans)
    )
    joined = all(
        any(abs(chapter - start) <= _ARM_JOIN for chapter in titles[whole]["chapters"])
        for (start, _), _ in spans[1:]
    )
    return {
        "title": whole,
        "parts": [
            {"title": part, "start": round(start, 3)} for (start, _), part in spans
        ],
        "interleaved": interleaved,
        "keep_whole": _arm_keep_whole(
            arm_keep_parts(
                labels,
                titles[whole],
                [titles[part] for part in parts],
            ),
            series=series,
            interleaved=interleaved,
            joined=joined,
        ),
    }


def _arm_keep_whole(
    labelled: bool | None,  # noqa: FBT001 - arm_keep_parts' three answers
    *,
    series: bool,
    interleaved: bool,
    joined: bool,
) -> bool:
    """Return whether to keep a whole rather than its parts.

    `labelled` is `arm_keep_parts`' answer: True to keep the parts, False the
    whole, None where the labels don't say. Parts that interleave are always
    kept, whatever is labelled, as a whole of them can't be cut back into
    them. Otherwise the labels decide where they say, and failing them a
    series keeps its parts and a movie disc the whole when its parts are
    `joined` at chapters.
    """
    if interleaved:
        return False
    if labelled is not None:
        return not labelled
    return not (series or not joined)


def _arm_whole_skips(
    titles: dict[int, dict], units: dict[int, float], wholes: list[dict]
) -> dict[int, str]:
    """Skip one side of each whole.

    A whole kept skips the titles it plays; otherwise the whole is skipped.
    """
    skip = {}
    for whole in wholes:
        number = whole["title"]
        if number in skip:
            continue
        if whole["keep_whole"]:
            for other in titles:
                if (
                    other != number
                    and other not in skip
                    and _arm_inside(titles, units, other, number) >= _ARM_COVERED
                ):
                    skip[other] = _ArmSkip(f"is played whole by title {number}", number)
        elif whole["interleaved"]:
            parts = " and ".join(str(part["title"]) for part in whole["parts"])
            skip[number] = f"interleaves titles {parts}"
        else:
            parts = ", ".join(str(part["title"]) for part in whole["parts"])
            skip[number] = f"plays titles {parts} in turn"
    return skip


def _arm_versions(
    titles: dict[int, dict],
    units: dict[int, float],
    whole: dict,
    skip: dict[int, str],
) -> dict[int, str]:
    """Return the titles that one of a whole's parts plays, to skip.

    A disc can offer each featurette of a play-all in more than one version:
    alone, after its title card, before an end card. Where the parts are
    kept, a version none of them is would be transcoded too, the featurette
    twice. Skipped is a title, not yet skipped and not a part, that a part
    plays at least 99% of, the share any skip leaves; `_arm_unskip` then
    holds it to that as it holds every other.
    """
    parts = [part["title"] for part in whole["parts"]]
    versions = {}
    for other in titles:
        if other in skip or other in parts:
            continue
        for part in parts:
            if _arm_inside(titles, units, other, part) >= _ARM_COVERED:
                versions[other] = _ArmSkip(f"is played by title {part}", part)
                break
    return versions


def _arm_unskip(
    titles: dict[int, dict], units: dict[int, float], skip: dict[int, str]
) -> None:
    # Unskip until every skipped title is played by those kept.
    while True:
        kept = [
            title["segments"] for number, title in titles.items() if number not in skip
        ]
        short = [
            number
            for number in sorted(skip)
            if _arm_covered(titles[number]["segments"], kept)
            < _ARM_COVERED * units[number]
        ]
        if not short:
            return
        del skip[short[0]]


def _arm_units(segments: list[tuple]) -> float:
    return sum(end - start for _, start, end, _ in segments)


def _arm_covered(segments: list[tuple], others: list[list[tuple]]) -> float:
    # How much of `segments` at least one of `others` also plays, in the
    # segments' own units: ticks of a clip, or sectors of a title set.
    total = 0
    for source, start, end, _ in segments:
        spans = sorted(
            (max(start, other_start), min(end, other_end))
            for other in others
            for other_source, other_start, other_end, _ in other
            if other_source == source and min(end, other_end) > max(start, other_start)
        )
        reached = start
        for span_start, span_end in spans:
            begins = max(span_start, reached)
            if span_end > begins:
                total += span_end - begins
                reached = span_end
    return total


def _arm_own(segments: list[tuple], others: list[list[tuple]]) -> list[tuple]:
    # `segments` less whatever any of `others` also plays.
    own = []
    for source, start, end, seconds in segments:
        rate = seconds / (end - start) if end > start else 0.0
        spans = sorted(
            (other_start, other_end)
            for other in others
            for other_source, other_start, other_end, _ in other
            if other_source == source
        )
        reached = start
        for span_start, span_end in [*spans, (end, end)]:
            if min(span_start, end) > reached:
                own.append(
                    (
                        source,
                        reached,
                        min(span_start, end),
                        (min(span_start, end) - reached) * rate,
                    )
                )
            reached = max(reached, span_end)
    return own


def _arm_span(part: list[tuple], whole: list[tuple]) -> tuple:
    # The first and last second of `whole` that plays any of `part`.
    first = last = None
    elapsed = 0.0
    for source, start, end, seconds in whole:
        rate = seconds / (end - start) if end > start else 0.0
        for part_source, part_start, part_end, _ in part:
            low, high = max(start, part_start), min(end, part_end)
            if part_source == source and high > low:
                begins = elapsed + (low - start) * rate
                ends = elapsed + (high - start) * rate
                first = begins if first is None else min(first, begins)
                last = ends if last is None else max(last, ends)
        elapsed += seconds
    return first, last


def _arm_bluray_titles(srcpath: str, tracks: dict[int, "Track"]) -> dict[int, dict]:
    # HandBrake numbers only the playlists libbluray keeps, and its JSON scan
    # names each one's playlist. --min-duration leaves the numbering as ARM's
    # own scan has it and skips decoding previews of every short playlist,
    # which on a disc of 180 took five minutes.
    scan = subprocess.run(
        [
            cfg.arm_config["HANDBRAKE_LOCAL"],
            "--json",
            "-i",
            srcpath,
            "-t",
            "0",
            "--scan",
            "--min-duration",
            str(cfg.arm_config["MINLENGTH"]),
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    marker = "JSON Title Set:"
    title_set, _ = _arm_json.JSONDecoder().raw_decode(
        scan[scan.index(marker) + len(marker) :].lstrip()
    )
    folder = os.path.join(srcpath, "BDMV", "PLAYLIST")
    playlists = {name.lower(): name for name in os.listdir(folder)}
    titles, spans = {}, {}
    for title in title_set["TitleList"]:
        if title["Index"] not in tracks:
            continue
        name = playlists[f"{title['Playlist']:05d}.mpls"]
        segments, chapters = _arm_mpls(os.path.join(folder, name))
        titles[title["Index"]] = {
            "segments": segments,
            "chapters": chapters,
            "source": {"playlist": name},
        }
        clip = _arm_whole_clip(srcpath, segments, spans)
        if clip is not None:
            titles[title["Index"]]["clip"] = clip
    return titles


def _arm_whole_clip(srcpath: str, segments: list[tuple], spans: dict) -> str | None:
    """Return the clip a playlist plays whole and alone, or None.

    It does when it is one play item whose IN and OUT times are the clip's
    presentation start and end, to the tick: on our discs every play item
    playing a whole clip does, and one a frame short is a menu's. A clip
    whose information can't be read gives None, so the title takes no clip
    label, and nothing else is lost.
    """
    if len(segments) != 1:
        return None
    clip, start, end, _ = segments[0]
    try:
        span = _arm_clip_span(srcpath, clip, spans)
    except (OSError, ValueError) as error:
        logging.warning("Clip %s's span can't be read: %r", clip, error)
        return None
    return clip if (start, end) == span else None


def _arm_mpls(path: str) -> tuple[list[tuple], list[float]]:
    # A playlist's play items, each a clip between two times, and its chapter
    # marks in seconds from the playlist's start.
    data = _arm_pathlib.Path(path).read_bytes()
    if data[:4] != b"MPLS":
        message = f"{path} is not a playlist"
        raise ValueError(message)
    items_at, marks_at = _arm_struct.unpack_from(">II", data, 8)
    offset = items_at + 10
    segments, starts, elapsed = [], [], 0.0
    for _ in range(_arm_struct.unpack_from(">H", data, items_at + 6)[0]):
        length = _arm_struct.unpack_from(">H", data, offset)[0]
        clip = data[offset + 2 : offset + 7].decode("ascii")
        start, end = _arm_struct.unpack_from(">II", data, offset + 14)
        segments.append((clip, start, end, (end - start) / _ARM_BD_TICK))
        starts.append(elapsed)
        elapsed += (end - start) / _ARM_BD_TICK
        offset += 2 + length
    chapters = []
    for mark in range(_arm_struct.unpack_from(">H", data, marks_at + 4)[0]):
        kind, item, stamp = _arm_struct.unpack_from(
            ">xBHI", data, marks_at + 6 + 14 * mark
        )
        # Kind 1 is an entry mark, a chapter; kind 2 is a link point.
        if kind == 1 and item < len(segments):
            chapters.append(starts[item] + (stamp - segments[item][1]) / _ARM_BD_TICK)
    return segments, chapters


def _arm_dvd_titles(record: dict | None, tracks: dict[int, "Track"]) -> dict[int, dict]:
    # The raw copy's titles pair HandBrake's numbers with the DVD's own, and
    # lsdvd reads each of those titles' cells and chapters from the image. A
    # cell's sectors count within its title set, whose number, like the frame
    # rate, only -v prints.
    mapped = [
        entry
        for entry in (record or {}).get("titles") or []
        if entry.get("handbrake_title") is not None
    ]
    image = (record or {}).get("image")
    if not mapped or not image:
        message = "the raw copy has no titles, or no image"
        raise ValueError(message)
    # Decoded leniently: the label is the disc's own bytes, and none of the
    # free text is read.
    listing = subprocess.run(
        ["lsdvd", "-c", "-d", "-v", "-Oy", image],
        capture_output=True,
        check=True,
    ).stdout.decode(errors="replace")
    # libdvdread prints its warnings to the same stdout, ahead of the literal,
    # and they hold `==`.
    _, start, literal = _ARM_LSDVD_FREE_TEXT.sub(r"\1'\2' : None\4", listing).partition(
        "lsdvd = {"
    )
    if not start:
        message = f"lsdvd printed no listing: {listing[:200]!r}"
        raise ValueError(message)
    disc = {
        title["ix"]: title for title in _arm_ast.literal_eval("{" + literal)["track"]
    }
    titles = {}
    for entry in mapped:
        number, disc_title = entry["handbrake_title"], entry["disc_title"]
        if number not in tracks or disc_title not in disc:
            continue
        title = disc[disc_title]
        second = _ARM_DVD_SECOND[title["fps"]]
        lengths = [chapter["length"] * second for chapter in title["chapter"]]
        titles[number] = {
            "segments": [
                (
                    title["vts"],
                    cell["first_sector"],
                    cell["last_sector"] + 1,
                    cell["length"] * second,
                )
                for cell in title["cell"]
            ],
            "chapters": [sum(lengths[:index]) for index in range(len(lengths))],
            "source": {"disc_title": disc_title},
        }
    return titles


def _arm_move_main_feature(
    job: "Job", tracks: dict[int, "Track"], skip: dict[int, str]
) -> None:
    # Gives the main-feature mark to the longest title that will be transcoded,
    # unless one of them already holds it.
    kept = [track for number, track in tracks.items() if number not in skip]
    if not kept or any(track.main_feature for track in kept):
        return
    for track in job.tracks.filter_by(source="HandBrake"):
        track.main_feature = False
    max(kept, key=lambda track: track.length).main_feature = True
    db.session.commit()


def _arm_record_scan(
    job: "Job",
    titles: dict[int, dict],
    skip: dict[int, str],
    wholes: list[dict],
    orders: list[dict],
) -> None:
    # Each title not transcoded, with what plays it said once: by a whole's own
    # parts, by the whole it is a part of, or by `played_by`. A whole's parts,
    # with where each starts, are what cut it into its parts later.
    record = utils._arm_raw_copy(job)  # noqa: SLF001
    if record is None:
        logging.warning("Not recording the skipped titles: no raw copy is recorded")
        return

    def key(number: int) -> dict:
        return dict(titles[number]["source"])

    if any("playlist" in title["source"] for title in titles.values()):
        # A Blu-ray's titles, each playlist against its title_N, as a DVD's
        # come from its extraction. Length can't stand in for the pairing:
        # featurette variants a second apart share all but a clip.
        entries = [{"handbrake_title": n, **key(n)} for n in sorted(titles)]
    else:
        entries = record.get("titles") or []
    by_number = {e["handbrake_title"]: e for e in entries if e.get("handbrake_title")}
    part_of = {
        part["title"]: whole["title"] for whole in wholes for part in whole["parts"]
    }
    for number, reason in skip.items():
        entry = by_number[number]
        recorded = getattr(reason, "recorded", "played_by_kept_titles")
        entry |= {"transcode": None, "reason": recorded}
        played_by = getattr(reason, "played_by", None)
        if played_by is not None and part_of.get(number) != played_by:
            entry["played_by"] = key(played_by)
    for whole in wholes:
        by_number[whole["title"]] |= {
            "interleaved": whole["interleaved"],
            "parts": [
                {**key(part["title"]), "start": part["start"]}
                for part in whole["parts"]
            ],
        }
    # How each choice among shuffles was made, for a person reading the record;
    # nothing downstream reads it.
    orders = [
        {
            **key(order["title"]),
            "mismatch": order["mismatch"] and round(order["mismatch"], 3),
            "titles": order["titles"],
            "runner_up": order["runner_up"]
            and {
                **key(order["runner_up"]["title"]),
                "mismatch": round(order["runner_up"]["mismatch"], 3),
            },
        }
        for order in orders
    ]
    utils._arm_save_raw_copy(  # noqa: SLF001
        job, titles=entries, titles_compared=True, orders=orders
    )
