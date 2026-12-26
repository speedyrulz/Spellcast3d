"""The game folder: what Export all saves also goes into a folder of the artist's game project, each prop in a folder of
its own there as in exports/. The files are saved into exports/ first (exports.py) and copied from there.

The only folder ever written to is one picked in the folder window of this computer (projectroutes.py): no request
names one. It is kept in game-folders.json beside code/settings.json, not in settings.json, which a page may change,
and not in project.json or in projects/, which can come from another PC. Each entry holds for one project on one PC.

In that folder only a prop's own files are written, whole or not at all, and nothing is ever deleted. A file that is
there already is replaced only while it is, byte for byte, what this prop put there last ("written" remembers the
prop and the file's SHA-256), or when the artist says so after seeing its name; else it stays as it is and the page
asks. A file found there with the very bytes to put there is left too, and stays another prop's when that one put it
there. A link is never followed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import platform
import secrets
import shutil
import stat
import threading
from pathlib import Path
from typing import Any, Callable

from . import paths, projectpaths
from .exports import HIGH, LOW, Saved, file_stems
from .projects import ProjectError, ProjectStore
from .settings import atomic_write_json
from .space import _own_folder

log = logging.getLogger(__name__)

FILE_NAME = "game-folders.json"
MODELS = (".glb", ".fbx", ".obj")
# The kinds of file that may go there. A map keeps the ending its project gives it, and a project can come from another
# PC: a script in a game project would be run by the engine.
KINDS = frozenset({*MODELS, ".mtl", ".png", ".jpg", ".jpeg", ".webp"})

GONE = "The game folder is not there now, so nothing was put into it. Connect its drive, or choose the folder again."
MOVED = "The game folder leads to another place now, so nothing was put into it. Choose it again."
WHOLE_DRIVE = "That is a whole drive. Choose a folder inside your game project, for example Assets/Props."
IN_APP = "That folder belongs to Spellcast3D. Choose a folder in your game project."
ELSEWHERE = ("Nothing was put into the game folder: that works only from the page on the computer Spellcast3D runs on. "
             "The files are in the exports folder.")
UNKNOWN = "Which game folder the project has could not be read ({}), so nothing was put into it. Export again."
NOT_SAVED = "The game folder could not be saved ({}). Try again."
CHOSEN_AGAIN = "The game folder was chosen again meanwhile, so nothing was replaced."
FOLDER_IS_LINK = "its folder there is a link or a file, not a folder"
FOLDER_IN_APP = "its folder there belongs to Spellcast3D"
NOT_A_FILE = "a link or a folder with that name is there"
LOCKED = "open in another program or write-protected. Close or unlock it there, then export again"
NO_RIGHTS = "Spellcast3D may not write into that folder. On Windows, look at “Controlled folder access” too"
NOT_READ = "it could not be read in the exports folder ({}). Export again"
WRONG_KIND = "this kind of file is not put into a game folder"


class _Refused(Exception):
    """Why one file was not put there."""


class GameFolders:
    """The game folders of the projects of this PC, and the copying into them."""

    def __init__(self, file: Path, store: ProjectStore):
        self.file = file
        self.store = store
        self.picking = False            # the window to choose one is open
        self._lock = threading.Lock()

    # ---- which folder ---------------------------------------------------------------------------------
    def state(self, project: str) -> dict[str, Any]:
        """{"folder": the project's game folder or None, "problem": why nothing can be put there now, or None}."""
        try:
            entry = self._entry(project)
        except OSError as e:
            log.warning("Could not read %s (%s)", self.file, e)
            entry = None
        if entry is None:
            return {"folder": None, "problem": None}
        try:
            self._still(entry)
        except ProjectError as e:
            return {"folder": entry["folder"], "problem": str(e)}
        return {"folder": entry["folder"], "problem": None}

    def choose(self, project: str, picked: str) -> None:
        """The folder `picked` in the window is the project's from now on. ProjectError when it cannot be one."""
        folder = str(self._usable(Path(picked)))
        here = {"created": self.store.get_project(project)["created"], "pc": platform.node(), "folder": folder}
        try:
            with self._lock:
                kept = self._read()
                before = kept.get(project, {})
                same = all(before.get(key) == value for key, value in here.items())
                # (a new "pick" each time: a yes to "Replace them…" counts for the pick it was given for)
                kept[project] = {**here, "pick": secrets.token_hex(8), "written": before["written"] if same else {}}
                self._write(kept)
        except OSError as e:
            raise ProjectError(NOT_SAVED.format(e.strerror or e), 500) from e

    def forget(self, project: str) -> None:
        """The project has no game folder any more. What is in the folder stays."""
        try:
            with self._lock:
                kept = self._read()
                if kept.pop(project, None) is not None:
                    self._write(kept)
        except OSError as e:
            raise ProjectError(NOT_SAVED.format(e.strerror or e), 500) from e

    def renamed(self, old: str, new: str) -> None:
        """The project `old` is called `new` now: its folder follows. (Failing that, it is chosen again.)"""
        try:
            with self._lock:
                kept = self._read()
                if old != new and old in kept:
                    kept[new] = kept.pop(old)
                    self._write(kept)
        except OSError as e:
            log.warning("%s has no game folder any more: could not save %s (%s)", new, self.file, e)

    # ---- the copying ----------------------------------------------------------------------------------
    def copy(self, project: str, saved: Saved, *, replace: Any = None, here: bool = True) -> dict[str, Any] | None:
        """The files of `saved` (Export all) into the project's game folder -> {"folder", "pick", "copied", "same": how
        many were there already, unchanged, "kept": ["Crate/L_Crate.glb", ...]: there already and not what the prop put
        there last, so left as they are, "problems": why others are not there}. None: the project has no game folder.
        `replace`: the artist's yes to replacing such files, {"pick", "files"} as an earlier answer named them; it
        counts for these names and that pick of the folder alone. `here`: asked by the page on this computer; else
        nothing is written. Never raises for a file: the saving into exports/ is done."""
        answer: dict[str, Any] = {"folder": None, "pick": None, "copied": 0, "same": 0, "kept": [], "problems": []}
        try:
            entry = self._entry(project)
        except OSError as e:
            log.warning("Could not read %s (%s)", self.file, e)
            answer["problems"].append(UNKNOWN.format(e.strerror or e))
            return answer
        if entry is None:
            return None
        if not here:
            answer["problems"].append(ELSEWHERE)
            return answer
        answer.update(folder=entry["folder"], pick=entry["pick"])
        try:
            base = self._still(entry)
        except ProjectError as e:
            answer["problems"].append(str(e))
            return answer
        pick, approved = _approved(replace)
        if approved and pick != entry["pick"]:
            answer["problems"].append(CHOSEN_AGAIN)
            approved = frozenset()
        props = {stem: prop for prop, stem in file_stems(self.store.get_project(project)["props"]).items()}
        placed: dict[str, list[str]] = {}
        found: dict[str, list[str]] = {}
        failed: dict[tuple[str, str], list[str]] = {}           # (prop's folder, why) -> its files
        # The models last: an engine that imports one at once finds its maps beside it.
        for rel in sorted(dict.fromkeys(saved.files), key=lambda rel: Path(rel).suffix.lower() in MODELS):
            parts = Path(rel).parts
            name, folder = "/".join(parts), parts[0]
            known, prop = name.casefold(), props.get(folder)
            try:
                _check_name(parts)
                put, digest = self._put(saved.folder / rel, base, parts, known in approved,
                                        lambda there: prop is not None and entry["written"].get(known) == [prop, there])
            except _Refused as e:
                failed.setdefault((folder, str(e)), []).append(parts[-1])
            except OSError as e:
                if not os.path.isdir(base):                     # gone while it was copied
                    answer["problems"].append(GONE)
                    break
                log.warning("Could not put %s into %s (%s)", rel, base, e)
                why = f"{e.strerror or e}. Check that the disk is not full and the folder’s path is not too long"
                failed.setdefault((folder, why), []).append(parts[-1])
            else:
                if put == "kept":
                    answer["kept"].append(name)
                    continue
                answer[put] += 1
                if prop is not None:
                    (placed if put == "copied" else found)[known] = [prop, digest]
        answer["problems"] += [f"Not put into the game folder: {folder}/{_some(names)}: {why}."
                               for (folder, why), names in failed.items()]
        self._remember(project, entry, placed, found)
        return answer

    def _put(self, src: Path, base: Path, parts: tuple[str, ...], approved: bool,
             ours: Callable[[str], bool]) -> tuple[str, str]:
        """One file into the prop's folder in `base` -> "copied", "same" or "kept", and the SHA-256 of `src`. ours(the
        SHA-256 of what is there): it is what the prop put there last."""
        try:
            digest = _digest(src)
        except OSError as e:
            raise _Refused(NOT_READ.format(e.strerror or e)) from e
        folder, name = base / parts[0], parts[1]
        if self._in_app(folder):
            raise _Refused(FOLDER_IN_APP)
        try:
            os.mkdir(folder)                    # (never `base` itself: it is gone then, not to be made)
        except FileExistsError:
            pass
        except PermissionError as e:
            raise _Refused(NO_RIGHTS) from e
        if not _own_folder(folder):
            raise _Refused(FOLDER_IS_LINK)
        target = folder / name
        before, writable = _look(target)
        if before == digest:
            return "same", digest               # not written again: the engine would import it again
        if before is not None and not approved and not ours(before):
            return "kept", digest
        if not writable:                        # (as version control leaves a file nobody checked out)
            raise _Refused(LOCKED)
        tmp = folder / f".{name}.spellcast3d.tmp"           # (what a crash left of it goes with the next export)
        with open(src, "rb") as reader:
            try:
                tmp.unlink(missing_ok=True)
                with open(tmp, "xb") as writer:             # ("x": never through a link)
                    shutil.copyfileobj(reader, writer, 1 << 20)
                    writer.flush()
                    os.fsync(writer.fileno())   # (a power cut may else keep the name and lose the bytes)
            except PermissionError as e:
                _drop(tmp)
                raise _Refused(NO_RIGHTS) from e
            except OSError:
                _drop(tmp)
                raise
        try:
            now, _ = _look(target)              # (the copying can take minutes: somebody may have saved there since)
            if now not in (before, None):
                return "same" if now == digest else "kept", digest
            paths._replace_retrying(tmp, target)
        except PermissionError as e:
            raise _Refused(LOCKED) from e
        finally:
            _drop(tmp)
        return "copied", digest

    # ---- the rules ------------------------------------------------------------------------------------
    def _usable(self, folder: Path) -> Path:
        """The real folder `folder` leads to, when it may be a game folder. ProjectError says why not."""
        try:
            real = folder.resolve(strict=True)
            there = folder.is_absolute() and real.is_dir()
        except (OSError, RuntimeError, ValueError):     # (links in a circle; a name no file system can hold)
            there = False
        if not there:
            raise ProjectError(GONE, 409)
        if real.parent == real:
            raise ProjectError(WHOLE_DRIVE, 409)
        if self._in_app(real):
            raise ProjectError(IN_APP, 409)
        return real

    def _still(self, entry: dict[str, Any]) -> Path:
        """The entry's folder, checked again: it is there and is still the place that was picked."""
        folder = Path(entry["folder"])
        real = self._usable(folder)
        if os.path.normcase(real) != os.path.normcase(folder):
            raise ProjectError(MOVED, 409)
        return real

    def _in_app(self, folder: Path) -> bool:
        return any(folder.is_relative_to(os.path.realpath(root))
                   for root in (paths.ROOT, self.store.root, self.store.exports))

    # ---- game-folders.json ----------------------------------------------------------------------------
    def _entry(self, project: str) -> dict[str, Any] | None:
        """The project's entry, if it is this project's (not one of the same name before it) and this PC's. OSError when
        the file cannot be read now."""
        created = self.store.get_project(project)["created"]
        with self._lock:
            entry = self._read().get(project)
        return entry if entry and entry["created"] == created and entry["pc"] == platform.node() else None

    def _remember(self, project: str, entry: dict[str, Any], placed: dict[str, list[str]],
                  found: dict[str, list[str]]) -> None:
        """The files `placed` ({name: [prop id, SHA-256]}) are what their props put there last; so are those `found`
        there with the same bytes, unless another prop put them there, of this project or of one with the same folder:
        that one's model may still use them."""
        if all(entry["written"].get(name) == put for name, put in (placed | found).items()):
            return
        try:
            with self._lock:
                kept = self._read()
                now = kept.get(project)
                if now is None or any(now[key] != entry[key] for key in ("created", "pc", "folder")):
                    return                                                      # changed meanwhile
                theirs = {(name, sha) for other, its in kept.items()
                          if other != project and os.path.normcase(its["folder"]) == os.path.normcase(now["folder"])
                          for name, (_prop, sha) in its["written"].items()}
                written = {**now["written"], **placed}
                for name, (prop, sha) in found.items():
                    last, its_sha = now["written"].get(name, (prop, sha))
                    if (name, sha) not in theirs and (last == prop or its_sha != sha):
                        written[name] = [prop, sha]
                if written != now["written"]:
                    now["written"] = written
                    self._write(kept)
        except OSError as e:            # the next export asks about these files: nothing is lost
            log.warning("Could not save %s (%s)", self.file, e)

    def _read(self) -> dict[str, dict[str, Any]]:
        """{project: its entry}, only whole ones; none when the file is damaged. OSError when it cannot be read now: it
        may be whole, so nobody writes a new one then. (The lock is held.)"""
        try:
            folders = json.loads(self.file.read_text(encoding="utf-8"))["folders"]
            return {project: {**entry, "written": {name: put for name, put in entry["written"].items() if _is_put(put)}}
                    for project, entry in folders.items() if isinstance(entry, dict)
                    and all(isinstance(entry.get(key), str) for key in ("created", "pc", "folder", "pick"))
                    and isinstance(entry.get("written"), dict)}
        except FileNotFoundError:
            return {}
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
            log.warning("%s cannot be read (%s): no project has a game folder until one is chosen again", self.file, e)
            return {}

    def _write(self, folders: dict[str, dict[str, Any]]) -> None:
        atomic_write_json(self.file, {"folders": folders}, durable=True)


def _is_put(put: Any) -> bool:
    """Whether `put` is one value of "written": [prop id, SHA-256]."""
    return isinstance(put, list) and len(put) == 2 and all(isinstance(part, str) for part in put)


def _approved(replace: Any) -> tuple[Any, frozenset[str]]:
    """(the pick, the files' names) of a request's "replace"; no names when it is anything else than it should be. They
    are only compared with the names of the files saved: no path is ever made from them."""
    if not isinstance(replace, dict):
        return None, frozenset()
    pick, files = replace.get("pick"), replace.get("files")
    if not isinstance(pick, str) or not isinstance(files, list) or not all(isinstance(file, str) for file in files):
        return None, frozenset()
    return pick, frozenset(file.casefold() for file in files)


def _check_name(parts: tuple[str, ...]) -> None:
    """_Refused unless `parts` are a prop's folder and one of its files, as Export all names them."""
    if len(parts) != 2 or not projectpaths.is_safe("/".join(parts)) or not parts[1].startswith((LOW, HIGH)) \
            or Path(parts[1]).suffix.lower() not in KINDS:
        raise _Refused(WRONG_KIND)


def _look(target: Path) -> tuple[str | None, bool]:
    """(the SHA-256 of the file `target`, or None when there is none; whether it may be written). _Refused when it is
    something else than a file, or cannot be read."""
    try:
        mode = os.lstat(target).st_mode
        if not stat.S_ISREG(mode):
            raise _Refused(NOT_A_FILE)
        return _digest(target), bool(mode & stat.S_IWUSR)
    except FileNotFoundError:
        return None, True
    except PermissionError as e:
        raise _Refused(LOCKED) from e


def _digest(path: Path) -> str:
    """The SHA-256 of a file."""
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _some(names: list[str]) -> str:
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _drop(tmp: Path) -> None:
    with contextlib.suppress(OSError):
        tmp.unlink(missing_ok=True)
