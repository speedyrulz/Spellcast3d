"""The bake a prop keeps beside the one it shows: baked again, the bake it had is kept with all that is painted on it,
and "Go back to the bake before" swaps the two (swap). Nothing is lost by that: the same button brings the newer one
back. The next bake ends it: the bake then on screen is the one kept, and the other one goes (parked, keep, tidy).

projection.previous = the other bake: what the prop's block says of a bake (BAKE_KEYS; its LODs too) and "settings", the
settings a bake is made with (own_settings), which go with it. "lods" and "keep_painting" say what the prop's next bake
is to do, not how one was made: they stay the prop's. A prop baked once, or in a project of before this, has none:
nothing is guessed from folders that lie there.

A NEW KEY OF projection THAT TELLS OF ONE BAKE BELONGS INTO BAKE_KEYS - of its painting, into PAINTING_KEYS. What makes
the bake shown out of date does the same to the other one (projects.py goes over bakes()): it never comes back as up to
date when it is not. Out of date is only a mark; where nobody knows, it is set.

A Spellcast3D from before there was a second bake keeps projection.previous as it is, and marks only the bake shown. So
each save notes beside it how things stood (note), and a project somebody else wrote since is noticed as it is read
(check): its other bake is then out of date. The note is of what project.json says, never of files or their times: a
project that was copied, renamed or opened from a backup keeps it.

Its painting is hand-made work. "painting_shared" {"of": a bake's GLB, "painted": the stamp} says that all that was
painted on a bake, when its "painted" was that, was on the bake "of" too: as the painting went onto the new bake in full,
and on that bake, which has it from the older one. Painted on since, never taken over, or beside another bake than that,
a bake holds painting of its own (own_painting), and baking again deletes the other one only with the artist's yes to
that (adapters/projection.py). What is painted over later on the bake that took it is not looked at.

The folders: the launcher keeps those it is told to (protected), and only once project.json has the new bake does the
hub remove the others (tidy) - a painted one that nobody agreed to lose is set aside instead (painted_NNN). rules.js has
the same of bakeBefore, beforeOutOfDate and otherPainted.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import time
from pathlib import Path, PurePosixPath
from typing import Any, Iterator, Mapping

from . import lods, projects        # (projects.py imports this module too: nothing of it is used while this one loads)

log = logging.getLogger(__name__)

KEY = "previous"
SEEN = "seen"                       # in projection.previous of project.json alone: note
TICKS = "looks_fine"                # in projection.previous: what the artist ticked off of that bake's doubts
SHARED = "painting_shared"
BAKED_AT = "baked_at"               # when the bake was made (milliseconds): the page tells the two apart by it
FOLDER = "projection"               # in the prop's folder: a folder bake_NNN per bake
# What of a prop's projection is one bake's: of its painting, and all of it.
PAINTING_KEYS = ("painted", "painted_maps", "unpainted", SHARED)
BAKE_KEYS = ("glb", "fbx", "obj", "maps", "source_mesh", "source_detail", "source_retopo", "source_size", "stale", "stats",
             "lods", "low_remade", BAKED_AT, *PAINTING_KEYS)
_BAKE_DIR = re.compile(r"bake_([0-9]+)")

NONE_KEPT = "This prop has no other bake to go to. Bake it again: the bake it has now is then kept beside the new one."
MOVED_ON = ("The bakes of this prop changed meanwhile, so nothing was swapped. Look at what it shows now, then press the "
            "button again.")
GONE = "The files of the other bake are no longer in this prop's folder, so it cannot come back. Nothing was changed."
HELD = ("An older bake of this prop could not be removed: a file of it is open in another program. Close that program, "
        "then bake again. Nothing was replaced.")


class Held(Exception):
    """A folder is in the way of a bake that would leave both bakes the prop has."""


# ---- the two bakes ---------------------------------------------------------------------------------------

def _other(block: Mapping[str, Any]) -> dict[str, Any] | None:
    other = block.get(KEY)
    return other if isinstance(other, dict) and other.get("glb") else None


def bakes(prop: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The prop's bakes, the one it shows first: its projection and projection.previous, as far as they are there."""
    block = prop.get("projection") or {}
    return [bake for bake in (block, _other(block)) if bake and bake.get("glb")]


def own_painting(bake: Mapping[str, Any] | None, other: Mapping[str, Any] | None) -> bool:
    """Something is painted on the bake that is not on the prop's other one too, as far as anyone knows."""
    if not bake or not bake.get("painted"):
        return False
    shared = bake.get(SHARED)
    return not (other and isinstance(shared, dict) and shared.get("painted") == bake["painted"]
                and shared.get("of") == other.get("glb"))


def lost_by_baking(prop: Mapping[str, Any], prop_dir: Path) -> Any:
    """The "painted" stamp of the bake that goes for good once the prop is baked again, while it has painting of its
    own; None when nothing painted goes. (With the files of the bake shown gone, the other one stays: parked.)"""
    block = prop["projection"]
    other = _other(block)
    return other["painted"] if other and own_painting(other, block) and _there(block, prop_dir) else None


def newest_stamp(block: Mapping[str, Any]) -> int | None:
    """The newest "painted" stamp of both bakes: a new one is above it, so a yes to losing the one painting never counts
    for the other."""
    stamps = [bake["painted"] for bake in (block, _other(block) or {})
              if isinstance(bake.get("painted"), int) and not isinstance(bake["painted"], bool)]
    return max(stamps, default=None)


def _there(bake: Mapping[str, Any], prop_dir: Path) -> bool:
    return bool(bake.get("glb")) and (prop_dir / bake["glb"]).is_file()


# ---- the settings a bake is made with --------------------------------------------------------------------

def own_settings(settings: Any) -> dict[str, Any] | None:
    """Of `settings`, those a bake is made with (all the baker takes: adapters/projection.py bake_settings), checked;
    None when they are not whole."""
    from .adapters.base import StageError                       # (the adapters import projects.py)
    from .adapters.projection import bake_settings

    try:
        return bake_settings({key: settings[key] for key in bake_settings({})})
    except (StageError, KeyError, TypeError):
        return None


def _made_with(bake: Mapping[str, Any], prop_dir: Path) -> dict[str, Any] | None:
    """The settings a bake was made with, from the bake.json beside its GLB; None when it cannot be read."""
    try:
        made = json.loads((prop_dir / bake["glb"]).with_name("bake.json").read_text(encoding="utf-8"))
        return own_settings(made["settings"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _made_at(bake: Mapping[str, Any], prop_dir: Path) -> int | None:
    """When a bake was made, from its bake.json: painting on it changes the other files."""
    try:
        return int((prop_dir / bake["glb"]).with_name("bake.json").stat().st_mtime * 1000)
    except OSError:
        return None


# ---- a new bake ------------------------------------------------------------------------------------------

def parked(prop: Mapping[str, Any], patch: Mapping[str, Any], prop_dir: Path) -> dict[str, Any] | None:
    """The bake the prop shows, as projection.previous keeps it once the new bake `patch` has taken its place;
    None when there is none to keep: the prop then keeps the other bake it has. patch["painting"]["whole"]: all that is
    painted on it went onto the new one - which has it all only where its textures are not smaller."""
    block = prop["projection"]
    if not patch.get("glb") or patch["glb"] == block.get("glb") or not _there(block, prop_dir):
        return None
    out = {key: copy.deepcopy(block[key]) for key in BAKE_KEYS if key in block and key != SHARED}
    was, now = ((made.get("stats") or {}).get("resolution") for made in (block, patch))
    smaller = isinstance(was, int) and isinstance(now, int) and now < was
    if out.get("painted") and (patch.get("painting") or {}).get("whole") is True and not smaller:
        out[SHARED] = {"of": patch["glb"], "painted": out["painted"]}
    if _ticks(prop):
        out[TICKS] = _ticks(prop)
    if BAKED_AT not in out:             # (made by an older version)
        out[BAKED_AT] = _made_at(block, prop_dir)
    if not (out.get("source_mesh") and out.get("source_retopo")):
        out["stale"] = True             # (an older version's: what it was made from could not be compared later)
    settings = _made_with(block, prop_dir)
    return {**out, "settings": settings} if settings else out


def keep(block: dict[str, Any], other: dict[str, Any] | None) -> None:
    """The new bake is in `block`, with the painting it took over: `other` (parked) is the one beside it."""
    block[BAKED_AT] = int(time.time() * 1000)
    if other is None:       # (the files of the bake shown are gone: the other one stays, with nothing of it on the new one,
        for bake in (block, _other(block) or {}):       # which may have the number of the bake that is gone)
            bake.pop(SHARED, None)
        return
    block[KEY] = other
    if block.get("painted"):
        block[SHARED] = {"of": other["glb"], "painted": block["painted"]}       # (it has all of it from there)


def _ticks(prop: Mapping[str, Any]) -> dict[str, Any]:
    """What is ticked off of the doubts about the bake the prop shows ("Looks fine")."""
    return copy.deepcopy((prop.get("looks_fine") or {}).get("projection") or {})


# ---- going back, and forward again ------------------------------------------------------------------------

def swap(prop: dict[str, Any], prop_dir: Path, leave: Any, want: Any) -> None:
    """The prop shows its other bake, and keeps the one it showed beside it, in place. `leave` and `want`: the GLBs of
    the bake shown and of the other one, as the artist saw them. 409 when they are others by now, or the files of the
    other one are gone."""
    block = prop["projection"]
    other = _other(block)
    if not block.get("glb") or other is None:
        raise projects.ProjectError(NONE_KEPT, 409)
    if (block["glb"], other["glb"]) != (leave, want):
        raise projects.ProjectError(MOVED_ON, 409)
    if not _there(other, prop_dir):
        raise projects.ProjectError(GONE, 409)
    aside = {key: block.pop(key) for key in BAKE_KEYS if key in block}
    # As the panel has them, not as the bake was made: a setting changed for the next bake is there again too.
    settings = own_settings(block["settings"])
    if settings:
        aside["settings"] = settings
    if _ticks(prop):
        aside[TICKS] = _ticks(prop)
    projects._set_looks_fine(prop, {"projection": other.get(TICKS)})
    unset = {key: value for key, value in projects.STAGE_DEFAULTS["projection"]["outputs"].items() if key in BAKE_KEYS}
    block.update(copy.deepcopy(unset), **{key: value for key, value in other.items() if key in BAKE_KEYS})
    block["settings"].update(other.get("settings") or {})
    block["stale"] = _stale(prop, block)
    block[KEY] = aside


def _stale(prop: Mapping[str, Any], bake: Mapping[str, Any]) -> bool:
    """The bake is marked out of date, or is not of the clean mesh the prop has now. (That it was made from another high
    poly is asked each time: lods.bake_fresh, rules.js bakeFresh.)"""
    low = (prop.get("retopo") or {}).get("obj")
    return bake.get("stale") is not False or bool(low) and bake.get("source_retopo") != low


# ---- project.json ----------------------------------------------------------------------------------------

def _state(prop: Mapping[str, Any], updated: Any) -> str:
    """What tells that a prop was changed by a Spellcast3D that knows nothing of its other bake. Whatever changes what
    bakes are made from marks the bake shown; only where that is out of date already no such mark is to be seen, so any
    later save of the project (`updated`) counts then. The clean meshes are asked too: one kept for another method can be
    made again, and the prop be back on the first method, with the bake shown as it was. (Asked of more or of other things,
    every other bake of a project saved before that would be out of date.)"""
    shown, retopo = (prop.get(stage) if isinstance(prop.get(stage), dict) else {} for stage in ("projection", "retopo"))
    fresh = shown.get("stale") is False
    now = [fresh or updated, [shown.get(key) for key in ("glb", "source_mesh", "source_detail", "source_retopo", "low_remade")],
           [retopo.get(key) for key in ("obj", "source", "stats", "variants", "kept")]]
    return hashlib.sha256(json.dumps(now, sort_keys=True).encode()).hexdigest()[:32]


def note(props: Any, updated: Any = None) -> None:
    """The props as they are about to be written: beside each other bake, how things stand (_state)."""
    for prop in props:
        other = _other(prop.get("projection") or {})
        if other:
            other[SEEN] = _state(prop, updated)


def check(props: Any, updated: Any = None) -> None:
    """The props as they were read, before anything of them is changed: an other bake whose note is not of what the file
    says now is out of date, whatever it says itself."""
    for prop in props if isinstance(props, list) else []:
        block = prop.get("projection") if isinstance(prop, dict) else None
        other = _other(block) if isinstance(block, dict) else None
        if not other or other.pop(SEEN, None) == _state(prop, updated):
            continue
        other["stale"] = True
        retopo = prop.get("retopo") if isinstance(prop.get("retopo"), dict) else {}
        kept = retopo.get("kept") if isinstance(retopo.get("kept"), dict) else {}
        for result in (retopo, *kept.values()):         # (nor is it up to date once a clean mesh is back)
            if isinstance(result, dict) and isinstance(result.get("bake_stale"), dict):
                result["bake_stale"].pop(other["glb"], None)


def normalized(raw: Any, shown: Any) -> dict[str, Any] | None:
    """projection.previous of an older or hand-edited project, whole, or None: it names no bake of its own (`shown`: the
    GLB of the one the prop shows)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("glb"), str) or raw["glb"] == shown:
        return None
    path = PurePosixPath(raw["glb"])
    if len(path.parts) != 3 or path.parts[0] != FOLDER or not _BAKE_DIR.fullmatch(path.parts[1]):
        return None
    out = {key: raw[key] for key in BAKE_KEYS if key in raw}
    for key in ("fbx", "obj", "source_mesh", "source_detail", "source_retopo", "low_remade"):
        if not isinstance(out.get(key), str):
            out[key] = None
    if out["low_remade"] is None:
        del out["low_remade"]
    maps = out.get("maps") if isinstance(out.get("maps"), list) else []
    out["maps"] = [m for m in maps if isinstance(m, dict) and isinstance(m.get("path"), str) and m["path"]]
    for key in ("source_size", BAKED_AT):
        number = out.get(key)
        out[key] = number if isinstance(number, (int, float)) and not isinstance(number, bool) else None
    out["stats"] = out["stats"] if isinstance(out.get("stats"), dict) else None
    out["stale"] = out.get("stale") is not False
    out["lods"] = lods.normalized(out.get("lods"))
    for key in ("painted_maps", "unpainted", SHARED):
        if key in out and not isinstance(out[key], dict):
            del out[key]
    if raw.get(TICKS) and projects._is_ticks(raw[TICKS]):
        out[TICKS] = raw[TICKS]
    settings = own_settings(raw.get("settings"))
    return {**out, "settings": settings} if settings else out


def forget_lost(prop: Mapping[str, Any], prop_dir: Path, busy: bool = False) -> bool:
    """Take the other bake out of the prop when its files are gone (deleted by hand, say), or its LODs that lost one,
    in place -> whether something went. Maps with painting that are still there are set aside first, so that no later
    bake removes them; where that can't be, the prop keeps the bake. `busy`: no file may be moved now, and what the
    prop forgets is not saved."""
    block = prop.get("projection") or {}
    other = _other(block)
    if other is None:
        return False
    if not _there(other, prop_dir):
        folder = (prop_dir / other["glb"]).parent
        if not busy and (other.get("painted") or _painted(folder)) and (folder / "maps").is_dir() and not _set_aside(folder):
            return False
        del block[KEY]      # type: ignore[attr-defined]
        return True
    return lods.forget_lost({"projection": other}, prop_dir)


# ---- the folders -----------------------------------------------------------------------------------------

def _named(prop: Mapping[str, Any], folder: str) -> list[str]:
    """The folders bake_NNN of `folder` ("projection", or a size's of the LODs) that one of the prop's bakes is in."""
    files = [PurePosixPath(made["glb"]) for bake in bakes(prop) for made in (bake, *(bake.get("lods") or []))]
    return list(dict.fromkeys(file.parent.name for file in files if str(file.parent.parent) == folder))


def _numbered(root: Path) -> list[Path]:
    """The bakes in a real folder `root`, the oldest first (never one that is still being written: bake_NNN.tmp)."""
    from .space import _entries, _own_folder        # (space.py imports projects.py through exports.py)

    found = [(int(match[1]), entry) for entry in _entries(root)
             if (match := _BAKE_DIR.fullmatch(entry.name)) and _own_folder(entry)]
    return [entry for _number, entry in sorted(found)]


def _folders(prop_dir: Path) -> Iterator[str]:
    """Where bakes of the prop are, never through a link."""
    from .space import _entries, _own_folder

    if not all(map(_own_folder, (prop_dir, prop_dir / FOLDER))):
        return
    yield FOLDER
    for size in _entries(prop_dir / lods.FOLDER):           # (_entries: none of a folder that is a link)
        if _own_folder(size):
            yield f"{lods.FOLDER}/{size.name}"


def _painted(folder: Path) -> bool:
    """The artist painted on a map in this bake's folder: the bake's own is kept beside it."""
    return any((folder / "maps").glob("*.unpainted.png"))


def _set_aside(folder: Path) -> bool:
    """A bake's folder becomes painted_NNN: nothing removes it, and its maps are there for the artist -> whether it did."""
    to = folder.with_name(folder.name.replace("bake_", "painted_"))
    if to.exists():
        to = to.with_name(f"{to.name}_{time.time_ns()}")
    try:
        folder.rename(to)
    except OSError as e:
        log.warning("The painted bake %s could not be set aside: %s", folder, e)
        return False
    log.info("The prop no longer has the painted bake %s; its maps are kept in %s", folder, to.name)
    return True


def tidy(prop_dir: Path, prop: Mapping[str, Any], newest: bool = False, agreed: str | None = None) -> None:
    """Remove the bakes the prop no longer has. `prop` is the prop as it was just saved: what it names stays, both bakes
    and their LODs, and a folder it names nothing in is left alone. The newest of a folder stays too, but with `newest`:
    the next bake there takes the number after it, and a page would take a new LOD of the same name for the one it has.
    One with painting goes only when it is `agreed` (the GLB of the other bake the new one replaced, which had nothing of
    its own or the artist's yes); any other is set aside.
    Best effort: a file another program holds open stays, and the next bake tries again."""
    from .space import _remove

    for folder in _folders(prop_dir):
        named = _named(prop, folder)
        for entry in _numbered(prop_dir / folder)[:None if newest else -1] if named else []:
            if entry.name in named:
                continue
            if folder == FOLDER and _painted(entry) and f"{FOLDER}/{entry.name}" != str(PurePosixPath(agreed or "").parent):
                _set_aside(entry)
            else:
                _remove(entry)


def protected(prop_dir: Path, prop: Mapping[str, Any], folder: str) -> dict[str, Any]:
    """What the launcher is told of the bakes in `folder` it must leave ("keep", "keep_too") while it bakes another one
    there. A launcher started before Spellcast3D was updated reads "keep" alone: it leaves that one and the newest two,
    the new bake among them, so "keep" is the one it would remove. Should that be both (a bake that was never recorded
    lies there, and cannot be removed): Held."""
    named = _named(prop, folder)
    if len(named) < 2:
        return {"keep": named[0]} if named else {}
    tidy(prop_dir, prop, newest=True)           # (one that was never recorded: no page has seen it)
    older = {entry.name for entry in _numbered(prop_dir / folder)[:-1]}
    going = [name for name in named if name in older]
    if len(going) > 1:
        raise Held(HELD)
    first = going[0] if going else named[0]
    return {"keep": first, "keep_too": [name for name in named if name != first]}
