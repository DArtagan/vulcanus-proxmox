"""Edits to ARM's source, applied at container start.

Each edit replaces text that must occur exactly once. ARM auto-updates, so
an edit whose text has moved is skipped and logged rather than guessed at;
the symptom would otherwise be the old behaviour returning with nothing
pointing back here. Edits carry a marker, so a container restart, which keeps
the already-patched files, re-applies nothing.
"""

import datetime
import sys
from pathlib import Path

RIPPER = "/opt/arm/arm/ripper"
ARMLOG = "/home/arm/logs/arm.log"

# Whole functions, appended so that they resolve the module's own globals as
# ARM's code does. Applied before EDITS, which call them. The last field is text
# the module must hold for the code to load at all, or None: the title-charset
# wrapper binds fix_job_title as it is appended, so appended to a utils.py
# without it, it would stop the module importing and every job with it.
APPENDS = [
    (
        # First, as the others call it. It wraps move_files only if utils.py
        # has one, so it needs nothing to load.
        "raw-copy-code",
        f"{RIPPER}/utils.py",
        "/usr/local/bin/arm-raw-copy.py",
        None,
    ),
    (
        "whole-disc-code",
        f"{RIPPER}/makemkv.py",
        "/usr/local/bin/arm-whole-disc.py",
        None,
    ),
    (
        # Before the duplicate-titles code, which calls it.
        "title-labels-code",
        f"{RIPPER}/handbrake.py",
        "/usr/local/bin/arm-title-labels.py",
        None,
    ),
    (
        "duplicate-titles-code",
        f"{RIPPER}/handbrake.py",
        "/usr/local/bin/arm-duplicate-titles.py",
        None,
    ),
    (
        "title-charset-code",
        f"{RIPPER}/utils.py",
        "/usr/local/bin/arm-title-charset.py",
        "\ndef fix_job_title(",
    ),
    (
        "audio-tracks-code",
        f"{RIPPER}/handbrake.py",
        "/usr/local/bin/arm-audio-tracks.py",
        None,
    ),
    (
        "identify-code",
        f"{RIPPER}/identify.py",
        "/usr/local/bin/arm-identify.py",
        None,
    ),
]

EDITS = [
    (
        # The disc's identity is read while identify() has it mounted, the
        # one point every rip method passes with the disc's files readable;
        # the backup that follows reads the drive raw. In identify.py, which
        # imports utils.
        "content-hash-identify",
        f"{RIPPER}/identify.py",
        (
            "    if mounted:\n"
            "        # Check with the job class to get the correct disc type\n"
            '        job.get_disc_type(utils.find_file("HVDVD_TS", '
            "job.mountpoint))\n"
        ),
        (
            "    if mounted:\n"
            "        # _arm_source_patch content-hash-identify\n"
            "        # Check with the job class to get the correct disc type\n"
            '        job.get_disc_type(utils.find_file("HVDVD_TS", '
            "job.mountpoint))\n"
            '        if job.disctype in ("dvd", "bluray"):\n'
            "            utils.arm_identify_content_hash(job)\n"
        ),
    ),
    (
        # A Blu-ray with neither bdmt_eng.xml nor a label is never searched, and
        # is asked of TheDiscDB here instead.
        "identify-unsearched",
        f"{RIPPER}/identify.py",
        (
            "            if res:\n"
            "                get_video_details(job)\n"
            "            else:\n"
        ),
        (
            "            if res:\n"
            "                get_video_details(job)\n"
            "            # _arm_source_patch identify-unsearched\n"
            "            elif not arm_identified_before_search(job):\n"
        ),
    ),
    (
        # A DVD's title lengths are read before its search, which an episodic
        # disc's needs, and the search is the module's. lsdvd's output is
        # still what the track-99 check reads.
        "identify-dvd",
        f"{RIPPER}/identify.py",
        (
            "    # Do we really need metaselector if we have got from ARM online db?\n"
            "    try:\n"
            "        dvd_info_xml = metadata_selector(job, dvd_title, year)\n"
            '        logging.debug(f"DVD_INFO_XML: {dvd_info_xml}")\n'
            "        identify_loop(job, dvd_info_xml, dvd_title, year)\n"
            "    except Exception:\n"
            "        dvd_info_xml = None\n"
            '        logging.debug("Cant connect to online service!")\n'
            "    # Failsafe so that we always have a title.\n"
            '    if job.title is None or job.title == "None":\n'
            "        job.title = str(job.label)\n"
            "        job.year = None\n"
            "\n"
            "    # Track 99 detection\n"
            "    # -Oy means output a python dict\n"
            '    output = arm_subprocess(["lsdvd", "-Oy", job.devpath])\n'
        ),
        (
            "    # _arm_source_patch identify-dvd\n"
            '    output = arm_subprocess(["lsdvd", "-Oy", job.devpath])\n'
            "    arm_identify_dvd_title(job, dvd_title, year, output)\n"
            "    # Failsafe so that we always have a title.\n"
            '    if job.title is None or job.title == "None":\n'
            "        job.title = str(job.label)\n"
            "        job.year = None\n"
            "\n"
            "    # Track 99 detection\n"
        ),
    ),
    (
        # A disc settled before the search, by TheDiscDB, the CRC64 database
        # or the series search, is not searched again; a DVD label's year is
        # the search's.
        "identify-details",
        f"{RIPPER}/identify.py",
        (
            '    logging.debug(f"Title: {title} | Year: {year}")\n'
            '    logging.debug(f"Calling webservice with title: {title} '
            'and year: {year}")\n'
        ),
        (
            "    # _arm_source_patch identify-details\n"
            "    if arm_identified_before_search(job):\n"
            "        return\n"
            "    title, year = arm_label_year(job, title, year)\n"
            '    logging.debug(f"Searching OMDb for {title}, year {year}")\n'
        ),
    ),
    (
        # Each function returns at once, leaving the rest of its body
        # unreached, so the edit matches only its first lines.
        "identify-choose",
        f"{RIPPER}/identify.py",
        (
            '    # logging.debug(f"s =======  {search_results}")\n'
            "    if 'Search' not in search_results:\n"
        ),
        (
            "    # _arm_source_patch identify-choose\n"
            "    return arm_update_job(job, search_results)\n"
            "    if 'Search' not in search_results:\n"
        ),
    ),
    (
        "identify-loop",
        f"{RIPPER}/identify.py",
        (
            "    # handle failures\n"
            "    # this is a little kludgy, but it kind of works...\n"
        ),
        (
            "    # _arm_source_patch identify-loop\n"
            "    return arm_identify_loop(job, response, title, year)\n"
        ),
    ),
    (
        # The disc stays in the drive until the job is complete, transcode
        # included; main.py's finally: block ejects it. Without this edit the
        # tray opens as soon as the rip ends, which reads as "done" while the
        # transcode still holds the drive. See todos/disc-ripping.md, D8.
        "eject-after-processing",
        f"{RIPPER}/makemkv.py",
        (
            "    job.eject()\n"
            '    logging.info(f"Exiting MakeMKV processing with return value '
            'of: {rawpath}")\n'
        ),
        (
            "    # _arm_source_patch eject-after-processing: main.py ejects when "
            "the job ends\n"
            '    logging.info(f"Exiting MakeMKV processing with return value '
            'of: {rawpath}")\n'
        ),
    ),
    (
        # On the DVD path every title is registered twice: by MakeMKV numbered
        # from 0, and by HandBrake's scan numbered from 1. Only HandBrake's
        # numbers mean anything to `-t`. Encoding both sets runs `-t 0` (scan
        # all, writes nothing) and then encodes every title twice into the same
        # files. See todos/disc-ripping.md, D14.
        "d14-encode",
        f"{RIPPER}/handbrake.py",
        (
            "    for track in job.tracks:\n"
            "        # Don't raise error if we past max titles"
        ),
        (
            '    for track in job.tracks.filter_by(source="HandBrake"):  '
            "# _arm_source_patch d14-encode\n"
            "        # Don't raise error if we past max titles"
        ),
    ),
    (
        # The series branch moves each track by its filename. With d14-encode in
        # place MakeMKV's tracks keep their raw names, which find_matching_file
        # fuzzy-matches onto the transcodes (`C3_t01` scores as `title_1`) and
        # moves under the wrong name. Movies are left alone: their first
        # MakeMKV track routes them to skip_transcode_movie, which picks the
        # main feature by file size from the directory listing.
        "d14-move-series",
        f"{RIPPER}/arm_ripper.py",
        '    if job.video_type == "series":\n        for track in tracks:\n',
        (
            '    if job.video_type == "series":\n'
            "        # _arm_source_patch d14-move-series: only HandBrake's tracks "
            "name files it wrote\n"
            '        if tracks.filter_by(source="HandBrake").count():\n'
            '            tracks = tracks.filter_by(source="HandBrake")\n'
            "        for track in tracks:\n"
        ),
    ),
    (
        # ARM backs up the whole disc only for a Blu-ray, and a DVD's raw copy
        # is otherwise its long titles alone. This records the raw folder
        # against its job, backs a DVD up whole, and fails the job on a backup
        # that is short. See todos/disc-ripping.md, phase 2c, D16 and D17.
        "whole-disc-route",
        f"{RIPPER}/makemkv.py",
        (
            '    logging.info(f"Processing files to: {rawpath}")\n'
            "    # Rip BluRay\n"
            '    if (job.config.RIPMETHOD in ("backup", "backup_dvd")) and '
            'job.disctype == "bluray":\n'
            "        makemkv_backup(job, rawpath)\n"
            "    # Rip BluRay or DVD\n"
        ),
        (
            '    logging.info(f"Processing files to: {rawpath}")\n'
            "    # _arm_source_patch whole-disc-route: record the folder, back up a "
            "DVD whole, check the backup\n"
            "    _arm_record_raw_copy(job, rawpath)\n"
            "    # Rip BluRay\n"
            '    if (job.config.RIPMETHOD in ("backup", "backup_dvd")) and '
            'job.disctype == "bluray":\n'
            "        _arm_record_check(job, rawpath, _arm_backup(job, rawpath), "
            "_arm_bluray_problems(rawpath))\n"
            '    elif job.config.RIPMETHOD == "backup_dvd" and job.disctype == "dvd":\n'
            "        rawpath = _arm_backup_dvd(job, rawpath)\n"
            "    # Rip BluRay or DVD\n"
        ),
    ),
    (
        # HandBrake otherwise encodes every title over MINLENGTH, a disc's
        # play-all included, repeating hours of encoding that the other titles
        # already hold. In handbrake_all, the only caller followed by this
        # debug line. Neither this edit nor the next spans d14-encode's line,
        # whose marker would read as applied wherever the text appeared.
        "duplicate-titles-scan",
        f"{RIPPER}/handbrake.py",
        (
            "    get_track_info(srcpath, job)\n"
            "\n"
            '    logging.debug(f"Total number of tracks is {job.no_of_titles}")\n'
        ),
        (
            "    get_track_info(srcpath, job)\n"
            "    # _arm_source_patch duplicate-titles-scan: titles the kept ones "
            "already play\n"
            "    duplicates = _arm_duplicate_titles(srcpath, job)\n"
            "\n"
            '    logging.debug(f"Total number of tracks is {job.no_of_titles}")\n'
        ),
    ),
    (
        # A movie's main feature keeps its title_N name instead of taking the
        # film's. The rename erased the one title number that ties the film's
        # transcode to the disc, and it named whatever ARM guessed: a bonus
        # disc's longest featurette, a film's in-film extras mode. Where it
        # lands, above extras/, still records the guess. Both routes that
        # pick a main feature, HandBrake's flag and skip_transcode_movie's
        # largest file, come through here.
        "keep-main-feature-name",
        f"{RIPPER}/utils.py",
        (
            "    if is_main_feature:\n"
            "        movie_file = os.path.join(movie_path, video_title + "
            '"." + job.config.DEST_EXT)\n'
        ),
        (
            "    if is_main_feature:\n"
            "        # _arm_source_patch keep-main-feature-name: the film is "
            "identified downstream\n"
            "        movie_file = os.path.join(movie_path, filename)\n"
        ),
    ),
    (
        # Each title's audio tracks are named to HandBrake, a Blu-ray's lossless
        # cores left out and each track given its bitrate. Every transcode here
        # names its title (handbrake_all), which is where this applies.
        "audio-tracks-args",
        f"{RIPPER}/handbrake.py",
        ('    if track_number is not None:\n        cmd += f"-t {track_number} "\n'),
        (
            "    if track_number is not None:\n"
            "        # _arm_source_patch audio-tracks-args\n"
            '        cmd += f"-t {track_number} "\n'
            "        cmd += audio_track_arguments(srcpath, track_number)\n"
        ),
    ),
    (
        # The type, so a series filed otherwise shows before its transcode.
        "identify-notify",
        f"{RIPPER}/utils.py",
        '               f"Found disc: {job.title}. Disc type is {job.disctype}. ',
        (
            "               # _arm_source_patch identify-notify\n"
            '               f"Found disc: {job.title}, '
            "{job.video_type if job.video_type in ('movie', 'series') "
            "else 'unidentified'}. Disc type is {job.disctype}. "
        ),
    ),
    (
        # Every disc is identified afresh. ARM copies the identity of the one
        # earlier job with the same label, which different discs share,
        # whether that identity was right or not. have_dupes is still returned.
        "identify-afresh",
        f"{RIPPER}/utils.py",
        "            database_updater(active_rip, job)\n            return True\n",
        (
            "            # _arm_source_patch identify-afresh: not copying active_rip\n"
            "            return True\n"
        ),
    ),
    (
        "duplicate-titles-skip",
        f"{RIPPER}/handbrake.py",
        (
            "            continue\n"
            '        if track.length < int(cfg.arm_config["MINLENGTH"]):\n'
            "            # too short\n"
        ),
        (
            "            continue\n"
            "        # _arm_source_patch duplicate-titles-skip\n"
            "        if int(track.track_number) in duplicates:\n"
            '            logging.info(f"Track #{track.track_number} of '
            '{job.no_of_titles}. "\n'
            '                         f"It {duplicates[int(track.track_number)]}. '
            'Skipping...")\n'
            '        elif track.length < int(cfg.arm_config["MINLENGTH"]):\n'
            "            # too short\n"
        ),
    ),
    (
        # A title corrected by hand is filed under its new name, and ARM
        # builds that folder without the check that gave the first its
        # `_<stage>` suffix, so two jobs corrected to one name shared a folder
        # and the second's moves were all refused (jobs 109 and 110). In
        # arm_ripper.py's rip_visual_media.
        "completed-folder-unique",
        f"{RIPPER}/arm_ripper.py",
        (
            "        job_title = utils.fix_job_title(job)\n"
            "        final_directory = os.path.join(job.config.COMPLETED_PATH, "
            "type_sub_folder, job_title)\n"
            "        # Update the job.path with the final directory\n"
        ),
        (
            "        job_title = utils.fix_job_title(job)\n"
            "        # _arm_source_patch completed-folder-unique\n"
            "        final_directory = utils.check_for_dupe_folder(\n"
            "            have_dupes,\n"
            "            os.path.join(job.config.COMPLETED_PATH, type_sub_folder, "
            "job_title),\n"
            "            job,\n"
            "        )\n"
            "        # Update the job.path with the final directory\n"
        ),
    ),
    (
        # A move onto a file already there is logged and passed over, and the
        # job succeeds with its transcode left behind in transcode/. Failing
        # it is what a data-integrity rule asks: loud, not silent.
        "move-refused-fails",
        f"{RIPPER}/utils.py",
        '        logging.info(f"File: {new_file} already exists.  Not moving.")\n',
        (
            "        # _arm_source_patch move-refused-fails\n"
            "        raise RipperException(\n"
            '            f"{new_file} already exists, so {old_file} is not moved"\n'
            "        )\n"
        ),
    ),
]


def log(message: str) -> None:
    """Append a line to arm.log, stamped as ARM stamps its own."""
    now = datetime.datetime.now(datetime.timezone.utc)
    with Path(ARMLOG).open("a") as f:
        f.write(f"{now:%a %b %d %H:%M:%S UTC %Y} [ARM] source-patches: {message}\n")


failed = False
for name, path, code, requires in APPENDS:
    source = Path(path).read_text()
    if f"_arm_source_patch {name}" in source:
        continue
    if requires is not None and requires not in source:
        log(f"cannot apply {name}: {requires.strip()!r} not found in {path}; skipped")
        failed = True
        continue
    with Path(path).open("a") as f:
        f.write(f"\n\n{Path(code).read_text()}")
    log(f"applied {name} to {path}")

for name, path, old, new in EDITS:
    source = Path(path).read_text()
    if f"_arm_source_patch {name}" in source:
        continue
    count = source.count(old)
    if count != 1:
        log(
            f"cannot apply {name}: expected text found {count} times in {path}; skipped"
        )
        failed = True
        continue
    Path(path).write_text(source.replace(old, new))
    log(f"applied {name} to {path}")

sys.exit(1 if failed else 0)
