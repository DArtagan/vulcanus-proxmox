# --- _arm_source_patch audio-tracks-code, appended by arm-source-patches.py ----
"""Name each title's audio tracks to HandBrake, and a 2160p title's encoder.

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

A 2160p title is encoded at a lower level of parallelism than the preset's,
read from the same per-title scan. HandBrakeCLI applies a preset before any
option on its command line, wherever the option stands, so this overrides the
preset's options though it comes before ARM's hb_args import the preset.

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
_ARM_PRESET = "/etc/arm/config/vulcanus-handbrake-preset.json"
# Above 1080 lines a title is UHD, and its encoder's memory a 2160p film's.
_ARM_HD_HEIGHT = 1080
_ARM_LP_2160P = 2


def audio_track_arguments(srcpath: str, title: int | str) -> str:
    """HandBrake's per-title options: its audio, and a 2160p title's encoder.

    "" leaves both to the preset. ARM keeps a track's number as a string.
    """
    try:
        found = _arm_scan(srcpath, int(title))
        if found is None:
            return ""
        scanned, log = found
        return _arm_encoder_options(scanned) + _arm_audio_options(scanned, log)
    except Exception:
        logging.exception("Title %s's options are left to the preset", title)
        return ""


def _arm_encoder_options(scanned: dict) -> str:
    """SVT-AV1's options for a 2160p title, or "" to leave the preset's.

    At the preset's lp=3 a 2160p film holds 18.6 GiB, over ARM's memory limit;
    at lp=2, 15.6 GiB. --encopts replaces the preset's options whole, so this is
    the preset's with lp alone changed. An --encopts in ARM's hb_args, which
    follow it, would replace this one in turn.
    """
    if scanned["Geometry"]["Height"] <= _ARM_HD_HEIGHT:
        return ""
    options = _arm_preset_video_options()
    if options is None:
        logging.warning(
            "Title %s is %sp, but the preset's encoder options can't be read; "
            "left to the preset",
            scanned["Index"],
            scanned["Geometry"]["Height"],
        )
        return ""
    parallel = _ARM_LP_2160P
    options = _arm_re.sub(r"(^|:)lp=\d+", rf"\g<1>lp={parallel}", options)
    if f"lp={parallel}" not in options.split(":"):
        options = f"lp={parallel}:{options}" if options else f"lp={parallel}"
    logging.info(
        "Title %s is %sp: encoded at SVT-AV1 lp=%s",
        scanned["Index"],
        scanned["Geometry"]["Height"],
        parallel,
    )
    return f"--encopts {shlex.quote(options)} "


def _arm_preset_video_options() -> str | None:
    """Return the preset's SVT-AV1 options, or None when they can't be read."""
    try:
        with open(_ARM_PRESET) as preset:  # noqa: PTH123 - ARM's Python 3.10
            (entry,) = _arm_json.load(preset)["PresetList"]
    except (OSError, ValueError, KeyError):
        return None
    options = entry.get("VideoOptionExtra")
    return options if isinstance(options, str) else None


def _arm_audio_options(scanned: dict, log: str) -> str:
    """HandBrake's audio options for the title, or "" to leave the preset's."""
    tracks = _arm_audio_tracks(scanned, log)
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


def _arm_scan(srcpath: str, title: int) -> tuple[dict, str] | None:
    """HandBrake's JSON scan of the title, and its log; None when unreadable."""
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
        logging.warning(
            "Title %s has no scan; its options are left to the preset", title
        )
        return None
    title_set, _ = _arm_json.JSONDecoder().raw_decode(
        scan.stdout[scan.stdout.index(marker) + len(marker) :].lstrip()
    )
    found = [t for t in title_set["TitleList"] if t["Index"] == title]
    if len(found) != 1:
        logging.warning(
            "The scan has no title %s; its options are left to the preset", title
        )
        return None
    return found[0], scan.stderr


def _arm_audio_tracks(scanned: dict, log: str) -> list[dict] | None:
    """Return the title's audio tracks, lossless tracks' cores left out.

    None when a Blu-ray's log can't pair its tracks with their ids.
    """
    title = scanned["Index"]
    tracks = scanned["AudioList"]
    if scanned["Type"] != _ARM_BD_TITLE:
        return tracks
    ids = _arm_audio_ids(log, title)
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
