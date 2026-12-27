"""A prop's real-world height (prop["height_m"]): checked and stored by the hub, its model measured (glbshape.height),
and every saved file scaled to it (spellcast/exports.py) - and without one, saved exactly as before, so that the caches
of earlier saves stay good. Hub venv, on every system."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest

from spellcast import exports, glbshape
from spellcast.projects import ProjectError, ProjectStore, check_height
from test_projection_hub import FakeConverter
from test_prop_names import name_as_before

QUARTER_TURN = [0.0, 0.0, 0.707106781, 0.707106781]        # a quarter turn about Z: +X goes to +Y


def _glb(*parts: list[tuple[float, float, float]], **more: Any) -> bytes:
    """A GLB of one mesh with a primitive per part (its points); `more` overrides keys of the document."""
    binary, views, accessors = b"", [], []
    for points in parts:
        data = b"".join(struct.pack("<3f", *point) for point in points)
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)})
        accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(points), "type": "VEC3"})
        binary += data
    document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
                "meshes": [{"primitives": [{"attributes": {"POSITION": i}} for i in range(len(parts))]}],
                "buffers": [{"byteLength": len(binary)}], "bufferViews": views, "accessors": accessors, **more}
    text = json.dumps(document).encode("utf-8")
    text += b" " * (-len(text) % 4)
    return (struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(binary)) + struct.pack("<II", len(text), 0x4E4F534A)
            + text + struct.pack("<II", len(binary), 0x004E4942) + binary)


# 4 wide (X), 0.5 tall (Y) over its two parts, 1 deep (Z).
MODEL = _glb([(0, 0, 0), (4, 0.2, 0), (0, 0, 1)], [(1, 0.5, 0), (2, 0.1, 0), (1, 0.1, 0)])


def test_a_height_is_checked() -> None:
    assert check_height(None) is None
    assert check_height(1.8) == 1.8 and check_height(2) == 2.0 and check_height(0.12345678) == 0.123457
    assert check_height(0.001) == 0.001 and check_height(1000) == 1000.0
    for bad in (0, -1, 0.0009, 1000.1, float("nan"), float("inf"), "1.8", True, [1], {}):
        with pytest.raises(ProjectError):
            check_height(bad)


def test_the_models_height_counts_every_part_and_the_turn() -> None:
    assert glbshape.height(MODEL) == pytest.approx(0.5)
    assert glbshape.height(MODEL, [0.0, 0.0, 0.0, 1.0]) == pytest.approx(0.5)
    assert glbshape.height(MODEL, QUARTER_TURN) == pytest.approx(4.0)          # its width now stands up


@pytest.mark.parametrize("raw", [
    b"glTF but not really",
    _glb([(0, 0, 0), (1, 1, 0)], nodes=[{"mesh": 0, "scale": [2, 2, 2]}]),
    _glb([(0, 0, 0), (1, 1, 0)], nodes=[{"mesh": 0}, {"matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]}]),
    _glb([(0, 0, 0), (1, 1, 0)], extensionsUsed=["KHR_draco_mesh_compression"]),
    _glb([(0, 0, 0), (1, 1, 0)], skins=[{}]),
    _glb([(0, 0, 0), (1, 0, 0), (0, 0, 1)]),                                   # flat: no height to scale
    _glb([(0, 0, 0), (1, float("nan"), 0)]),
    _glb([(0, 0, 0), (1, 1, 0)], nodes=[]),
    MODEL[:-8],                                                                # cut short
])
def test_a_model_that_cannot_be_measured_is_refused(raw: bytes) -> None:
    with pytest.raises(glbshape.ShapeError):
        glbshape.height(raw)


def _project(tmp_path: Path) -> tuple[ProjectStore, str, Path]:
    """A project with one prop, "Crate": a 3D model (MODEL) and a clean mesh."""
    store = ProjectStore(tmp_path / "projects")
    store.create_project("Demo")
    pid = store.add_prop("Demo", "Crate")["id"]
    glb = store.prop_dir("Demo", pid) / "mesh" / "mesh.glb"
    glb.parent.mkdir(parents=True)
    glb.write_bytes(MODEL)
    store.apply_stage_patch("Demo", pid, "mesh", {"glb": "mesh/mesh.glb"})
    obj = store.prop_dir("Demo", pid) / "retopo" / "lato2.obj"
    obj.parent.mkdir(parents=True)
    obj.write_text("v 1 0 0\nvn 1 0 0\nf 1//1 1//1 1//1\n", encoding="utf-8")
    store.apply_stage_patch("Demo", pid, "retopo", {"obj": "retopo/lato2.obj", "method": "lato2", "source": "mesh/mesh.glb"})
    return store, pid, tmp_path / "exports" / "Demo" / "Crate"


def test_the_height_is_stored_and_cleared(tmp_path: Path) -> None:
    store, pid, _folder = _project(tmp_path)
    assert "height_m" not in store.get_prop("Demo", pid)                        # as older projects are
    assert store.patch_prop("Demo", pid, {"height_m": 1.8})["height_m"] == 1.8
    assert store.patch_prop("Demo", pid, {"name": "Crate"})["height_m"] == 1.8   # another change keeps it
    with pytest.raises(ProjectError):
        store.patch_prop("Demo", pid, {"height_m": -1})
    assert store.get_prop("Demo", pid)["height_m"] == 1.8
    assert store.patch_prop("Demo", pid, {"height_m": None})["height_m"] is None
    other = store.add_prop("Demo", "Barrel")
    assert other.get("height_m") is None                                        # never taken over from a prop before


def test_without_a_height_the_cache_key_is_byte_for_byte_as_before(tmp_path: Path) -> None:
    """What source.json holds decides whether a cache is made again: without a height, and without anything else in use,
    it is written exactly as earlier versions wrote it."""
    store, pid, _folder = _project(tmp_path)
    exporter = exports.Exporter(store, FakeConverter(), lambda fmt: None)
    prop_dir = store.prop_dir("Demo", pid)
    stat = (prop_dir / "mesh" / "mesh.glb").stat()
    head = (f'{{"source": {{"file": "mesh/mesh.glb", "size": {stat.st_size}, "mtime_ns": {stat.st_mtime_ns}, '
            f'"name": "H_Crate", "version": 2')
    exporter.save_prop("Demo", pid, "mesh", "fbx")
    cache = prop_dir / "export_cache" / "mesh" / "fbx" / "source.json"
    assert cache.read_text(encoding="utf-8") == head + '}, "files": ["H_Crate.fbx"]}'
    store.patch_prop("Demo", pid, {"placement": {"move": [0, 1, 0], "turn": [0, 0, 0, 1]}})
    exporter.save_prop("Demo", pid, "mesh", "fbx")
    assert cache.read_text(encoding="utf-8") == (
        head + ', "placement": {"move": [0.0, 1.0, 0.0], "turn": [0.0, 0.0, 0.0, 1.0]}}, "files": ["H_Crate.fbx"]}')


def test_every_file_is_scaled_to_the_height(tmp_path: Path) -> None:
    store, pid, folder = _project(tmp_path)
    converter = FakeConverter()
    exporter = exports.Exporter(store, converter, lambda fmt: None)
    exporter.save_prop("Demo", pid, "mesh", "glb")
    assert converter.calls == []                                                # as made: the model's own file

    store.patch_prop("Demo", pid, {"height_m": 2.0})
    assert exporter.save_all("Demo").warnings == []
    scaled = {"move": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0, 1.0], "scale": pytest.approx(4.0)}
    assert converter.placements == [scaled]                                     # H_: GLB, FBX and OBJ of one call
    assert converter.calls[0][1] == ["fbx", "glb", "obj"]
    assert (folder / "H_Crate.glb").read_bytes() == b"placed " + MODEL
    low = (folder / "L_Crate_retopo.obj").read_text(encoding="utf-8").splitlines()
    assert [float(n) for n in low[0].split()[1:]] == pytest.approx([4.0, 0.0, 0.0])
    assert [float(n) for n in low[1].split()[1:]] == pytest.approx([1.0, 0.0, 0.0])      # a normal is not scaled
    exporter.save_all("Demo")
    assert len(converter.calls) == 1                                            # kept while nothing changes

    store.patch_prop("Demo", pid, {"height_m": 1.0})
    exporter.save_prop("Demo", pid, "mesh", "glb")
    assert len(converter.calls) == 2 and converter.placements[-1]["scale"] == pytest.approx(2.0)

    # Turned on its side, the model is measured as it stands then; the move is scaled with it.
    store.patch_prop("Demo", pid, {"placement": {"move": [0, 1, 0], "turn": QUARTER_TURN}})
    exporter.save_all("Demo")
    assert converter.placements[-1]["scale"] == pytest.approx(0.25)
    low = (folder / "L_Crate_retopo.obj").read_text(encoding="utf-8").splitlines()
    assert [float(n) for n in low[0].split()[1:]] == pytest.approx([0.0, 0.5, 0.0], abs=1e-6)   # 0.25 x (R p + t)
    assert [float(n) for n in low[1].split()[1:]] == pytest.approx([0.0, 1.0, 0.0], abs=1e-6)


def test_a_bake_is_scaled_by_the_3d_models_height_and_measured_by_itself_without_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The L_ files take the 3D model's factor, so they lie on the H_ files; the bake's own FBX goes through its GLB,
    its own OBJ has its points scaled. Without the 3D model's file the bake's GLB is measured."""
    store, pid, folder = _project(tmp_path)
    bake = store.prop_dir("Demo", pid) / "projection"
    bake.mkdir()
    (bake / "projection.glb").write_bytes(_glb([(0, 0, 0), (1, 1, 0)]))          # 1 tall, unlike the 3D model
    (bake / "projection.fbx").write_bytes(b"the bake's own")
    (bake / "projection.obj").write_text("v 0 0.5 0\n", encoding="utf-8")
    baked = {"dir": bake, "glb": bake / "projection.glb", "fbx": bake / "projection.fbx",
             "obj": bake / "projection.obj", "maps": []}
    monkeypatch.setattr(store, "projection_files", lambda project, prop: baked)
    converter = FakeConverter()
    exporter = exports.Exporter(store, converter, lambda fmt: None)
    store.patch_prop("Demo", pid, {"height_m": 1.0})

    exporter.save_prop("Demo", pid, "projection", "fbx")
    assert converter.calls == [(baked["glb"], ["fbx"], "L_Crate")] and converter.placements[0]["scale"] == pytest.approx(2.0)
    exporter.save_prop("Demo", pid, "projection", "obj")
    assert (folder / "L_Crate.obj").read_text(encoding="utf-8").split() == ["v", "0", "1", "0"]

    (store.prop_dir("Demo", pid) / "mesh" / "mesh.glb").unlink()
    exporter.save_prop("Demo", pid, "projection", "glb")
    assert converter.placements[-1]["scale"] == pytest.approx(1.0)


def test_an_unmeasurable_model_is_never_saved_at_a_wrong_size(tmp_path: Path) -> None:
    store, pid, folder = _project(tmp_path)
    (store.prop_dir("Demo", pid) / "mesh" / "mesh.glb").write_bytes(_glb([(0, 0, 0), (1, 0, 1)]))     # flat
    exporter = exports.Exporter(store, FakeConverter(), lambda fmt: None)
    store.patch_prop("Demo", pid, {"height_m": 2.0})
    with pytest.raises(ProjectError) as e:
        exporter.save_prop("Demo", pid, "mesh", "glb")
    assert e.value.status_code == 409 and "has no height" in str(e.value) and "Height in the saved files" in str(e.value)
    with pytest.raises(ProjectError) as e:
        exporter.save_all("Demo")                                               # both versions, one reason, said once
    assert str(e.value).count("has no height") == 1
    assert not list(folder.glob("*"))


def test_two_props_of_one_name_are_each_warned_of(tmp_path: Path) -> None:
    store, pid, _folder = _project(tmp_path)
    flat = _glb([(0, 0, 0), (1, 0, 1)])
    ids = [pid, store.add_prop("Demo", "Crate")["id"], store.add_prop("Demo", "Barrel")["id"]]
    name_as_before(store, "Demo", {ids[1]: "Crate"})
    for prop_id in ids:
        glb = store.prop_dir("Demo", prop_id) / "mesh" / "mesh.glb"
        glb.parent.mkdir(parents=True, exist_ok=True)
        glb.write_bytes(MODEL if prop_id == ids[2] else flat)
        store.apply_stage_patch("Demo", prop_id, "mesh", {"glb": "mesh/mesh.glb"})
    for prop_id in ids[:2]:
        store.patch_prop("Demo", prop_id, {"height_m": 2.0})
    warnings = exports.Exporter(store, FakeConverter(), lambda fmt: None).save_all("Demo").warnings
    assert len(warnings) == 2 and warnings[0] == warnings[1] and warnings[0].startswith("Crate: ")


def test_the_worker_is_asked_with_the_scale_and_the_extra_keywords(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[dict[str, Any]] = []
    monkeypatch.setattr(exports, "_run_worker", lambda request, *args: asked.append(request) or {})
    outputs = {"fbx": tmp_path / "c" / "fbx"}
    placement = {"move": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0, 1.0], "scale": 2.0}
    exports.run_export_worker(tmp_path / "a.glb", outputs, "H_A", placement, None, normal_directx=tmp_path / "n.png")
    exports.run_export_worker(tmp_path / "a.glb", outputs, "H_A")
    assert asked[0]["placement"] == placement and asked[0]["normal_directx"] == str(tmp_path / "n.png")
    assert set(asked[1]) == {"cmd", "src", "name", "files", "outputs"}
