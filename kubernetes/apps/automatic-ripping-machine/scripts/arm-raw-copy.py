# --- _arm_source_patch raw-copy-code, appended by arm-source-patches.py -------
"""A job's raw copy, recorded in ARM's database for reelbarrow's exporter.

ARM's database records a job's completed folder and never its raw one, nor
whether the copy is whole, nor which transcode each disc title became. The
patches record those here, one JSON document a job, in a table of their own,
and reelbarrow's exporter copies them out with the job. The document is in the
shape of the manifest's `raw` and `titles`, so the exporter only translates
ARM's paths and drops `handbrake_title`, the record's own key for a title:
HandBrake and ARM's moves know a title by nothing else. Appended to utils.py,
whose os, logging and db it uses as module globals, and whose move_files it
wraps so that each transcode's final path is recorded where ARM put it.

The table declares no foreign key: ARM's migrations rebuild `job` with
batch_alter_table, and leave a table they don't name alone. Writes go through
ARM's own session, as a second connection would wait on ARM's uncommitted
writes in this same thread until it timed out.
"""

import hashlib as _arm_hashlib
import json as _arm_json
import struct as _arm_struct

_ARM_RAW_COPY_SCHEMA = 1

# Each job's disc, by TheDiscDB's content hash, read while identify() has the
# disc mounted and held until the record is made as the rip starts. Written
# into the record then, not before: a record without its folder is one the
# exporter can't read, and a job waits in MANUAL_WAIT for ten minutes between.
_arm_content_hashes: dict[int, str] = {}


def _arm_content_hash(mountpoint: str) -> str | None:
    """Return TheDiscDB's content hash of a mounted disc, or None.

    As optical-disc-manifest v1 defines it (section 4.1): MD5 over each media
    file's size, 8 bytes little-endian, ordered by bare file name. A Blu-ray's
    are BDMV/STREAM's .m2ts files, a DVD's VIDEO_TS's VOBs, IFOs and BUPs; a
    disc with neither has none. reelbarrow computes the same from the raw copy
    and compares.
    """

    def folder(parent: str | None, name: str) -> str | None:
        # A disc's names are matched without regard to case, as the
        # specification selects them.
        if parent is None or not os.path.isdir(parent):
            return None
        found = [e for e in os.listdir(parent) if e.upper() == name]
        return os.path.join(parent, found[0]) if found else None

    stream = folder(folder(mountpoint, "BDMV"), "STREAM")
    video_ts = folder(mountpoint, "VIDEO_TS")
    if stream is not None:
        path, suffixes, key = stream, (".M2TS",), str
    elif video_ts is not None:
        # A DVD's names are uppercase on the disc; reelbarrow keys them so.
        path, suffixes, key = video_ts, (".VOB", ".IFO", ".BUP"), str.upper
    else:
        return None
    sizes = {
        key(name): os.path.getsize(os.path.join(path, name))
        for name in os.listdir(path)
        if name.upper().endswith(suffixes) and os.path.isfile(os.path.join(path, name))
    }
    if not sizes:
        return None
    data = b"".join(
        _arm_struct.pack("<q", sizes[name])
        for name in sorted(sizes, key=lambda name: name.encode())
    )
    return _arm_hashlib.md5(data).hexdigest().upper()  # noqa: S324 - TheDiscDB's


def arm_identify_content_hash(job: "Job") -> None:
    """Read the job's disc's content hash, called with the disc mounted.

    Anything it can't read leaves the job without a hash, which reelbarrow
    computes from the raw copy instead.
    """
    try:
        content_hash = _arm_content_hash(job.mountpoint)
    except OSError:
        logging.exception("Not recording the disc's content hash")
        return
    if content_hash is None:
        logging.info("No disc structure at %s to hash", job.mountpoint)
        return
    logging.info("Disc content hash (TheDiscDB's) is %s", content_hash)
    _arm_content_hashes[job.job_id] = content_hash


def arm_disc_identity(job: "Job") -> dict:
    """Return the record's fields for the disc's identity, as far as read."""
    content_hash = _arm_content_hashes.get(job.job_id)
    return {} if content_hash is None else {"thediscdb_content_hash": content_hash}


def _arm_raw_copy_table() -> None:
    db.session.execute(
        db.text(
            "CREATE TABLE IF NOT EXISTS reelbarrow_raw_copy"
            " (job_id INTEGER PRIMARY KEY, document TEXT NOT NULL)"
        )
    )


def _arm_raw_copy(job: "Job") -> dict | None:
    """Return the job's document, or None if nothing is recorded for it."""
    _arm_raw_copy_table()
    document = db.session.execute(
        db.text("SELECT document FROM reelbarrow_raw_copy WHERE job_id = :job_id"),
        {"job_id": job.job_id},
    ).scalar()
    return None if document is None else _arm_json.loads(document)


def _arm_save_raw_copy(job: "Job", **fields: object) -> dict:
    """Set `fields` in the job's document, creating it, and commit."""
    document = _arm_raw_copy(job) or {"schema": _ARM_RAW_COPY_SCHEMA}
    document.update(fields)
    db.session.execute(
        db.text(
            "INSERT INTO reelbarrow_raw_copy (job_id, document)"
            " VALUES (:job_id, :document)"
            " ON CONFLICT (job_id) DO UPDATE SET document = excluded.document"
        ),
        {"job_id": job.job_id, "document": _arm_json.dumps(document)},
    )
    db.session.commit()
    return document


def _arm_record_transcode(job: "Job", filename: str, path: str) -> None:
    # On its title, found by HandBrake's number for it. A file no HandBrake
    # track names, such as a raw MKV ARM files untranscoded, is no transcode.
    track = job.tracks.filter_by(source="HandBrake", filename=filename).first()
    if track is None:
        return
    titles = (_arm_raw_copy(job) or {}).get("titles") or []
    number = int(track.track_number)
    title = next((t for t in titles if t.get("handbrake_title") == number), None)
    if title is None:
        logging.warning("Not recording %s: no title %s is recorded", path, number)
        return
    title |= {"transcode": path, "reason": None}
    _arm_save_raw_copy(job, titles=titles)


def _arm_recording_moves(move_files):  # noqa: ANN001, ANN202 - ARM's own
    def recording(base_path, filename, job, is_main_feature=False):  # noqa: ANN001, ANN202, FBT002
        result = move_files(base_path, filename, job, is_main_feature)
        if not filename:
            return result
        # Where ARM's move_files puts it: a series' files and, with
        # keep-main-feature-name, a movie's main feature under their own names
        # in the job's folder, a movie's others in its extras folder.
        if is_main_feature or job.video_type == "series":
            path = os.path.join(job.path, filename)
        else:
            path = os.path.join(job.path, job.config.EXTRAS_SUB, filename)
        # ARM logs a move that fails and carries on, and so does this: the file
        # has moved, and a path not recorded reads downstream as not recorded.
        if not os.path.isfile(path):
            logging.warning("Not recording %s as a transcode: it isn't there", path)
            return result
        try:
            _arm_record_transcode(job, filename, path)
        except Exception:
            db.session.rollback()
            logging.exception("Not recording %s as a transcode", path)
        return result

    return recording


# Rebound here, so ARM's callers, which look move_files up on the module, reach
# the wrapper. Without move_files the rest still loads, and records no paths.
if "move_files" in globals():
    move_files = _arm_recording_moves(move_files)
