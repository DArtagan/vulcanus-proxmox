"""Tests for arm-source-patches.py and the code it appends to ARM's makemkv.py.

Run with `python3 -m unittest discover -s .` from this directory.

The patcher is run in a sandbox against stub modules holding the text each edit
replaces. Whether that text still matches ARM's real source is a property of
the image, not of this repository, and shows at container start as one
`source-patches: applied` line per edit in arm.log.

The appended code is exercised against a fake MakeMKV: `run` answers each
command the way makemkvcon would, and a backup writes a disc image or a BDMV
tree whose size the test chooses. Sizes sit at the boundary that matters, a
file of exactly the declared size against one a byte short.
"""

import contextlib
import dataclasses
import datetime
import hashlib
import json
import logging
import os
import shlex
import sqlite3
import struct
import subprocess
import tempfile
import textwrap
import types
import unittest
from pathlib import Path

import sqlalchemy
import sqlalchemy.orm

SCRIPTS = Path(__file__).resolve().parent.parent
RIPPER = "/opt/arm/arm/ripper"
ARM_LOG = "/home/arm/logs/arm.log"
RAW_COPY_PY = "/usr/local/bin/arm-raw-copy.py"
WHOLE_DISC_PY = "/usr/local/bin/arm-whole-disc.py"
TITLE_LABELS_PY = "/usr/local/bin/arm-title-labels.py"
DUPLICATE_TITLES_PY = "/usr/local/bin/arm-duplicate-titles.py"
TITLE_CHARSET_PY = "/usr/local/bin/arm-title-charset.py"
AUDIO_TRACKS_PY = "/usr/local/bin/arm-audio-tracks.py"
IDENTIFY_PY = "/usr/local/bin/arm-identify.py"
# The function the title-charset wrapper needs in utils.py to be appended.
FIX_JOB_TITLE = "def fix_job_title(job):\n    return job.title\n"

SECTOR = 2048
PACKET = 192
APPLIED = 25


def load_script(name: str) -> str:
    return (SCRIPTS / name).read_text()


def patcher_namespace() -> dict:
    """Read the patcher's EDITS and APPENDS without running it."""
    source = load_script("arm-source-patches.py")
    head = source.split("\ndef log(", 1)[0]
    ns: dict = {}
    exec(compile(head, "arm-source-patches.py", "exec"), ns)  # noqa: S102
    return ns


# --- the patcher ------------------------------------------------------------


class Patcher:
    """arm-source-patches.py in a temporary directory, against stub modules."""

    def __init__(self, tmpdir: str) -> None:
        self.root = Path(tmpdir)
        self.ripper = self.root / "ripper"
        self.ripper.mkdir()
        self.log = self.root / "arm.log"
        self.raw_copy = self.root / "arm-raw-copy.py"
        self.raw_copy.write_text(load_script("arm-raw-copy.py"))
        self.whole_disc = self.root / "arm-whole-disc.py"
        self.whole_disc.write_text(load_script("arm-whole-disc.py"))
        self.title_labels = self.root / "arm-title-labels.py"
        self.title_labels.write_text(load_script("arm-title-labels.py"))
        self.duplicate_titles = self.root / "arm-duplicate-titles.py"
        self.duplicate_titles.write_text(load_script("arm-duplicate-titles.py"))
        self.title_charset = self.root / "arm-title-charset.py"
        self.title_charset.write_text(load_script("arm-title-charset.py"))
        self.audio_tracks = self.root / "arm-audio-tracks.py"
        self.audio_tracks.write_text(load_script("arm-audio-tracks.py"))
        self.identify = self.root / "arm-identify.py"
        self.identify.write_text(load_script("arm-identify.py"))
        ns = patcher_namespace()
        self.edits = [
            (name, Path(path.replace(RIPPER, str(self.ripper))), old)
            for name, path, old, _ in ns["EDITS"]
        ]
        # Each stub holds the text its edits replace, between lines of its own.
        for path in {path for _, path, _ in self.edits}:
            olds = [old for _, p, old in self.edits if p == path]
            path.write_text("# head\n" + "# between\n".join(olds) + "# tail\n")
        self.utils = self.ripper / "utils.py"
        self.utils.write_text(self.utils.read_text() + "\n" + FIX_JOB_TITLE)
        script = load_script("arm-source-patches.py")
        for original, replacement in (
            (RIPPER, self.ripper),
            (ARM_LOG, self.log),
            (RAW_COPY_PY, self.raw_copy),
            (WHOLE_DISC_PY, self.whole_disc),
            (TITLE_LABELS_PY, self.title_labels),
            (DUPLICATE_TITLES_PY, self.duplicate_titles),
            (TITLE_CHARSET_PY, self.title_charset),
            (AUDIO_TRACKS_PY, self.audio_tracks),
            (IDENTIFY_PY, self.identify),
        ):
            if original not in script:
                message = (
                    f"arm-source-patches.py no longer contains {original!r}; "
                    "update the constants at the top of this test."
                )
                raise AssertionError(message)
            script = script.replace(original, str(replacement))
        self.script = self.root / "arm-source-patches.py"
        self.script.write_text(script)

    def run(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", self.script],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def log_lines(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


class Patching(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Patcher(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_every_edit_applies_once(self) -> None:
        result = self.p.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        applied = [line for line in self.p.log_lines() if "applied" in line]
        self.assertEqual(len(applied), APPLIED, applied)
        for name, path, old in self.p.edits:
            text = path.read_text()
            self.assertIn(f"_arm_source_patch {name}", text)
            self.assertNotIn(old, text, f"{name} left its original text")

    def test_the_code_is_appended_before_the_edit_that_calls_it(self) -> None:
        self.p.run()
        order = [line.split("applied ", 1)[1].split()[0] for line in self.p.log_lines()]
        self.assertLess(order.index("whole-disc-code"), order.index("whole-disc-route"))
        self.assertLess(order.index("raw-copy-code"), order.index("whole-disc-route"))
        self.assertLess(
            order.index("raw-copy-code"), order.index("content-hash-identify")
        )
        self.assertLess(
            order.index("duplicate-titles-code"), order.index("duplicate-titles-scan")
        )
        self.assertLess(
            order.index("title-labels-code"), order.index("duplicate-titles-code")
        )
        self.assertLess(
            order.index("audio-tracks-code"), order.index("audio-tracks-args")
        )
        self.assertLess(order.index("identify-code"), order.index("identify-dvd"))
        makemkv = (self.p.ripper / "makemkv.py").read_text()
        self.assertIn("\ndef _arm_backup_dvd(", makemkv)
        handbrake = (self.p.ripper / "handbrake.py").read_text()
        self.assertIn("\ndef _arm_duplicate_titles(", handbrake)
        # The edit calls the module by its public name; the rest is private.
        self.assertIn("\ndef audio_track_arguments(", handbrake)
        self.assertIn("cmd += audio_track_arguments(srcpath, track_number)", handbrake)
        self.assertIn("\ndef _arm_save_raw_copy(", self.p.utils.read_text())

    def test_a_restart_applies_nothing_again(self) -> None:
        # The container keeps its patched files across a restart.
        self.p.run()
        before = {path: path.read_text() for _, path, _ in self.p.edits}
        result = self.p.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({path: path.read_text() for path in before}, before)
        applied = [line for line in self.p.log_lines() if "applied" in line]
        self.assertEqual(len(applied), APPLIED)

    def test_moved_text_is_skipped_loudly_and_the_rest_still_apply(self) -> None:
        # An ARM update that rewrites makemkv()'s routing must not take the D14
        # edits down with it, and must say so in arm.log.
        makemkv = self.p.ripper / "makemkv.py"
        makemkv.write_text(
            makemkv.read_text().replace("# Rip BluRay\n", "# Rip a Blu-ray\n")
        )
        result = self.p.run()
        self.assertNotEqual(result.returncode, 0)
        log = "\n".join(self.p.log_lines())
        self.assertIn("cannot apply whole-disc-route", log)
        self.assertIn("applied d14-encode", log)
        self.assertNotIn("_arm_source_patch whole-disc-route", makemkv.read_text())

    def test_an_append_whose_module_lacks_what_it_needs_is_skipped(self) -> None:
        # The charset wrapper binds fix_job_title as it loads, so appended to a
        # utils.py without it, it would stop ARM importing the module at all.
        self.p.utils.write_text(self.p.utils.read_text().replace(FIX_JOB_TITLE, ""))
        result = self.p.run()
        self.assertNotEqual(result.returncode, 0)
        log = "\n".join(self.p.log_lines())
        self.assertIn("cannot apply title-charset-code", log)
        self.assertIn("applied keep-main-feature-name", log)
        self.assertNotIn(
            "_arm_source_patch title-charset-code", self.p.utils.read_text()
        )

    def test_a_move_onto_a_file_already_there_fails_the_job(self) -> None:
        # Job 110: nine transcodes refused, one at a time, and the job passed.
        self.p.run()
        body = next(
            new
            for name, _, _, new in patcher_namespace()["EDITS"]
            if name == "move-refused-fails"
        )
        ns = {"RipperException": RipperError, "logging": logging}
        code = (
            "def move_files_main(old_file, new_file, base_path):\n"
            "    if not __import__('os').path.isfile(new_file):\n"
            "        moved.append(old_file)\n"
            "    else:\n" + body
        )
        exec(compile(code, "utils.py", "exec"), ns)  # noqa: S102
        ns["moved"] = []
        with tempfile.TemporaryDirectory() as tmp:
            there = Path(tmp, "title_8.mkv")
            there.write_bytes(b"D1's")
            with self.assertRaisesRegex(RipperError, "already exists"):
                ns["move_files_main"]("transcode/title_8.mkv", str(there), tmp)
            ns["move_files_main"]("transcode/title_9.mkv", f"{tmp}/title_9.mkv", tmp)
        self.assertEqual(ns["moved"], ["transcode/title_9.mkv"])

    def test_a_corrected_title_takes_a_folder_of_its_own(self) -> None:
        # Jobs 109 and 110, both corrected to Cowboy Bebop (1998-1999): the
        # second's folder takes the job's stage, as the first rip's did.
        body = next(
            new
            for name, _, _, new in patcher_namespace()["EDITS"]
            if name == "completed-folder-unique"
        )
        checked = []

        def check_for_dupe_folder(have_dupes, path, job):  # noqa: ANN001, ANN202
            checked.append((have_dupes, path))
            return f"{path}_{job.stage}"

        utils = types.SimpleNamespace(
            fix_job_title=lambda _job: "Cowboy Bebop (1998-1999)",
            check_for_dupe_folder=check_for_dupe_folder,
        )
        job = types.SimpleNamespace(
            stage="179643815517",
            config=types.SimpleNamespace(COMPLETED_PATH="/root/video/completed/"),
        )
        ns = {
            "utils": utils,
            "os": os,
            "job": job,
            "have_dupes": True,
            "type_sub_folder": "movies",
        }
        exec(compile(textwrap.dedent(body), "arm_ripper.py", "exec"), ns)  # noqa: S102
        folder = "/root/video/completed/movies/Cowboy Bebop (1998-1999)"
        self.assertEqual(checked, [(True, folder)])
        self.assertEqual(ns["final_directory"], f"{folder}_179643815517")

    def test_patch_names_are_not_prefixes_of_each_other(self) -> None:
        # The marker check is a substring test, so a name that prefixes another
        # would read as applied whenever the longer one is.
        ns = patcher_namespace()
        names = [entry[0] for entry in ns["APPENDS"]] + [e[0] for e in ns["EDITS"]]
        for a in names:
            for b in names:
                if a != b:
                    self.assertFalse(b.startswith(a), f"{a} prefixes {b}")


# --- the appended code ------------------------------------------------------


def arm_db(test: unittest.TestCase, *, timeout: float = 5.0) -> types.SimpleNamespace:
    """Return ARM's `db`, as far as arm-raw-copy.py uses it, for one test.

    It is a real SQLAlchemy session and `text`, on a SQLite database of the
    test's own. Flask-SQLAlchemy's `db.session` is a scoped session of exactly this, and
    its `db.text` is SQLAlchemy's. The database is a file rather than memory so
    that `committed` reads it over a connection of its own, as the exporter
    reads ARM's from another process. Closed and removed with the test.
    """
    folder = tempfile.TemporaryDirectory()
    path = Path(folder.name, "arm.db")
    engine = sqlalchemy.create_engine(
        f"sqlite:///{path}", connect_args={"timeout": timeout}
    )
    session = sqlalchemy.orm.Session(engine)
    test.addCleanup(folder.cleanup)
    test.addCleanup(engine.dispose)
    test.addCleanup(session.close)
    return types.SimpleNamespace(session=session, text=sqlalchemy.text, path=path)


def committed(db: types.SimpleNamespace, sql: str) -> list[tuple]:
    """Return what another connection to ARM's database reads."""
    with contextlib.closing(sqlite3.connect(db.path)) as connection:
        return connection.execute(sql).fetchall()


def raw_copy(db: types.SimpleNamespace, **globals_: object) -> types.SimpleNamespace:
    """Load arm-raw-copy.py into a namespace standing in for utils.py's."""
    ns = {"os": os, "logging": logging, "db": db, **globals_}
    exec(compile(load_script("arm-raw-copy.py"), "arm-raw-copy.py", "exec"), ns)  # noqa: S102
    return types.SimpleNamespace(**ns)


class Message:
    def __init__(self, text: str) -> None:
        self.message = text


class FakeMakeMKV:
    """Answers makemkvcon commands as run() would yield them."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.backup = lambda _dest: None
        self.backup_messages: list[str] = ["Backup done"]
        # (title id, disc title, file, duration) as `info` lists them. MakeMKV's
        # file names sort differently from its title ids, as real ones can.
        self.listed = [
            (0, "01", "B1_t00.mkv", "0:07:09"),
            (1, "04", "A2_t01.mkv", "0:07:29"),
        ]
        self.titles_saved = ["B1_t00.mkv", "A2_t01.mkv"]
        # Each title's kept cells, as `info` lists them, by title id.
        self.cells: dict[int, str] = {0: "6", 1: "6"}

    def run(self, cmd: list[str], _select: object):  # noqa: ANN201 - a generator, as ARM's is
        self.commands.append(list(cmd))
        verb = cmd[0]
        if verb == "backup":
            self.backup(cmd[-1])
            # ARM's output checker returns None for some messages.
            yield None
            yield from (Message(text) for text in self.backup_messages)
        elif verb == "info":
            yield CInfo(1, 6206, "DVD disc")
            for tid, disc_title, mkv, duration in self.listed:
                yield TInfo(2, 0, "PINKY AND THE BRAIN VOL 3 DISC 2", tid)
                yield TInfo(9, 0, duration, tid)
                yield TInfo(24, 0, disc_title, tid)
                if tid in self.cells:
                    yield TInfo(25, 0, self.cells[tid], tid)
                yield TInfo(27, 0, mkv, tid)
        elif verb == "mkv":
            dest = cmd[cmd.index("all") + 1]
            for name in self.titles_saved:
                Path(dest, name).write_bytes(b"mkv")
            yield Message(f"{len(self.titles_saved)} titles saved")


@dataclasses.dataclass
class CInfo:
    id: int
    code: int
    value: str


@dataclasses.dataclass
class TInfo(CInfo):
    tid: int


class TrackInfoProcessor:
    seen: list = []  # noqa: RUF012 - reset per test

    def __init__(self, job: object, index: object) -> None:
        self.job = job
        self.index = index

    def _process_message(self, message: object) -> None:
        TrackInfoProcessor.seen.append(message)

    def _add_track(self) -> None:
        TrackInfoProcessor.seen.append("added")


class RipperError(Exception):
    pass


class UnorderedOs:
    """os, but listing directories in reverse order.

    The share promises no order, and a local filesystem that happens to list in
    sorted order would hide code that forgets to sort.
    """

    def __getattr__(self, name: str) -> object:
        return getattr(os, name)

    @staticmethod
    def listdir(path: str) -> list[str]:
        return sorted(os.listdir(path), reverse=True)  # noqa: PTH208 - stands in for it


class FakeProbe:
    """subprocess, answering ffprobe with each MKV's duration by its name."""

    SubprocessError = subprocess.SubprocessError
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self) -> None:
        # A title of video unless a test says otherwise: as long as listed.
        self.durations: dict[str, float] = {}
        self.commands: list[list[str]] = []

    def run(self, cmd: list[str], **_kwargs: object) -> types.SimpleNamespace:
        self.commands.append(list(cmd))
        name = Path(cmd[-1]).name
        if name not in self.durations:
            raise subprocess.CalledProcessError(1, cmd)
        duration = json.dumps({"format": {"duration": f"{self.durations[name]}"}})
        return types.SimpleNamespace(stdout=duration, returncode=0)


def whole_disc(
    fake: FakeMakeMKV, utils: types.SimpleNamespace, probe: FakeProbe | None = None
) -> dict:
    """Load the appended code into a namespace standing in for makemkv.py's."""
    ns = {
        "os": UnorderedOs(),
        "subprocess": probe or FakeProbe(),
        "logging": logging,
        "shlex": shlex,
        "collections": __import__("collections"),
        "run": fake.run,
        "progress_log": lambda job: f"/root/logs/progress/{job.job_id}.log",
        "OutputType": types.SimpleNamespace(
            CINFO=1, SINFO=2, TCOUNT=4, TINFO=8, MSG=16
        ),
        "TrackInfoProcessor": TrackInfoProcessor,
        "TInfo": TInfo,
        "TrackID": types.SimpleNamespace(FILENAME=27),
        "utils": utils,
    }
    exec(compile(load_script("arm-whole-disc.py"), "arm-whole-disc.py", "exec"), ns)  # noqa: S102
    return ns


def make_job(**overrides: object) -> types.SimpleNamespace:
    job = types.SimpleNamespace(
        job_id=76,
        label="PINKY_AND_THE_BRAIN_D2",
        disctype="dvd",
        crc_id="7969bce42a920b30",
        stage="179258877540",
        start_time=datetime.datetime(2026, 10, 21, 13, 19, 30, tzinfo=datetime.UTC),
        drive=types.SimpleNamespace(mdisc=0),
        config=types.SimpleNamespace(
            MINLENGTH="420", MKV_ARGS="", RIPMETHOD="backup_dvd"
        ),
    )
    for key, value in overrides.items():
        setattr(job, key, value)
    return job


def write_iso(path: str, blocks: int, *, size: int | None = None) -> None:
    """Write a disc image whose volume descriptor declares `blocks` sectors."""
    descriptor = bytearray(SECTOR)
    descriptor[:6] = b"\x01CD001"
    struct.pack_into("<I", descriptor, 80, blocks)
    struct.pack_into(">I", descriptor, 84, blocks)
    struct.pack_into("<H", descriptor, 128, SECTOR)
    with Path(path).open("wb") as f:
        f.seek(16 * SECTOR)
        f.write(descriptor)
        f.truncate(blocks * SECTOR if size is None else size)


def write_clip(raw: Path, clip: str, packets: int, *, size: int | None) -> None:
    """Write a CLIPINF entry declaring `packets`, and its stream at `size` bytes."""
    clipinf = raw / "BDMV" / "CLIPINF"
    stream = raw / "BDMV" / "STREAM"
    clipinf.mkdir(parents=True, exist_ok=True)
    stream.mkdir(parents=True, exist_ok=True)
    header = bytearray(64)
    header[:8] = b"HDMV0200"
    struct.pack_into(">I", header, 56, packets)
    (clipinf / f"{clip}.clpi").write_bytes(bytes(header))
    if size is not None:
        with (stream / f"{clip}.m2ts").open("wb") as f:
            f.truncate(size)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name, "Pinky-and-the-Brain_179258877540")
        self.raw.mkdir()
        self.fake = FakeMakeMKV()
        self.probe = FakeProbe()
        self.probe.durations = {"B1_t00.mkv": 429.0, "A2_t01.mkv": 449.0}
        self.utils = raw_copy(arm_db(self), RipperException=RipperError)
        self.ns = whole_disc(self.fake, self.utils, self.probe)
        TrackInfoProcessor.seen = []
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def record(self) -> dict:
        return self.utils._arm_raw_copy(make_job())  # noqa: SLF001

    def check(self) -> dict:
        return self.record()["check"]


class Record(Base):
    def test_the_discs_content_hash_read_at_identify_is_recorded(self) -> None:
        mounted = Path(self.tmp.name, "mnt")
        (mounted / "VIDEO_TS").mkdir(parents=True)
        (mounted / "VIDEO_TS" / "VIDEO_TS.IFO").write_bytes(bytes(16384))
        job = make_job(mountpoint=str(mounted))
        self.utils.arm_identify_content_hash(job)
        self.ns["_arm_record_raw_copy"](job, str(self.raw))
        expected = hashlib.md5(struct.pack("<q", 16384)).hexdigest().upper()  # noqa: S324
        self.assertEqual(self.record()["thediscdb_content_hash"], expected)

    def test_a_disc_never_hashed_records_no_content_hash(self) -> None:
        self.ns["_arm_record_raw_copy"](make_job(), str(self.raw))
        self.assertNotIn("thediscdb_content_hash", self.record())

    def test_recorded_at_the_start_with_completeness_unchecked(self) -> None:
        self.ns["_arm_record_raw_copy"](make_job(), str(self.raw))
        self.assertEqual(
            self.record(),
            {
                "schema": 1,
                "folder": str(self.raw),
                "form": "dvd-image",
                "check": {"sizes": "not_run", "hashes": "not_run"},
                "problems": [],
            },
        )

    def test_the_form_is_what_the_folder_will_hold(self) -> None:
        cases = (("bluray", "backup"), ("bluray", "backup_dvd"), ("dvd", "mkv"))
        for (disctype, method), form in zip(
            cases, ("bluray-backup", "bluray-backup", "mkv-titles"), strict=True
        ):
            job = make_job(disctype=disctype)
            job.config.RIPMETHOD = method
            self.ns["_arm_record_raw_copy"](job, str(self.raw))
            self.assertEqual(self.record()["form"], form, (disctype, method))

    def test_a_check_updates_the_record_and_writes_nothing_beside_the_copy(
        self,
    ) -> None:
        job = make_job()
        self.ns["_arm_record_raw_copy"](job, str(self.raw))
        with self.assertRaises(RipperError):
            self.ns["_arm_record_check"](job, str(self.raw), [], ["x is missing"])
        self.assertEqual(
            self.record()["check"], {"sizes": "failed", "hashes": "passed"}
        )
        self.assertEqual(self.record()["problems"], ["x is missing"])
        self.assertEqual(self.record()["folder"], str(self.raw))
        self.assertEqual(list(self.raw.iterdir()), [])

    def test_a_failed_hash_check_fails_the_job_after_recording_it(self) -> None:
        with self.assertRaises(RipperError):
            self.ns["_arm_record_check"](make_job(), str(self.raw), ["1 failed"], [])
        self.assertEqual(
            self.record()["check"], {"sizes": "passed", "hashes": "failed"}
        )

    def test_a_clean_check_records_both_passed(self) -> None:
        self.ns["_arm_record_check"](make_job(), str(self.raw), [], [])
        self.assertEqual(
            self.record()["check"], {"sizes": "passed", "hashes": "passed"}
        )


class Backup(Base):
    def test_the_command_is_makemkv_backups_own(self) -> None:
        # The Blu-ray path is proven on this command; only the messages differ.
        self.ns["_arm_backup"](make_job(), "/dest")
        self.assertEqual(
            self.fake.commands,
            [
                [
                    "backup",
                    "--decrypt",
                    "--minlength=420",
                    "--progress=/root/logs/progress/76.log",
                    "disc:0",
                    "/dest",
                ]
            ],
        )

    def test_mkv_args_are_passed_through(self) -> None:
        job = make_job()
        job.config.MKV_ARGS = "--debug=-stdout --cache=16"
        self.ns["_arm_backup"](job, "/dest")
        self.assertEqual(self.fake.commands[0][2:4], ["--debug=-stdout", "--cache=16"])

    def test_hash_check_failures_are_reported(self) -> None:
        self.fake.backup_messages = [
            "Backup done but 3 files failed hash check",
            "Backup done.",
        ]
        self.assertEqual(
            self.ns["_arm_backup"](make_job(), "/dest"),
            ["Backup done but 3 files failed hash check"],
        )

    def test_a_clean_backup_reports_nothing(self) -> None:
        self.assertEqual(self.ns["_arm_backup"](make_job(), "/dest"), [])


class BluRay(Base):
    def problems(self) -> list[str]:
        return self.ns["_arm_bluray_problems"](str(self.raw))

    def test_every_clip_at_its_declared_size_is_complete(self) -> None:
        write_clip(self.raw, "00000", 1000, size=1000 * PACKET)
        write_clip(self.raw, "00001", 1, size=PACKET)
        self.assertEqual(self.problems(), [])

    def test_a_stream_one_byte_short_is_incomplete(self) -> None:
        write_clip(self.raw, "00000", 1000, size=1000 * PACKET)
        write_clip(self.raw, "00001", 1000, size=1000 * PACKET - 1)
        self.assertEqual(
            self.problems(),
            [f"STREAM/00001.m2ts is {1000 * PACKET - 1} bytes of {1000 * PACKET}"],
        )

    def test_a_missing_stream_is_incomplete(self) -> None:
        # How the seven 2024 backups D16 found lack their films.
        write_clip(self.raw, "00000", 1000, size=1000 * PACKET)
        write_clip(self.raw, "00800", 50_000_000, size=None)
        self.assertEqual(self.problems(), ["STREAM/00800.m2ts is missing"])

    def test_no_clip_info_is_incomplete(self) -> None:
        self.assertEqual(self.problems(), ["BDMV/CLIPINF is missing"])
        (self.raw / "BDMV" / "CLIPINF").mkdir(parents=True)
        self.assertEqual(self.problems(), ["BDMV/CLIPINF holds no clips"])

    def test_a_truncated_clip_info_is_incomplete(self) -> None:
        write_clip(self.raw, "00000", 1, size=PACKET)
        (self.raw / "BDMV" / "CLIPINF" / "00000.clpi").write_bytes(b"HDMV0200")
        self.assertEqual(self.problems(), ["CLIPINF/00000.clpi is too short to read"])


class Iso(Base):
    def iso(self) -> str:
        return str(self.raw / "disc.iso")

    def test_exactly_the_declared_size_is_complete(self) -> None:
        write_iso(self.iso(), 2_000_000)
        self.assertEqual(self.ns["_arm_iso_problems"](self.iso()), [])

    def test_one_byte_short_is_incomplete(self) -> None:
        write_iso(self.iso(), 2_000_000, size=2_000_000 * SECTOR - 1)
        self.assertEqual(
            self.ns["_arm_iso_problems"](self.iso()),
            [f"disc.iso is {2_000_000 * SECTOR - 1} bytes of {2_000_000 * SECTOR}"],
        )

    def test_missing_is_incomplete(self) -> None:
        self.assertEqual(
            self.ns["_arm_iso_problems"](self.iso()), ["disc.iso is missing"]
        )

    def test_an_image_without_a_volume_descriptor_is_incomplete(self) -> None:
        # Cut off before sector 16, or not a disc image at all.
        Path(self.iso()).write_bytes(b"\0" * (16 * SECTOR))
        self.assertEqual(
            self.ns["_arm_iso_problems"](self.iso()),
            ["disc.iso has no ISO 9660 volume descriptor"],
        )


class Dvd(Base):
    BLOCKS = 3_000_000

    def setUp(self) -> None:
        super().setUp()
        self.fake.backup = lambda dest: write_iso(dest, self.BLOCKS)

    def backup_dvd(self) -> str:
        # As the whole-disc route does: recorded, then backed up.
        self.ns["_arm_record_raw_copy"](make_job(), str(self.raw))
        return self.ns["_arm_backup_dvd"](make_job(), str(self.raw))

    def test_the_image_is_named_after_its_folder(self) -> None:
        # Given a folder, MakeMKV refuses a DVD backup; it takes a file name.
        self.backup_dvd()
        iso = str(self.raw / "Pinky-and-the-Brain_179258877540.iso")
        self.assertEqual(self.fake.commands[0][0], "backup")
        self.assertEqual(self.fake.commands[0][-1], iso)
        self.assertTrue(Path(iso).is_file())

    def test_the_drive_is_read_once(self) -> None:
        # The backup is the one command that names the disc; the rest read the
        # image, with --noscan so MakeMKV does not probe the drive either.
        self.backup_dvd()
        verbs = [cmd[0] for cmd in self.fake.commands]
        self.assertEqual(verbs, ["backup", "info", "mkv"])
        iso = f"iso:{self.raw / 'Pinky-and-the-Brain_179258877540.iso'}"
        for cmd in self.fake.commands[1:]:
            self.assertIn("--noscan", cmd)
            self.assertIn(iso, cmd)
            self.assertFalse(
                [arg for arg in cmd if arg.startswith(("disc:", "dev:"))], cmd
            )

    def test_titles_go_to_their_own_folder_which_is_returned(self) -> None:
        # HandBrake scans the folder it is given and counts every file in it,
        # so the image stays one level up.
        titles = self.backup_dvd()
        self.assertEqual(titles, str(self.raw / "titles"))
        names = sorted(path.name for path in Path(titles).iterdir())
        self.assertEqual(names, ["A2_t01.mkv", "B1_t00.mkv"])
        mkv = self.fake.commands[2]
        self.assertEqual(mkv[mkv.index("all") + 1], titles)
        self.assertIn("--minlength=420", mkv)

    def test_makemkvs_track_rows_come_from_the_image(self) -> None:
        self.backup_dvd()
        # ARM's processor sees every message, as it would from the drive.
        # The disc, five attributes for each of two titles, and the end.
        self.assertEqual(len(TrackInfoProcessor.seen), 1 + 5 * 2 + 1)
        self.assertEqual(TrackInfoProcessor.seen[-1], "added")
        self.assertIn("--minlength=420", self.fake.commands[1])

    def test_a_complete_image_is_recorded_complete(self) -> None:
        self.backup_dvd()
        self.assertEqual(self.check(), {"sizes": "passed", "hashes": "passed"})
        iso = self.raw / "Pinky-and-the-Brain_179258877540.iso"
        self.assertEqual(self.record()["image"], str(iso))
        self.assertEqual(
            sorted(p.name for p in self.raw.iterdir()), [iso.name, "titles"]
        )

    def test_a_short_image_fails_before_anything_is_extracted(self) -> None:
        self.fake.backup = lambda dest: write_iso(
            dest, self.BLOCKS, size=self.BLOCKS * SECTOR - 1
        )
        with self.assertRaises(RipperError):
            self.backup_dvd()
        self.assertEqual([cmd[0] for cmd in self.fake.commands], ["backup"])
        self.assertEqual(self.check(), {"sizes": "failed", "hashes": "passed"})
        self.assertFalse((self.raw / "titles").exists())

    def test_hash_check_failures_fail_the_job(self) -> None:
        self.fake.backup_messages = ["Backup done but 1 files failed hash check"]
        with self.assertRaises(RipperError):
            self.backup_dvd()
        self.assertEqual(
            self.record()["problems"], ["Backup done but 1 files failed hash check"]
        )
        self.assertEqual(self.check(), {"sizes": "passed", "hashes": "failed"})

    def test_no_titles_extracted_fails_the_job(self) -> None:
        # The image is the archive and stays complete; the job still fails,
        # because nothing will be transcoded.
        self.fake.titles_saved = []
        with self.assertRaises(RipperError):
            self.backup_dvd()
        self.assertEqual(self.check(), {"sizes": "passed", "hashes": "passed"})

    def test_each_title_is_mapped_from_the_disc_to_handbrake(self) -> None:
        # HandBrake numbers by file name, so A2_t01 is its title 1 and B1_t00
        # its title 2, whatever MakeMKV's own numbering.
        titles = self.backup_dvd()
        self.assertEqual(
            self.record()["titles"],
            [
                {
                    "disc_title": 1,
                    "handbrake_title": 2,
                    "extracted": f"{titles}/B1_t00.mkv",
                },
                {
                    "disc_title": 4,
                    "handbrake_title": 1,
                    "extracted": f"{titles}/A2_t01.mkv",
                },
            ],
        )

    def test_handbrake_numbers_in_byte_order_not_alphabetical(self) -> None:
        # strcmp, as libhb's qsort uses: upper case sorts before lower.
        self.fake.listed = [
            (0, "02", "b_t00.mkv", "0:08:00"),
            (1, "03", "C_t01.mkv", "0:08:00"),
        ]
        self.fake.titles_saved = ["b_t00.mkv", "C_t01.mkv"]
        self.backup_dvd()
        numbers = {
            Path(t["extracted"]).name: t["handbrake_title"]
            for t in self.record()["titles"]
        }
        self.assertEqual(numbers, {"C_t01.mkv": 1, "b_t00.mkv": 2})

    def test_a_title_listed_but_not_saved_has_no_handbrake_number(self) -> None:
        # The ones after it move up, because HandBrake counts what is there.
        self.fake.titles_saved = ["B1_t00.mkv"]
        self.backup_dvd()
        saved, unsaved = self.record()["titles"]
        self.assertEqual((saved["disc_title"], saved["handbrake_title"]), (1, 1))
        # Never transcoded, and nothing to point at.
        self.assertEqual(
            unsaved,
            {
                "disc_title": 4,
                "handbrake_title": None,
                "transcode": None,
                "reason": "not_extracted",
            },
        )

    def test_a_reencode_extracts_again_from_the_image_into_its_own_folder(
        self,
    ) -> None:
        # As reencode.py does: the image listed and extracted at today's
        # MINLENGTH into a folder beside titles/, and the record's titles
        # pointed at it, with the drive untouched and ARM's track rows alone.
        self.backup_dvd()
        self.fake.commands.clear()
        seen = len(TrackInfoProcessor.seen)
        iso = str(self.raw / "Pinky-and-the-Brain_179258877540.iso")
        fresh = self.raw / "titles-17970"
        fresh.mkdir()
        job = make_job(config=types.SimpleNamespace(MINLENGTH="60", MKV_ARGS=""))
        info = self.ns["_arm_dvd_info"](job, iso)
        returned = self.ns["_arm_extract_dvd"](job, iso, str(fresh), info)
        self.assertEqual(returned, str(fresh))
        self.assertEqual([cmd[0] for cmd in self.fake.commands], ["info", "mkv"])
        for cmd in self.fake.commands:
            self.assertIn("--minlength=60", cmd)
            self.assertIn(f"iso:{iso}", cmd)
        self.assertEqual(len(TrackInfoProcessor.seen), seen)
        self.assertEqual(
            [t["extracted"] for t in self.record()["titles"]],
            [f"{fresh}/B1_t00.mkv", f"{fresh}/A2_t01.mkv"],
        )
        self.assertEqual(
            sorted(p.name for p in (self.raw / "titles").iterdir()),
            ["A2_t01.mkv", "B1_t00.mkv"],
            "the rip's titles/ is left as it was",
        )

    def test_a_title_of_stills_is_recorded_as_needing_no_transcode(self) -> None:
        # Duel's disc title 6: 22 cells of a stills gallery, of which MakeMKV
        # keeps 21, and an MKV of 21 frames, 0.7 s.
        self.fake.cells[1] = "21"
        self.probe.durations["A2_t01.mkv"] = 0.7
        titles = self.backup_dvd()
        _, stills = self.record()["titles"]
        self.assertEqual(
            stills,
            {
                "disc_title": 4,
                "handbrake_title": 1,
                "extracted": f"{titles}/A2_t01.mkv",
                "transcode": None,
                "reason": "stills",
            },
        )

    def test_a_frame_a_cell_is_stills_and_more_is_video(self) -> None:
        # 21 cells hold 0.84 s of stills at PAL's 25 frames a second.
        self.fake.cells[1] = "21"
        self.probe.durations["A2_t01.mkv"] = 0.85
        self.backup_dvd()
        _, title = self.record()["titles"]
        self.assertNotIn("reason", title)

    def test_a_title_whose_mkv_cannot_be_read_is_taken_as_video(self) -> None:
        del self.probe.durations["A2_t01.mkv"]
        self.backup_dvd()
        _, title = self.record()["titles"]
        self.assertNotIn("reason", title)

    def test_a_title_listed_without_its_cells_is_taken_as_video(self) -> None:
        del self.fake.cells[1]
        self.probe.durations["A2_t01.mkv"] = 0.03
        self.backup_dvd()
        _, title = self.record()["titles"]
        self.assertNotIn("reason", title)
        self.assertEqual(len(self.probe.commands), 1, "only the title with cells")

    def test_the_record_has_no_titles_until_they_are_extracted(self) -> None:
        self.fake.backup = lambda dest: write_iso(
            dest, self.BLOCKS, size=self.BLOCKS * SECTOR - 1
        )
        with self.assertRaises(RipperError):
            self.backup_dvd()
        self.assertNotIn("titles", self.record())


class Query(list):
    """ARM's `job.tracks`, as far as the record queries it."""

    def filter_by(self, **criteria: object) -> "Query":
        return Query(
            t for t in self if all(getattr(t, k) == v for k, v in criteria.items())
        )

    def first(self) -> object:
        return self[0] if self else None


class RawCopy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.completed = Path(self.tmp.name, "completed", "Robin-Hood (2010)")
        (self.completed / "extras").mkdir(parents=True)
        self.moved: list[tuple] = []
        self.db = arm_db(self, timeout=0.05)
        self.utils = raw_copy(self.db, move_files=self.move_files)
        self.job = types.SimpleNamespace(
            job_id=87,
            path=str(self.completed),
            video_type="movie",
            config=types.SimpleNamespace(EXTRAS_SUB="extras"),
            tracks=Query(
                types.SimpleNamespace(source=s, filename=f, track_number=n)
                for s, f, n in (
                    ("MakeMKV", "ROBIN HOOD-E1_t00.mkv", "0"),
                    ("HandBrake", "title_3.mkv", "3"),
                    ("HandBrake", "title_4.mkv", "4"),
                )
            ),
        )
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def move_files(self, base_path, filename, job, is_main_feature=False):  # noqa: ANN001, ANN201, FBT002
        """ARM's move_files, placing the file as ARM's own does."""
        self.moved.append((base_path, filename, is_main_feature))
        folder = self.completed if is_main_feature else self.completed / "extras"
        if job.video_type == "series":
            folder = self.completed
        (folder / filename).write_bytes(b"")
        return str(self.completed)

    def record(self) -> dict | None:
        return self.utils._arm_raw_copy(self.job)  # noqa: SLF001

    def titled(self) -> None:
        """Record titles 3 and 4, as extraction or the scan would."""
        titles = [{"disc_title": n, "handbrake_title": n} for n in (3, 4)]
        self.utils._arm_save_raw_copy(self.job, titles=titles)  # noqa: SLF001

    def transcodes(self) -> dict:
        return {
            t["handbrake_title"]: t["transcode"]
            for t in self.record()["titles"]
            if "transcode" in t
        }

    def test_nothing_is_recorded_until_something_is_saved(self) -> None:
        self.assertIsNone(self.record())

    def test_fields_are_merged_into_one_document_and_committed(self) -> None:
        self.utils._arm_save_raw_copy(self.job, folder="/root/video/raw/X")  # noqa: SLF001
        self.utils._arm_save_raw_copy(self.job, image="/root/video/raw/X/X.iso")  # noqa: SLF001
        self.assertEqual(
            self.record(),
            {
                "schema": 1,
                "folder": "/root/video/raw/X",
                "image": "/root/video/raw/X/X.iso",
            },
        )
        # Committed, so the exporter, on a connection of its own, reads it.
        rows = committed(self.db, "SELECT job_id, document FROM reelbarrow_raw_copy")
        self.assertEqual([(n, json.loads(d)) for n, d in rows], [(87, self.record())])

    def test_the_table_declares_no_foreign_key(self) -> None:
        # ARM's migrations rebuild `job`, which a key to it would trip over.
        self.utils._arm_save_raw_copy(self.job)  # noqa: SLF001
        keys = committed(self.db, "PRAGMA foreign_key_list(reelbarrow_raw_copy)")
        self.assertEqual(keys, [])

    def test_a_movies_transcodes_are_recorded_where_arm_put_them(self) -> None:
        self.titled()
        self.utils.move_files("/root/video/transcode/x", "title_3.mkv", self.job, True)  # noqa: FBT003
        self.utils.move_files("/root/video/transcode/x", "title_4.mkv", self.job, False)  # noqa: FBT003
        self.assertEqual(
            self.transcodes(),
            {
                3: str(self.completed / "title_3.mkv"),
                4: str(self.completed / "extras" / "title_4.mkv"),
            },
        )
        self.assertEqual(
            self.record()["titles"][0],
            {
                "disc_title": 3,
                "handbrake_title": 3,
                "transcode": str(self.completed / "title_3.mkv"),
                "reason": None,
            },
        )
        self.assertEqual(len(self.moved), 2)

    def test_a_transcode_of_no_recorded_title_is_not_recorded(self) -> None:
        self.utils._arm_save_raw_copy(self.job)  # noqa: SLF001
        result = self.utils.move_files("/t", "title_3.mkv", self.job, True)  # noqa: FBT003
        self.assertEqual(result, str(self.completed))
        self.assertNotIn("titles", self.record())

    def test_a_series_transcodes_are_recorded_in_its_folder(self) -> None:
        self.job.video_type = "series"
        self.titled()
        self.utils.move_files("/t", "title_4.mkv", self.job, False)  # noqa: FBT003
        self.assertEqual(self.transcodes(), {4: str(self.completed / "title_4.mkv")})

    def test_a_file_not_where_arm_put_it_is_not_recorded(self) -> None:
        self.titled()
        self.move_files = lambda *_args, **_kw: None
        utils = raw_copy(self.db, move_files=self.move_files)
        utils.move_files("/t", "title_3.mkv", self.job, True)  # noqa: FBT003
        self.assertEqual(self.transcodes(), {})

    def test_a_file_no_handbrake_track_names_is_no_transcode(self) -> None:
        self.titled()
        self.utils.move_files("/t", "ROBIN HOOD-E1_t00.mkv", self.job, True)  # noqa: FBT003
        self.assertEqual(self.transcodes(), {})

    def test_no_record_leaves_the_move_alone(self) -> None:
        result = self.utils.move_files("/t", "title_3.mkv", self.job, True)  # noqa: FBT003
        self.assertEqual(result, str(self.completed))
        self.assertIsNone(self.record())

    def test_a_locked_database_leaves_the_move_alone_and_the_session_usable(
        self,
    ) -> None:
        # Another process holding ARM's database past the session's timeout.
        self.titled()
        with contextlib.closing(sqlite3.connect(self.db.path)) as other:
            other.execute("BEGIN EXCLUSIVE")
            result = self.utils.move_files("/t", "title_3.mkv", self.job, True)  # noqa: FBT003
            other.rollback()
        self.assertEqual(result, str(self.completed))
        self.assertEqual(self.transcodes(), {})
        # Rolled back, so ARM's next write through the session goes through.
        self.utils.move_files("/t", "title_4.mkv", self.job, False)  # noqa: FBT003
        self.assertEqual(list(self.transcodes()), [4])

    def test_it_loads_into_a_utils_without_move_files(self) -> None:
        utils = raw_copy(arm_db(self))
        self.assertFalse(hasattr(utils, "move_files"))
        utils._arm_save_raw_copy(self.job, folder="f")  # noqa: SLF001
        self.assertEqual(utils._arm_raw_copy(self.job)["folder"], "f")  # noqa: SLF001


class ContentHash(unittest.TestCase):
    """TheDiscDB's content hash of a mounted disc.

    Checked against the examples optical-disc-manifest v1 publishes,
    examples/v1/{dvd,blu-ray}/basic.json.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.mnt = Path(self.tmp.name)
        self.utils = raw_copy(arm_db(self))
        logging.disable(logging.CRITICAL)

    def tearDown(self) -> None:
        logging.disable(logging.NOTSET)
        self.tmp.cleanup()

    def files(self, folder: str, sizes: dict[str, int]) -> None:
        # Sparse, so a gigabyte VOB costs nothing.
        path = self.mnt / folder
        path.mkdir(parents=True, exist_ok=True)
        for name, size in sizes.items():
            with (path / name).open("wb") as f:
                f.truncate(size)

    def content_hash(self) -> str | None:
        return self.utils._arm_content_hash(str(self.mnt))  # noqa: SLF001

    def test_a_dvd_hashes_as_the_specifications_example(self) -> None:
        self.files(
            "VIDEO_TS",
            {"VIDEO_TS.IFO": 16384, "VTS_01_0.IFO": 65536, "VTS_01_1.VOB": 1073709056},
        )
        self.assertEqual(self.content_hash(), "6EA135E733DB603765376D13F02A2D9D")

    def test_a_bluray_hashes_as_the_specifications_example(self) -> None:
        self.files("BDMV/STREAM", {"01000.m2ts": 27027738624})
        self.files("BDMV/PLAYLIST", {"00800.mpls": 298})
        self.files("AACS", {"Unit_Key_RO.inf": 524288})
        self.assertEqual(self.content_hash(), "0633802636ACA37258C27FBDAEB527A6")

    def test_only_a_dvds_vobs_ifos_and_bups_count(self) -> None:
        self.files(
            "VIDEO_TS",
            {"VIDEO_TS.IFO": 16384, "VTS_01_0.IFO": 65536, "VTS_01_1.VOB": 1073709056},
        )
        self.files("VIDEO_TS", {"VIDEO_TS.NFO": 12})
        self.files("AUDIO_TS", {"AUDIO_TS.IFO": 99})
        self.assertEqual(self.content_hash(), "6EA135E733DB603765376D13F02A2D9D")

    def test_a_dvds_names_are_ordered_uppercase(self) -> None:
        # Mounted in mixed case, as a disc's may be. Keyed as they were, "VTS"
        # (0x56) would sort before "vid" (0x76); uppercase, as on the disc's
        # own record and as reelbarrow keys them, VIDEO_TS.IFO comes first.
        self.files("VIDEO_TS", {"VTS_01_1.VOB": 2, "video_ts.ifo": 1})
        expected = hashlib.md5(struct.pack("<qq", 1, 2)).hexdigest().upper()  # noqa: S324
        self.assertEqual(self.content_hash(), expected)

    def test_a_disc_with_neither_structure_has_none(self) -> None:
        self.files("DATA", {"file.bin": 1})
        self.assertIsNone(self.content_hash())

    def test_an_unreadable_disc_leaves_the_job_unhashed(self) -> None:
        job = make_job(mountpoint=str(self.mnt / "gone"))
        self.utils.arm_identify_content_hash(job)
        self.assertEqual(self.utils.arm_disc_identity(job), {})


if __name__ == "__main__":
    unittest.main()
