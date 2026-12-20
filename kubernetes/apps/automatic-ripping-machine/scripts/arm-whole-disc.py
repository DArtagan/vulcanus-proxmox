# --- _arm_source_patch whole-disc-code, appended by arm-source-patches.py -----
"""A disc's raw copy: the whole disc, decrypted, recorded and checked.

The raw copy of a disc is the whole disc, decrypted, in a folder recorded
against the job that made it, and a backup that is short fails its job rather
than passing for complete. Appended to makemkv.py, whose run(), progress_log(),
OutputType, TInfo, TrackID, TrackInfoProcessor and utils it uses as module
globals; the record is utils.py's, from raw-copy-code.
"""

import json as _arm_json
import pathlib as _arm_pathlib
import struct as _arm_struct

# MakeMKV's TINFO attribute for the disc's own title number, ap_iaOriginalTitleId.
_ARM_DISC_TITLE = 24
# MakeMKV's TINFO attribute for the number of cells a title keeps.
_ARM_CELLS = 25
# A title of still pictures (a gallery, a text card) holds each for as long as
# the disc says, and its MKV holds a frame for each of its cells: 0.03 s for
# one title's 84 cells, where a title of video runs for its cells' seconds.
# A frame is a 25th of a second at the longest, PAL's. reelbarrow tells a
# title of stills by the same measure, and the record's reason is its.
_ARM_STILL_FRAME = 1 / 25
# A clip's .clpi holds its source-packet count, a big-endian uint32, at byte 56.
_ARM_CLPI_HEADER = 60
_ARM_SECTOR = 2048


def _arm_record_raw_copy(job: "Job", rawpath: str) -> None:
    # Before anything is copied. Neither check has run until the backup has,
    # so a folder whose job died mid-backup never claims to be whole.
    if job.disctype == "bluray" and job.config.RIPMETHOD in ("backup", "backup_dvd"):
        form = "bluray-backup"
    elif job.disctype == "dvd" and job.config.RIPMETHOD == "backup_dvd":
        form = "dvd-image"
    else:
        form = "mkv-titles"
    utils._arm_save_raw_copy(  # noqa: SLF001
        job,
        folder=rawpath,
        form=form,
        check={"sizes": "not_run", "hashes": "not_run"},
        problems=[],
        **utils.arm_disc_identity(job),
    )


def _arm_record_check(
    job: "Job", rawpath: str, hashes: list[str], sizes: list[str]
) -> None:
    # Each check by its own result: MakeMKV's hashes as it copied, then every
    # size against the disc's own record of it.
    problems = hashes + sizes
    utils._arm_save_raw_copy(  # noqa: SLF001
        job,
        check={
            "sizes": "failed" if sizes else "passed",
            "hashes": "failed" if hashes else "passed",
        },
        problems=problems,
    )
    if problems:
        for problem in problems:
            logging.critical("Backup incomplete: %s", problem)
        message = f"The backup in {rawpath} is incomplete: {'; '.join(problems)}"
        raise utils.RipperException(message)
    logging.info("Backup in %s checked complete", rawpath)


def _arm_backup(job: "Job", dest: str) -> list[str]:
    # makemkv_backup's command, run here because makemkv_backup discards every
    # message, and with them MakeMKV's report of clips whose data failed the
    # disc's own hashes. The files are kept at full size, so no size check
    # sees them.
    cmd = ["backup", "--decrypt"]
    cmd += shlex.split(job.config.MKV_ARGS)
    cmd += [
        f"--minlength={job.config.MINLENGTH}",
        f"--progress={progress_log(job)}",
        f"disc:{job.drive.mdisc:d}",
        dest,
    ]
    logging.info("Backing up disc to %s", dest)
    return [
        message.message
        for message in run(cmd, OutputType.MSG)
        if message is not None and "failed hash check" in message.message
    ]


def _arm_bluray_problems(rawpath: str) -> list[str]:
    # Every clip's .m2ts is 192 bytes a packet.
    clipinf = os.path.join(rawpath, "BDMV", "CLIPINF")
    stream = os.path.join(rawpath, "BDMV", "STREAM")
    if not os.path.isdir(clipinf):
        return ["BDMV/CLIPINF is missing"]
    clips = sorted(name for name in os.listdir(clipinf) if name.endswith(".clpi"))
    if not clips:
        return ["BDMV/CLIPINF holds no clips"]
    problems = []
    for clip in clips:
        with _arm_pathlib.Path(clipinf, clip).open("rb") as f:
            header = f.read(_ARM_CLPI_HEADER)
        m2ts = f"{clip[: -len('.clpi')]}.m2ts"
        if len(header) < _ARM_CLPI_HEADER:
            problems.append(f"CLIPINF/{clip} is too short to read")
            continue
        expected = 192 * _arm_struct.unpack_from(">I", header, 56)[0]
        try:
            size = os.path.getsize(os.path.join(stream, m2ts))
        except FileNotFoundError:
            problems.append(f"STREAM/{m2ts} is missing")
            continue
        if size < expected:
            problems.append(f"STREAM/{m2ts} is {size} bytes of {expected}")
    return problems


def _arm_iso_problems(iso: str) -> list[str]:
    # The image's own ISO 9660 volume descriptor, in sector 16, gives the
    # volume's size. MakeMKV writes it first, so a partial image still declares
    # the whole disc.
    name = os.path.basename(iso)
    if not os.path.isfile(iso):
        return [f"{name} is missing"]
    with _arm_pathlib.Path(iso).open("rb") as f:
        f.seek(16 * _ARM_SECTOR)
        descriptor = f.read(_ARM_SECTOR)
    if len(descriptor) < _ARM_SECTOR or descriptor[:6] != b"\x01CD001":
        return [f"{name} has no ISO 9660 volume descriptor"]
    blocks = _arm_struct.unpack_from("<I", descriptor, 80)[0]
    block_size = _arm_struct.unpack_from("<H", descriptor, 128)[0]
    size = os.path.getsize(iso)
    if size < blocks * block_size:
        return [f"{name} is {size} bytes of {blocks * block_size}"]
    return []


def _arm_backup_dvd(job: "Job", rawpath: str) -> str:
    # The ISO is the drive's only read. Titles are extracted from it by MakeMKV
    # rather than HandBrake, which would meet a structure-protected disc's
    # decoy titles unguarded, and into titles/ because HandBrake's folder scan
    # counts every file beside them as a title. --noscan keeps those two runs
    # off the drive. For a DVD the destination is the image's file name: given
    # a folder, MakeMKV refuses it as already holding a backup.
    iso = os.path.join(rawpath, f"{os.path.basename(rawpath)}.iso")
    utils._arm_save_raw_copy(job, image=iso)  # noqa: SLF001
    _arm_record_check(job, rawpath, _arm_backup(job, iso), _arm_iso_problems(iso))

    titles = os.path.join(rawpath, "titles")
    os.makedirs(titles)
    info = _arm_dvd_info(job, iso)
    # D14's patches match on MakeMKV's track rows, which ARM otherwise reads
    # from the drive.
    tracks = TrackInfoProcessor(job, None)
    for message in info:
        # ARM offers no public way to feed it messages read elsewhere.
        tracks._process_message(message)  # noqa: SLF001
    tracks._add_track()  # noqa: SLF001
    return _arm_extract_dvd(job, iso, titles, info)


def _arm_dvd_info(job: "Job", iso: str) -> list:
    # MakeMKV's listing of the image's titles of MINLENGTH or more.
    info = [
        "info",
        "--cache=1",
        "--noscan",
        f"iso:{iso}",
        f"--minlength={job.config.MINLENGTH}",
    ]
    return list(
        run(
            info,
            OutputType.CINFO | OutputType.SINFO | OutputType.TCOUNT | OutputType.TINFO,
        )
    )


def _arm_extract_dvd(job: "Job", iso: str, titles: str, info: list) -> str:
    # Each title `info` lists, extracted from the image into `titles`, an empty
    # folder, and recorded as the raw copy's titles. A re-encode extracts again
    # from the image into a folder of its own, at the MINLENGTH of its day.
    found = {}
    for message in info:
        if isinstance(message, TInfo):
            found.setdefault(message.tid, {})[message.id] = message.value
    cmd = ["mkv"]
    cmd += shlex.split(job.config.MKV_ARGS)
    cmd += [
        "--noscan",
        f"--progress={progress_log(job)}",
        f"iso:{iso}",
        "all",
        titles,
        f"--minlength={job.config.MINLENGTH}",
    ]
    logging.info("Extracting titles from %s", iso)
    collections.deque(run(cmd, OutputType.MSG), maxlen=0)
    # ARM looks for no titles saved only in MSG 5004, which MakeMKV sends when a
    # title failed. A run with no failures reports 5005.
    if not any(name.endswith(".mkv") for name in os.listdir(titles)):
        message = f"MakeMKV extracted no titles from {iso}"
        raise utils.RipperException(message)
    utils._arm_save_raw_copy(job, titles=_arm_titles(found, titles))  # noqa: SLF001
    return titles


def _arm_titles(found: dict[int, dict[int, str]], titles: str) -> list[dict]:
    # Each title by the disc's own number for it, which is what finds it again
    # in the ISO once titles/ is gone: MakeMKV's _tNN counts only the titles it
    # kept. HandBrake numbers a folder's files from 1 in byte order of their
    # names (qsort in libhb/batch.c), and that number is ARM's title_N, kept as
    # `handbrake_title` for the record's own use. A title MakeMKV listed but
    # did not save has neither, and never a transcode.
    saved = sorted(
        name
        for name in os.listdir(titles)
        if os.path.isfile(os.path.join(titles, name))
    )
    entries = []
    for _, attributes in sorted(found.items()):
        mkv = attributes.get(TrackID.FILENAME)
        disc_title = attributes.get(_ARM_DISC_TITLE)
        entry = {"disc_title": int(disc_title) if disc_title else None}
        if mkv in saved:
            entry["handbrake_title"] = saved.index(mkv) + 1
            entry["extracted"] = os.path.join(titles, mkv)
            if _arm_stills(entry["extracted"], attributes.get(_ARM_CELLS)):
                # Nothing to transcode: HandBrake skips it as too short.
                entry |= {"transcode": None, "reason": "stills"}
        else:
            entry["handbrake_title"] = None
            entry |= {"transcode": None, "reason": "not_extracted"}
        entries.append(entry)
    return entries


def _arm_stills(mkv: str, cells: str | None) -> bool:
    # Whether an MKV holds no more than a frame for each of its title's cells.
    # Not knowing, the title is taken as video and left to HandBrake.
    if not cells or not cells.isdigit():
        return False
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                mkv,
            ],
            capture_output=True,
            check=True,
            text=True,
        )
        duration = float(_arm_json.loads(probe.stdout)["format"]["duration"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        logging.warning("Not checking %s for stills: %r", mkv, error)
        return False
    return duration <= int(cells) * _ARM_STILL_FRAME
