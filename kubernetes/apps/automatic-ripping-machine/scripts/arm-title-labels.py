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
structural rule and MINLENGTH alone. Asked once a job, by the content hash
the raw copy's record holds, as reelbarrow asks it.

Appended to handbrake.py, before the duplicate-titles code, which calls
`arm_title_labels`; it uses that module's os, logging and utils.
"""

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
        discs { contentHash titles { sourceFile item { title type } } }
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

_arm_labels: dict[int, dict[str, tuple[str, str]] | None] = {}


def arm_title_labels(job: "Job") -> dict[str, tuple[str, str]] | None:
    """Return the disc's labels, by source in lower case.

    A source is a playlist (`00800.mpls`) or a DVD title (`01`), its label a
    (name, type) its release records agree on. None: TheDiscDB doesn't know
    the disc, or couldn't be asked.
    """
    if job.job_id not in _arm_labels:
        _arm_labels[job.job_id] = _arm_ask(job)
    return _arm_labels[job.job_id]


def _arm_ask(job: "Job") -> dict[str, tuple[str, str]] | None:
    record = utils._arm_raw_copy(job) or {}  # noqa: SLF001
    content_hash = record.get("thediscdb_content_hash")
    if not content_hash:
        return None
    try:
        request = _arm_labels_request.Request(
            _ARM_LABELS_API,
            data=_arm_labels_json.dumps(
                {"query": _ARM_LABELS_QUERY, "variables": {"hash": content_hash}}
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with _arm_labels_request.urlopen(  # noqa: S310
            request, timeout=_ARM_LABELS_TIMEOUT
        ) as response:
            reply = _arm_labels_json.load(response)
        labels = _arm_agreed(reply, content_hash)
    except Exception:
        # The labels sharpen a choice ARM can make without them.
        logging.warning("TheDiscDB's labels could not be read", exc_info=True)
        return None
    if labels is None:
        logging.info("TheDiscDB doesn't know %s", content_hash)
    else:
        logging.info("TheDiscDB labels %s titles of %s", len(labels), content_hash)
    return labels


def _arm_agreed(reply: dict, content_hash: str) -> dict[str, tuple[str, str]] | None:
    # Each source's label where every release record labelling it agrees;
    # None when no record holds the disc.
    found: dict[str, set[tuple[str, str]]] = {}
    known = False
    for node in reply["data"]["mediaItems"]["nodes"]:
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
                            (item["title"], item["type"])
                        )
    if not known:
        return None
    return {source: next(iter(v)) for source, v in found.items() if len(v) == 1}


def arm_label(
    labels: dict[str, tuple[str, str]], source: dict
) -> tuple[str, str] | None:
    """Return a title's label, by its playlist or its DVD title number."""
    if "playlist" in source:
        return labels.get(source["playlist"].lower())
    if "disc_title" in source:
        return labels.get(f"{source['disc_title']:02d}")
    return None


def arm_keep_parts(
    labels: dict[str, tuple[str, str]] | None,
    whole: dict,
    parts: list[dict],
) -> bool | None:
    """Return whether TheDiscDB's labels keep a whole's parts.

    True for the parts, False for the whole; None where they don't say, and
    ARM's own rule decides.
    """
    if labels is None:
        return None
    own = arm_label(labels, whole["source"])
    theirs = [arm_label(labels, part["source"]) for part in parts]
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


def arm_too_short(
    labels: dict[str, tuple[str, str]] | None, source: dict, length: int
) -> bool:
    """Return whether a title over MINLENGTH is still too short to transcode.

    It is, on a disc TheDiscDB knows, when unlabelled or labelled only as a
    menu or a logo, and under seven minutes.
    """
    if labels is None or length >= _ARM_UNLABELLED_MINIMUM:
        return False
    label = arm_label(labels, source)
    return label is None or label[1] in _ARM_UNWANTED
