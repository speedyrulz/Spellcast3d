"""A whole project as one zip: a backup made (pack) and a backup opened as a project of its own (unpack). The routes,
and what keeps the project still meanwhile, are in ziproutes.py; the page's dialog is static/js/shell/backup.js.

The zip holds <project name>/project.json and <project name>/props/..., so that it can be unpacked into projects/ by
hand as well. Left out are the deleted props, the tools' scratch files, the converted files a save keeps and what a
crash left half written - never a file a prop's entry names.

A backup is whole or there is none: it is written under a name of its own in the exports folder (_PART) and gets its
real one in one rename, once every file in it has proved unchanged since it was listed. An opened one is unpacked into
a hidden folder of projects/ (_IMPORT) and becomes a project in one rename. What a crash leaves of either goes at the
next start (sweep), by these names alone.

A backup is somebody else's file until it has been checked. Nothing in it is trusted to be what it says: every name in
it and every path in its project.json goes by one strict rule on every system (projectpaths.is_safe), its size is
counted against the disk before anything is written and again while it is, and a file is only ever made new, in a
folder made for it.
"""

from __future__ import annotations

import datetime
import io
import json
import logging
import os
import re
import secrets
import shutil
import stat
import struct
import threading
import time
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Callable, Iterable

from . import __version__, floor, projectpaths, projects
from .exports import CACHE_FOLDER
from .projects import (DELETED_RECORD, MAX_PROJECT_NAME, PROJECT_FILE, PROP_ID_RE, ProjectError, ProjectStore,
                       check_height, check_placement, safe_name)
from .propcopy import _DISK_FULL, _left_out, _listed, _size, _without_viewer
from .settings import atomic_write_json
from .space import _is_link, _long, _own_folder, _rename

log = logging.getLogger(__name__)

# Unfinished work of this module, and nothing else, has these names (sweep deletes by them).
_PART = re.compile(r"\.backup-[0-9a-f]{12}\.part")          # a file in the exports folder
_IMPORT = re.compile(r"\.import-[0-9a-f]{12}")              # a folder in the projects folder

PROPS = "props"
THUMBS = "thumbs/"                  # in a prop's folder: small pictures the page draws by itself, and draws again
CHUNK = 1024 ** 2                   # read and written at once: a cancel waits for one of these at most
SYNC = 256 * 1024 ** 2              # ... and for what the disk still has to write of these
MAX_FILES = 200_000                 # files in a backup
MAX_PROPS = 10_000                  # props in one
MAX_NESTED = 50                     # lists and entries of project.json in each other (the page's answers: 254)
MAX_INDEX = 64 * 1024 ** 2          # bytes of a zip's list of files, read into memory whole
MAX_PROJECT_FILE = 64 * 1024 ** 2   # bytes of project.json, likewise
MAX_PATH = 259                      # characters of a path on Windows without its long paths
BLOCK = 4096                        # what a small file takes on the disk
SPARE = 64 * 1024 ** 2              # bytes that stay free: the project files of the others are still saved
PATIENCE = 20                       # times what is finished is moved into its place, half a second apart
# Packed as they are: another packing gains nothing and takes minutes.
STORED = frozenset({".png", ".jpg", ".jpeg", ".webp", ".npz"})

CHANGED = "The project changed while it was backed up, so no zip file was made. Back it up again."
LINKED = ("A part of this project (\"{}\") is a link to another place, so Spellcast3D cannot back up all of it. "
          "Put the real files there, then try again.")
NOT_A_ZIP = "This file is not a zip file that can be opened. It may be damaged or not downloaded to the end."
DAMAGED = ("This backup is damaged: \"{}\" in it cannot be read. Copy or download the zip file again, or use an "
           "older backup.")
DAMAGED_LIST = "This backup is damaged. Copy or download the zip file again, or use an older backup."
NO_PROJECT = ("This zip holds no Spellcast3D project: there is no project.json in it, or in the one folder it holds. "
              "Choose a zip that \"Back up as a zip\" made, or one of a project's folder.")
TWO_PROJECTS = ("This zip holds more than one project, and a backup is opened one project at a time. Unpack it and put "
                "the project folders you want into Spellcast3D's projects folder.")
ENCRYPTED = ("This zip is protected with a password. Unpack it yourself, then put the project's folder into "
             "Spellcast3D's projects folder.")
OTHER_PACKING = ("This zip is packed in a way Spellcast3D cannot read (Windows does so with files over 2 GB). Unpack "
                 "it yourself, then put the project's folder into Spellcast3D's projects folder.")
NOT_A_PROJECT = "The project.json in this zip is damaged, or it is not one of a Spellcast3D project."
UNSAFE = ("This zip was not opened, because it holds something no backup of Spellcast3D has: {}. Only open backups of "
          "people you trust.")


class Cancelled(Exception):
    """The artist (or the hub, closing) stopped it."""


@dataclass
class Transfer:
    """One backup made or opened, as GET /api/transfer tells of it."""
    kind: str                                   # "backup" | "open"
    project: str = ""                           # the project backed up
    id: str = field(default_factory=lambda: secrets.token_hex(6))
    state: str = "running"                      # "done" | "failed" | "cancelled"
    phase: str = "checking"                     # "packing" | "unpacking"
    done: int = 0                               # bytes
    total: int = 0
    error: str | None = None
    result: dict[str, Any] | None = None
    stopped: threading.Event = field(default_factory=threading.Event)

    def check(self) -> None:
        if self.stopped.is_set():
            raise Cancelled

    def add(self, size: int) -> None:
        self.done = min(self.done + size, self.total)       # (a small picture of the page's can have grown meanwhile)

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in ("id", "kind", "project", "state", "phase", "done", "total", "error",
                                                    "result")}


def sweep(store: ProjectStore) -> int:
    """Removes what a backup half made or half opened left when the hub was closed or crashed -> how many. For the
    hub's start, and before another one: only while none runs."""
    removed = 0
    for folder, names, gone in ((store.exports, _PART, _delete_file), (store.root, _IMPORT, _delete_folder)):
        try:
            entries = [entry for entry in folder.iterdir() if names.fullmatch(entry.name)]
        except OSError:
            continue        # (no such folder yet)
        for entry in entries:
            if gone(entry):
                removed += 1
            else:
                log.info("Could not remove %s, left of an unfinished backup, yet", entry)
    if removed:
        log.info("Removed %d leftover(s) of unfinished backups", removed)
    return removed


def _patiently(move: Callable[[], Any], check: Callable[[], None]) -> Any:
    """move(), the last step of minutes of work, tried again for a while: an antivirus may still be reading what was
    just written, and Windows then moves nothing."""
    for left in reversed(range(PATIENCE)):
        check()
        try:
            return move()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.5)
    return None


def _delete_file(path: Path) -> bool:
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return False
        os.unlink(path)
    except OSError:
        return False
    return True


def _delete_folder(path: Path) -> bool:
    if not _own_folder(path):
        return False
    try:
        shutil.rmtree(_long(path), ignore_errors=True)
    except RecursionError:      # (folders in each other by the thousand: not a backup's, and no reason not to start)
        log.warning("%s is too deep to be removed", path)
    return not os.path.lexists(path)


# ---- a backup made ------------------------------------------------------------------------------------

@dataclass
class _Packed:
    """What goes into a backup, as it is at one moment."""
    raw: bytes                                  # project.json
    data: dict[str, Any]                        # ... as the hub reads it
    props: list[str]                            # the folders of props/, whether an entry has them or not
    files: dict[str, tuple[int, int]]           # "props/<id>/...": (size, time of its last change)

    @property
    def total(self) -> int:
        return sum(size for size, _time in self.files.values()) + len(self.raw)


class _Steady(io.BufferedWriter):
    """The zip being written: its bytes are on the disk every SYNC of them, not all at the end."""
    waiting = 0

    def write(self, data: Any, /) -> int:
        written = super().write(data)
        self.waiting += written
        if self.waiting >= SYNC:
            self.sync()
        return written

    def sync(self) -> None:
        self.flush()
        os.fsync(self.fileno())
        self.waiting = 0


def check_room(store: ProjectStore, project: str) -> None:
    """507 when the disk has no room for a backup of the project (404 no such project): asked before it begins."""
    try:
        _check_free(store, _look(store, project, lambda: None).total)
    except OSError as e:
        raise _pack_refused(e) from e


def _check_free(store: ProjectStore, needed: int) -> None:
    folder = store.exports
    while not folder.is_dir() and folder != folder.parent:
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    if needed + SPARE > free:
        raise ProjectError(f"There is not enough disk space for this backup: it can take up to {_size(needed)}, and "
                           f"{_size(free)} is free on the disk of the exports folder. Free some space, then try again.",
                           507)


def pack(store: ProjectStore, project: str, transfer: Transfer) -> dict[str, Any]:
    """The project packed into a new zip in the exports folder -> {"file", "path", "bytes"}. ProjectError or
    Cancelled otherwise, and then there is no zip. The caller keeps the project's files still. Blocking, for minutes."""
    transfer.check()
    sweep(store)
    part = store.exports / f".backup-{secrets.token_hex(6)}.part"
    try:
        found = _look(store, project, transfer.check)
        _check_free(store, found.total)
        name = _name_of(found.data)
        store.exports.mkdir(parents=True, exist_ok=True)
        transfer.total, transfer.phase = found.total, "packing"
        with _Steady(io.FileIO(_long(part), "x")) as out:
            members = _write_zip(out, store.project_dir(project), _folder_of(name), found, transfer)
            out.sync()
        _check_written(part, members)
        _check_unchanged(store, project, found)
        path = _free_file(store.exports, f"{name} {datetime.date.today():%Y-%m-%d}")
        size = os.stat(_long(part)).st_size
        _patiently(lambda: _rename(part, path), transfer.check)
    except OSError as e:
        log.warning("Could not back up %s: %s", project, e)
        raise _pack_refused(e) from e
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, ValueError, RuntimeError) as e:
        log.exception("Could not back up %s", project)
        raise ProjectError("The zip file could not be written whole, so there is no backup. Try again.", 500) from e
    finally:
        if os.path.lexists(_long(part)):        # (it has its real name when all went well)
            _delete_file(Path(_long(part)))
    log.info("Backed up %s: %s, %d files, %s", project, path, len(members), _size(size))
    return {"file": path.name, "path": str(path), "bytes": size}


def _name_of(data: dict[str, Any]) -> str:
    return safe_name(str(data["name"])) or data["id"]


def _folder_of(name: str) -> str:
    """The folder in the zip. (A project on Linux can have a name that is no folder's on Windows.)"""
    return name if projectpaths.is_safe(name) else f"_{name}"


def _look(store: ProjectStore, project: str, check: Callable[[], None]) -> _Packed:
    """What a backup of the project holds. ProjectError when it could not hold all of it."""
    root = store.project_dir(project)
    with store._lock:
        data = store._read(project)         # (a damaged file is put right by this, so it is read first)
        raw = (root / PROJECT_FILE).read_bytes()
    if _is_link(root / PROPS):
        raise ProjectError(LINKED.format(PROPS), 409)
    entries = {prop["id"]: prop for prop in data["props"]}
    # A folder no entry has can be the artist's newest prop, once a damaged project.json fell back on the one before
    # (space.py): it goes in as well.
    try:
        found = [entry for entry in os.listdir(_long(root / PROPS)) if PROP_ID_RE.fullmatch(entry)]
    except FileNotFoundError:
        found = []
    files: dict[str, tuple[int, int]] = {}
    for prop_id in sorted(found):
        check()
        folder = root / PROPS / prop_id
        if _is_link(folder):
            raise ProjectError(LINKED.format(f"{PROPS}/{prop_id}"), 409)
        folders, sizes = _listed(_long(folder))
        _check_links(folder, folders)
        listed = {name.replace(os.sep, "/") for name in sizes}
        listed |= _also_named(folder, listed, projectpaths.paths_in(entries.get(prop_id)))
        for name in sorted(listed):
            try:
                files[f"{PROPS}/{prop_id}/{name}"] = _stamp(folder, name)
            except FileNotFoundError:
                if not name.startswith(THUMBS):
                    raise ProjectError(CHANGED, 409) from None
    outer = _folder_of(_name_of(data))
    problem = _wrong_name((f"{outer}/{name}" for name in files), check)         # (as they are called in the zip)
    if problem:
        raise ProjectError(f"This project cannot be backed up: a backup with {problem} could not be opened again. "
                           f"Rename that file in the project's folder, then try again.", 409)
    if len(files) > MAX_FILES or len(raw) > MAX_PROJECT_FILE:
        raise ProjectError("This project has too many files for one backup. Copy its folder instead.", 409)
    return _Packed(raw, data, sorted(set(found) | set(entries)), files)


def _check_links(prop: Path, folders: list[str]) -> None:
    """409 for a link or junction in one of the prop's `folders`, which _listed passes over: named by an entry or not,
    a backup without what is behind it would not be whole."""
    for folder in folders:
        with os.scandir(_long(prop / folder)) as entries:
            for entry in entries:
                name = f"{folder}/{entry.name}".replace(os.sep, "/").lstrip("/")
                if _is_link(Path(entry.path)) and not _left_out(name, entry.name):
                    raise ProjectError(LINKED.format(_short(f"{PROPS}/{prop.name}/{name}")), 409)


def _also_named(folder: Path, listed: set[str], named: Iterable[str]) -> set[str]:
    """The files the prop's entry names that are there and not among the `listed`: one whose name looks like a file
    half written goes in too. 409 for one behind a link, which is not the project's to pack."""
    known, more = {_folded(name) for name in listed}, set()
    for path in named:
        name = path.replace("\\", "/")
        if not name or _folded(name) in known or not os.path.exists(_long(folder / name)):
            continue
        below = folder
        for part in name.split("/"):
            below /= part
            if _is_link(below):
                raise ProjectError(LINKED.format(f"{PROPS}/{folder.name}/{name}"), 409)
        if os.path.isfile(_long(folder / name)):
            more.add(name)
    return more


def _stamp(folder: Path, name: str) -> tuple[int, int]:
    about = os.lstat(_long(folder / name))
    return about.st_size, about.st_mtime_ns


def _write_zip(out: IO[bytes], root: Path, name: str, found: _Packed, transfer: Transfer) -> dict[str, int]:
    """-> what is in the zip: {name in it: size}."""
    members: dict[str, int] = {}
    # strict_timestamps: a file dated before 1980, which a zip cannot say, is packed all the same.
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True, strict_timestamps=False) as archive:
        archive.comment = f"Spellcast3D {__version__}".encode()
        for prop_id in found.props:             # (a draft's folder is empty, and there all the same)
            folder = zipfile.ZipInfo(f"{name}/{PROPS}/{prop_id}/", datetime.datetime.now().timetuple()[:6])
            folder.external_attr = (0o40755 << 16) | 0x10
            archive.writestr(folder, b"")
        gone = set()
        for file, (size, _time) in found.files.items():
            transfer.check()
            drawn = file.split("/", 2)[2].startswith(THUMBS)
            if drawn:           # the page may be drawing it anew right now, also as a picture of another kind
                try:
                    with open(_long(root / file), "rb") as src:
                        picture = src.read()
                except OSError:
                    gone.add(file)
                    continue
                written = _write_file(archive, f"{name}/{file}", io.BytesIO(picture), transfer)
            else:
                try:
                    with open(_long(root / file), "rb") as src:
                        written = _write_file(archive, f"{name}/{file}", src, transfer)
                except FileNotFoundError:
                    raise ProjectError(CHANGED, 409) from None
                if written != size:
                    raise ProjectError(CHANGED, 409)
            members[f"{name}/{file}"] = written
        raw = _project_file(found, gone)
        members[f"{name}/{PROJECT_FILE}"] = _write_file(archive, f"{name}/{PROJECT_FILE}", io.BytesIO(raw), transfer)
    transfer.done = transfer.total
    return members


def _write_file(archive: zipfile.ZipFile, member: str, src: IO[bytes], transfer: Transfer) -> int:
    try:
        changed = datetime.datetime.fromtimestamp(os.fstat(src.fileno()).st_mtime)
    except (OSError, ValueError, OverflowError):        # (project.json from memory, or a date no calendar has)
        changed = datetime.datetime.now()
    info = zipfile.ZipInfo(member, changed.timetuple()[:6] if 1980 <= changed.year <= 2107 else (1980, 1, 1, 0, 0, 0))
    info.external_attr = 0o100644 << 16
    if os.path.splitext(member)[1].lower() in STORED:
        info.compress_type = zipfile.ZIP_STORED
    else:
        info.compress_type, info._compresslevel = zipfile.ZIP_DEFLATED, 1       # (a 3D model gains by it; more is slow)
    written = 0
    with archive.open(info, "w", force_zip64=True) as dst:      # (its size may be any)
        while chunk := src.read(CHUNK):
            transfer.check()
            dst.write(chunk)
            written += len(chunk)
            transfer.add(len(chunk))
    return written


def _project_file(found: _Packed, gone: set[str]) -> bytes:
    """project.json for the backup: as it is, but for the small pictures (`gone`) the zip has not, what names files
    outside the project (the hub does not follow it either) and the project's name, which is its folder's when somebody
    renamed that by hand. 409 when the backup could not be opened again with it."""
    data = json.loads(found.raw)
    outside: list[str] = []
    for prop in data["props"] if isinstance(data.get("props"), list) else []:
        outside += projectpaths.drop_unsafe(prop)
        thumbs = prop.get("thumbs") if isinstance(prop, dict) else None
        if gone and isinstance(thumbs, dict):
            prop["thumbs"] = {stage: thumb for stage, thumb in thumbs.items() if not isinstance(thumb, dict)
                              or f"{PROPS}/{prop.get('id')}/{thumb.get('path')}" not in gone}
    raw = found.raw
    if gone or outside or data.get("name") != found.data["name"]:
        data["name"] = found.data["name"]
        raw = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        _checked_project(raw)
    except ProjectError as e:
        raise ProjectError("This project's project.json holds something Spellcast3D did not write, and a backup with "
                           "it could not be opened again. Copy the project's folder instead.", 409) from e
    return raw


def _check_written(part: Path, members: dict[str, int]) -> None:
    """The zip on the disk lists every file that went into it, each with its size."""
    with zipfile.ZipFile(_long(part)) as archive:
        listed = {info.filename: info.file_size for info in archive.infolist() if not info.is_dir()}
    if listed != members:
        raise ProjectError("The zip file could not be written whole, so there is no backup. Try again.", 500)


def _check_unchanged(store: ProjectStore, project: str, found: _Packed) -> None:
    """409 when the project is not as it was listed: a file of it, or what an entry says its files are. (All that could
    change it is refused meanwhile, but not another program, nor a hub started twice.)"""
    now = {prop["id"]: prop for prop in store.get_project(project)["props"]}
    if any(prop["id"] not in now or _compared(now[prop["id"]]) != _compared(prop) for prop in found.data["props"]):
        raise ProjectError(CHANGED, 409)
    root = store.project_dir(project)
    for file, stamp in found.files.items():
        if file.split("/", 2)[2].startswith(THUMBS):
            continue
        try:
            same = _stamp(root, file) == stamp
        except FileNotFoundError:
            same = False
        if not same:
            raise ProjectError(CHANGED, 409)


def _compared(prop: dict[str, Any]) -> dict[str, Any]:
    """What of a prop's entry must be the same before and after: all but what the page changes by itself - the small
    pictures, the viewer it opens and the settings of the empty draft."""
    out = {**prop, "thumbs": None, "retopo": _without_viewer(prop["retopo"])}
    if prop["draft"]:
        out = {key: {**value, "settings": None} if isinstance(value, dict) and "settings" in value else value
               for key, value in out.items()}
    return out


def _free_file(folder: Path, stem: str) -> Path:
    path, number = folder / f"{stem}.zip", 2
    while os.path.lexists(path):
        path, number = folder / f"{stem} ({number}).zip", number + 1
    return path


def _disk_full(e: OSError) -> bool:
    return e.errno in _DISK_FULL or getattr(e, "winerror", None) in (39, 112)


def _pack_refused(e: OSError) -> ProjectError:
    if _disk_full(e):
        return ProjectError("The disk of the exports folder is full, so no zip file was made. Free some space, then "
                            "try again.", 507)
    return ProjectError(f"A file could not be read or written ({e.strerror or e}), so no zip file was made. Close any "
                        f"program that has a file of this project open, then try again.", 409)


# ---- a backup opened ----------------------------------------------------------------------------------

def unpack(store: ProjectStore, source: Path, transfer: Transfer) -> dict[str, Any]:
    """The project in the zip `source` becomes a project of its own -> {"project", "name", "wanted", "renamed"}.
    ProjectError or Cancelled otherwise, and then nothing of it is left. Blocking, for minutes."""
    transfer.check()
    sweep(store)
    staged = store.root / f".import-{secrets.token_hex(6)}"
    try:
        with _Bounded(io.FileIO(source)) as file, zipfile.ZipFile(file) as archive:
            project_file, files = _members(archive, transfer.check)
            data = _checked_project(_read_whole(archive, project_file))
            wanted = _wanted_name(data, source)
            _check_lengths(store, wanted, files)
            needed = sum(info.file_size for info in files.values())
            _check_space(store, needed + BLOCK * (len(files) + len(data["props"])))
            transfer.total, transfer.phase = needed, "unpacking"
            os.mkdir(_long(staged))
            for folder in (PROPS, *(f"{PROPS}/{prop['id']}" for prop in data["props"])):
                transfer.check()
                os.makedirs(_long(staged / folder), exist_ok=True)
            for name, info in files.items():
                transfer.check()
                target = _long(staged / name)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                _unpack_file(archive, info, target, transfer)
        answer = _patiently(lambda: _add(store, staged, data, wanted), transfer.check)
    except OSError as e:
        log.warning("Could not open the backup %s: %s", source, e)
        raise _unpack_refused(e) from e
    except _TooLong as e:
        raise ProjectError(DAMAGED_LIST) from e
    except NotImplementedError as e:            # (a zip of a later kind than Python reads)
        raise ProjectError(OTHER_PACKING) from e
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, RuntimeError, struct.error) as e:
        log.warning("Could not open the backup %s: %r", source, e)
        raise ProjectError(NOT_A_ZIP) from e
    finally:
        if os.path.lexists(_long(staged)):      # (it is a project when all went well)
            _delete_folder(staged)
    log.info("Opened the backup %s as %s", source, answer["project"])
    return answer


class _TooLong(Exception):
    """A zip's list of files is larger than any backup's."""


class _Bounded(io.BufferedReader):
    """The zip file. zipfile reads the list of its files into memory at once, however long the zip says it is."""

    def read(self, size: int | None = -1, /) -> bytes:
        if size is None or size < 0:
            size = max(0, os.fstat(self.fileno()).st_size - self.tell())
        if size > MAX_INDEX:
            raise _TooLong
        return super().read(size)


def _members(archive: zipfile.ZipFile, check: Callable[[], None]) -> tuple[zipfile.ZipInfo, dict[str, zipfile.ZipInfo]]:
    """(The zip's project.json, {name in the project's folder: each file of its props}), every name in the zip checked.
    What else is in it - deleted/, temp/, the saved versions of project.json, a file somebody put there - is left."""
    names: dict[str, zipfile.ZipInfo] = {}
    for count, info in enumerate(archive.infolist()):
        if count % 1000 == 0:
            check()
        # A zip made by hand can have "\\" in its names (Windows PowerShell's), which Linux takes for a letter.
        name = re.sub(r"^(\./)+", "", _name_in(info).replace("\\", "/"))
        if not name:
            continue
        if name.endswith("/"):
            if not projectpaths.is_safe(name[:-1]):
                raise _unsafe(name)
            continue
        if not projectpaths.is_safe(name):
            raise _unsafe(name)
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ProjectError(UNSAFE.format(f'"{_short(name)}", a link to another file'))
        if name in names:
            raise ProjectError(UNSAFE.format(f'"{_short(name)}" twice'))
        names[name] = info
    # (macOS packs notes of its own beside every file)
    roots = [name[:-len(PROJECT_FILE)] for name in names if name.count("/") <= 1 and not name.startswith("__MACOSX/")
             and name.split("/")[-1] == PROJECT_FILE]
    if len(roots) != 1:
        raise ProjectError(TWO_PROJECTS if roots else NO_PROJECT)
    (root,) = roots
    files = {name[len(root):]: info for name, info in names.items() if name.startswith(f"{root}{PROPS}/")}
    files = {name: info for name, info in files.items() if _wanted(name)}
    if len(files) > MAX_FILES:
        raise ProjectError(UNSAFE.format(f"more than {MAX_FILES:,} files"))
    problem = _wrong_name(files, check)
    if problem:
        raise ProjectError(UNSAFE.format(problem))
    project_file = names[root + PROJECT_FILE]
    if project_file.file_size > MAX_PROJECT_FILE:
        raise ProjectError(UNSAFE.format(f"a {PROJECT_FILE} of {_size(project_file.file_size)}"))
    for info in (project_file, *files.values()):
        if info.flag_bits & 0x41:               # (0x40: the stronger kind)
            raise ProjectError(ENCRYPTED)
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ProjectError(OTHER_PACKING)
    return project_file, files


def _name_in(info: zipfile.ZipInfo) -> str:
    """The file's name. One not marked as UTF-8 is by the rules of the year 1989 (cp437), but Linux's zip and macOS
    write UTF-8 without saying so."""
    name = info.orig_filename
    if info.flag_bits & 0x800 or name.isascii():
        return name
    try:
        return name.encode("cp437").decode("utf-8")
    except UnicodeError:
        return name


def _wanted(name: str) -> bool:
    """Whether "props/..." is a file of a prop: in a folder with a prop's name, and nothing made again anyway."""
    parts = name.split("/")
    return len(parts) > 2 and PROP_ID_RE.fullmatch(parts[1]) is not None \
        and parts[2] != CACHE_FOLDER and parts[2:] != [DELETED_RECORD]


def _wrong_name(names: Iterable[str], check: Callable[[], None]) -> str | None:
    """What is wrong with the names of a backup's files, for the artist, or None: one that is not safe on every system,
    or two that Windows takes for one."""
    files: dict[str, str] = {}
    for count, name in enumerate(names):
        if count % 1000 == 0:
            check()
        if "\\" in name or not projectpaths.is_safe(name):          # (Linux's "a\\b" is a folder and a file in a zip)
            return f'the file name "{_short(name)}"'
        folded = _folded(name)
        if folded in files:
            return f'both "{_short(files[folded])}" and "{_short(name)}", one name for Windows'
        files[folded] = name
    # (The folders are looked up one by one, never collected: there can be MAX_PARTS of them for every file.)
    before = ""
    for count, folded in enumerate(files):
        if count % 1000 == 0:
            check()
        folder = parent = folded.rpartition("/")[0]
        while folder and parent != before:
            if folder in files:
                return f'"{_short(files[folder])}" as a file and as a folder'
            folder = folder.rpartition("/")[0]
        before = parent
    return None


def _folded(name: str) -> str:
    """A name as Windows compares it: letter by letter in upper case ("\u00df" stays, unlike in str.upper)."""
    return "".join(upper if len(upper := letter.upper()) == 1 else letter for letter in name)


def _short(name: str) -> str:
    """A name from the zip, fit to be shown: a screenful of it at most, and no control characters."""
    shown = "".join(c if c.isprintable() else "?" for c in name)
    return shown if len(shown) <= 80 else f"{shown[:40]}...{shown[-35:]}"


def _unsafe(name: str) -> ProjectError:
    return ProjectError(UNSAFE.format(f'the file name "{_short(name)}"'))


def _read_whole(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    try:
        with archive.open(info) as src:
            raw = src.read(MAX_PROJECT_FILE + 1)
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError) as e:
        raise ProjectError(DAMAGED.format(PROJECT_FILE)) from e
    if len(raw) != info.file_size:
        raise ProjectError(DAMAGED.format(PROJECT_FILE))
    return raw


def _checked_project(raw: bytes) -> dict[str, Any]:
    """The backup's project.json as the opened project gets it. ProjectError when the hub could not read it, or when it
    names a file outside its own folder."""
    try:
        data = projects._parse_project(raw)
        _check_nested(data)
        _check_plain(data)
        entries = data.get("props") if isinstance(data.get("props"), list) else []
        if len(entries) > MAX_PROPS:
            raise ProjectError(UNSAFE.format(f"more than {MAX_PROPS:,} props"))
        outside = [path for prop in projects._copy(data)["props"] for path in projectpaths.drop_unsafe(prop)] \
            if entries else []
        if outside:
            raise _unsafe(outside[0])
        data["props"] = [_checked_prop(prop) for prop in entries
                         if isinstance(prop, dict) and PROP_ID_RE.fullmatch(str(prop.get("id", "")))]
        data.pop(floor.KEY, None)           # (what can be put back, of the other PC)
        # The hub reads it now as it will then: what goes wrong with it does so here, and in words.
        read = projects._normalize(projects._copy(data), "Backup")
        projects._is_empty(read)
        _check_plain(read)
        if not all(isinstance(read[key], str) for key in ("name", "created", "updated")):
            raise ValueError("a date or the name is no text")
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as e:
        log.warning("The backup's %s cannot be read: %r", PROJECT_FILE, e)
        raise ProjectError(NOT_A_PROJECT) from e
    return data


def _check_nested(data: Any) -> None:
    """ValueError when lists and entries are in each other deeper than the page can be sent them."""
    level = [data]
    for _ in range(MAX_NESTED):
        level = [held for value in level if isinstance(value, (dict, list))
                 for held in (value.values() if isinstance(value, dict) else value)]
        if not level:
            return
    raise ValueError("too many lists and entries in each other")


def _check_plain(data: dict[str, Any]) -> None:
    """ValueError when the data cannot be written to a file or sent to the page (half a letter in a text)."""
    json.dumps(data, ensure_ascii=False).encode("utf-8")


def _checked_prop(prop: dict[str, Any]) -> dict[str, Any]:
    """A prop's entry without what is no use here - the viewer open on it on the other PC - and with a place and a
    height the page could have set (they go into the saved files)."""
    if not isinstance(prop.get("name", ""), str) or not isinstance(prop.get("created", ""), str):
        raise ValueError("a prop's name or date is no text")
    if isinstance(prop.get("retopo"), dict):
        prop["retopo"] = {**_without_viewer(prop["retopo"]), "session_id": None}
    for key, check in (("placement", check_placement), ("height_m", check_height)):
        if key in prop:
            try:
                prop[key] = check(prop[key])
            except ProjectError:
                log.warning("The %s of the prop %s in the backup is not right, and is left out", key, prop["id"])
                prop[key] = None
    return prop


def _wanted_name(data: dict[str, Any], source: Path) -> str:
    """The name the project had. One that never got a name takes the zip's."""
    name = data.get("name") if data.get("untitled") is not True and isinstance(data.get("name"), str) else ""
    return safe_name(name) or safe_name(unicodedata.normalize("NFC", source.stem)) or "Backup"


def _check_lengths(store: ProjectStore, name: str, files: Iterable[str]) -> None:
    """On Windows without its long paths, the tools cannot open a file whose path gets longer than MAX_PATH."""
    if os.name != "nt" or _long_paths():
        return
    longest = max(files, key=len, default="")
    if len(os.path.abspath(store.root / f"{name} (99)" / longest)) > MAX_PATH:
        raise ProjectError(f"Files of this backup would get paths too long for Windows here (over {MAX_PATH} "
                           f"characters). Move the Spellcast3D folder to a short path such as C:\\Spellcast3D, then "
                           f"open the backup again.")


def _long_paths() -> bool:
    from .install.preflight import _long_paths_enabled

    return _long_paths_enabled()


def _check_space(store: ProjectStore, needed: int) -> None:
    store.root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(store.root).free
    if needed + SPARE > free:
        raise ProjectError(f"There is not enough disk space to open this backup: its files take {_size(needed)}, and "
                           f"{_size(free)} is free on the disk your projects are on. Free some space, then try again.",
                           507)


def _unpack_file(archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: str, transfer: Transfer) -> None:
    """One file of the zip as the new file `target`: exactly as long as the zip says, or none."""
    left = info.file_size
    try:
        with archive.open(info) as src, open(target, "xb") as out:
            while chunk := src.read(CHUNK):         # (its checksum is compared at the end)
                transfer.check()
                left -= len(chunk)
                if left < 0:
                    break
                out.write(chunk)
                transfer.add(len(chunk))
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, RuntimeError) as e:
        log.warning("%s in the backup cannot be read: %r", info.filename, e)
        raise ProjectError(DAMAGED.format(_short(info.filename))) from e
    if left:
        raise ProjectError(DAMAGED.format(_short(info.filename)))


def _add(store: ProjectStore, staged: Path, data: dict[str, Any], wanted: str) -> dict[str, Any]:
    """The unpacked folder becomes a project, under its name or the first free one after it: "Tavern (2)"."""
    with store._lock:
        taken = {_folded(entry) for entry in os.listdir(store.root)}
        name, number = wanted, 2
        while _folded(name) in taken:
            end = f" ({number})"
            name, number = f"{wanted[:MAX_PROJECT_NAME - len(end)].rstrip(' .')}{end}", number + 1
        data["name"] = name
        if "untitled" in data:
            data["untitled"] = False
        atomic_write_json(Path(_long(staged)) / PROJECT_FILE, data, durable=True)
        os.rename(staged, store.root / name)
        store._cache.pop(name, None)
    return {"project": name, "name": name, "wanted": wanted, "renamed": name != wanted}


def _unpack_refused(e: OSError) -> ProjectError:
    if _disk_full(e):
        return ProjectError("The disk your projects are on is full, so the backup was not opened. Free some space, "
                            "then try again.", 507)
    return ProjectError(f"The backup could not be opened ({e.strerror or e}). Check that the zip file is still there "
                        f"and that no other program uses it, then try again.", 409)
