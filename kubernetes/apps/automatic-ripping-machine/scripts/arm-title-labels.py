# --- _arm_source_patch title-labels-code, appended by arm-source-patches.py ---
"""Which titles to transcode, by TheDiscDB's labels for the disc.

TheDiscDB (https://thediscdb.com) lists a disc, by its content hash, title by
title, each a community's label for it: a name and a type. Where it knows
the disc, those labels decide two things structure alone can't:

- **A whole or its parts.** A play-all of featurettes and a documentary in
  parts look the same, N titles back to back with a chapter at each join.
  TheDiscDB names the parts of the one and the whole of the other. So the
  parts are kept when each is labelled and the whole is unlabelled or labelled
  only "Play All"; the whole when it is labelled by another name, or as the
  film. Of TheDiscDB's 7,070 discs (its data at 9586ddb), 473 wholes have
  every part labelled and the whole not, 69 "Play All" with every part
  labelled, and 211 the whole labelled by name and the parts not.
- **A short title worth transcoding.** 58% of TheDiscDB's labelled extras are
  under seven minutes; MINLENGTH keeps titles down to a minute, and where the
  disc is known, one under seven minutes is transcoded only if it is labelled.
  Unlabelled short titles on a known disc are menus, logos and stingers.

A disc TheDiscDB doesn't know, or one it can't be asked about, keeps ARM's
structural rule and MINLENGTH alone. It is asked by the content hash the raw
copy's record holds, as reelbarrow asks it.

Appended to handbrake.py, before the duplicate-titles code, which calls
`arm_title_labels`; it uses that module's logging and utils.
"""

import http.client as _arm_labels_http
import json as _arm_labels_json
import urllib.request as _arm_labels_request

_ARM_LABELS_API = "https://thediscdb.com/graphql"
_ARM_LABELS_TIMEOUT = 20
# Every release record holding the hash, and of each, its titles' sources and
# labels. reelbarrow's query, trimmed to what this reads.
_ARM_LABELS_QUERY = """
query ByHash($hash: String!) {
  mediaItems(
    where: { releases: { some: { discs: { some: { contentHash: { eq: $hash } } } } } }
  ) {
    nodes {
      releases {
        discs { contentHash titles { sourceFile duration item { title type } } }
      }
    }
  }
}
"""
# A label that says only "these, in turn".
_ARM_PLAY_ALL = "play all"
# The film, which is kept however its titles are arranged.
_ARM_FEATURE = "MainMovie"
# Labelled, but not worth a title of its own: menus, logos, region notices.
_ARM_UNWANTED = frozenset({"Other"})
# Below this, a title on a disc TheDiscDB knows is transcoded only if labelled.
_ARM_UNLABELLED_MINIMUM = 420
# Seconds a playlist may differ from the clip label it takes, TheDiscDB's
# lengths being whole seconds. reelbarrow's tolerance for the same match.
_ARM_CLIP_LENGTH_TOLERANCE = 1

# A label: its name, its type, and TheDiscDB's length in whole seconds.
Label = tuple[str, str, int | None]


def arm_title_labels(job: "Job") -> dict[str, Label] | None:
    """Ask TheDiscDB for the labels of the job's disc.

    Returns a dict from each source, in lower case, to its label: a source is
    a playlist (`00800.mpls`), a clip (`00352.m2ts`) or a DVD title (`01`),
    and a label the (name, type, seconds) that every release record labelling
    it agrees on.
    Returns None when the disc has no content hash, TheDiscDB doesn't know
    it, or TheDiscDB can't be asked; the caller then decides without labels,
    so none of these fails the job.
    """
    record = utils._arm_raw_copy(job) or {}  # noqa: SLF001
    content_hash = record.get("thediscdb_content_hash")
    if not content_hash:
        return None
    request = _arm_labels_request.Request(
        _ARM_LABELS_API,
        data=_arm_labels_json.dumps(
            {"query": _ARM_LABELS_QUERY, "variables": {"hash": content_hash}}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with _arm_labels_request.urlopen(  # noqa: S310
            request, timeout=_ARM_LABELS_TIMEOUT
        ) as response:
            reply = _arm_labels_json.load(response)
    except (OSError, _arm_labels_http.HTTPException, ValueError) as error:
        # Unreachable, timed out, an HTTP error status (URLError and
        # HTTPError are OSErrors), a connection cut mid-reply, or a body that
        # isn't JSON.
        logging.warning("TheDiscDB could not be asked: %r", error)
        return None
    labels = _arm_agreed(reply, content_hash)
    if labels is None:
        logging.info("TheDiscDB doesn't know %s", content_hash)
    else:
        logging.info("TheDiscDB labels %s titles of %s", len(labels), content_hash)
    return labels


def _arm_agreed(reply: object, content_hash: str) -> dict[str, Label] | None:
    """Read the labels for one disc out of TheDiscDB's reply.

    A source keeps its label only where every release record that labels it
    gives the same one. Returns None when no release record holds a disc
    with `content_hash`, and also when the reply carries GraphQL errors or
    isn't shaped as the query asks, which are logged.
    """
    if (
        not isinstance(reply, dict)
        or reply.get("errors")
        or not isinstance(reply.get("data"), dict)
    ):
        logging.warning("TheDiscDB's reply holds no labels: %.500r", reply)
        return None
    try:
        return _arm_agreed_labels(reply["data"], content_hash)
    except (KeyError, TypeError, AttributeError) as error:
        logging.warning("TheDiscDB's reply isn't shaped as asked: %r", error)
        return None


def _arm_agreed_labels(data: dict, content_hash: str) -> dict[str, Label] | None:
    """Collect each source's label where its release records agree.

    Returns None when no release record holds the disc. Raises KeyError,
    TypeError or AttributeError where `data` isn't shaped as the query asks.
    """
    found: dict[str, set[Label]] = {}
    known = False
    for node in data["mediaItems"]["nodes"]:
        for release in node.get("releases") or []:
            for disc in release.get("discs") or []:
                if (disc.get("contentHash") or "").upper() != content_hash.upper():
                    continue
                known = True
                for title in disc.get("titles") or []:
                    item = title.get("item") or {}
                    source = (title.get("sourceFile") or "").lower()
                    if source and item.get("title") and item.get("type"):
                        found.setdefault(source, set()).add(
                            (
                                item["title"],
                                item["type"],
                                _arm_seconds(title.get("duration")),
                            )
                        )
    if not known:
        return None
    return {source: next(iter(v)) for source, v in found.items() if len(v) == 1}


def _arm_seconds(duration: object) -> int | None:
    """Return TheDiscDB's `H:MM:SS` in seconds, or None if it isn't one."""
    try:
        hours, minutes, seconds = (int(part) for part in str(duration).split(":"))
    except ValueError:
        return None
    return hours * 3600 + minutes * 60 + seconds


def arm_label(labels: dict[str, Label], title: dict) -> Label | None:
    """Return a title's label, by its playlist, the clip it plays, or its number.

    A playlist's own label first. TheDiscDB lists many short extras by clip
    instead (`00352.m2ts`), each played alone by a playlist of its own, so a
    playlist playing one clip, as long as TheDiscDB's label for the clip
    within a second, takes that clip's label; one playing part of a clip
    doesn't. A DVD title by its number.
    """
    source = title["source"]
    if "disc_title" in source:
        return labels.get(f"{source['disc_title']:02d}")
    if "playlist" not in source:
        return None
    own = labels.get(source["playlist"].lower())
    if own is not None:
        return own
    clips = {segment[0] for segment in title["segments"]}
    if len(clips) != 1:
        return None
    label = labels.get(f"{clips.pop()}.m2ts".lower())
    seconds = sum(segment[3] for segment in title["segments"])
    if (
        label is None
        or label[2] is None
        or abs(label[2] - int(seconds)) > _ARM_CLIP_LENGTH_TOLERANCE
    ):
        return None
    return label


def arm_names_parts(labels: dict[str, Label] | None, whole: dict) -> bool:
    """Return whether TheDiscDB leaves a whole's naming to its parts.

    It does when it knows the disc and the whole is unlabelled or labelled
    only "Play All": the shape of a featurette play-all, whose parts are
    then looked for among the titles it labels. A whole it names, or labels
    as the film, is not.
    """
    if labels is None:
        return False
    own = arm_label(labels, whole)
    return own is None or (own[1] != _ARM_FEATURE and _ARM_PLAY_ALL in own[0].lower())


def arm_keep_parts(
    labels: dict[str, Label] | None,
    whole: dict,
    parts: list[dict],
) -> bool | None:
    """Return whether TheDiscDB's labels keep a whole's parts.

    True for the parts, False for the whole; None where they don't say, and
    ARM's own rule decides.
    """
    if labels is None:
        return None
    own = arm_label(labels, whole)
    theirs = [arm_label(labels, part) for part in parts]
    if (own and own[1] == _ARM_FEATURE) or any(
        label and label[1] == _ARM_FEATURE for label in theirs
    ):
        # The film whole: a film and its credits as two titles is no choice.
        return False
    named = own is not None and _ARM_PLAY_ALL not in own[0].lower()
    if all(theirs) and not named:
        return True
    if named and not any(theirs):
        return False
    return None


def arm_too_short(labels: dict[str, Label] | None, title: dict, length: int) -> bool:
    """Return whether a title over MINLENGTH is still too short to transcode.

    It is, on a disc TheDiscDB knows, when unlabelled or labelled only as a
    menu or a logo, and under seven minutes.
    """
    if labels is None or length >= _ARM_UNLABELLED_MINIMUM:
        return False
    label = arm_label(labels, title)
    return label is None or label[1] in _ARM_UNWANTED
