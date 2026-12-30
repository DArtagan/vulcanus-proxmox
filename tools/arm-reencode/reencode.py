"""Re-encode a finished ARM job from its raw copy, as ARM would encode it today.

One job at a time, while ARM is idle, from a checkout with kubectl:

    python3 tools/arm-reencode/reencode.py <job>            # what a run would do
    python3 tools/arm-reencode/reencode.py <job> --run      # starts it, detached
    python3 tools/arm-reencode/reencode.py <job> --watch    # waits, then --status
    python3 tools/arm-reencode/reencode.py <job> --status   # where a run stands
    python3 tools/arm-reencode/reencode.py <job> --check    # its transcodes, checked
    python3 tools/arm-reencode/reencode.py <job> --finish   # deletes the old
    python3 tools/arm-reencode/reencode.py <job> --restore  # undoes a killed run

`--extras` with --run, or with no mode to see the plan, encodes only the titles
the rip's MINLENGTH passed over, of a job in EXTRAS_ONLY, beside the transcodes
it keeps: ARM's own choice of titles runs as it would, and every title the rip
considered is skipped, whatever ARM chooses for it today. `--check` then checks
the new titles and that the kept ones are still recorded, and `--finish` moves
the new ones into the job's own folder, all of them or none, deleting nothing.

`--encopts` with --run, or with no mode to see the plan, replaces the
preset's SVT-AV1 options for that run alone, given whole as the preset's
VideoOptionExtra is: HandBrake takes the last --encopts it is given, so a
part given alone drops the rest.

Outside ARM's container the script copies itself into it and runs there, so
the copy in the pod is always this one. `--watch` alone stays outside: it asks
for `--status` every few minutes until the run leaves `running`, for up to 45
minutes or the seconds given, then prints it. It waits out here, in short
looks, because one exec held open to wait 45 minutes in the pod was killed
partway with no output.

`--run` refuses, and says why, unless ARM is idle and the raw copy whole. It
then starts itself again in a session of its own, which outlives the exec it
was started from, on every CPU but the first, as ARM's disc wrapper runs a job.

The run gives the job today's configuration and, for the jobs in IDENTITY_OF,
the identity they should have had, then calls ARM's own handbrake_all and
move_files_post: the duplicate-titles skip, the audio edit and the record's
transcode paths are ARM's, not this script's. It encodes into a scratch folder
and moves into a completed folder of its own, so the old transcodes stay where
they are until `--finish`. Its log is the job's log with `_reencode` added, in
ARM's log folder.

What a run changes is saved first, in STATE on ARM's log volume, which outlives
the pod: the job's fields, the configuration it sets, the job's HandBrake
tracks and its record. A run that fails restores them, and `--restore` does the
same for one killed outright. The container's Python is 3.10, older than the
repository's target.
"""

import argparse
import contextlib
import datetime
import io
import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

STATE = Path("/root/logs/reencode")
PRESET = Path("/etc/arm/config/vulcanus-handbrake-preset.json")

NAMESPACE = CONTAINER = "automatic-ripping-machine"
# Beside the runs' state on ARM's log volume, so a run outliving a restart of
# the pod still has the file it was started from.
IN_POD = STATE / "reencode.py"
# Under the 50 minutes Will asks a run be looked at within.
WATCH_SECONDS = 45 * 60
POLL_SECONDS = 240

# The 21 discs, by the job whose raw copy is re-encoded: the copy that passed
# both checks and that the disc's last successful job used.
JOBS = frozenset(
    {78, 79, 80, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98}
    | {103, 104}
)
# Jobs whose rip is whole but whose transcode died, finished from the raw copy.
# Job 113, Into the Spider-Verse in 4K, was OOM-killed in HandBrake.
FAILED_TRANSCODE = frozenset({113})
# Jobs transcoded under the current preset at the seven-minute MINLENGTH,
# given only the titles of a minute or more they lack (`--extras`): a full
# run would encode their films and episodes again for a few short titles.
# Blu-rays only: a DVD's fresh extraction renumbers its titles, so its new
# extras would take the names of the transcodes it keeps.
EXTRAS_ONLY = frozenset({106, 107, 108, 109, 110, 111, 113})
# Jobs outside the 21 redone in full: job 105, Shrek the Third, a DVD of the
# same vintage as EXTRAS_ONLY, whose full run costs under two hours.
REDONE_IN_FULL = frozenset({105})

# Downton Abbey's series discs take the identity job 103 was given by hand,
# the most ARM's UI can set: seven ran as a movie under OMDb's
# "Downton-Abbey-Season-4-Promo", the rest under a title spelled apart from
# it. ARM has nowhere to put a season or a disc; the label carries both, and
# reelbarrow's episode matching files the episodes.
IDENTITY_OF = dict.fromkeys((80, 83, 84, 85, 86, 93, 94, 95, 96, 97), 103)
IDENTITY = ("title", "year", "video_type", "imdb_id", "poster_url")

# The job's own fields a run sets, saved to be restored.
JOB_FIELDS = (
    *IDENTITY,
    *(f"{field}_manual" for field in IDENTITY),
    "hasnicetitle",
    "path",
    "status",
    "errors",
    "no_of_titles",
    "pid",
    "pid_hash",
)

# The record's keys that come from comparing titles, cleared so the run's
# comparison is the only one recorded. A DVD's comparison updates its titles
# in place, and would otherwise leave the old one's reasons standing.
TITLE_COMPARISON = ("transcode", "reason", "played_by", "parts", "interleaved")
RECORD_COMPARISON = ("titles_compared", "orders")

# The audio edit's bitrate by a track's channels: mono, stereo, up to 5.1 and
# up to 7.1, which is the most it keeps.
BITRATES = ((1, 96), (2, 192), (6, 320), (8, 384))
MOST_CHANNELS = 8
QUALITY = {"dvd": 24.0, "bluray": 26.0}
# HandBrake names a TrueHD track "Dolby TrueHD", with "+ Dolby Atmos" when it
# carries Atmos.
LOSSLESS = re.compile(r"\((?:DTS-HD|(?:Dolby )?TrueHD)")
DURATION_TOLERANCE = 1.0

Record = dict[str, Any]


# --- the record --------------------------------------------------------------


def reset_record(record: Record) -> Record:
    """Return the record with no title transcoded and nothing compared.

    A title MakeMKV never extracted keeps its reason: no run changes it.
    """
    record = json.loads(json.dumps(record))
    for key in RECORD_COMPARISON:
        record.pop(key, None)
    for title in record.get("titles") or []:
        never_extracted = title.get("reason") == "not_extracted"
        for key in TITLE_COMPARISON:
            title.pop(key, None)
        if never_extracted:
            title |= {"transcode": None, "reason": "not_extracted"}
    return record


def fresh_record(state: dict) -> Record:
    """Return the record a run starts from: the saved one, reset.

    The disc's content hash goes in if the record lacks one, as a job ripped
    before ARM recorded it does; the labels code finds TheDiscDB's labels for
    the disc by it, and without them a run transcodes every title over
    MINLENGTH.
    """
    record = reset_record(state["saved"]["record"])
    if state.get("content_hash") and not record.get("thediscdb_content_hash"):
        record["thediscdb_content_hash"] = state["content_hash"]
    return record


def transcodes(record: Record | None) -> dict[int, str]:
    """Return each transcoded title's path, by HandBrake's number for it."""
    return {
        title["handbrake_title"]: title["transcode"]
        for title in (record or {}).get("titles") or []
        if title.get("transcode")
    }


def disc_key(title: dict) -> str:
    """Return the disc's own name for a recorded title.

    HandBrake's number for a DVD title is its place among the files extracted,
    which a fresh extraction at another MINLENGTH moves; the disc's own title
    number and a Blu-ray's playlist stay put.
    """
    if title.get("playlist"):
        return title["playlist"]
    return f"disc title {title.get('disc_title')}"


def transcodes_by_disc(record: Record | None) -> dict[str, tuple[int, str]]:
    """Return each transcode's HandBrake number and path, by the disc's key."""
    return {
        disc_key(title): (title["handbrake_title"], title["transcode"])
        for title in (record or {}).get("titles") or []
        if title.get("transcode")
    }


def source(record: Record) -> Path:
    """Return what a run encodes from: a Blu-ray's backup or a DVD's image.

    A DVD's titles are extracted afresh from its image on every run, at
    today's MINLENGTH, as the titles/ of its rip hold only what that day's
    MINLENGTH kept.
    """
    if record.get("form") == "bluray-backup":
        return Path(record["folder"])
    if record.get("form") == "dvd-image" and record.get("image"):
        return Path(record["image"])
    message = f"a {record.get('form')} raw copy is not re-encoded here"
    raise ValueError(message)


def whole(record: Record) -> list[str]:
    """Return why the record's copy can't be encoded from, if it can't."""
    checks = record.get("check") or {}
    problems = [
        f"check {name} {result}"
        for name, result in checks.items()
        if result != "passed"
    ]
    if set(checks) != {"sizes", "hashes"}:
        problems.append(f"checks {sorted(checks)}, not sizes and hashes")
    return problems


def this_run(log: str, job_id: int) -> str:
    """Return the part of a job's re-encode log its latest run wrote.

    Every run of a job appends to the same log.
    """
    marker = f"reencode.run: Re-encoding job {job_id} from"
    start = log.rfind(marker)
    return log if start == -1 else log[log.rfind("\n", 0, start) + 1 :]


# --- the log -----------------------------------------------------------------


def encodes(log: str) -> list[dict]:
    """Return each encode in a job log: its command's audio, its scan, its job.

    ARM logs each HandBrake command, and HandBrake, appending to the same
    file, follows it with its scan of the title and the job it runs, as JSON.
    """
    found = []
    commands = list(re.finditer(r"Sending command: (nice \S*HandBrakeCLI .*)", log))
    for index, match in enumerate(commands):
        end = commands[index + 1].start() if index + 1 < len(commands) else len(log)
        body = log[match.end() : end]
        output = re.search(r" -o ('[^']*'|\S+)", match.group(1))
        if output is None:
            continue
        job = None
        marker = body.find("json job:")
        if marker != -1:
            job, _ = json.JSONDecoder().raw_decode(body[body.index("{", marker) :])
        found.append(
            {
                "output": output.group(1).strip("'"),
                "audio": options(match.group(1)),
                "tracks": scanned_audio(body),
                "job": job,
            }
        )
    return found


def options(command: str) -> dict[str, list[str]]:
    """Return the audio edit's track numbers and bitrates in a command."""
    words = shlex.split(command.split(" >> ", 1)[0])
    found = {}
    for name in ("audio", "ab"):
        flag = f"--{name}"
        found[name] = words[words.index(flag) + 1].split(",") if flag in words else []
    return found


def scanned_audio(body: str) -> dict[int, str]:
    """Return the audio tracks HandBrake's scan lists, by its number.

    The list's lines are indented one level deeper than its heading; the
    subtitle list follows at the heading's own.
    """
    listing = re.search(r"\n(\s+)\+ audio tracks:\n((?:\1\s+\+ .*\n)*)", body)
    if listing is None:
        return {}
    return {
        int(line.group(1)): line.group(2)
        for line in re.finditer(r"\+ (\d+), (.*)", listing.group(2))
    }


def bitrate(channels: int) -> int | None:
    """Return the audio edit's bitrate for an output track's channels."""
    return next((rate for most, rate in BITRATES if channels <= most), None)


def language(description: str) -> str:
    """Return the language a scanned track's description opens with."""
    return description.split(" (", 1)[0]


def channels(description: str) -> int | None:
    """Return the channels a scanned track describes, as "5.1 ch" is six."""
    match = re.search(r"(\d)\.(\d) ch", description)
    if match is None:
        return None
    return int(match.group(1)) + int(match.group(2))


def video_problems(job: dict, disctype: str, video_options: str) -> list[str]:
    """Return how an encode's video departs from the preset."""
    video = job["Video"]
    problems = []
    if video.get("Quality") != QUALITY[disctype]:
        problems.append(f"quality {video.get('Quality')}, not {QUALITY[disctype]}")
    if video.get("Tune") != "psnr":
        problems.append(f"tune {video.get('Tune')}, not psnr")
    if video.get("Options") != video_options:
        problems.append(f"options {video.get('Options')!r}")
    return problems


def chosen_problems(encode: dict, chosen: list[int]) -> list[str]:
    """Return how the audio the edit chose departs from what it should be."""
    if not chosen:
        # A title with no audio, such as a disclaimer card, has none to name.
        return ["the audio was left to the preset"] if encode["tracks"] else []
    problems = []
    listed = encode["job"]["Audio"]["AudioList"]
    if [entry["Track"] + 1 for entry in listed] != chosen:
        problems.append(f"HandBrake ran audio {listed}, the edit chose {chosen}")
    if [entry["Bitrate"] for entry in listed] != [
        int(b) for b in encode["audio"]["ab"]
    ]:
        problems.append("HandBrake's bitrates are not the edit's")
    tracks = encode["tracks"]
    for number in chosen:
        current, following = tracks.get(number, ""), tracks.get(number + 1, "")
        if (
            not LOSSLESS.search(current)
            and LOSSLESS.search(following)
            and language(current) == language(following)
        ):
            problems.append(f"audio {number} is the core of {number + 1}")
    lossless = [n for n, text in sorted(tracks.items()) if LOSSLESS.search(text)]
    if lossless and chosen[0] != lossless[0]:
        problems.append(f"the first audio is {chosen[0]}, not lossless {lossless[0]}")
    return problems


def stream_problems(encode: dict, chosen: list[int], streams: list[dict]) -> list[str]:
    """Return how the transcode's audio streams depart from the edit's."""
    sound = [s for s in streams if s.get("codec_type") == "audio"]
    problems = []
    if len(sound) != len(chosen):
        problems.append(f"{len(sound)} audio streams, {len(chosen)} chosen")
    rates = encode["audio"]["ab"]
    for index, (stream, rate) in enumerate(zip(sound, rates, strict=False), 1):
        if stream.get("codec_name") != "opus":
            problems.append(f"audio stream {index} is {stream.get('codec_name')}")
        if bitrate(stream.get("channels") or 0) != int(rate):
            problems.append(
                f"audio stream {index} has {stream.get('channels')} channels"
                f" at {rate} kb/s"
            )
    if sound and chosen:
        scanned = channels(encode["tracks"].get(chosen[0], "")) or 0
        expected = min(scanned, MOST_CHANNELS)
        if sound[0].get("channels") != expected:
            problems.append(
                f"the first audio has {sound[0].get('channels')} channels,"
                f" its source {scanned}"
            )
    defaults = [s.get("disposition", {}).get("default", 0) for s in sound]
    if defaults and defaults != [1] + [0] * (len(defaults) - 1):
        problems.append(f"audio default flags {defaults}, not the first alone")
    return problems


def encode_problems(
    encode: dict, disctype: str, video_options: str, streams: list[dict]
) -> list[str]:
    """Return how one encode departs from the preset and the audio edit."""
    if encode["job"] is None:
        return ["no json job in the log"]
    chosen = [int(track) for track in encode["audio"]["audio"]]
    return [
        *video_problems(encode["job"], disctype, video_options),
        *chosen_problems(encode, chosen),
        *stream_problems(encode, chosen, streams),
    ]


def duration_problem(new: float | None, old: float | None) -> str | None:
    """Return how a new transcode's length departs from the old one's."""
    if new is None:
        return "no duration"
    if old is not None and abs(new - old) > DURATION_TOLERANCE:
        return f"{new:.1f}s, the old was {old:.1f}s"
    return None


# Lines of a job log worth a status: the titles taken and those the duplicate
# skip left out, never the dozens too short to be titles, and how a run ended.
EVENTS = re.compile(
    r"handbrake_all: (?:Processing track|Track #\d+ of \d+\. It )"
    r"|ARM: ERROR|Traceback|reencode\.run: "
)


def progress(log: str, events: int = 8) -> list[str]:
    """Return a log's last events and the encode's latest progress.

    HandBrake rewrites its progress in place with carriage returns, and its
    next log line can follow the last one with no line end between.
    """
    found = [line for line in log.splitlines() if EVENTS.search(line)][-events:]
    latest = re.findall(r"Encoding: task [^\r\n\[]*", log[-20000:])
    return [line[:200] for line in found] + [latest[-1].strip()] if latest else found


def phase_of(status: str) -> str | None:
    """Return the phase a `--status` reports, from its first line."""
    first = status.split("\n", 1)[0].split()
    return first[1] if len(first) > 1 and first[0] == "phase" else None


# --- the old transcodes ------------------------------------------------------


def to_delete(
    old: dict[int, str], keep: set[str], completed: Path
) -> tuple[list[Path], list[Path]]:
    """Return the old transcodes to delete, and those kept as another's.

    Only files under completed/ are deleted, and none that `keep` names: the
    job's new transcodes, and every other job's. Two jobs sharing a folder can
    record one file, as ARM's move leaves a file already there and the record
    takes the path regardless.
    """
    paths = sorted({Path(p) for p in old.values()} - {Path(p) for p in keep}, key=str)
    shared = sorted({Path(p) for p in old.values()} & {Path(p) for p in keep}, key=str)
    return [p for p in paths if completed in p.parents], shared


def emptied(paths: list[Path], completed: Path) -> list[Path]:
    """Return the folders deleting `paths` may empty, deepest first.

    Each file's folder and, for a movie's extras, the movie's folder; never
    completed/ or its type folders.
    """
    found = set()
    for path in paths:
        folder = path.parent
        while folder.parent != completed and completed in folder.parents:
            found.add(folder)
            folder = folder.parent
    return sorted(found, key=lambda f: (-len(f.parts), str(f)))


def moved(path: str, folder: Path, to: Path) -> str:
    """Return a path under `folder` as it is once `folder` is renamed `to`."""
    return str(to / Path(path).relative_to(folder))


# --- in ARM's container ------------------------------------------------------


def arm_modules() -> SimpleNamespace:
    """Import ARM, as its main.py does, and return what this uses of it."""
    sys.path.insert(0, "/opt/arm")
    import arm.config.config as cfg  # noqa: PLC0415
    from arm.models.job import Job  # noqa: PLC0415
    from arm.models.track import Track  # noqa: PLC0415
    from arm.ripper import (  # noqa: PLC0415
        arm_ripper,
        handbrake,
        logger,
        makemkv,
        utils,
    )
    from arm.ui import app, constants, db  # noqa: PLC0415

    return SimpleNamespace(
        config=cfg.arm_config,
        Job=Job,
        Track=Track,
        arm_ripper=arm_ripper,
        handbrake=handbrake,
        makemkv=makemkv,
        logger=logger,
        utils=utils,
        app=app,
        constants=constants,
        db=db,
    )


def state_path(job_id: int) -> Path:
    """Return where the job's run saves what it changes."""
    return STATE / f"job-{job_id}.json"


def read_state(job_id: int) -> dict | None:
    """Return the job's saved state, or None if it has none."""
    path = state_path(job_id)
    return json.loads(path.read_text()) if path.exists() else None


def write_state(job_id: int, state: dict) -> None:
    """Save the job's state, whole or not at all."""
    STATE.mkdir(parents=True, exist_ok=True)
    temporary = state_path(job_id).with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2, default=str))
    temporary.replace(state_path(job_id))


def busy() -> list[str]:
    """Return what in the container is ripping or encoding."""
    found = subprocess.run(
        ["pgrep", "-a", "HandBrakeCLI|makemkvcon"],
        capture_output=True,
        text=True,
        check=False,
    )
    return found.stdout.splitlines()


def record_of(arm: SimpleNamespace, job: object) -> Record | None:
    """Return the job's raw copy's record."""
    return arm.utils._arm_raw_copy(job)  # noqa: SLF001


def save_record(arm: SimpleNamespace, job: object, **fields: object) -> None:
    """Set fields in the job's raw copy's record."""
    arm.utils._arm_save_raw_copy(job, **fields)  # noqa: SLF001


def replace_record(arm: SimpleNamespace, job: object, record: Record) -> None:
    """Replace the job's raw copy's record whole.

    The patches' own save merges into the document, which would keep the keys
    a reset drops, and on a restore the keys the run added.
    """
    arm.db.session.execute(
        arm.db.text(
            "UPDATE reelbarrow_raw_copy SET document = :document WHERE job_id = :job_id"
        ),
        {"job_id": job.job_id, "document": json.dumps(record)},
    )
    arm.db.session.commit()
    if record_of(arm, job) != record:
        message = f"job {job.job_id}'s record was not replaced"
        raise RuntimeError(message)


def recorded_elsewhere(arm: SimpleNamespace, job: object) -> set[str]:
    """Return every transcode another successful job's record names.

    A failed job's record can name another's files: job 99 died after its
    transcodes, which job 103, the same disc, moved over its own.
    """
    rows = arm.db.session.execute(
        arm.db.text(
            "SELECT document FROM reelbarrow_raw_copy JOIN job USING (job_id)"
            " WHERE job_id != :job_id AND status = 'success'"
        ),
        {"job_id": job.job_id},
    ).scalars()
    return {path for row in rows for path in transcodes(json.loads(row)).values()}


def config_columns(job: object) -> list[str]:
    """Return the names of the job's configuration settings."""
    keys = {"CONFIG_ID", "job_id"}
    return [c.name for c in job.config.__table__.columns if c.name not in keys]


def snapshot(arm: SimpleNamespace, job: object, config: list[str]) -> dict:
    """Return what a run changes of the job, as it stands.

    Of its configuration, only the settings the run sets: the rest hold ARM's
    API keys, which have no business in a file of this script's.
    """
    tracks = [
        {c.name: getattr(t, c.name) for c in t.__table__.columns}
        for t in job.tracks.filter_by(source="HandBrake")
    ]
    return {
        "job": {field: getattr(job, field) for field in JOB_FIELDS},
        "config": {c: getattr(job.config, c) for c in config},
        "tracks": tracks,
        "record": record_of(arm, job),
    }


def put_back(arm: SimpleNamespace, job: object, saved: dict) -> None:
    """Restore the job to a snapshot."""
    for field, value in saved["job"].items():
        setattr(job, field, value)
    for column, value in saved["config"].items():
        setattr(job.config, column, value)
    job.tracks.filter_by(source="HandBrake").delete()
    for row in saved["tracks"]:
        track = arm.Track(
            row["job_id"],
            row["track_number"],
            row["length"],
            row["aspect_ratio"],
            row["fps"],
            row["main_feature"],
            row["source"],
            row["basename"],
            row["filename"],
        )
        for column, value in row.items():
            setattr(track, column, value)
        arm.db.session.add(track)
    arm.db.session.commit()
    replace_record(arm, job, saved["record"])


def blockers(
    arm: SimpleNamespace, job: object, record: Record | None, *, extras: bool = False
) -> list[str]:
    """Return what stops a run of the job now."""
    problems = []
    if extras and job.job_id not in EXTRAS_ONLY:
        problems.append(f"job {job.job_id} is not one to give its extras alone")
    elif not extras and job.job_id in EXTRAS_ONLY - FAILED_TRANSCODE:
        problems.append(f"job {job.job_id} is given its extras alone: --extras")
    elif not extras and job.job_id not in JOBS | FAILED_TRANSCODE | REDONE_IN_FULL:
        problems.append(f"job {job.job_id} is not one of the discs to re-encode")
    state = read_state(job.job_id)
    if state is not None and state.get("phase") not in ("finished", "restored"):
        problems.append(
            f"its last run is {state['phase']}; see {state_path(job.job_id)}"
        )
    finishable = job.job_id in FAILED_TRANSCODE and job.status == "fail"
    if job.status != "success" and not finishable:
        problems.append(f"the job is {job.status}")
    problems += [f"busy: {line}" for line in busy()]
    unfinished = arm.Job.query.filter(arm.Job.status.notin_(["success", "fail"]))
    problems += [f"job {other.job_id} is {other.status}" for other in unfinished]
    if record is None:
        return [*problems, "no raw copy is recorded"]
    problems += whole(record)
    try:
        srcpath = source(record)
    except ValueError as error:
        return [*problems, str(error)]
    if not srcpath.exists():
        problems.append(f"{srcpath} is not there")
    return problems


def plan(
    arm: SimpleNamespace,
    job: object,
    encopts: str | None = None,
    *,
    extras: bool = False,
) -> tuple[dict, list[str]]:
    """Return what a run of the job would do, and what stops it."""
    record = record_of(arm, job)
    problems = blockers(arm, job, record, extras=extras)
    if record is None or any("raw copy is" in p for p in problems):
        return {}, problems
    if extras:
        problems += kept_problems(transcodes(record), recorded_elsewhere(arm, job))
    identity = {}
    if job.job_id in IDENTITY_OF:
        model = arm.db.session.get(arm.Job, IDENTITY_OF[job.job_id])
        identity = {field: getattr(model, field) for field in IDENTITY}
    # The job's copy holds every setting as text.
    config = {
        column: arm.config[column]
        for column in config_columns(job)
        if column in arm.config
        and str(getattr(job.config, column)) != str(arm.config[column])
    }
    # An extras-only run encodes what the rip's MINLENGTH passed over, which
    # is nothing where it was today's; the snapshot saves the rip's because
    # this config sets it.
    if extras and "MINLENGTH" not in config:
        problems.append("it was ripped at today's MINLENGTH, so lacks no short titles")
    if encopts:
        column = "HB_ARGS_DVD" if job.disctype == "dvd" else "HB_ARGS_BD"
        base = config.get(column, getattr(job.config, column))
        config[column] = f"{base} --encopts {shlex.quote(encopts)}"
    return {
        "source": str(source(record)),
        "identity": identity,
        "config": config,
        "old": transcodes(record),
        "old_path": job.path,
        "encopts": encopts,
        "content_hash": content_hash(arm, record),
        "extras": extras,
    }, problems


def content_hash(arm: SimpleNamespace, record: Record) -> str | None:
    """Return the disc's content hash: the record's, or read from its backup.

    A Blu-ray backup keeps the disc's BDMV/STREAM, so the hash ARM takes of
    the disc at identify is taken of the backup by the same code. A DVD's is
    over the VIDEO_TS inside its image, which this doesn't open, so a DVD
    lacking one has none.
    """
    if record.get("thediscdb_content_hash"):
        return record["thediscdb_content_hash"]
    if record.get("form") != "bluray-backup":
        return None
    return arm.utils._arm_content_hash(record["folder"])  # noqa: SLF001


def start(
    arm: SimpleNamespace,
    job: object,
    encopts: str | None = None,
    *,
    extras: bool = False,
) -> int:
    """Start a run of the job, detached, if nothing stops it."""
    steps, problems = plan(arm, job, encopts, extras=extras)
    if problems:
        print("\n".join(problems))
        return 1
    command = [sys.executable, str(Path(__file__).resolve()), str(job.job_id)]
    if encopts:
        command += ["--encopts", encopts]
    if extras:
        command += ["--extras"]
    cpus = os.cpu_count() or 1
    if cpus > 1:
        command = ["taskset", "-c", f"1-{cpus - 1}", *command]
    # What the run prints before its log is open, or a crash in ARM's import,
    # would otherwise go nowhere.
    STATE.mkdir(parents=True, exist_ok=True)
    output = STATE / f"job-{job.job_id}.out"
    with Path(os.devnull).open("rb") as null, output.open("ab") as out:
        subprocess.Popen(
            [*command, "--detached"],
            stdin=null,
            stdout=out,
            stderr=out,
            start_new_session=True,
        )
    print(f"started job {job.job_id} from {steps['source']}; its output: {output}")
    print(f"its state is in {state_path(job.job_id)}")
    return 0


def log_to(arm: SimpleNamespace, job: object) -> Path:
    """Log to the job's log with `_reencode` added; return its path."""
    stem = Path(job.logfile or f"job-{job.job_id}.log").stem
    path = Path(arm.config["LOGPATH"]) / f"{stem}_reencode.log"
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.FileHandler(path)
    handler.setFormatter(arm.logger.long_formatter)
    root.addHandler(handler)
    for noisy in ("apprise", "requests", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return path


def folders(arm: SimpleNamespace, job: object, stage: str) -> tuple[Path, Path]:
    """Return the scratch folder to encode into and the new completed folder."""
    kind = arm.utils.convert_job_type(job.video_type)
    title = arm.utils.fix_job_title(job)
    scratch = Path(arm.config["TRANSCODE_PATH"], kind, f"{title}_reencode_{stage}")
    final = Path(arm.config["COMPLETED_PATH"], kind, title)
    if final.exists():
        final = final.with_name(f"{final.name}_{stage}")
    return scratch, final


def prepare_and_place(
    arm: SimpleNamespace, job: object, state: dict, stage: str
) -> tuple[Path, Path]:
    """Prepare the job, then choose its folders, and record them in `state`.

    In that order: a folder's name and type come from the job's title and
    type, which prepare() corrects. Chosen first, job 80's episodes landed in
    a folder of its old title's spelling, and a disc ARM filed as a movie
    would land in movies/.
    """
    prepare(arm, job, state)
    scratch, final = folders(arm, job, stage)
    extracted_to = extraction(state["source"], stage)
    state |= {
        "scratch": str(scratch),
        "final": str(final),
        "extracted_to": extracted_to and str(extracted_to),
    }
    return scratch, final


def extraction(source: str, stage: str) -> Path | None:
    """Return the folder a DVD's run extracts its titles into, or None.

    Beside titles/, never in it: HandBrake's scan of a folder takes every file
    in it for a title. titles/ is left as it is until --finish.
    """
    if not source.endswith(".iso"):
        return None
    return Path(source).parent / f"titles-{stage}"


def prepare(arm: SimpleNamespace, job: object, state: dict) -> None:
    """Give the job its identity, today's configuration and a clean record."""
    import psutil  # noqa: PLC0415 - ARM's, in its container only

    log = logging.getLogger(__name__)
    for field, value in state["identity"].items():
        setattr(job, field, value)
        setattr(job, f"{field}_manual", value)
    if state["identity"]:
        job.hasnicetitle = True
        log.info("Identity: %s", state["identity"])
    for column, value in state["config"].items():
        log.info("Config %s: %r", column, value)
        setattr(job.config, column, value)
    # ARM fails an unfinished job whose pid is gone, as a new disc's job does
    # on starting; this one's is this process.
    job.pid = os.getpid()
    job.pid_hash = hash(psutil.Process(job.pid))
    job.errors = None
    job.tracks.filter_by(source="HandBrake").delete()
    arm.db.session.commit()
    replace_record(arm, job, fresh_record(state))


def extract(arm: SimpleNamespace, job: object, state: dict) -> None:
    """Extract a DVD's titles from its image, by ARM's own extraction.

    MakeMKV's track rows are not fed to ARM again, as a rip's are: the job
    keeps those of its rip, and the re-encode's moves go by HandBrake's.
    """
    titles = Path(state["extracted_to"])
    titles.mkdir()
    # Busy to ARM while MakeMKV runs; a restore puts the job's status back.
    arm.utils.database_updater({"status": "ripping"}, job)
    info = arm.makemkv._arm_dvd_info(job, state["source"])  # noqa: SLF001
    arm.makemkv._arm_extract_dvd(job, state["source"], str(titles), info)  # noqa: SLF001
    # handbrake_all skips every title numbered above no_of_titles. HandBrake's
    # scan of a folder of files never sets it, so a rip's count, from MakeMKV's
    # listing at the rip's MINLENGTH, would leave the titles past it unencoded.
    count = sum(1 for path in titles.iterdir() if path.suffix == ".mkv")
    arm.utils.database_updater({"no_of_titles": count}, job)


def kept_problems(kept: dict[int, str], elsewhere: set[str]) -> list[str]:
    """Return why a job's transcodes can't be kept as its own, if they can't.

    A file another job's record also names may not be this job's at all: job
    110's nine moves were refused onto job 109's files of the same names, and
    its record names 109's. Kept, its own titles would never be encoded.
    """
    if not kept:
        return ["it records no transcodes to keep"]
    problems = [
        f"{path} is not there" for path in kept.values() if not Path(path).is_file()
    ]
    shared = sorted(set(kept.values()) & elsewhere)
    if shared:
        problems.append(
            f"{len(shared)} of its transcodes are named by another job's record too,"
            f" so may not be its own ({shared[0]}); it needs a full run"
        )
    return problems


def shorter_than(lengths: dict[int, int], minimum: int) -> set[int]:
    """Return the titles, by HandBrake's number, shorter than `minimum` seconds.

    As ARM's own test is: a rip at `minimum` passed over every title with
    `length < minimum`, and considered the rest.
    """
    return {number for number, length in lengths.items() if length < minimum}


def merge_record(saved: Record, today: Record, short: set[int]) -> Record:
    """Return the rip's record, with today's entries for the titles in `short`.

    A title the rip's MINLENGTH let it consider stays as the rip chose it, its
    transcode or its reason. Today's choice can differ: on job 113 TheDiscDB
    names the film with its credits, title 117, where the rip kept title 1.
    The shuffles' orders are the rip's, as they chose among its titles.
    """
    record = json.loads(json.dumps(today))
    titles = json.loads(json.dumps(saved.get("titles") or []))
    by_key = {disc_key(title): title for title in titles}
    for title in today.get("titles") or []:
        if title.get("handbrake_title") not in short:
            continue
        entry = by_key.get(disc_key(title))
        if entry is None:
            titles.append(json.loads(json.dumps(title)))
        else:
            entry.clear()
            entry.update(json.loads(json.dumps(title)))
    record["titles"] = titles
    record["orders"] = saved.get("orders") or []
    return record


def move_extras(arm: SimpleNamespace, job: object, scratch: Path) -> None:
    """Move an extras-only run's transcodes by ARM's own move, none as the film.

    move_files_post would take a DVD movie's largest file for the main
    feature, and an extras-only run's folder holds no film: Shrek the Third's
    largest extra would be filed above extras/.
    """
    for track in job.tracks.filter_by(source="HandBrake"):
        if track.filename and (scratch / track.filename).is_file():
            arm.utils.move_files(str(scratch), track.filename, job, False)  # noqa: FBT003 - ARM's


Choice = Callable[[str, object], dict[int, str]]


def track_lengths(job: object) -> dict[int, int]:
    """Return each HandBrake title's length in seconds, as ARM's scan read it."""
    return {
        int(track.track_number): int(track.length)
        for track in job.tracks.filter_by(source="HandBrake")
    }


def extras_only(duplicate_titles: Choice, rip_minlength: int) -> Choice:
    """Wrap ARM's choice of titles to encode only those its rip passed over.

    ARM's choice runs first, unchanged, so the short titles it keeps are those
    a full run would keep. Every title the rip's MINLENGTH let it consider is
    then skipped: the rip encoded or skipped it already.
    """

    def choose(srcpath: str, job: object) -> dict[int, str]:
        skip = duplicate_titles(srcpath, job)
        lengths = track_lengths(job)
        considered = set(lengths) - shorter_than(lengths, rip_minlength)
        reason = f"is {rip_minlength} seconds or more, so the rip chose for it"
        return {**dict.fromkeys(considered - set(skip), reason), **skip}

    return choose


def encode(arm: SimpleNamespace, job: object, state: dict) -> dict[int, str]:
    """Run ARM's transcode and move; return the transcodes recorded."""
    scratch, final = Path(state["scratch"]), Path(state["final"])
    arm.utils.database_updater({"path": str(final)}, job)
    srcpath = state.get("extracted_to") or state["source"]
    rip_minlength = int(state["saved"]["config"].get("MINLENGTH") or 0)
    if state.get("extras"):
        # handbrake_all looks the function up in its module as it runs.
        arm.handbrake._arm_duplicate_titles = extras_only(  # noqa: SLF001
            arm.handbrake._arm_duplicate_titles,  # noqa: SLF001
            rip_minlength,
        )
    arm.handbrake.handbrake_all(srcpath, str(scratch), state["log"], job)
    arm.db.session.commit()
    if state.get("extras"):
        move_extras(arm, job, scratch)
        short = shorter_than(track_lengths(job), rip_minlength)
        merged = merge_record(state["saved"]["record"], record_of(arm, job), short)
        replace_record(arm, job, merged)
    else:
        arm.arm_ripper.move_files_post(str(scratch), job)
    left = [p.name for p in scratch.iterdir()]
    if left:
        message = f"{scratch} still holds {left}"
        raise RuntimeError(message)
    scratch.rmdir()
    new = transcodes(record_of(arm, job))
    if not new:
        message = "no transcode is recorded"
        raise RuntimeError(message)
    job.status = "success"
    release_drive(job)
    arm.db.session.commit()
    return new


def release_drive(job: object) -> None:
    """Release the drive from the job, as ARM's own ending does.

    A job whose process died never released its drive, and while a drive holds
    a job ARM refuses every disc put in it (duplicate_run_check).
    """
    drive = getattr(job, "drive", None)
    if drive is not None:
        drive.release_current_job()


def undo(arm: SimpleNamespace, job: object, state: dict) -> None:
    """Restore the job and remove what its run made."""
    put_back(arm, job, state["saved"])
    for folder in (state.get("scratch"), state.get("final"), state.get("extracted_to")):
        if folder and Path(folder).is_dir():
            shutil.rmtree(folder)
            print(f"removed {folder}")


def run(
    arm: SimpleNamespace,
    job: object,
    encopts: str | None = None,
    *,
    extras: bool = False,
) -> int:
    """Re-encode the job; return the exit status."""
    steps, problems = plan(arm, job, encopts, extras=extras)
    if problems:
        print("\n".join(problems))
        return 1
    stage = str(round(datetime.datetime.now(datetime.timezone.utc).timestamp() * 100))
    state = {
        "phase": "running",
        "started": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "saved": snapshot(arm, job, list(steps["config"])),
        **steps,
    }
    log = log_to(arm, job)
    state["log"] = str(log)
    write_state(job.job_id, state)

    def stop(_signal: int, _frame: object) -> None:
        message = "Received SIGTERM"
        raise arm.utils.RipperException(message)

    signal.signal(signal.SIGTERM, stop)
    logger = logging.getLogger(__name__)
    try:
        logger.info("Re-encoding job %s from %s", job.job_id, steps["source"])
        scratch, final = prepare_and_place(arm, job, state, stage)
        write_state(job.job_id, state)
        scratch.mkdir(parents=True)
        final.mkdir(parents=True)
        if state["extracted_to"]:
            extract(arm, job, state)
        new = encode(arm, job, state)
    except BaseException as error:
        logger.exception("Re-encode of job %s failed; restoring it", job.job_id)
        arm.db.session.rollback()
        undo(arm, job, state)
        state |= {"phase": "restored", "error": repr(error)}
        write_state(job.job_id, state)
        arm.utils.notify(
            job,
            arm.constants.NOTIFY_TITLE,
            f"Re-encode of job {job.job_id} failed and was undone: {error}",
        )
        return 1
    state |= {"phase": "encoded", "new": new}
    write_state(job.job_id, state)
    logger.info("Re-encode of job %s complete: %s", job.job_id, new)
    arm.utils.notify(
        job,
        arm.constants.NOTIFY_TITLE,
        f"Re-encode of job {job.job_id} complete: {len(new)} transcodes,"
        f" {len(steps['old'])} before. Check it before the next.",
    )
    return 0


def probe(path: Path) -> dict:
    """Return ffprobe's account of a file's streams and length."""
    found = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            (
                "format=duration"
                ":stream=codec_type,codec_name,channels:stream_disposition=default"
            ),
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(found.stdout)


def length(path: Path) -> float | None:
    """Return a file's length in seconds, or None if it can't be read."""
    with contextlib.suppress(subprocess.CalledProcessError, KeyError, ValueError):
        return float(probe(path)["format"]["duration"])
    return None


def title_problems(
    path: Path, before: str | None, encode: dict | None, context: dict
) -> list[str]:
    """Return how one new transcode fails its checks."""
    if not path.is_file():
        return ["not there"]
    if context["final"] not in path.parents:
        return [f"outside {context['final']}"]
    streams = probe(path)
    problems = (
        ["no encode of it in the log"]
        if encode is None
        else encode_problems(
            encode, context["disctype"], context["options"], streams["streams"]
        )
    )
    old = Path(before) if before else None
    problem = duration_problem(
        float(streams["format"]["duration"]),
        length(old) if old and old.is_file() else None,
    )
    return [*problems, problem] if problem else problems


def check(arm: SimpleNamespace, job: object) -> int:
    """Check the run's transcodes; return the exit status."""
    state = read_state(job.job_id)
    if state is None or state.get("phase") not in ("encoded", "checked"):
        print(f"no finished run of job {job.job_id} to check")
        return 1
    new = transcodes_by_disc(record_of(arm, job))
    old = {
        key: path
        for key, (_, path) in transcodes_by_disc(state["saved"]["record"]).items()
    }
    if state.get("extras"):
        return check_extras(job, state, new, old)
    log = this_run(Path(state["log"]).read_text(errors="replace"), job.job_id)
    by_output = {Path(e["output"]).name: e for e in encodes(log)}
    preset = json.loads(PRESET.read_text())["PresetList"][0]
    context = {
        "final": Path(state["final"]),
        "disctype": job.disctype,
        "options": state.get("encopts") or preset["VideoOptionExtra"],
    }
    failed = False
    for key, (number, path) in sorted(new.items(), key=lambda item: item[1][0]):
        problems = title_problems(
            Path(path), old.get(key), by_output.get(Path(path).name), context
        )
        failed |= bool(problems)
        print(f"title {number} ({key}): {'; '.join(problems) or 'ok'}  {path}")
    recorded = {Path(path) for _, path in new.values()}
    for stray in sorted(set(context["final"].rglob("*.mkv")) - recorded):
        failed = True
        print(f"not recorded: {stray}")
    print(f"titles: {len(new)} now, {len(old)} before")
    print(f"  only before: {sorted(set(old) - set(new))}")
    print(f"  only now:    {sorted(set(new) - set(old))}")
    for line in re.findall(
        r"handbrake_all: (Track #\d+ of \d+\. (?:It |Length \(\d+\) is less).*)", log
    ):
        print(f"  {line}")
    if failed:
        print("FAILED")
        return 1
    state["phase"] = "checked"
    write_state(job.job_id, state)
    print("PASSED")
    return 0


def check_extras(
    job: object,
    state: dict,
    new: dict[str, tuple[int, str]],
    old: dict[str, str],
) -> int:
    """Check an extras-only run: its new titles, and that it kept the old."""
    log = this_run(Path(state["log"]).read_text(errors="replace"), job.job_id)
    by_output = {Path(e["output"]).name: e for e in encodes(log)}
    preset = json.loads(PRESET.read_text())["PresetList"][0]
    context = {
        "final": Path(state["final"]),
        "disctype": job.disctype,
        "options": state.get("encopts") or preset["VideoOptionExtra"],
    }
    added = {key: entry for key, entry in new.items() if key not in old}
    failed = False
    for key, path in sorted(old.items()):
        now = new.get(key, (None, None))[1]
        if now != path or not Path(path).is_file():
            failed = True
            print(f"kept {key}: the record names {now}, not {path}")
    for key, (number, path) in sorted(added.items(), key=lambda item: item[1][0]):
        problems = title_problems(
            Path(path), None, by_output.get(Path(path).name), context
        )
        failed |= bool(problems)
        print(f"title {number} ({key}): {'; '.join(problems) or 'ok'}  {path}")
    recorded = {Path(path) for _, path in added.values()}
    for stray in sorted(set(context["final"].rglob("*.mkv")) - recorded):
        failed = True
        print(f"not recorded: {stray}")
    for clash in clashes(added, context["final"], Path(state["old_path"])):
        failed = True
        print(f"would land on a file already there: {clash}")
    print(f"titles: {len(old)} kept, {len(added)} added")
    for line in re.findall(
        r"handbrake_all: (Track #\d+ of \d+\. (?:It |Length \(\d+\) is less).*)", log
    ):
        print(f"  {line}")
    if failed:
        print("FAILED")
        return 1
    state["phase"] = "checked"
    write_state(job.job_id, state)
    print("PASSED")
    return 0


def clashes(added: dict[str, tuple[int, str]], final: Path, folder: Path) -> list[Path]:
    """Return where an extras-only run's new files would meet one already there.

    Its new files join the job's own folder, which another job's can share:
    jobs 106-108 each filed their episodes in one folder.
    """
    return [
        folder / Path(path).relative_to(final)
        for _, path in added.values()
        if (folder / Path(path).relative_to(final)).exists()
    ]


def finish_extras(arm: SimpleNamespace, job: object, state: dict) -> int:
    """Move an extras-only run's new files in beside the transcodes it kept.

    Nothing is deleted: the old transcodes are the job's still. All of the
    move, or none of it.
    """
    final, folder = Path(state["final"]), Path(state["old_path"])
    record = record_of(arm, job)
    old = transcodes_by_disc(state["saved"]["record"])
    added = {k: v for k, v in transcodes_by_disc(record).items() if k not in old}
    found = clashes(added, final, folder)
    if found:
        print("\n".join(f"already there: {path}" for path in found))
        return 1
    for _, path in added.values():
        target = folder / Path(path).relative_to(final)
        target.parent.mkdir(parents=True, exist_ok=True)
        Path(path).rename(target)
        print(f"moved {target}")
    for title in record.get("titles") or []:
        if title.get("transcode") and disc_key(title) in added:
            title["transcode"] = moved(title["transcode"], final, folder)
    save_record(arm, job, titles=record["titles"])
    arm.utils.database_updater({"path": str(folder)}, job)
    for leftover in sorted(final.rglob("*"), key=lambda p: -len(p.parts)):
        if leftover.is_dir() and not any(leftover.iterdir()):
            leftover.rmdir()
    if final.is_dir() and not any(final.iterdir()):
        final.rmdir()
    if state.get("extracted_to"):
        replace_titles(arm, job, Path(state["extracted_to"]))
    state["phase"] = "finished"
    write_state(job.job_id, state)
    return 0


def finish(arm: SimpleNamespace, job: object) -> int:
    """Delete the old transcodes of a checked run; return the exit status."""
    state = read_state(job.job_id)
    if state is None or state.get("phase") != "checked":
        print(f"job {job.job_id} has no checked run; run --check first")
        return 1
    if state.get("extras"):
        return finish_extras(arm, job, state)
    completed = Path(arm.config["COMPLETED_PATH"])
    record = record_of(arm, job)
    old = {int(k): v for k, v in state["old"].items()}
    keep = set(transcodes(record).values()) | recorded_elsewhere(arm, job)
    doomed, shared = to_delete(old, keep, completed)
    for path in shared:
        print(f"kept {path}: another job's record names it")
    for path in doomed:
        if path.is_file():
            path.unlink()
            print(f"deleted {path}")
    for folder in emptied(doomed, completed):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            print(f"removed {folder}")
    take_old_name(arm, job, state)
    if state.get("extracted_to"):
        replace_titles(arm, job, Path(state["extracted_to"]))
    state["phase"] = "finished"
    write_state(job.job_id, state)
    return 0


def take_old_name(arm: SimpleNamespace, job: object, state: dict) -> None:
    """Give the new folder the old one's name, once that folder is gone.

    Only for a job keeping its identity; one given a new identity keeps the
    folder named for it.
    """
    before, final = Path(state["old_path"]), Path(state["final"])
    if (
        state["identity"]
        or before == final
        or before.parent != final.parent
        or before.exists()
    ):
        return
    final.rename(before)
    record = record_of(arm, job)
    for title in record.get("titles") or []:
        if title.get("transcode"):
            title["transcode"] = moved(title["transcode"], final, before)
    save_record(arm, job, titles=record["titles"])
    arm.utils.database_updater({"path": str(before)}, job)
    state["final"] = str(before)
    print(f"renamed {final} to {before}")


def replace_titles(arm: SimpleNamespace, job: object, extracted: Path) -> None:
    """Put a DVD's fresh extraction where its rip's titles were.

    The rip's titles/ is set aside before the fresh one takes its name, and
    deleted only once the record names the fresh one's files.
    """
    titles = extracted.with_name("titles")
    aside = extracted.with_name(f"{extracted.name}-replaced")
    if titles.exists():
        titles.rename(aside)
    extracted.rename(titles)
    record = record_of(arm, job)
    for title in record.get("titles") or []:
        if title.get("extracted"):
            title["extracted"] = moved(title["extracted"], extracted, titles)
    save_record(arm, job, titles=record["titles"])
    if aside.exists():
        shutil.rmtree(aside)
    print(f"replaced {titles} with the fresh extraction")


def restore(arm: SimpleNamespace, job: object) -> int:
    """Undo a run that was killed before it could undo itself."""
    state = read_state(job.job_id)
    if state is None or state.get("phase") != "running":
        print(f"job {job.job_id} has no run to restore")
        return 1
    if busy():
        print("a HandBrake or MakeMKV process is still running")
        return 1
    undo(arm, job, state)
    state["phase"] = "restored"
    write_state(job.job_id, state)
    return 0


def status(job_id: int) -> int:
    """Print where the job's run stands; needs nothing of ARM's."""
    state = read_state(job_id)
    phase = state["phase"] if state else "none"
    error = f" {state['error']}" if state and state.get("error") else ""
    print(f"phase {phase}{error}")
    # What a run prints before its log opens, such as why it refused.
    output = STATE / f"job-{job_id}.out"
    lines = []
    if output.exists():
        tail = output.read_text(errors="replace").splitlines()[-5:]
        lines += [f"output: {line}" for line in tail if line.strip()]
    log = Path(state["log"]) if state and state.get("log") else None
    if log and log.exists():
        lines += progress(log.read_text(errors="replace"))
    # Whatever the pod is ripping or encoding, this run's or a disc's own job.
    for line in busy():
        title = re.search(r" -t (\d+)", line)
        name = Path(line.split()[1] if len(line.split()) > 1 else line).name
        lines.append(f"in the pod: {name}" + (f" title {title[1]}" if title else ""))
    if lines:
        print("\n".join(lines))
    print(f"at {datetime.datetime.now(datetime.timezone.utc):%H:%M} UTC")
    return 0 if state else 1


def arm_pod() -> str:
    """Return ARM's one running pod."""
    found = subprocess.run(
        [
            *("kubectl", "-n", NAMESPACE, "get", "pod", "-l", f"app={CONTAINER}"),
            *("--field-selector=status.phase=Running", "-o", "name"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    pods = found.stdout.split()
    if found.returncode != 0 or len(pods) != 1:
        message = f"not one running ARM pod: {pods or found.stderr.strip()}"
        raise RuntimeError(message)
    return pods[0]


def remote(
    arguments: list[str], *, capture: bool = False
) -> subprocess.CompletedProcess:
    """Run this script in ARM's container, copying it in first.

    Copied on every call, as a copy left from an earlier version would run
    without saying so. Replaced by a rename, so a run already started keeps
    the file it opened.
    """
    pod = arm_pod()
    exec_ = ["kubectl", "-n", NAMESPACE, "exec", "-c", CONTAINER]
    copy = subprocess.run(
        [
            *exec_,
            "-i",
            pod,
            "--",
            "sh",
            "-c",
            f"mkdir -p {STATE} && cat > {IN_POD}.new && mv {IN_POD}.new {IN_POD}",
        ],
        input=Path(__file__).read_bytes(),
        capture_output=True,
        check=False,
    )
    if copy.returncode != 0:
        message = f"copying into {pod}: {copy.stderr.decode(errors='replace').strip()}"
        raise RuntimeError(message)
    return subprocess.run(
        [*exec_, pod, "--", "python3", str(IN_POD), *arguments],
        capture_output=capture,
        text=True,
        check=False,
    )


def watch(job_id: int, seconds: int) -> int:
    """Wait until the job's run leaves `running`, or `seconds` pass; then report.

    A run just started writes its state within seconds, so a first look
    finding none waits one more poll before taking it for a run that refused.
    A look that fails, such as while the pod restarts, is waited past.
    """
    end = time.monotonic() + seconds
    looks = 0
    while time.monotonic() < end:
        try:
            found = remote([str(job_id), "--status"], capture=True)
            phase = phase_of(found.stdout)
        except RuntimeError:
            phase = None
        looks += 1
        if phase not in (None, "running") and (phase != "none" or looks > 1):
            break
        time.sleep(max(0.0, min(POLL_SECONDS, end - time.monotonic())))
    return remote([str(job_id), "--status"]).returncode


def describe(
    arm: SimpleNamespace,
    job: object,
    encopts: str | None = None,
    *,
    extras: bool = False,
) -> int:
    """Print what a run of the job would do; return the exit status."""
    steps, problems = plan(arm, job, encopts, extras=extras)
    print(f"job {job.job_id}: {job.label}, {job.disctype}, {job.video_type}")
    state = read_state(job.job_id)
    if state:
        print(f"last run: {state['phase']}")
    for key, value in steps.items():
        print(f"{key}: {value}")
    print("\n".join(problems) or "ready")
    return 1 if problems else 0


def outside(args: argparse.Namespace, argv: list[str]) -> int:
    """Run the mode asked for from outside ARM's container."""
    try:
        if args.watch is not None:
            return watch(args.job, args.watch)
        return remote(argv).returncode
    except RuntimeError as error:
        print(error)
        return 1


def main(argv: list[str]) -> int:
    """Run the mode asked for."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("job", type=int)
    modes = {
        "run": start,
        "detached": run,
        "check": check,
        "finish": finish,
        "restore": restore,
    }
    group = parser.add_mutually_exclusive_group()
    for name in (*modes, "status"):
        group.add_argument(f"--{name}", action="store_true")
    group.add_argument(
        "--watch", type=int, nargs="?", const=WATCH_SECONDS, metavar="SECONDS"
    )
    parser.add_argument("--encopts", metavar="OPTIONS")
    parser.add_argument("--extras", action="store_true")
    args = parser.parse_args(argv)
    for option in ("encopts", "extras"):
        if getattr(args, option) and any(
            getattr(args, name) for name in ("check", "finish", "restore", "status")
        ):
            parser.error(f"--{option} is for --run, or the plan")
    if not Path("/opt/arm/arm").is_dir():
        return outside(args, argv)
    if args.watch is not None:
        print("--watch runs from outside ARM's container")
        return 1
    if args.status:
        return status(args.job)
    # ARM logs its start-up at DEBUG to the terminal; a run logs to its file.
    with contextlib.redirect_stderr(io.StringIO()):
        arm = arm_modules()
    logging.getLogger().setLevel(logging.WARNING)
    with arm.app.app_context():
        job = arm.db.session.get(arm.Job, args.job)
        if job is None:
            print(f"no job {args.job}")
            return 1
        action = next((f for name, f in modes.items() if getattr(args, name)), describe)
        if action in (start, run, describe):
            return action(arm, job, args.encopts, extras=args.extras)
        return action(arm, job)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
