"""Every prop of a project stood on the floor at once and put back (spellcast/floor.py and its routes): the numbers are
the page's own (viewer3d.js placeOnFloor), nothing is measured or moved that should not be, it is one write, and a
prop placed by hand always gets its place back. These run on every system; those that ask the page's own code need
Node.js, a developer tool."""

from __future__ import annotations

import base64
import io
import itertools
import json
import math
import os
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import exports, floor, glbshape
from spellcast.projects import PROJECT_FILE, ProjectError, ProjectStore, check_placement
from spellcast.server import create_app
from spellcast.settings import SettingsStore
from spellcast.ziproutes import BEING_BACKED_UP
from test_projection_hub import FakeConverter
from test_real_size import QUARTER_TURN, _glb

STATIC = Path(__file__).resolve().parents[1] / "spellcast" / "static"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

# 2 x 1 x 4, its lowest point at y = 1, its middle at (2, 1.5, 3), in two parts.
MODEL = _glb([(1, 1, 1), (3, 1.2, 1)], [(1, 2, 5), (2, 1.1, 2)])
ON_FLOOR = [-2.0, -1.0, -3.0]
# The same corners as a clean mesh; the last vertex is in no face, so it is not on screen.
LOW = b"# a clean mesh\nv 1 1 1\nv 3 1.2 1\nv 1 2 5\nv 2 1.1 2\nv 50 -50 50\nvn 0 1 0\nf 1//1 2//1 3//1 4//1\n"
AS_MADE = [0.0, 0.0, 0.0, 1.0]
TILTED = [math.sin(0.4) * n / math.sqrt(14) for n in (1, 2, 3)] + [math.cos(0.4)]


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    return store


@pytest.fixture
def client(store: ProjectStore, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client


def _file(store: ProjectStore, prop_id: str, rel: str) -> Path:
    return store.prop_dir("P", prop_id) / rel


def _prop(store: ProjectStore, name: str, glb: bytes | None = MODEL, placement: Any = None) -> str:
    """A prop with a 3D model (None: without) that stands at `placement` -> its id."""
    prop_id = store.add_prop("P", name)["id"]
    if glb is not None:
        _file(store, prop_id, "mesh").mkdir(parents=True, exist_ok=True)
        _file(store, prop_id, "mesh/mesh.glb").write_bytes(glb)
        store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb"})
    if placement is not None:
        store.patch_prop("P", prop_id, {"placement": placement})
    return prop_id


def _at(*move: float, turn: list[float] = AS_MADE) -> dict[str, Any]:
    return {"move": [float(n) for n in move], "turn": turn}


def _where(store: ProjectStore, prop_id: str) -> Any:
    return store.get_prop("P", prop_id).get("placement")


def _saved(store: ProjectStore) -> dict[str, Any]:
    return json.loads((store.project_dir("P") / PROJECT_FILE).read_bytes())


def _edit(store: ProjectStore, change: Any) -> None:
    """project.json changed by hand."""
    data = _saved(store)
    change(data)
    (store.project_dir("P") / PROJECT_FILE).write_bytes(json.dumps(data).encode("utf-8"))


@pytest.fixture
def writes(store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The project's writes from now on: empty it when the props are made."""
    seen: list[str] = []
    real = store._write
    monkeypatch.setattr(store, "_write", lambda project, data: (seen.append(project), real(project, data))[1])
    return seen


# ---- the same as the page ---------------------------------------------------------------------------------------------

def _node(script: str) -> Any:
    """`script` run by Node.js (read from stdin: a command line on Windows ends at 32 767 characters) -> what it says."""
    run = subprocess.run([NODE, "--input-type=module", "-"], input=script, capture_output=True, text=True,
                         encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


VIEWER = """
import { registerHooks } from 'node:module';
const STATIC = %s;
const cases = %s;
registerHooks({ resolve(s, c, next) {
  if (s === 'three') return { url: STATIC + 'vendor/three/build/three.module.js', shortCircuit: true };
  if (s.startsWith('three/addons/')) return { url: STATIC + 'vendor/three/examples/jsm/' + s.slice(13), shortCircuit: true };
  return next(s, c);
} });
const THREE = await import('three');
const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
const { OBJLoader } = await import('three/addons/loaders/OBJLoader.js');
const { viewer } = await import(STATIC + 'js/viewer3d.js');
viewer.orbit = { fit() {} };
const out = [];
for (const [kind, data, placement] of cases) {
  const bytes = Buffer.from(data, 'base64');
  const object = kind === 'obj' ? new OBJLoader().parse(bytes.toString())
    : (await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), '')).scene;
  viewer.current = new THREE.Group().add(object);
  object.position.set(0.3, -0.2, 0.1);            // wherever the view has it
  viewer.placed.move.fromArray(placement?.move || [0, 0, 0]);
  viewer.placed.turn.fromArray(placement?.turn || [0, 0, 0, 1]);
  object.quaternion.copy(viewer.placed.turn);
  out.push(viewer.placeOnFloor());
}
console.log(JSON.stringify(out));
process.exit(0);
"""


@needs_node
def test_a_prop_goes_where_the_button_beside_the_view_puts_it(store: ProjectStore) -> None:
    glb = _glb([(0.1, 0.2, -0.3), (0.9, -0.15, 0.2), (-0.7, 0.45, 0.35)], [(0.33, 0.77, 0.11), (-0.2, 0.1, -0.61)])
    # (quads, a corner with a normal alone, corners counted from the end, and a vertex no face names)
    obj = (b"v 0.1 0.2 -0.3\nv 0.9 -0.15 0.2\nv -0.7 0.45 0.35\nv 0.33 0.77 0.11\nv 9 -9 9\nvn 0 1 0\n"
           b"f 1//1 2//1 3//1 4//1\nv -0.2 0.1 -0.61\nf -1 -5 -4\n")
    placements = [None, _at(0.25, -0.5, 1), _at(0, 0, 0, turn=TILTED), _at(0.2, 0.3, -0.4, turn=QUARTER_TURN),
                  _at(-1, 2, 0.5, turn=TILTED)]
    cases, ids = [], []
    for kind, placement in itertools.product(("glb", "obj"), placements):
        prop_id = _prop(store, f"{kind} {len(ids)}", glb, placement)
        if kind == "obj":
            _file(store, prop_id, "retopo").mkdir(parents=True, exist_ok=True)
            _file(store, prop_id, "retopo/retopo.obj").write_bytes(obj)
            store.apply_stage_patch("P", prop_id, "retopo", {"obj": "retopo/retopo.obj"})
        ids.append(prop_id)
        cases.append([kind, base64.b64encode(obj if kind == "obj" else glb).decode(), _where(store, prop_id)])
    assert floor.stand(store, "P", ids) == {"moved": ids, "problems": []}
    page = _node(VIEWER % (json.dumps(STATIC.as_uri() + "/"), json.dumps(cases)))
    for (kind, _data, placement), viewer, prop_id in zip(cases, page, ids, strict=True):
        hub = _where(store, prop_id)
        assert hub["move"] == pytest.approx(viewer["move"], abs=2e-6), (kind, placement)
        assert hub["turn"] == pytest.approx(viewer["turn"], abs=1e-8), (kind, placement)
    assert floor.plan(store, "P") == {"moves": [], "own": [], "standing": len(ids), "problems": []}
    # A prop the page's button placed stands on the floor for the hub too.
    for prop_id, viewer in zip(ids, page):
        store.patch_prop("P", prop_id, {"placement": viewer})
    assert floor.plan(store, "P")["moves"] == []


@needs_node
def test_the_model_measured_is_the_one_the_page_shows(store: ProjectStore) -> None:
    base = store.add_prop("P", "Barrel")
    props = []
    for bake, low, omni, chosen, mesh, sizes in itertools.product((0, 1), (0, 1), (0, 1), (0, 1), (0, 1), ([], [2])):
        prop = json.loads(json.dumps(base))
        prop["projection"]["glb"] = "projection/bake_001/projection.glb" if bake else None
        prop["retopo"]["obj"] = "retopo/retopo.obj" if low else None
        prop["retopo"]["settings"]["sizes"] = sizes
        prop["omnitexture"].update(glb="omnitexture/ot_001/textured.glb" if omni else None, source_mesh="mesh/mesh.glb",
                                   views=["front"])
        prop["omnitexture"]["settings"]["chosen"] = bool(chosen)
        prop["mesh"]["glb"] = "mesh/mesh.glb" if mesh else None
        props.append(prop)
    rules = json.dumps((STATIC / "js" / "stages" / "rules.js").as_uri())
    page = _node(f"import {{ finishedStage }} from {rules};\n"
                 f"console.log(JSON.stringify({json.dumps(props)}.map(finishedStage)));")
    hub = [floor.finished(prop) for prop in props]
    assert [found and found[0] for found in hub] == page
    assert set(page) == {"projection", "retopo", "omnitexture", "mesh", None}
    for prop, found in zip(props, hub):
        assert found is None or prop[found[0]][found[1]]            # (the key of a file it has)


# ---- measuring --------------------------------------------------------------------------------------------------------

def test_the_box_of_a_model_is_read_without_its_pictures() -> None:
    pictures = 1 << 20
    json_length = struct.unpack_from("<I", MODEL, 12)[0]
    binary = 20 + json_length
    length = struct.unpack_from("<I", MODEL, binary)[0] + pictures
    raw = MODEL[:binary] + struct.pack("<I", length) + MODEL[binary + 4:] + bytes(pictures)

    class Counting(io.BytesIO):
        count = 0

        def read(self, size: int | None = -1) -> bytes:
            data = super().read(size)
            Counting.count += len(data)
            return data

    low, high = glbshape.box(Counting(raw))
    assert (low, high) == (pytest.approx((1, 1, 1)), pytest.approx((3, 2, 5)))
    assert 0 < Counting.count < 2 * len(MODEL)


def test_a_flat_model_has_a_box_and_no_height() -> None:
    rug = _glb([(0, 0.5, 0), (2, 0.5, 0), (0, 0.5, 4)])
    assert glbshape.box(io.BytesIO(rug)) == ((0, 0.5, 0), (2, 0.5, 4))
    with pytest.raises(glbshape.ShapeError, match="flat"):
        glbshape.height(rug)


def test_the_box_of_a_turned_model_is_of_its_own_points() -> None:
    """Never the box of the turned box: a tilted model would hover over the floor."""
    diamond = _glb([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)])
    eighth = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
    low, high = glbshape.box(io.BytesIO(diamond), eighth)
    assert (low[1], high[1]) == pytest.approx((-math.sqrt(0.5), math.sqrt(0.5)))
    assert glbshape.height(diamond, eighth) == pytest.approx(math.sqrt(2))


# ---- what would move --------------------------------------------------------------------------------------------------

def test_the_plan_names_what_moves_and_changes_nothing(store: ProjectStore) -> None:
    plain = _prop(store, "Lamp")
    moved = _prop(store, "Shelf", placement=_at(0, 3, 0))
    turned = _prop(store, "Sign", placement=_at(0, 0, 0, turn=QUARTER_TURN))
    _prop(store, "Crate", placement=_at(*ON_FLOOR))
    _prop(store, "Box", placement=_at(-2.0002, -1, -3))                     # as good as there: a tenth of a permille
    near = _prop(store, "Bench", placement=_at(-2.01, -1, -3))              # (no longer)
    gone = _prop(store, "Rope")
    _file(store, gone, "mesh/mesh.glb").unlink()
    short = _prop(store, "Chain", MODEL[:-8])
    _prop(store, "Idea", None)
    far = _prop(store, "Moon", _glb([(5000, 0, 0), (5001, 1, 1)]))
    draft = store.ensure_draft("P")["id"]
    _edit(store, lambda data: [p["mesh"].update(glb="mesh/mesh.glb") for p in data["props"] if p["id"] == draft])
    before = (store.project_dir("P") / PROJECT_FILE).read_bytes()
    plan = floor.plan(store, "P")
    assert (store.project_dir("P") / PROJECT_FILE).read_bytes() == before
    assert plan["moves"] == [plain, moved, turned, near]
    assert plan["own"] == [moved, near]                                     # (turned alone, it still needs the floor)
    assert plan["standing"] == 2
    assert [p["id"] for p in plan["problems"]] == [gone, short, far]
    assert [p["why"] for p in plan["problems"]] == [
        "Its model file is missing.", "The model file has no data part.", "Its model lies too far from the origin."]


def test_a_tiny_model_stands_once_it_was_stood(store: ProjectStore) -> None:
    """A placement is kept to a millionth, which is much for a model a thousandth across."""
    lamp = _prop(store, "Lamp", _glb([(0.00012345, 0.00054321, 0.0007), (0.00098765, 0.0011111, 0.0003333)]))
    assert floor.stand(store, "P", [lamp])["moved"] == [lamp]
    assert floor.plan(store, "P")["moves"] == []


def test_a_placement_that_is_none_counts_as_none(store: ProjectStore) -> None:
    lamp = _prop(store, "Lamp")
    _edit(store, lambda data: data["props"][0].update(placement={"move": "up"}))
    plan = floor.plan(store, "P")
    assert (plan["moves"], plan["own"]) == ([lamp], [])
    floor.stand(store, "P", [lamp])
    assert _where(store, lamp) == _at(*ON_FLOOR)


def test_a_turn_of_another_length_is_measured_as_it_is_kept(store: ProjectStore) -> None:
    """A hand-edited one: the page and the saves would have it at unit length."""
    lamp = _prop(store, "Lamp")
    _edit(store, lambda data: data["props"][0].update(placement=_at(0, 0, 0, turn=[0, 0, 2, 0])))
    floor.stand(store, "P", [lamp])
    assert _where(store, lamp) == _at(2, 2, -3, turn=[0.0, 0.0, 1.0, 0.0])          # (upside down)
    assert floor.plan(store, "P")["moves"] == []


# ---- no longer on the floor -------------------------------------------------------------------------------------------

def _model(low: float) -> bytes:
    """MODEL (4 across) with its lowest point at y = `low`."""
    return _glb([(1, low, 1), (3, 1.2, 1)], [(1, 2, 5), (2, 1.1, 2)])


def test_a_new_model_takes_a_stood_prop_off_the_floor(client: TestClient, store: ProjectStore) -> None:
    def off() -> list[str]:
        return client.get("/api/projects/P/floor/off").json()["props"]

    def new_model(low: float, *ids: str) -> None:
        for prop_id in ids:
            file = _file(store, prop_id, "mesh/mesh.glb")
            made = file.stat().st_mtime_ns
            file.write_bytes(_model(low))
            os.utime(file, ns=(made + 10 ** 9, made + 10 ** 9))     # (Windows' clock may stand still between two writes)

    lamp, sign, shelf, rope = (_prop(store, name) for name in ("Lamp", "Sign", "Shelf", "Rope"))
    assert off() == []                                              # (none was stood: nothing says that they should be)
    floor.stand(store, "P", [lamp, sign, rope])
    store.patch_prop("P", shelf, {"placement": _at(*ON_FLOOR)})     # there as well, but by hand
    before = (store.project_dir("P") / PROJECT_FILE).read_bytes()
    assert off() == []

    new_model(0.97, lamp, sign, shelf, rope)                        # (less than a hundredth of its 4)
    assert off() == []
    new_model(0.95, lamp, sign, shelf)
    _file(store, rope, "mesh/mesh.glb").unlink()                    # (cannot be measured: not named)
    assert off() == [lamp, sign]
    assert (store.project_dir("P") / PROJECT_FILE).read_bytes() == before     # asking moves nothing

    store.patch_prop("P", sign, {"placement": _at(0, 1, 0)})        # placed by hand since
    assert off() == [lamp]
    # A clean mesh is what counts once there is one, as All Pivots shows it.
    _file(store, lamp, "retopo").mkdir(parents=True)
    _file(store, lamp, "retopo/retopo.obj").write_bytes(LOW)
    store.apply_stage_patch("P", lamp, "retopo", {"obj": "retopo/retopo.obj"})
    assert off() == []
    _file(store, lamp, "retopo/retopo.obj").write_bytes(LOW.replace(b"v 1 1 1", b"v 1 0.5 1"))
    assert off() == [lamp]
    floor.stand(store, "P", [lamp])
    assert off() == []


def test_a_stood_prop_with_a_new_model_goes_back_to_the_floor_without_those_placed_by_hand(store: ProjectStore) -> None:
    """The window's "Only the other N" leaves the artist's own alone (own): what the button placed is none of them."""
    lamp, sign, again = _prop(store, "Lamp"), _prop(store, "Sign"), _prop(store, "Again")
    floor.stand(store, "P", [lamp, sign, again])
    for prop_id in (sign, again):
        store.patch_prop("P", prop_id, {"placement": _at(0, 3, 0)})         # (a wall sign: by hand, after the press)
    floor.stand(store, "P", [again])
    for prop_id in (lamp, again):
        file = _file(store, prop_id, "mesh/mesh.glb")
        made = file.stat().st_mtime_ns
        file.write_bytes(_model(0))
        os.utime(file, ns=(made + 10 ** 9, made + 10 ** 9))
    plan = floor.plan(store, "P")
    assert (plan["moves"], plan["own"]) == ([lamp, sign, again], [sign])
    assert floor.off_floor(store, "P") == [lamp, again]
    floor.stand(store, "P", [prop_id for prop_id in plan["moves"] if prop_id not in plan["own"]])
    assert floor.off_floor(store, "P") == []
    assert _where(store, sign) == _at(0, 3, 0)


def test_only_the_props_the_button_placed_are_measured_and_each_model_once(
        store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    lamp, _other = _prop(store, "Lamp"), _prop(store, "Crate")
    floor.stand(store, "P", [lamp])
    floor._measured.cache_clear()
    read: list[Any] = []
    real = glbshape.box
    monkeypatch.setattr(glbshape, "box", lambda *args: (read.append(args), real(*args))[1])
    for _ in range(3):
        assert floor.off_floor(store, "P") == []
    assert len(read) == 1


# ---- standing them ----------------------------------------------------------------------------------------------------

def test_many_props_are_moved_in_one_write(store: ProjectStore, writes: list[str]) -> None:
    ids = [_prop(store, f"Prop {n}") for n in range(12)]
    writes.clear()
    assert floor.stand(store, "P", ids) == {"moved": ids, "problems": []}
    assert writes == ["P"]
    assert all(_where(store, i) == _at(*ON_FLOOR) for i in ids)
    kept = _saved(store)[floor.KEY]
    assert kept == {i: {"before": None, "after": _at(*ON_FLOOR)} for i in ids}

    assert floor.stand(store, "P", ids) == {"moved": [], "problems": []}      # they stand there: nothing is written,
    assert writes == ["P"] and _saved(store)[floor.KEY] == kept               # and the last press can still go back


def test_only_the_props_asked_for_move(store: ProjectStore) -> None:
    lamp, shelf = _prop(store, "Lamp"), _prop(store, "Shelf", placement=_at(0, 3, 0))
    assert floor.stand(store, "P", [lamp, "p_unknown"]) == {"moved": [lamp], "problems": []}
    assert _where(store, shelf) == _at(0, 3, 0)


def test_a_model_replaced_meanwhile_is_measured_again(store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    lamp = _prop(store, "Lamp")
    file = _file(store, lamp, "mesh/mesh.glb")
    floor.plan(store, "P")
    file.write_bytes(_glb([(0, 5, 0), (2, 6, 2), (1, 7, 1)]))
    floor.stand(store, "P", [lamp])
    assert _where(store, lamp) == _at(-1, -5, -1)

    # Also between the measuring and the lock.
    floor.put_back(store, "P")
    real = store._read
    reads: list[str] = []

    def read(project: str) -> dict[str, Any]:
        reads.append(project)
        if len(reads) == 2:
            file.write_bytes(_glb([(0, 9, 0), (4, 10, 2), (1, 11, 1), (1, 10, 1)]))
        return real(project)

    monkeypatch.setattr(store, "_read", read)
    floor.stand(store, "P", [lamp])
    monkeypatch.undo()
    assert _where(store, lamp) == _at(-2, -9, -1)


def test_a_model_gone_since_the_plan_is_said(store: ProjectStore) -> None:
    lamp, rope = _prop(store, "Lamp"), _prop(store, "Rope")
    assert floor.plan(store, "P")["moves"] == [lamp, rope]
    _file(store, rope, "mesh/mesh.glb").unlink()
    assert floor.stand(store, "P", [lamp, rope]) == {
        "moved": [lamp], "problems": [{"id": rope, "why": "Its model file is missing."}]}


# ---- putting them back ------------------------------------------------------------------------------------------------

def test_every_prop_goes_back_exactly_also_after_a_restart(store: ProjectStore) -> None:
    lamp = _prop(store, "Lamp")
    shelf = _prop(store, "Shelf", placement=_at(0.1, 3.123456, 0, turn=TILTED))
    sign = _prop(store, "Sign")
    before = [_where(store, i) for i in (lamp, shelf, sign)]
    assert before[0] is None
    floor.stand(store, "P", [lamp, shelf, sign])
    store.patch_prop("P", sign, {"placement": _at(0, 7, 0)})                  # placed again since: it stays
    again = ProjectStore(store.root, store.exports)
    assert floor.put_back(again, "P") == {"moved": [lamp, shelf], "left": 1}
    assert [_where(again, i) for i in (lamp, shelf, sign)] == [None, before[1], _at(0, 7, 0)]
    assert list(_saved(again)[floor.KEY]) == [sign]
    with pytest.raises(ProjectError) as refused:
        floor.put_back(again, "P")
    assert refused.value.status_code == 409
    store.patch_prop("P", sign, {"placement": _at(*ON_FLOOR)})                # that placement taken back: it goes back too
    assert floor.put_back(store, "P") == {"moved": [sign], "left": 0}
    assert _where(store, sign) is None and floor.KEY not in _saved(store)


def test_a_second_press_keeps_what_the_first_can_put_back(store: ProjectStore) -> None:
    """A placement by hand is not lost, whatever is pressed after the press that moved it."""
    lamp = _prop(store, "Lamp", placement=_at(1, 2, 3))
    floor.stand(store, "P", [lamp])
    crate = _prop(store, "Crate")
    assert floor.stand(store, "P", [lamp, crate])["moved"] == [crate]
    # Made again, its model is taller: it moves once more, and still goes back to where it stood at first.
    _file(store, lamp, "mesh/mesh.glb").write_bytes(_glb([(0, 5, 0), (2, 6, 2), (1, 7, 1)]))
    assert floor.stand(store, "P", [lamp, crate])["moved"] == [lamp]
    assert _where(store, lamp) == _at(-1, -5, -1)
    assert floor.put_back(store, "P") == {"moved": [lamp, crate], "left": 0}
    assert (_where(store, lamp), _where(store, crate)) == (_at(1, 2, 3), None)


def test_a_prop_placed_between_two_presses_goes_back_to_that_place(store: ProjectStore) -> None:
    lamp = _prop(store, "Lamp", placement=_at(1, 2, 3))
    floor.stand(store, "P", [lamp])
    store.patch_prop("P", lamp, {"placement": _at(4, 5, 6)})
    floor.stand(store, "P", [lamp])
    floor.put_back(store, "P")
    assert _where(store, lamp) == _at(4, 5, 6)


def test_a_press_for_other_props_keeps_where_one_placed_since_stood(store: ProjectStore) -> None:
    """The lamp is dragged after a press, the next press leaves it there, and the drag is taken back (Ctrl+Z)."""
    lamp, crate = _prop(store, "Lamp", placement=_at(1, 2, 3)), _prop(store, "Crate")
    floor.stand(store, "P", [lamp])
    store.patch_prop("P", lamp, {"placement": _at(4, 5, 6)})
    floor.stand(store, "P", [crate])
    store.patch_prop("P", lamp, {"placement": _at(*ON_FLOOR)})
    assert floor.put_back(store, "P") == {"moved": [lamp, crate], "left": 0}
    assert _where(store, lamp) == _at(1, 2, 3)


@pytest.mark.parametrize("before", [{"move": "x"}, "up", {"move": [0, 0, 0], "turn": [0, 0, 0, 0]}])
def test_a_place_no_prop_can_have_is_never_put_back(store: ProjectStore, before: Any) -> None:
    lamp, shelf = _prop(store, "Lamp"), _prop(store, "Shelf")
    floor.stand(store, "P", [lamp, shelf])
    _edit(store, lambda data: data[floor.KEY][lamp].update(before=before))
    assert floor.put_back(store, "P") == {"moved": [shelf], "left": 0}
    assert _where(store, lamp) == _at(*ON_FLOOR)
    assert floor.KEY not in _saved(store)


def test_a_record_of_no_use_is_gone_once_it_was_tried(store: ProjectStore, writes: list[str]) -> None:
    """The page counts it on its button, so a press on that must not leave it there."""
    lamp = _prop(store, "Lamp")
    floor.stand(store, "P", [lamp])
    _edit(store, lambda data: data[floor.KEY][lamp].update(before={"move": "x"}))
    writes.clear()
    for _ in range(2):
        with pytest.raises(ProjectError) as refused:
            floor.put_back(store, "P")
        assert refused.value.status_code == 409
        assert floor.KEY not in _saved(store) and writes == ["P"]
    assert _where(store, lamp) == _at(*ON_FLOOR)


@pytest.mark.parametrize("kept", [None, [], "x", {"p_1": 3}, {}])
def test_a_damaged_record_puts_nothing_back_and_stops_no_press(store: ProjectStore, kept: Any) -> None:
    lamp = _prop(store, "Lamp")
    _edit(store, lambda data: data.update({floor.KEY: kept if kept != {} else {lamp: {"after": None}}}))
    with pytest.raises(ProjectError):
        floor.put_back(store, "P")
    assert floor.stand(store, "P", [lamp])["moved"] == [lamp]
    assert floor.put_back(store, "P")["moved"] == [lamp]


def test_a_prop_deleted_since_can_go_back_once_it_is_restored(store: ProjectStore) -> None:
    lamp, shelf = _prop(store, "Lamp", placement=_at(1, 2, 3)), _prop(store, "Shelf")
    floor.stand(store, "P", [lamp, shelf])
    deleted = store.delete_prop("P", lamp)
    crate = _prop(store, "Crate")
    floor.stand(store, "P", [crate])                                        # (neither a press nor an undo forgets it)
    assert floor.put_back(store, "P") == {"moved": [shelf, crate], "left": 0}
    assert list(_saved(store)[floor.KEY]) == [lamp]
    with pytest.raises(ProjectError):
        floor.put_back(store, "P")
    store.restore_prop("P", deleted)
    assert floor.put_back(store, "P") == {"moved": [lamp], "left": 0}
    assert _where(store, lamp) == _at(1, 2, 3) and floor.KEY not in _saved(store)


def test_a_drag_taken_back_leaves_the_prop_where_the_press_put_it(store: ProjectStore) -> None:
    """The page sends the press's own placement again (Ctrl+Z after a drag): the undo still knows it."""
    lamp = _prop(store, "Lamp", placement=_at(0.5, 0, 0, turn=TILTED))
    before = _where(store, lamp)
    floor.stand(store, "P", [lamp])
    after = _where(store, lamp)
    store.patch_prop("P", lamp, {"placement": _at(0, 9, 0, turn=TILTED)})
    store.patch_prop("P", lamp, {"placement": after})
    assert _where(store, lamp) == after
    assert floor.put_back(store, "P") == {"moved": [lamp], "left": 0}
    assert _where(store, lamp) == before


# ---- the saved files --------------------------------------------------------------------------------------------------

def test_with_a_height_the_saved_file_stands_on_the_floor(store: ProjectStore) -> None:
    lamp = _prop(store, "Lamp", placement=_at(0, 0.3, 0, turn=TILTED))
    _file(store, lamp, "retopo").mkdir(parents=True)
    _file(store, lamp, "retopo/retopo.obj").write_bytes(LOW)
    store.apply_stage_patch("P", lamp, "retopo", {"obj": "retopo/retopo.obj", "source": "mesh/mesh.glb"})
    store.patch_prop("P", lamp, {"height_m": 1.8})

    def save() -> tuple[list[list[float]], float]:
        """The corners of the saved low poly that a face names, and the scale of its high poly."""
        converter = FakeConverter()
        exports.Exporter(store, converter, lambda _fmt: None).save_all("P")
        text = (store.exports / "P" / "Lamp" / "L_Lamp_retopo.obj").read_text(encoding="utf-8")
        points = [[float(n) for n in line.split()[1:4]] for line in text.splitlines() if line.startswith("v ")]
        return points[:4], converter.placements[-1]["scale"]

    points, scale = save()
    assert abs(min(p[1] for p in points)) > 0.1
    assert floor.stand(store, "P", [lamp])["moved"] == [lamp]
    points, stood = save()
    assert stood == pytest.approx(scale)
    assert min(p[1] for p in points) == pytest.approx(0, abs=1e-5)
    for axis in (0, 2):
        along = [p[axis] for p in points]
        assert min(along) + max(along) == pytest.approx(0, abs=1e-5)


# ---- the routes -------------------------------------------------------------------------------------------------------

def test_the_routes(store: ProjectStore, client: TestClient) -> None:
    lamp, shelf = _prop(store, "Lamp"), _prop(store, "Shelf", placement=_at(0, 3, 0))
    url = "/api/projects/P/floor"
    assert client.get(url).json() == {"moves": [lamp, shelf], "own": [shelf], "standing": 0, "problems": []}
    for body in ({}, {"props": lamp}, {"props": [1]}, {"props": [lamp], "move": [0, 0, 0]}, [lamp]):
        assert client.post(url, json=body).status_code == 422, body
    assert _where(store, lamp) is None
    assert client.post(url + "/undo").status_code == 409
    assert client.post(url, json={"props": [lamp]}).json() == {"moved": [lamp], "problems": []}
    assert client.post(url + "/undo").json() == {"moved": [lamp], "left": 0}
    nowhere = "/api/projects/Nowhere/floor"
    answers = client.get(nowhere), client.post(nowhere, json={"props": []}), client.post(nowhere + "/undo")
    assert [answer.status_code for answer in answers] == [404] * 3


def test_nothing_is_moved_while_the_project_is_backed_up(store: ProjectStore, client: TestClient) -> None:
    lamp = _prop(store, "Lamp")
    floor.stand(store, "P", [lamp])
    hub = client.app.state.hub                      # type: ignore[attr-defined]
    hub.backing_up = "P"
    try:
        for url, body in (("/api/projects/P/floor", {"props": [lamp]}), ("/api/projects/P/floor/undo", None)):
            answer = client.post(url, json=body)
            assert (answer.status_code, answer.json()["detail"]) == (409, BEING_BACKED_UP)
        assert client.get("/api/projects/P/floor").status_code == 200       # (it changes nothing)
    finally:
        hub.backing_up = None
    assert _where(store, lamp) == _at(*ON_FLOOR)


def test_what_is_kept_is_a_placement_as_the_hub_stores_it(store: ProjectStore) -> None:
    lamp = _prop(store, "Lamp", placement=_at(0, 0, 0, turn=TILTED))
    floor.stand(store, "P", [lamp])
    after = _saved(store)[floor.KEY][lamp]["after"]
    assert after == _where(store, lamp) and check_placement(after)["move"] == after["move"]
