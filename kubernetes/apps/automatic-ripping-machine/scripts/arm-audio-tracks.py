# --- _arm_source_patch audio-tracks-code, appended by arm-source-patches.py ----
"""Each title's audio tracks, named to HandBrake one by one.

The preset selects every audio track, and with that selection HandBrake 1.11
keeps a Blu-ray lossless track's embedded core as a track of its own, ahead of
it, so the film's first and default track is encoded from the lossy core
(HandBrake's `3215c7ee9`). This names the title's tracks to HandBrake with the
cores left out, each with a bitrate by its channels, which a preset can't give:
its automatic bitrate is 96 kb/s for stereo. Appended to handbrake.py, whose
logging, subprocess, shlex and cfg it uses as module globals.

A core and its lossless track are one stream, and HandBrake gives the core an
id whose low 16 bits are the stream's (`libhb/bd.c`). Its JSON scan leaves ids
out; its log has them, one line a track in the JSON's order, which a scan of
every raw copy here (2,146 Blu-ray titles) bore out without exception.

`audio_track_arguments` is what the edit to `build_handbrake_command` calls;
the `_arm_` functions are this module's own. ARM defines no name it shares.
"""

import json as _arm_json
import re as _arm_re

# kb/s by the channels encoded. Every stereo track gets the same: nothing on a
# disc tells a commentary from a film's original-language mix. Mono gets
# stereo's rate a channel, for the same reason.
_ARM_BITRATES = {1: 96, 2: 192, 6: 320, 8: 384}
# HandBrake's codec of a lossless track a core is split from: DTS-HD and TrueHD.
# DTS Express shares DTS-HD's, and has no core sharing its stream.
_ARM_LOSSLESS = (0x40000, 0x2000000)
_ARM_BD_TITLE = 1


def audio_track_arguments(srcpath: str, title: int | str) -> str:
    """HandBrake's audio options for one title, or "" to leave the preset's.

    ARM keeps a track's number as a string.
    """
    try:
        tracks = _arm_audio_tracks(srcpath, int(title))
    except Exception:
        logging.exception("Title %s's audio is left to the preset", title)
        return ""
    if not tracks:
        return ""
    count = len(tracks)
    return (
        f"--audio {','.join(str(t['TrackNumber']) for t in tracks)} "
        f"--aencoder {','.join(['opus'] * count)} "
        # HandBrake never upmixes, so each track keeps its own layout, a Dolby
        # Surround one its matrix, as the preset's one encoder does.
        f"--mixdown {','.join(['7point1'] * count)} "
        f"--ab {','.join(str(_arm_bitrate(t)) for t in tracks)} "
        f"--aname {shlex.quote(','.join(_arm_audio_name(t) for t in tracks))} "
    )


def _arm_audio_tracks(srcpath: str, title: int) -> list[dict] | None:
    """Read the title's tracks from its scan, leaving lossless tracks' cores out.

    None when the scan can't be read.
    """
    scan = subprocess.run(
        [
            cfg.arm_config["HANDBRAKE_LOCAL"],
            "--json",
            "-i",
            srcpath,
            "-t",
            str(title),
            "--scan",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    marker = "JSON Title Set:"
    if marker not in scan.stdout:
        logging.warning("Title %s has no scan; its audio is left to the preset", title)
        return None
    title_set, _ = _arm_json.JSONDecoder().raw_decode(
        scan.stdout[scan.stdout.index(marker) + len(marker) :].lstrip()
    )
    found = [t for t in title_set["TitleList"] if t["Index"] == title]
    if len(found) != 1:
        logging.warning(
            "The scan has no title %s; its audio is left to the preset", title
        )
        return None
    (scanned,) = found
    tracks = scanned["AudioList"]
    if scanned["Type"] != _ARM_BD_TITLE:
        return tracks
    ids = _arm_audio_ids(scan.stderr, title)
    if ids is None or len(ids) != len(tracks):
        logging.warning(
            "Title %s's scan logs %s audio ids for %s tracks; its audio is left to "
            "the preset",
            title,
            "no" if ids is None else len(ids),
            len(tracks),
        )
        return None
    cores = {
        index - 1
        for index, track in enumerate(tracks)
        if index > 0
        and track["Codec"] in _ARM_LOSSLESS
        and ids[index - 1] != ids[index]
        and ids[index - 1] & 0xFFFF == ids[index] & 0xFFFF
        and tracks[index - 1]["LanguageCode"] == track["LanguageCode"]
    }
    for index in sorted(cores):
        logging.info(
            "Title %s: audio track %s is track %s's core, and is left out",
            title,
            tracks[index]["TrackNumber"],
            tracks[index + 1]["TrackNumber"],
        )
    return [t for index, t in enumerate(tracks) if index not in cores]


def _arm_audio_ids(log: str, title: int) -> list[int] | None:
    """Read a Blu-ray title's audio ids from its scan's log.

    Less any the scan removed afterwards; None when the log doesn't scan the
    title.
    """
    ids, current = None, None
    for line in log.splitlines():
        if found := _arm_re.search(r"bd: scanning title (\d+)", line):
            current = int(found.group(1))
            if current == title:
                ids = []
        elif current == title and (
            found := _arm_re.search(r"bd: audio id=0x([0-9a-f]+),", line)
        ):
            ids.append(int(found.group(1), 16))
        elif ids is not None and (
            found := _arm_re.search(r"scan: removing audio 0x([0-9a-f]+) ", line)
        ):
            removed = int(found.group(1), 16)
            ids = [i for i in ids if i != removed]
    return ids


def _arm_channels(track: dict) -> int:
    """Count the channels encoded: the source's, up to the 7.1 asked for."""
    return min(track["ChannelCount"], 8)


def _arm_bitrate(track: dict) -> int:
    channels = _arm_channels(track)
    if channels <= 2:  # noqa: PLR2004 - mono and stereo
        return _ARM_BITRATES[channels]
    return _ARM_BITRATES[6 if channels <= 6 else 8]  # noqa: PLR2004 - 5.1's


def _arm_audio_name(track: dict) -> str:
    # The channels, as nothing says what a track holds. Never a comma, which
    # would split the option's list.
    channels = _arm_channels(track)
    if channels == 1:
        return "Mono"
    if channels == 2:  # noqa: PLR2004 - stereo
        return "Stereo"
    return "Surround 5.1" if channels <= 6 else "Surround 7.1"  # noqa: PLR2004
