"""Every prop of a project stood on the floor of its saved files at once, and put back (the "Stand all props on the
floor" button of the All Pivots page, static/js/stages/floorall.js; the routes are in projectroutes.py).

Each prop's placement (projects.check_placement) becomes the one the floor button beside the view gives the prop on
screen (viewer3d.js placeOnFloor): the files' origin under the middle of the model that page shows, turned as it is.
The models are measured here, from their vertices alone, so a hundred props take a moment and no model is loaded into
the page. The project keeps where the props stood before the button first moved them (its key KEY), so it can be taken
back after a reload and in another tab too.
"""

from __future__ import annotations

import logging
from array import array
from collections.abc import Collection, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from . import glbshape
from .projects import ProjectError, ProjectStore, check_placement, omnitexture_used, retopo_skipped

log = logging.getLogger(__name__)

# project.json: {prop id: {"before": its placement or null, "after": the one a press gave it}}. A later press adds to
# it, and "before" stays where the prop stood first, however often the button is pressed.
KEY = "stood"
# A prop that stands this near to its place on the floor, as a share of its own size, stands there already: the page's
# button and this module round a little differently.
NEAR = 1e-4
# A prop the button placed whose model of now would have it this much elsewhere, as a share of its size, is no longer on
# the floor: less is what any new clean mesh or bake of the same prop differs by, and nobody sees it (off_floor).
OFF = 0.01
ROUNDED = 2e-6          # (and a placement is stored to a millionth: for a tiny model that is the larger of the two)
AS_MADE: dict[str, list[float]] = {"move": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0, 1.0]}
NOTHING_BACK = ("There is nothing to put back: these props were put back already, or placed again since. Reload the "
                "page (F5).")


class Found(NamedTuple):
    """A prop with a finished model."""

    prop: dict[str, Any]
    before: dict[str, Any] | None       # its placement
    after: dict[str, Any] | None        # the one that stands it on the floor
    moves: bool                         # whether that is another place
    why: str | None                     # why it cannot be measured, in the artist's words


def finished(prop: dict[str, Any]) -> tuple[str, str] | None:
    """(stage, the key of its file) of the model All Pivots shows of the prop and Export all saves first: its bake, else
    its clean mesh, else its Omni-Texture while used, else its 3D model. rules.js finishedStage says the same."""
    skipped = retopo_skipped(prop)
    if prop["projection"].get("glb") and not skipped:
        return "projection", "glb"
    if prop["retopo"].get("obj") and not skipped:
        return "retopo", "obj"
    if omnitexture_used(prop):
        return "omnitexture", "glb"
    return ("mesh", "glb") if prop["mesh"].get("glb") else None


def plan(store: ProjectStore, project: str) -> dict[str, Any]:
    """What standing every prop on the floor would do; nothing is changed -> {"moves": the ids of the props that would
    move, "own": those of them that the artist moved before, "standing": how many stand there already, "problems": [{"id",
    "why"}] of those that cannot be measured}. A prop without a model, and the draft, are in none. One that stands where
    an earlier press put it (off_floor names those) is not the artist's own: it can follow its new model to the floor
    while those placed by hand stay."""
    data = store.get_project(project)
    stood, _gone = _kept(data)
    found = list(_found(store, project, data))
    return {"moves": [f.prop["id"] for f in found if f.moves],
            "own": [f.prop["id"] for f in found if f.moves and any((f.before or AS_MADE)["move"])
                    and not _still(f.prop, stood.get(f.prop["id"]))],
            "standing": sum(1 for f in found if not f.moves and f.why is None),
            "problems": [{"id": f.prop["id"], "why": f.why} for f in found if f.why is not None]}


def stand(store: ProjectStore, project: str, ids: Collection[str]) -> dict[str, Any]:
    """The props `ids` stood on the floor, in one write of the project -> {"moved": the ids of those that moved,
    "problems": as plan}. Where they stood is kept for put_back, with what earlier presses can still put back; a press
    that moves none leaves what is kept."""
    # Measured before the lock is taken: under it, only what changed meanwhile is measured again (_measured).
    for _ in _found(store, project, store.get_project(project), ids):
        pass
    with store._lock:
        data = store._read(project)
        found = list(_found(store, project, data, ids))
        stood, gone = _kept(data)
        moved = []
        for prop, before, after, moves, _why in found:
            if moves:
                kept = stood.get(prop["id"])
                stood[prop["id"]] = {"before": kept["before"] if _still(prop, kept) else before, "after": after}
                prop["placement"] = after
                moved.append(prop["id"])
        if moved:
            data[KEY] = stood | gone
            store._write(project, data)
    log.info("Stood %d props of %s on the floor", len(moved), project)
    return {"moved": moved, "problems": [{"id": f.prop["id"], "why": f.why} for f in found if f.why is not None]}


def put_back(store: ProjectStore, project: str) -> dict[str, Any]:
    """The props the button stood on the floor back where they were before it first moved them, in one write ->
    {"moved": their ids, "left": how many stay, because they were placed again since}. What is kept of those stays: once
    one stands on the floor again, it can go back too. 409 when there is none to put back."""
    with store._lock:
        data = store._read(project)
        stood, rest = _kept(data)
        moved, left = [], 0
        for prop in data["props"]:
            kept = stood.get(prop["id"])
            if kept is None:
                continue
            if _still(prop, kept):
                prop["placement"] = kept["before"]
                moved.append(prop["id"])
            else:
                rest[prop["id"]] = kept
                left += 1
        if rest != data.get(KEY, {}):       # (moved or not: the page counts what _kept left out until it is gone)
            data[KEY] = rest
            if not rest:
                del data[KEY]
            store._write(project, data)
        if not moved:
            raise ProjectError(NOTHING_BACK, 409)
    return {"moved": moved, "left": left}


def off_floor(store: ProjectStore, project: str) -> list[str]:
    """The ids of the props that stand exactly where a press put them, but whose finished model has changed since, so
    that the floor is now more than OFF of its size from there (static/js/stages/floorcheck.js). A prop placed by hand,
    before or since, is never one: nothing says that it should stand on the floor. Nothing is changed."""
    data = store.get_project(project)
    stood, _gone = _kept(data)
    ids = {prop["id"] for prop in data["props"] if _still(prop, stood.get(prop["id"]))}
    return [f.prop["id"] for f in _found(store, project, data, ids, OFF) if f.moves]


def _kept(data: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """What the project keeps to put back (KEY) -> (that of its props, that of props it does not list now: one deleted
    since may be restored). An entry that is none, or whose "before" no prop can have, is left out."""
    listed = {prop["id"] for prop in data["props"]}
    stood: dict[str, dict[str, Any]] = {}
    gone: dict[str, dict[str, Any]] = {}
    entries = data.get(KEY)
    for prop_id, kept in entries.items() if isinstance(entries, dict) else ():
        if not isinstance(kept, dict) or not {"before", "after"} <= set(kept):
            continue
        try:
            check_placement(kept["before"])
        except ProjectError:
            continue                    # (a hand-edited file: the saves could not use it)
        (stood if prop_id in listed else gone)[prop_id] = kept
    return stood, gone


def _still(prop: dict[str, Any], kept: dict[str, Any] | None) -> bool:
    """Whether the prop stands where a press put it (`kept`: what is kept of it)."""
    return kept is not None and prop.get("placement") == kept["after"]


def _found(store: ProjectStore, project: str, data: dict[str, Any],
           ids: Collection[str] | None = None, near: float = NEAR) -> Iterator[Found]:
    """Every prop of `data` (those of `ids`; None: all) that has a finished model, measured. near: see _on_floor."""
    for prop in data["props"]:
        model = finished(prop)
        if model is None or prop["draft"] or (ids is not None and prop["id"] not in ids):
            continue
        try:
            stands = check_placement(prop.get("placement"))
        except ProjectError:
            stands = None               # (a hand-edited file: as good as none)
        before = prop["placement"] if stands else None
        try:
            after, moves = _on_floor(store.result_file(project, prop, *model), stands or AS_MADE, near)
        except glbshape.ShapeError as e:
            yield Found(prop, before, None, False, str(e))
        else:
            yield Found(prop, before, after, moves, None)


def _on_floor(file: Path | None, placement: dict[str, Any], near: float) -> tuple[dict[str, Any] | None, bool]:
    """(the placement that stands the model `file` on the floor, turned as `placement` turns it; whether that moves it
    from there by more than `near` of its size). ShapeError when it cannot be measured."""
    if file is None:
        raise glbshape.ShapeError("Its model file is missing.")
    turn = placement["turn"]
    try:
        stat = file.stat()
        low, high = _measured(str(file), stat.st_size, stat.st_mtime_ns, tuple(turn))
    except OSError as e:
        raise glbshape.ShapeError("Its model file could not be read.") from e
    move = [-(low[0] + high[0]) / 2, -low[1], -(low[2] + high[2]) / 2]
    try:
        after = check_placement({"move": move, "turn": turn})
    except ProjectError as e:
        raise glbshape.ShapeError("Its model lies too far from the origin.") from e
    least = max(near * max(h - lo for lo, h in zip(low, high)), ROUNDED)
    return after, any(abs(a - b) > least for a, b in zip(placement["move"], move))


@lru_cache(maxsize=4096)
def _measured(path: str, size: int, mtime_ns: int, turn: tuple[float, ...]) -> glbshape.Box:
    """The corners of the model file, turned. Kept while the file is the same (`size`, `mtime_ns`): the page asks what
    would move, then for the move."""
    with open(path, "rb") as file:
        if path.lower().endswith(".obj"):
            return glbshape.extent([_obj_points(file)], turn)
        return glbshape.box(file, turn)


def _obj_points(lines: Iterator[bytes]) -> glbshape.Axes:
    """The vertices a clean mesh's faces use, as the viewer draws it: one that no face names is not on screen."""
    axes = array("d"), array("d"), array("d")
    used: set[int] = set()
    try:
        for line in lines:
            if line[:2] == b"v ":
                for axis, number in zip(axes, line.split()[1:4], strict=True):
                    axis.append(float(number))
            elif line[:2] == b"f ":
                for corner in line.split()[1:]:
                    at = int(corner.split(b"/", 1)[0])
                    used.add(at - 1 if at > 0 else len(axes[0]) + at)
        points = [array("d", (axis[at] for at in used)) for axis in axes]
    except (ValueError, IndexError) as e:
        raise glbshape.ShapeError("The clean mesh's file cannot be read.") from e
    if not used:
        raise glbshape.ShapeError("The model has no vertices.")
    return points[0], points[1], points[2]
