"""The disk space of a project, and the only code that removes an artist's work for good: what each prop uses
(usage), deleted props removed from the project's deleted/ (remove_deleted) and the converted files a save keeps
(clear_export_cache). The routes are in projectroutes.py, the page's dialog in static/js/shell/space.js. Nothing here
runs by itself: every removal is one the artist asked for.

What can be removed is a folder of deleted/ with a name delete_prop or _set_aside_orphan gave it (_FOLDER), and the
export_cache/ of a prop in the props list - nothing else, whatever a request names. A link or a junction is never
followed, neither to remove nor to measure: what it leads to is not the project's. A folder in props/ that no prop owns
is counted (usage's "other") and never offered: once a damaged project.json fell back on its backup, it can be the
artist's newest prop.

A deleted prop goes in two steps. First its folder gets a leftover's name (ORPHAN_SUFFIX) in one rename: a file that is
open in another program refuses that on Windows, and then nothing has changed. Only then are its files deleted. When
that stops halfway (a file opened meanwhile, the hub closed), what is left is a leftover, never half a prop that looks
as if it could be brought back, and the next clean-up takes it.
"""

from __future__ import annotations

import datetime
import itertools
import json
import logging
import os
import re
import shutil
import stat
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .exports import CACHE_FOLDER
from .install.models import is_junction
from .projects import DELETED_RECORD, ORPHAN_SUFFIX, PROP_ID_RE, ProjectError, ProjectStore

log = logging.getLogger(__name__)

DELETED = "deleted"
# A folder of deleted/: <prop id>_<time>, a number when that was taken, and ORPHAN_SUFFIX for a leftover. Matched whole
# (fullmatch) and in ASCII: these names become paths that are deleted.
_FOLDER = re.compile(rf"(?P<prop>p_[0-9a-f]{{6}})_(?P<time>[0-9]{{8}}-[0-9]{{6}})(?:-[0-9]+)?"
                     rf"(?P<leftover>{re.escape(ORPHAN_SUFFIX)})?")
UNKNOWN = "That deleted prop is not there any more."
LINKED = ("The project's \"deleted\" folder is a link to another place, so Spellcast3D removes nothing from it. "
          "Remove the files there yourself.")


# ---- looking ------------------------------------------------------------------------------------------

def _long(path: Path) -> str:
    """`path` for the file functions, however long the paths in it get: a file's path in deleted/ is up to 25
    characters longer than in props/, and Windows refuses one over 260 unless it is told so (_extended)."""
    return _extended(os.path.abspath(path)) if os.name == "nt" else str(path)


def _extended(path: str) -> str:
    """An absolute Windows path in the form that may be longer than 260 characters."""
    if path.startswith("\\\\?\\"):
        return path
    return f"\\\\?\\UNC{path[1:]}" if path.startswith("\\\\") else f"\\\\?\\{path}"


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or is_junction(path)


def _own_folder(path: Path) -> bool:
    """Whether `path` is a real folder: there, and no link or junction to another one."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode) and not _is_link(path)
    except OSError:
        return False


def _entries(folder: Path) -> list[Path]:
    """What is in a real folder, [] when it is not one (or cannot be read now)."""
    if not _own_folder(folder):
        return []
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def size_of(path: Path) -> int:
    """The bytes of the files in `path` (a folder, or one file). Links are not followed, and what vanishes meanwhile
    or cannot be read counts nothing: the size is a moment's picture."""
    if _is_link(path):
        return 0
    if not _own_folder(path):
        try:
            return os.lstat(path).st_size
        except OSError:
            return 0
    total, folders = 0, [Path(_long(path))]
    while folders:
        try:
            with os.scandir(folders.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if not entry.is_dir(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif not is_junction(Path(entry.path)):
                            folders.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _record(folder: Path, prop_id: str) -> dict[str, Any] | None:
    """The prop's entry kept with its deleted folder, when restore_prop would take it, else None. Whatever a damaged
    one holds: a single bad record must not keep the whole list from the artist."""
    try:
        record = json.loads((folder / DELETED_RECORD).read_text(encoding="utf-8"))
        prop, _index = record["prop"], int(record["index"])
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None
    return prop if isinstance(prop, dict) and prop.get("id") == prop_id else None


def _name(prop: dict[str, Any] | None) -> str:
    name = prop.get("name") if prop else None
    return name.encode("utf-8", "replace").decode("utf-8") if isinstance(name, str) else ""   # (half a character)


def _picture(folder: Path, prop: dict[str, Any] | None) -> str | None:
    """The deleted prop's small picture, as a path in the project for /files: the thumbnail of its picture, that
    picture, or its 3D model's thumbnail, the first that is there. The record may come from another PC, so a path that
    leads out of the prop's folder is passed over before anything touches it."""
    if prop is None:
        return None
    thumbs = prop.get("thumbs") if isinstance(prop.get("thumbs"), dict) else {}
    images = prop.get("images") if isinstance(prop.get("images"), dict) else {}
    made = {stage: thumb.get("path") for stage, thumb in thumbs.items() if isinstance(thumb, dict)}
    for rel in (made.get("images"), images.get("chosen"), made.get("mesh")):
        if not isinstance(rel, str) or any(c in rel for c in "\\:\0") \
                or any(part in ("", ".", "..") for part in rel.split("/")):
            continue
        try:
            rel.encode("utf-8")
            if (folder / rel).is_file():
                return f"{DELETED}/{folder.name}/{rel}"
        except (OSError, ValueError):       # too long for a path, or half a character
            continue
    return None


def _deleted_at(stamp: str) -> str:
    """When a prop was deleted, from its folder's name, as an ISO time ("" when it names no time)."""
    try:
        return datetime.datetime.strptime(stamp, "%Y%m%d-%H%M%S").astimezone().isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return ""


def _deleted_folders(root: Path) -> Iterator[tuple[Path, re.Match[str]]]:
    """(folder, its name's parts) of the real folders in a project's deleted/ that Spellcast3D put there."""
    for folder in _entries(root / DELETED):
        match = _FOLDER.fullmatch(folder.name)
        if match and _own_folder(folder):
            yield folder, match


def usage(store: ProjectStore, project: str) -> dict[str, Any]:
    """What a project's folder uses, in bytes -> {"total",
    "props": [{"id", "name", "draft", "bytes"}] (largest first),
    "deleted": [{"name": its folder, "prop_name", "deleted_at", "bytes", "thumb": a path for /files or None,
    "restorable", "listed": its prop is in the props list, so its files stay}] (newest first),
    "leftovers": {"count", "bytes"}: what tools still wrote for deleted props, and removals that stopped halfway,
    "export_cache": the converted files kept in the props' folders (counted with their props too),
    "other": everything else, "linked": deleted/ is a link, which is not looked into}.
    It reads the whole folder, so it never holds the store's lock meanwhile: call it off the event loop."""
    data = store.get_project(project)
    root = store.project_dir(project)
    ids = {p["id"] for p in data["props"]}
    folders = {folder.name: folder for folder in _entries(root / "props")}
    kept = list(_deleted_folders(root))
    beside = [entry for entry in root.iterdir() if entry.name not in ("props", DELETED)]
    props = [{"id": p["id"], "name": p["name"], "draft": bool(p["draft"]),
              "bytes": size_of(folders[p["id"]]) if p["id"] in folders else 0} for p in data["props"]]
    deleted, leftovers = [], {"count": 0, "bytes": 0}
    for folder, match in kept:
        size = size_of(folder)
        if match["leftover"]:
            leftovers["count"] += 1
            leftovers["bytes"] += size
            continue
        prop = _record(folder, match["prop"])
        listed = match["prop"] in ids
        deleted.append({"name": folder.name, "prop_name": _name(prop), "deleted_at": _deleted_at(match["time"]),
                        "bytes": size, "thumb": _picture(folder, prop),
                        "restorable": prop is not None and not listed, "listed": listed})
    deleted.sort(key=lambda d: (d["deleted_at"], d["name"]), reverse=True)
    props.sort(key=lambda p: p["bytes"], reverse=True)
    other = sum(map(size_of, [*beside, *(folder for name, folder in folders.items() if name not in ids),
                              *(entry for entry in _entries(root / DELETED) if not _FOLDER.fullmatch(entry.name))]))
    total = sum(p["bytes"] for p in props) + sum(d["bytes"] for d in deleted) + leftovers["bytes"] + other
    return {"total": total, "props": props, "deleted": deleted, "leftovers": leftovers,
            "export_cache": sum(size_of(cache) for cache in _export_caches(root, ids)),
            "other": other, "linked": _is_link(root / DELETED)}


# ---- removing for good --------------------------------------------------------------------------------

def remove_deleted(store: ProjectStore, project: str, names: Iterable[Any] | None = None, *,
                   leftovers: bool = False, check: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """Remove deleted props for good: the folders of deleted/ called `names`, or (None) every one that can go. With
    `leftovers` (and with None) every leftover goes too -> {"removed": [the names of the deleted props that went],
    "left": how many folders still have files that could not be deleted now}.

    All of them or none: 404 for a name that is not there, 409 when a file is open in another program or the folder
    belongs to a prop in the props list (its only files, once project.json fell back on its backup). What a tool wrote
    for such a prop after it was deleted (props/<id>, made again) goes with it: it is recognised only while the prop is
    in deleted/ (ProjectStore._set_aside_orphan), so nobody could tidy it afterwards.

    The caller keeps the project from being renamed until this returns. check() raises when a job began on the project
    meanwhile: asked under the store's lock, so no prop is deleted between the answer and the removal."""
    wanted = None if names is None else list(dict.fromkeys(_checked(name) for name in names))
    with store._lock:
        root = store.project_dir(project)
        listed = {p["id"] for p in store._read(project)["props"]}
        if _is_link(root / DELETED):
            raise ProjectError(LINKED, 409)
        there = {folder.name: (folder, match) for folder, match in _deleted_folders(root)}
        if wanted is None:
            leftovers = True
            wanted = [name for name, (_folder, match) in there.items()
                      if not match["leftover"] and match["prop"] not in listed]
        if any(name not in there for name in wanted):
            raise ProjectError(UNKNOWN, 404)
        check()
        going = [there[name] for name in wanted if not there[name][1]["leftover"]]
        for folder, match in going:
            if match["prop"] in listed:
                raise ProjectError(f"{_called(folder, match)} is in the props list, so its files in \"deleted\" stay. "
                                   f"Delete it in the list first.", 409)
        for folder, match in going:
            if not store._set_aside_orphan(project, match["prop"]):
                raise _held(folder, match)
        renamed = _all_as_leftovers(going)
        ids = {match["prop"] for _folder, match in going}
        doomed = renamed + [folder for folder, match in _deleted_folders(root) if match["leftover"]
                            and folder not in renamed
                            and (leftovers or match["prop"] in ids or folder.name in wanted)]
    left = sum(not _remove(folder) for folder in doomed)
    log.info("Removed %d deleted prop(s) of %s for good%s", len(going), project,
             f"; {left} folder(s) still have open files" if left else "")
    return {"removed": [folder.name for folder, _match in going], "left": left}


def _checked(name: Any) -> str:
    if not isinstance(name, str) or not _FOLDER.fullmatch(name):
        raise ProjectError(UNKNOWN, 404)
    return name


def _called(folder: Path, match: re.Match[str]) -> str:
    name = _name(_record(folder, match["prop"]))
    return f'"{name}"' if name else "A deleted prop"


def _held(folder: Path, match: re.Match[str]) -> ProjectError:
    return ProjectError(f"{_called(folder, match)} has a file open in another program, so nothing was removed. Close "
                        f"any program that uses the project's files, then try again.", 409)


def _all_as_leftovers(going: list[tuple[Path, re.Match[str]]]) -> list[Path]:
    """Give the deleted props' folders the names of leftovers, all of them or none -> the folders as they are called
    now. Until this is through not one file is deleted."""
    done: list[tuple[Path, Path, re.Match[str]]] = []
    for folder, match in going:
        held = _held(folder, match)         # (worded while the folder has its name)
        try:
            aside = _free_name(folder, match)
            _rename(folder, aside)
        except OSError as e:
            log.info("Could not remove %s yet: %s", folder, e)
            stuck = []
            for was, now, its in reversed(done):
                try:
                    _rename(now, was)
                except OSError as back:
                    log.warning("Could not give %s its name %s back: %s", now, was.name, back)
                    stuck.append(f'{_called(now, its)} ("{now.name}")')
            raise (_misnamed(stuck) if stuck else held) from e
        done.append((folder, aside, match))
    return [now for _was, now, _match in done]


def _misnamed(stuck: list[str]) -> ProjectError:
    """A file was held, and these props ("name" (folder)) could not get their folders' names back. They are whole, but
    the page counts them as leftovers, which the next clean-up takes: the artist is told, and how to keep them."""
    return ProjectError(f"A file is open in another program, so no files were deleted. But these deleted props now "
                        f"count as leftover files, and removing what is left deletes them: {', '.join(stuck)}. To "
                        f"keep one, take \"{ORPHAN_SUFFIX}\" off the end of its folder's name in the project's "
                        f"\"deleted\" folder first.", 409)


def _free_name(folder: Path, match: re.Match[str]) -> Path:
    aside = folder.with_name(folder.name + ORPHAN_SUFFIX)
    for n in itertools.count(1):
        if not os.path.lexists(aside):
            break
        aside = folder.with_name(f"{match['prop']}_{match['time']}-{n}{ORPHAN_SUFFIX}")
    return aside


def _rename(src: Path, dst: Path) -> None:
    """os.rename, tried for a second (the page's picture of the prop may be being read at that moment). Never
    projects._move_folder: where a rename is not possible that one copies and deletes, which can stop halfway."""
    for attempt in range(10):
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.1)


def _remove(folder: Path) -> bool:
    """Delete a folder with all that is in it (a link in it goes, not what it leads to) -> whether it is gone. A file
    that cannot be deleted now stays, and the rest goes."""
    if not _own_folder(folder):
        return not os.path.lexists(folder)
    shutil.rmtree(_long(folder), ignore_errors=True)
    return not os.path.lexists(folder)


def _export_caches(root: Path, ids: Iterable[str]) -> list[Path]:
    """The export_cache/ folders of the project's own props `ids`, none of them reached through a link. (A project
    from another PC may hold any id: only a prop's is made a path.)"""
    props = root / "props"
    if not _own_folder(props):
        return []
    return [props / prop_id / CACHE_FOLDER for prop_id in ids
            if isinstance(prop_id, str) and PROP_ID_RE.fullmatch(prop_id)
            and _own_folder(props / prop_id) and _own_folder(props / prop_id / CACHE_FOLDER)]


def clear_export_cache(store: ProjectStore, project: str) -> dict[str, Any]:
    """Remove the converted files (FBX, OBJ...) kept in the props' folders so that saving them again is quick; the next
    save makes them again -> {"left": how many props still have files that could not be deleted now}. What was saved
    into the export folder is not touched. The caller holds hub.export_lock: no save is reading or writing them."""
    ids = [p["id"] for p in store.get_project(project)["props"]]
    left = sum(not _remove(cache) for cache in _export_caches(store.project_dir(project), ids))
    log.info("Cleared the export cache of %s%s", project, f"; {left} prop(s) still have open files" if left else "")
    return {"left": left}
