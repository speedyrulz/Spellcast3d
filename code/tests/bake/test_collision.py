"""Collision for game engines: the convex parts of a model (spellbake.collision) and the files they go into
(spellbake.convert, export_worker.py's "collision").

The shapes are solids whose inside is known exactly (boxes, a ball, a ring), so how far a part sticks out of the model
and what it misses are measured against the solid, not against another program's hulls. The files are read back by
Spellcast3D's own readers (fbx.parse_fbx, test_fbx's, test_glb's), Assimp where it is installed, and trimesh.
"""

from __future__ import annotations

import io
import json
import struct
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import export_worker
from spellbake import fbx, glb
from spellbake.collision import MAX_PARTS, MAX_VERTICES, Hull, _filled, _hull, _volume, convex_parts
from spellbake.convert import COLLISION, convert, placement_of
from test_engine_maps import _high
from test_export import QUARTER_TURN, _bake_box, _lines, _request, model  # noqa: F401  (model: a fixture)
from test_fbx import _child, _contents, _parse
from test_glb import accessor, parse, validate, views_aligned

Mesh = tuple[np.ndarray, np.ndarray]
Box = tuple[tuple[float, float, float], tuple[float, float, float]]        # (its size, its centre)

CHAIR: list[Box] = [*[((.06, .45, .06), (x, .225, z)) for x in (-.2, .2) for z in (-.2, .2)],
                    ((.5, .06, .5), (0, .48, 0)), ((.5, .5, .05), (0, .75, -.22))]
TABLE: list[Box] = [*[((.08, .7, .08), (x, .35, z)) for x in (-.7, .7) for z in (-.35, .35)],
                    ((1.6, .05, .9), (0, .725, 0))]
ARCH: list[Box] = [((.2, 1, .2), (-.5, .5, 0)), ((.2, 1, .2), (.5, .5, 0)), ((1.2, .2, .2), (0, 1.1, 0))]
CORNER: list[Box] = [((1, .2, .3), (.5, .1, 0)), ((.2, .8, .3), (.1, .6, 0))]
CRATE: list[Box] = [((1, .6, .8), (0, 0, 0))]


def _boxes(boxes: list[Box]) -> Mesh:
    corners = np.stack(np.meshgrid(*[(-.5, .5)] * 3, indexing="ij"), -1).reshape(-1, 3)
    sides = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
                      (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
    return (np.concatenate([corners * size + centre for size, centre in boxes]),
            np.concatenate([sides + 8 * k for k in range(len(boxes))]))


def _ring(around: int = 48, across: int = 16) -> Mesh:
    """A ring of the radius 0.4, 0.24 thick, standing in the xy plane."""
    u, v = np.meshgrid(np.arange(around), np.arange(across), indexing="ij")
    a, b = 2 * np.pi * u / around, 2 * np.pi * v / across
    points = np.stack([(.4 + .12 * np.cos(b)) * np.cos(a), (.4 + .12 * np.cos(b)) * np.sin(a), .12 * np.sin(b)], -1)

    def at(i: int, j: int) -> np.ndarray:
        return (((u + i) % around) * across + (v + j) % across).reshape(-1)
    return points.reshape(-1, 3), np.concatenate([np.stack([at(0, 0), at(1, 0), at(1, 1)], 1),
                                                  np.stack([at(0, 0), at(1, 1), at(0, 1)], 1)])


def _ball(times: int = 3) -> Mesh:
    points, faces = _finer((np.concatenate([np.eye(3), -np.eye(3)]), np.array(
        [(0, 1, 2), (1, 3, 2), (3, 4, 2), (4, 0, 2), (1, 0, 5), (3, 1, 5), (4, 3, 5), (0, 4, 5)])), times)
    return points / np.linalg.norm(points, axis=1)[:, None], faces


def _finer(mesh: Mesh, times: int) -> Mesh:
    """Every triangle in four, `times` over; no corner is shared."""
    corners = mesh[0][mesh[1]]
    for _ in range(times):
        a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        corners = np.concatenate([np.stack(t, 1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
    return corners.reshape(-1, 3), np.arange(3 * len(corners)).reshape(-1, 3)


def _torn(mesh: Mesh, triangles: int) -> Mesh:
    """As a generated model comes: many small triangles, uneven by 0.1% of its size, one in twenty missing."""
    rng = np.random.default_rng(5)
    times = int(np.ceil(np.log(triangles / len(mesh[1])) / np.log(4)))
    points, faces = _finer(mesh, times)
    _, same = np.unique(points.round(9), axis=0, return_inverse=True)
    points = points + rng.normal(0, .001, (same.max() + 1, 3))[same.reshape(-1)]
    return points, faces[rng.random(len(faces)) > .05]


def _out_of_boxes(boxes: list[Box]) -> Callable[[np.ndarray], np.ndarray]:
    def distance(points: np.ndarray) -> np.ndarray:
        each = [np.abs(points - centre) - np.array(size) / 2 for size, centre in boxes]
        return np.min([np.linalg.norm(np.maximum(e, 0), axis=1) for e in each], axis=0)
    return distance


def _out_of_ring(points: np.ndarray) -> np.ndarray:
    return np.maximum(np.hypot(np.hypot(points[:, 0], points[:, 1]) - .4, points[:, 2]) - .12, 0)


def _surface(mesh: Mesh, count: int = 6000) -> np.ndarray:
    corners = mesh[0][mesh[1]]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    rng = np.random.default_rng(1)
    u, v = np.sort(rng.random((2, count)), axis=0)
    a, b, c = np.moveaxis(corners[rng.choice(len(area), count, p=area / area.sum())], 1, 0)
    return a * u[:, None] + b * (v - u)[:, None] + c * (1 - v)[:, None]


def _beyond(hull: Hull, points: np.ndarray) -> np.ndarray:
    """How far each point is outside the hull's planes (0: in it)."""
    a, b, c = (hull[0][hull[1][:, k]] for k in range(3))
    normals = np.cross(b - a, c - a)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return np.maximum((points @ normals.T - (normals * a).sum(1)).max(1), 0)


def _check(parts: list[Hull]) -> None:
    """Closed, wound outwards, convex, and small enough for every engine."""
    assert len(parts) <= MAX_PARTS
    for vertices, triangles in parts:
        assert 4 <= len(vertices) <= MAX_VERTICES and len(triangles) == 2 * len(vertices) - 4 <= 124
        edges = {(a, b) for t in triangles.tolist() for a, b in zip(t, t[1:] + t[:1])}
        assert len(edges) == 3 * len(triangles) and all((b, a) in edges for a, b in edges), "not closed"
        assert set(triangles.reshape(-1).tolist()) == set(range(len(vertices)))
        assert _volume((vertices, triangles)) > 0, "inside out"
        assert _beyond((vertices, triangles), vertices).max() < 1e-5 * np.ptp(vertices, axis=0).max(), "not convex"


# ---- the parts ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("boxes", "count"), [(CRATE, 1), (CORNER, 2), (ARCH, 3), (TABLE, 5), (CHAIR, 6)])
def test_a_prop_of_boxes_gets_a_part_for_each_of_them(boxes: list[Box], count: int) -> None:
    mesh = _boxes(boxes)
    parts = convex_parts(*mesh)
    _check(parts)
    assert len(parts) == count
    size = np.ptp(mesh[0], axis=0).max()
    missed = np.min([_beyond(part, _surface(mesh)) for part in parts], axis=0)
    assert missed.max() < .003 * size
    out = np.concatenate([_out_of_boxes(boxes)(_surface(part)) for part in parts])
    assert out.max() < .015 * size and np.mean(out) < .002 * size
    if count == 1:
        assert len(parts[0][0]) == 8 and _volume(parts[0]) == pytest.approx(.48)


def test_a_ball_is_one_part_and_a_ring_keeps_its_hole() -> None:
    ball = convex_parts(*_ball())
    _check(ball)
    assert len(ball) == 1 and _beyond(ball[0], _ball()[0]).max() < .03 * 2
    ring = convex_parts(*_ring())
    _check(ring)
    assert len(ring) > 3
    assert min(_beyond(part, np.zeros((1, 3)))[0] for part in ring) > .15, "the hole, of the radius 0.28"
    assert np.min([_beyond(part, _ring()[0]) for part in ring], axis=0).max() < .01
    assert max(_out_of_ring(_surface(part)).max() for part in ring) < .1


@pytest.mark.parametrize("turned", [0.0, 35.0])
def test_a_torn_model_gets_the_parts_of_the_clean_one(turned: float) -> None:
    angle = np.radians(turned)
    turn = np.array([[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]])
    points, faces = _torn(_boxes(CHAIR), 60_000)
    parts = convex_parts(points @ turn.T, faces)
    _check(parts)
    assert 6 <= len(parts) <= 8
    out = np.concatenate([_out_of_boxes(CHAIR)(_surface(part) @ turn) for part in parts])
    assert np.quantile(out, .95) < .02
    assert np.min([_beyond(part, _surface((points @ turn.T, faces))) for part in parts], axis=0).max() < .01


def test_the_parts_do_not_depend_on_size_or_place_and_are_the_same_every_time() -> None:
    points, faces = _boxes(CHAIR)
    parts = convex_parts(points, faces)
    for (first, one), (second, other) in zip(parts, convex_parts(points, faces), strict=True):
        assert np.array_equal(first, second) and np.array_equal(one, other)
    for size, move in ((.02, (0, 0, 0)), (50.0, (300.0, -20.0, 7.0))):
        other_parts = convex_parts(points * size + move, faces)
        _check(other_parts)
        assert len(other_parts) == len(parts)
        for (vertices, _), (moved, _) in zip(parts, other_parts):
            np.testing.assert_allclose((np.stack([moved.min(0), moved.max(0)]) - move) / size,
                                       np.stack([vertices.min(0), vertices.max(0)]), atol=1e-6)


@pytest.mark.parametrize("shape", ["sheet", "ring", "chair"])
def test_nor_on_how_its_points_are_split(shape: str) -> None:
    """The same hulls, corner for corner. The sheet is bent a little, a thickness of nothing: whether it is cut hangs by
    a hair, and a rounding in the last digit decided it."""
    across, along = (n.reshape(-1) for n in np.meshgrid(*[np.linspace(-1, 1, 20)] * 2, indexing="ij"))
    a = (np.arange(19)[:, None] * 20 + np.arange(19)).reshape(-1)
    sheet = (np.stack([across, .5 * across * across, along], 1),
             np.concatenate([np.stack([a, a + 1, a + 20], 1), np.stack([a + 1, a + 21, a + 20], 1)]))
    points, faces = {"sheet": lambda: sheet, "ring": _ring, "chair": lambda: _boxes(CHAIR)}[shape]()
    parts = convex_parts(points, faces)
    _check(parts)
    split = points[faces].reshape(-1, 3), np.arange(faces.size).reshape(-1, 3)
    for (other_points, other_faces), size, move in ((split, 1.0, (0, 0, 0)), ((points, faces), 1000.0, (0, 0, 0)),
                                                    (split, .02, (3.0, -.5, .7))):
        others = convex_parts(other_points * size + move, other_faces)
        assert len(others) == len(parts)
        for (vertices, triangles), (moved, same) in zip(parts, others):
            assert np.array_equal(triangles, same)
            np.testing.assert_allclose((moved - move) / size, vertices, atol=1e-8)


def test_thin_loose_doubled_and_broken_triangles() -> None:
    tilt = np.linalg.qr(np.array([(1.0, .3, .2), (0, 1, .4), (.1, 0, 1)]))[0]
    for size, turn in (((1, .005, .6), np.eye(3)), ((.01, 1, .01), np.eye(3)), ((1, .005, .6), tilt)):   # plate, rod
        points, faces = _boxes([(size, (0, 0, 0))])
        parts = convex_parts(points @ turn, faces if np.linalg.det(turn) > 0 else faces[:, ::-1])
        _check(parts)
        assert len(parts) == 1 and _volume(parts[0]) == pytest.approx(np.prod(size), rel=1e-6)
    loose = _boxes([((.3, .3, .3), (0, 0, 0)), ((.2, .2, .2), (1, 0, .3)), ((.1, .8, .1), (.2, .4, 1))])
    parts = convex_parts(*loose)
    _check(parts)
    assert len(parts) == 3 and sum(map(_volume, parts)) == pytest.approx(.043, rel=.01)
    # The same with every triangle twice, points no triangle uses (one no number), and triangles without an area
    points = np.concatenate([loose[0], [[np.nan] * 3, [9, 9, 9]]])
    again = convex_parts(points, np.concatenate([loose[1], loose[1][:, ::-1], [[0, 0, 0], [0, 1, 1]]]))
    assert [len(v) for v, _ in again] == [len(v) for v, _ in parts]
    # Two sheets standing on each other: neither has a thickness, the model has
    sheets = np.array([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1), (0, 1, 0), (1, 1, 0)], float)
    parts = convex_parts(sheets, np.array([(0, 2, 1), (0, 3, 2), (0, 1, 5), (0, 5, 4)]))
    _check(parts)
    assert len(parts) == 2 and np.min([_beyond(part, sheets) for part in parts], axis=0).max() < 1e-6


def _barrel(around: int = 64) -> Mesh:
    """A closed barrel of long, narrow triangles."""
    profile = np.array([(0, 0), (.35, 0), (.45, .5), (.35, 1), (0, 1)])
    turn = 2 * np.pi * np.arange(around) / around
    points = np.stack([np.outer(profile[:, 0], np.cos(turn)), np.repeat(profile[:, 1:], around, 1),
                       np.outer(profile[:, 0], np.sin(turn))], -1).reshape(-1, 3)
    j, k = (n.reshape(-1) for n in np.meshgrid(np.arange(4), np.arange(around), indexing="ij"))
    a, b, c, d = j * around + k, j * around + (k + 1) % around, (j + 1) * around + k, (j + 1) * around + (k + 1) % around
    return points, np.concatenate([np.stack([a, c, b], 1), np.stack([b, c, d], 1)])


def test_the_outside_does_not_get_into_a_closed_model() -> None:
    """However large, narrow or slanted its triangles are, the grid is filled: a barrel is one part, not its staves."""
    parts = convex_parts(*_barrel())
    _check(parts)
    assert len(parts) == 1
    rng = np.random.default_rng(2)
    for mesh, volume in ((_barrel(), .525), (_boxes(CRATE), .48), (_ball(1), 2.9)):
        for _ in range(12):
            points = mesh[0] @ np.linalg.qr(rng.normal(size=(3, 3)))[0]
            points = (points - points.min(0)) * 40.0
            surface, inside = _filled(points[mesh[1]])
            assert inside.sum() < volume * 40.0 ** 3 < (surface | inside).sum()


def test_a_flat_model_has_no_part() -> None:
    square = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 1), (0, 1, 1)], float)
    faces = np.array([(0, 1, 2), (0, 2, 3)])
    assert convex_parts(square, faces) == [] and convex_parts(square, faces[:0]) == []
    assert convex_parts(np.zeros((3, 3)), faces[:1]) == [] and convex_parts(np.full((4, 3), np.nan), faces) == []


def test_a_hull_is_closed_whatever_the_points() -> None:
    """Points in lines and planes, as models have them: grids, prisms, all turned any way and rounded to float32."""
    rng = np.random.default_rng(0)
    for number in range(150):
        count = int(rng.integers(8, 800))
        around = rng.integers(0, 24, count) * np.pi / 12
        points = [rng.random((count, 3)), rng.integers(0, 6, (count, 3)) / 6,
                  np.stack([np.cos(around), np.sin(around), rng.integers(0, 5, count)], 1)][number % 3]
        points = points @ np.linalg.qr(rng.normal(size=(3, 3)))[0].T
        points = np.float64(np.float32((points - points.min(0)) / np.ptp(points, axis=0).max()))
        hull = _hull(points)
        assert hull is not None
        _check([hull])
        assert len(hull[0]) >= 60 or _beyond(hull, points).max() < .01


def test_a_model_of_a_million_triangles_is_done_in_time() -> None:
    points, faces = _torn(_boxes(CHAIR), 1_000_000)
    assert len(faces) > 1_000_000
    started = time.perf_counter()
    parts = convex_parts(points, faces)
    seconds = time.perf_counter() - started
    _check(parts)
    assert 6 <= len(parts) <= 8
    assert seconds < 90, seconds            # about 7 s where it was written


# ---- the files ---------------------------------------------------------------------------------------------------

def _models(path: Path) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(name, points in metres, triangles) of each model of an FBX that hangs in its scene with a mesh of its own."""
    records = {node[0]: node for node in _parse(path)}
    objects = {node[1][0]: node for node in records["Objects"][2]}
    links = [tuple(node[1][1:3]) for node in records["Connections"][2]]
    counts = {node[1][0]: _child(node, "Count")[1][0] for node in records["Definitions"][2] if node[0] == "ObjectType"}
    out = []
    for key, node in objects.items():
        if node[0] == "Model":
            assert (key, 0) in links
            mesh, = [objects[child] for child, parent in links if parent == key and objects[child][0] == "Geometry"]
            index = np.asarray(_child(mesh, "PolygonVertexIndex")[1][0]).reshape(-1, 3)
            out.append((node[1][1].split("\0")[0], np.asarray(_child(mesh, "Vertices")[1][0]).reshape(-1, 3) / 100,
                        np.stack([index[:, 0], index[:, 1], ~index[:, 2]], 1)))
    assert counts["Model"] == counts["Geometry"] == len(out)
    assert _child(records["Definitions"], "Count")[1][0] == sum(counts.values())
    assert len(set(objects)) == len(records["Objects"][2]), "every object has an id of its own"
    return out


def _nodes(path: Path) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(name, points, triangles) of each collision node of a GLB, all of them in its scene."""
    document, binary = parse(path)
    out = []
    for index in document["scenes"][document["scene"]]["nodes"]:
        node = document["nodes"][index]
        if node.get("name", "").endswith("-convcolonly"):
            primitive, = document["meshes"][node["mesh"]]["primitives"]
            assert "material" not in primitive and set(node) == {"mesh", "name"}
            points = accessor(document, binary, primitive["attributes"]["POSITION"])
            entry = document["accessors"][primitive["attributes"]["POSITION"]]
            assert entry["min"] == points.min(0).tolist() and entry["max"] == points.max(0).tolist()
            out.append((node["name"], points, accessor(document, binary, primitive["indices"]).reshape(-1, 3)))
    return out


def _saved(path: Path, engine: str, name: str) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """The collision convert() put into the folder `path`, wherever the engine wants it."""
    if engine == "godot":
        return _nodes(path / "glb" / f"{name}.glb")
    models = _models(path / "fbx" / (f"{name}.fbx" if engine == "unreal" else f"{name}_collision.fbx"))
    return models[1:] if engine == "unreal" else models


def _outputs(folder: Path, engine: str) -> dict[str, Path]:
    return {fmt: folder / fmt for fmt in [COLLISION[engine][0]]}


def _write(path: Path, mesh: Mesh) -> Path:
    corners = mesh[0][mesh[1]]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals = np.repeat(normals / np.linalg.norm(normals, axis=1)[:, None], 3, axis=0)
    glb.write_glb(path, [glb.Primitive(corners.reshape(-1, 3), normals, np.arange(len(normals)).reshape(-1, 3),
                                       np.zeros((len(normals), 2)))], [glb.Material("clay")])
    return path


NAMES = {"unreal": [f"UCX_L_Arch_0{k}" for k in range(3)], "unity": [f"L_Arch_collision_0{k}" for k in range(3)],
         "godot": [f"L_Arch_collision_0{k}-convcolonly" for k in range(3)]}


@pytest.mark.parametrize("engine", list(COLLISION))
def test_each_engine_finds_the_parts_where_it_looks(tmp_path: Path, engine: str) -> None:
    src = _write(tmp_path / "arch.glb", _boxes(ARCH))
    result = convert(src, _outputs(tmp_path, engine), name="L_Arch", collision=engine)
    files = {"unreal": ["L_Arch.fbx"], "unity": ["L_Arch.fbx", "L_Arch_collision.fbx"], "godot": ["L_Arch.glb"]}[engine]
    fmt = COLLISION[engine][0]
    assert result[fmt]["files"] == files and result["warnings"] == []
    assert sorted(p.name for p in (tmp_path / fmt).iterdir()) == files
    parts = _saved(tmp_path, engine, "L_Arch")
    assert [name for name, _, _ in parts] == NAMES[engine]
    _check([(points, triangles) for _, points, triangles in parts])
    # (the parts of the points as the GLB keeps them: float32)
    expected = convex_parts(np.float32(_boxes(ARCH)[0]), _boxes(ARCH)[1])
    for (_, points, _), (vertices, _) in zip(parts, expected, strict=True):
        assert len(points) == len(vertices)
        np.testing.assert_allclose(points[np.lexsort(points.round(5).T)], vertices[np.lexsort(vertices.round(5).T)],
                                   atol=1e-6)
    if engine != "godot":
        assert _models(tmp_path / "fbx" / "L_Arch.fbx")[0][0] == "L_Arch"
        for file in files:
            data = (tmp_path / "fbx" / file).read_bytes()
            assert fbx._file_bytes(fbx.parse_fbx(data)) == data
    if engine == "unity":
        kinds = {node[0] for node in next(n for n in _parse(tmp_path / "fbx" / files[1]) if n[0] == "Objects")[2]}
        assert kinds == {"Geometry", "Model"}, "no material, no texture"


def _pieces(path: Path) -> list[Any]:
    """The records of an FBX that make up its render mesh, its materials and its maps."""
    objects = next(node for node in _parse(path) if node[0] == "Objects")[2]
    return [node for node in objects if "UCX_" not in str(node[1][1])]


def _same(one: Any, other: Any) -> bool:
    if isinstance(one, np.ndarray):
        return np.array_equal(one, other)
    if isinstance(one, (list, tuple)):
        return len(one) == len(other) and all(map(_same, one, other))
    return one == other


@pytest.mark.parametrize("placed", [False, True])
def test_the_model_itself_is_the_same_with_collision(model: dict[str, Any], tmp_path: Path, placed: bool) -> None:  # noqa: F811
    """Vertices, normals, tangents, UVs, triangles, materials and pictures, in each of the engines' files; and what
    collision does not go into is the same file."""
    src = model["folder"] / "model.glb"
    placement = placement_of({"move": [0, 1, 0], "turn": QUARTER_TURN, "scale": 2.0}) if placed else None
    asked: dict[str, Any] = {"name": "H_Crate", "placement": placement, "maps": ["basecolor"]}
    convert(src, {fmt: tmp_path / "none" / fmt for fmt in ("fbx", "obj", *(["glb"] if placed else []))}, **asked)
    before = {p.name: p.read_bytes() for p in (tmp_path / "none").rglob("*") if p.is_file()}
    if not placed:
        before["H_Crate.glb"] = src.read_bytes()
        (tmp_path / "none" / "H_Crate.glb").write_bytes(before["H_Crate.glb"])
    for engine in COLLISION:
        folders = {fmt: tmp_path / engine / fmt
                   for fmt in ("fbx", "obj", *(["glb"] if placed or engine == "godot" else []))}
        convert(src, folders, collision=engine, **asked)
        after = {p.name: p.read_bytes() for p in (tmp_path / engine).rglob("*") if p.is_file()}
        changed = {name for name in after if after[name] != before.get(name)}
        meant = {"unreal": "H_Crate.fbx", "unity": "H_Crate_collision.fbx", "godot": "H_Crate.glb"}
        assert changed == {meant[engine]}
    unreal = tmp_path / "unreal" / "fbx" / "H_Crate.fbx"
    assert _same(_pieces(unreal), _pieces(tmp_path / "none" / "fbx" / "H_Crate.fbx"))
    assert len(_contents(unreal)) == 5 and _contents(unreal) == _contents(tmp_path / "none" / "fbx" / "H_Crate.fbx")
    (old, old_binary), (new, new_binary) = (parse(next((tmp_path / which).rglob("H_Crate.glb")))
                                            for which in ("none", "godot"))
    validate(tmp_path / "godot" / "glb" / "H_Crate.glb")
    views_aligned(new, new_binary)
    assert new_binary[:len(old_binary)] == old_binary
    for key, value in old.items():
        if isinstance(value, list) and key not in ("buffers", "scenes"):
            assert new[key][:len(value)] == value, key
        elif key not in ("buffers", "scenes"):
            assert new[key] == value, key
    assert new["scenes"][0]["nodes"] == [0, 1] and set(new) == set(old)


@pytest.mark.parametrize("engine", list(COLLISION))
def test_the_parts_stand_where_the_prop_was_placed(tmp_path: Path, engine: str) -> None:
    """A turned, moved and scaled prop has the parts it had, turned, moved and scaled; so has one whose GLB carries its
    placement in a node (glb._place_scenes), whose parts must not get it twice."""
    src = _write(tmp_path / "chair.glb", _boxes(CHAIR))
    placement = placement_of({"move": [.5, 2, -1], "turn": [.1825741858, .3651483717, .5477225575, .7302967433],
                              "scale": .25})
    assert placement is not None
    rotation, move, scale = placement
    convert(src, _outputs(tmp_path / "made", engine), name="L_Chair", collision=engine)
    convert(src, _outputs(tmp_path / "placed", engine), name="L_Chair", collision=engine, placement=placement)
    made, placed = (_saved(tmp_path / which, engine, "L_Chair") for which in ("made", "placed"))
    for (name, points, triangles), (other, moved, others) in zip(made, placed, strict=True):
        assert name == other and len(triangles) == len(others)
        expected = (points @ rotation.T + move) * scale
        np.testing.assert_allclose([moved.min(0), moved.max(0)], [expected.min(0), expected.max(0)], atol=1e-5)

    data = src.read_bytes()             # the same model by a program that keeps a transform in the node
    length = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(data[20:20 + length])
    document["nodes"][0]["translation"] = [0.0, 0.0, 3.0]
    text = json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    rest = data[20 + length:]
    (tmp_path / "other.glb").write_bytes(struct.pack("<III", 0x46546C67, 2, 20 + len(text) + len(rest))
                                         + struct.pack("<II", len(text), 0x4E4F534A) + text + rest)
    convert(tmp_path / "other.glb", _outputs(tmp_path / "other", engine), name="L_Chair", collision=engine,
            placement=placement)
    ends = [np.concatenate([points for _, points, _ in _saved(tmp_path / which, engine, "L_Chair")])
            for which in ("made", "other")]
    expected = (((ends[0] + (0, 0, 3)) @ rotation.T) + move) * scale
    np.testing.assert_allclose([ends[1].min(0), ends[1].max(0)], [expected.min(0), expected.max(0)], atol=1e-5)
    if engine == "godot":
        validate(tmp_path / "other" / "glb" / "L_Chair.glb")


@pytest.mark.parametrize("engine", list(COLLISION))
def test_a_flat_model_is_saved_without_and_says_so(tmp_path: Path, engine: str) -> None:
    square = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], float)
    src = _write(tmp_path / "poster.glb", (square, np.array([(0, 1, 2), (0, 2, 3)])))
    result = convert(src, _outputs(tmp_path / engine, engine), name="H_Poster", collision=engine)
    fmt = COLLISION[engine][0]
    assert result[fmt]["files"] == [f"H_Poster.{fmt}"]
    assert result["warnings"] == ["H_Poster is saved without collision: the model is completely flat, and collision "
                                  "needs some thickness."]
    if engine == "godot":
        assert (tmp_path / engine / "glb" / "H_Poster.glb").read_bytes() == src.read_bytes()
    else:
        convert(src, {"fbx": tmp_path / "none"}, name="H_Poster")
        plain = (tmp_path / "none" / "H_Poster.fbx").read_bytes()
        assert (tmp_path / engine / "fbx" / "H_Poster.fbx").read_bytes() == plain


def test_a_directx_bake_keeps_its_own_normal_map_beside_the_parts(tmp_path: Path) -> None:
    bake_dir = _bake_box(tmp_path, alpha=False, normal_y="directx")
    directx = bake_dir / "maps" / "normal_directx.png"
    stdout = io.StringIO()
    request = _request(tmp_path, bake_dir / "projection.glb", outputs={"fbx": str(tmp_path / "fbx")}, name="L_Box",
                       normal_directx=str(directx), collision="unreal")
    assert export_worker.main([str(request)], stdout) == 0
    assert _lines(stdout)[-1]["result"]["fbx"]["files"] == ["L_Box.fbx"]
    assert _contents(tmp_path / "fbx" / "L_Box.fbx")["normal"] == directx.read_bytes()
    models = _models(tmp_path / "fbx" / "L_Box.fbx")
    assert [name for name, _, _ in models] == ["L_Box", "UCX_L_Box_00"] and len(models[1][1]) == 8
    np.testing.assert_allclose([models[1][1].min(0), models[1][1].max(0)], [models[0][1].min(0), models[0][1].max(0)],
                               atol=1e-6)


def test_what_the_worker_is_asked_is_checked(tmp_path: Path) -> None:
    src = tmp_path / "high.glb"
    _high(src)

    def ask(source: Path = src, **changes: Any) -> tuple[int, dict[str, Any]]:
        stdout = io.StringIO()
        code = export_worker.main([str(_request(tmp_path, source, **changes))], stdout)
        return code, _lines(stdout)[-1]

    glb_alone = {"outputs": {"glb": str(tmp_path / "glb")}}
    code, answer = ask(**glb_alone, collision="godot")          # a GLB without a placement, for Godot alone
    assert code == 0 and answer["result"]["glb"]["files"] == ["H_Crate.glb"]
    assert len(_nodes(tmp_path / "glb" / "H_Crate.glb")) == 1
    code, answer = ask(outputs={"obj": str(tmp_path / "obj")}, collision="unreal")      # (its FBX is there already)
    assert code == 0 and "H_Crate.obj" in answer["result"]["obj"]["files"]
    code, answer = ask(outputs={"fbx": str(tmp_path / "fbx")}, collision=None)
    assert code == 0 and answer["result"]["fbx"]["files"] == ["H_Crate.fbx"]
    own = tmp_path / "fbx" / "H_Crate.fbx"
    for source, wrong in ((src, {**glb_alone}), (src, {**glb_alone, "collision": "unreal"}),
                          (src, {"collision": "blender"}), (src, {"collision": True}), (src, {"collision": ["unity"]}),
                          (own, {"outputs": {"fbx": str(tmp_path / "x")}, "collision": "unreal"})):
        code, answer = ask(source, **wrong)
        assert code == 1 and answer["kind"] == "internal", wrong
        assert not (tmp_path / "x").exists()


def test_assimp_and_trimesh_read_the_parts(tmp_path: Path) -> None:
    trimesh = pytest.importorskip("trimesh")
    src = _write(tmp_path / "arch.glb", _boxes(ARCH))
    for engine in COLLISION:
        convert(src, _outputs(tmp_path / engine, engine), name="L_Arch", collision=engine)
    scene = trimesh.load(tmp_path / "godot" / "glb" / "L_Arch.glb", process=False)
    parts = [mesh for mesh in scene.geometry.values() if len(mesh.faces) < 36]
    assert len(parts) == 3 and all(mesh.is_watertight and mesh.volume > 0 for mesh in parts)
    assert NAMES["godot"] == sorted(node for node in scene.graph.nodes_geometry if node.endswith("convcolonly"))
    assimp = pytest.importorskip("assimp_py")
    for file, names in ((tmp_path / "unreal" / "fbx" / "L_Arch.fbx", ["L_Arch", *NAMES["unreal"]]),
                        (tmp_path / "unity" / "fbx" / "L_Arch_collision.fbx", NAMES["unity"])):
        read = assimp.import_file(str(file), assimp.Process_Triangulate)
        assert [mesh.name for mesh in read.meshes] == names
        points = np.concatenate([np.array(mesh.vertices).reshape(-1, 3) for mesh in read.meshes[-3:]]) / 100
        np.testing.assert_allclose([points.min(0), points.max(0)], [(-.6, 0, -.1), (.6, 1.2, .1)], atol=1e-5)
        for mesh in read.meshes[-3:]:           # each normal is its triangle's
            corners = np.array(mesh.vertices).reshape(-1, 3)[np.array(mesh.indices).reshape(-1, 3)]
            normals = np.array(mesh.normals).reshape(-1, 3)[np.array(mesh.indices).reshape(-1, 3)[:, 0]]
            meant = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            assert ((meant / np.linalg.norm(meant, axis=1)[:, None] * normals).sum(1) > .999).all()
