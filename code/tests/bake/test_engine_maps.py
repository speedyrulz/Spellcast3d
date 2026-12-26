"""The files a game engine gets, made by the real worker (export_worker.py, spellbake.convert) and by the hub around it
(spellcast/exports.py, engines.py): the normal map in the direction asked for wherever it is, the loose maps beside the
FBX, and a painting in both. What is asked of the worker is tested in tests/test_engines.py; here the pictures are
looked at. The bakes are a box onto itself (512 px) under a high poly whose normal map tilts every way.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import export_worker
from spellbake import glb
from spellbake.bake import bake
from spellbake.convert import LOOSE_MAPS, convert
from spellbake.sampling import CLAMP_TO_EDGE
from spellbake.settings import BakeSettings
from test_export import SIZE, _bake_box, _box, _lines, _png, _read, _request, model  # noqa: F401  (model: a fixture)
from test_fbx import _contents
from test_glb import image_bytes, parse


def _turned(normal: np.ndarray) -> np.ndarray:
    out = normal.copy()
    out[..., 1] = 255 - out[..., 1]
    return out


def _pixels(png: bytes) -> np.ndarray:
    return _read(io.BytesIO(png))       # type: ignore[arg-type]


def _tilted(size: int = SIZE) -> np.ndarray:
    tilt = np.random.default_rng(3).uniform(-0.5, 0.5, (size, size, 2))
    normal = np.concatenate([tilt, np.sqrt(1.0 - (tilt ** 2).sum(-1, keepdims=True))], -1)
    return np.round((normal + 1.0) * 127.5).astype(np.uint8)


def _high(path: Path, *, normal: bool = True, occlusion: bool = True) -> dict[str, np.ndarray]:
    """A box with one material: base colour, an ORM map (without `occlusion` its red channel is no AO), a normal map."""
    rng = np.random.default_rng(4)
    maps = {"basecolor": rng.integers(0, 256, (SIZE, SIZE, 3), np.uint8),
            "orm": rng.integers(0, 256, (SIZE, SIZE, 3), np.uint8), "normal": _tilted()}
    orm = glb.Texture(_png(maps["orm"]), "orm", CLAMP_TO_EDGE, CLAMP_TO_EDGE)
    material = glb.Material("clay", base_color=glb.Texture(_png(maps["basecolor"])), metallic_roughness=orm,
                            occlusion=orm if occlusion else None,
                            normal=glb.Texture(_png(maps["normal"])) if normal else None)
    positions, normals, uvs, faces = _box()
    glb.write_glb(path, [glb.Primitive(positions, normals, faces, uvs, material=0)], [material])
    return maps


# ---- the worker --------------------------------------------------------------------------------------------------

def test_the_normal_map_alone_is_turned(tmp_path: Path) -> None:
    source = _high(tmp_path / "high.glb")
    plain = convert(tmp_path / "high.glb", {f: tmp_path / "plain" / f for f in ("fbx", "obj")}, name="H_Box")
    turned = convert(tmp_path / "high.glb", {f: tmp_path / "turned" / f for f in ("fbx", "obj")}, name="H_Box",
                     flip_normal=True, maps=["normal_directx"])
    assert plain["fbx"]["files"] == ["H_Box.fbx"] and turned["fbx"]["files"] == ["H_Box.fbx", "H_Box_normal_directx.png"]
    before, after = (_contents(tmp_path / which / "fbx" / "H_Box.fbx") for which in ("plain", "turned"))
    assert before.keys() == after.keys() and {key for key in after if after[key] != before[key]} == {"normal"}
    assert np.array_equal(_pixels(before["normal"]), source["normal"])
    assert np.array_equal(_pixels(after["normal"]), _turned(source["normal"]))          # green alone
    for fmt in ("fbx", "obj"):
        assert (tmp_path / "turned" / fmt / "H_Box_normal_directx.png").read_bytes() == after["normal"]
    data = (tmp_path / "turned" / "fbx" / "H_Box.fbx").read_bytes()
    assert b"H_Box_normal_directx.png" in data and b"H_Box_normal.png" not in data
    points = [(tmp_path / which / "obj" / "H_Box.obj").read_bytes() for which in ("plain", "turned")]
    assert points[0] == points[1]
    mtl = [(tmp_path / which / "obj" / "H_Box.mtl").read_text(encoding="utf-8") for which in ("plain", "turned")]
    assert mtl[0].replace("H_Box_normal.png", "H_Box_normal_directx.png") == mtl[1] != mtl[0]
    assert set(turned["obj"]["files"]) ^ set(plain["obj"]["files"]) == {"H_Box_normal.png", "H_Box_normal_directx.png"}


def test_a_model_without_a_normal_map_has_none_to_turn(tmp_path: Path) -> None:
    _high(tmp_path / "high.glb", normal=False)
    for which, asked in (("plain", {}), ("turned", {"flip_normal": True})):
        convert(tmp_path / "high.glb", {f: tmp_path / which / f for f in ("fbx", "obj")}, name="H_Box", **asked)
    assert _contents(tmp_path / "plain" / "fbx" / "H_Box.fbx") == _contents(tmp_path / "turned" / "fbx" / "H_Box.fbx")
    files = [{p.name: p.read_bytes() for p in (tmp_path / which / "obj").iterdir()} for which in ("plain", "turned")]
    assert files[0] == files[1]
    result = convert(tmp_path / "high.glb", {"fbx": tmp_path / "loose"}, name="H_Box", flip_normal=True,
                     maps=["normal", "normal_directx", "roughness"])
    assert result["fbx"]["files"] == ["H_Box.fbx", "H_Box_roughness.png"]


@pytest.mark.parametrize("occlusion", [True, False])
def test_the_loose_maps_of_a_model_with_one_material(tmp_path: Path, occlusion: bool) -> None:
    source = _high(tmp_path / "high.glb", occlusion=occlusion)
    result = convert(tmp_path / "high.glb", {"fbx": tmp_path / "fbx"}, name="H_Box", maps=list(LOOSE_MAPS))
    maps = {"basecolor", "normal", "orm", "roughness", "metallic", *(["ao"] if occlusion else [])}
    assert sorted(result["fbx"]["files"]) == sorted(["H_Box.fbx", *(f"H_Box_{m}.png" for m in maps)])
    assert {p.name for p in (tmp_path / "fbx").iterdir()} == set(result["fbx"]["files"])
    saved = {m: _read(tmp_path / "fbx" / f"H_Box_{m}.png") for m in maps}
    assert np.array_equal(saved["basecolor"], source["basecolor"]) and np.array_equal(saved["normal"], source["normal"])
    orm = source["orm"].copy()
    if not occlusion:           # glTF gives that channel no meaning then: a map read as ORM must not be dark there
        orm[..., 0] = 255
    assert np.array_equal(saved["orm"], orm), "glTF's own"
    assert np.array_equal(saved["roughness"], orm[..., 1]) and np.array_equal(saved["metallic"], orm[..., 2])


def test_the_loose_maps_of_a_model_with_several_materials(model: dict[str, Any], tmp_path: Path) -> None:  # noqa: F811
    """Each map with its material's name, its factors folded in; a material of plain values has none."""
    result = convert(model["folder"] / "model.glb", {"fbx": tmp_path / "fbx"}, name="H_Crate", flip_normal=True,
                     maps=["basecolor", "normal_directx", "orm", "emissive", "opacity", "height"])
    names = [f"H_Crate_Painted_wood_{m}.png" for m in ("basecolor", "normal_directx", "orm", "emissive", "opacity")]
    assert sorted(result["fbx"]["files"]) == sorted(["H_Crate.fbx", *names])
    # The same pictures the OBJ has, and in the FBX
    folder, beside = tmp_path / "fbx", model["out"] / "obj"
    for key in ("basecolor", "emissive", "opacity"):
        assert (folder / f"H_Crate_Painted_wood_{key}.png").read_bytes() \
            == (beside / f"H_Crate_Painted_wood_{key}.png").read_bytes()
    grey = [_read(beside / f"H_Crate_Painted_wood_{key}.png") for key in ("ao", "roughness", "metallic")]
    assert np.array_equal(_read(folder / "H_Crate_Painted_wood_orm.png"), np.stack(grey, axis=-1))
    embedded = _contents(folder / "H_Crate.fbx")
    assert embedded["Painted_wood_normal"] == (folder / "H_Crate_Painted_wood_normal_directx.png").read_bytes()
    assert np.array_equal(_pixels(embedded["Painted_wood_normal"]), _turned(model["maps"]["normal"]))


def test_what_the_worker_is_asked_is_checked(tmp_path: Path) -> None:
    _high(tmp_path / "high.glb")
    fbx = {"fbx": str(tmp_path / "cache" / "fbx")}
    asked = {"outputs": fbx, "flip_normal": True, "maps": ["normal_directx", "orm"]}
    stdout = io.StringIO()
    assert export_worker.main([str(_request(tmp_path, tmp_path / "high.glb", **asked))], stdout) == 0
    files = ["H_Crate.fbx", "H_Crate_normal_directx.png", "H_Crate_orm.png"]
    assert sorted(_lines(stdout)[-1]["result"]["fbx"]["files"]) == files
    assert sorted(p.name for p in (tmp_path / "cache" / "fbx").iterdir()) == files
    own = tmp_path / "cache" / "fbx" / "H_Crate.fbx"
    for src, wrong in ((tmp_path / "high.glb", {"flip_normal": 1}), (tmp_path / "high.glb", {"maps": "orm"}),
                       (tmp_path / "high.glb", {"maps": ["../x"]}), (own, {"maps": ["orm"]}), (own, {"flip_normal": True})):
        stdout = io.StringIO()
        request = _request(tmp_path, src, outputs={"fbx": str(tmp_path / "x")}, **wrong)
        assert export_worker.main([str(request)], stdout) == 1 and _lines(stdout)[-1]["kind"] == "internal", wrong
        assert not (tmp_path / "x").exists()


# ---- a prop, saved by the hub ------------------------------------------------------------------------------------

MAP_IDS = ("basecolor", "normal", "normal_directx", "roughness", "metallic", "ao", "orm", "height")


@pytest.fixture(scope="module")
def bakes(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """The same box baked for OpenGL and for DirectX -> {direction: bake folder}, high.glb beside each."""
    out = {}
    for direction in ("opengl", "directx"):
        folder = tmp_path_factory.mktemp(direction)
        _high(folder / "high.glb")
        positions, _normals, uvs, faces = _box()
        lines = [f"v {x} {y} {z}" for x, y, z in positions] + [f"vt {u} {v}" for u, v in uvs]
        lines += ["f " + " ".join(f"{i + 1}/{i + 1}" for i in face) for face in faces]
        (folder / "low.obj").write_text("\n".join(lines) + "\n", encoding="utf-8")
        settings = BakeSettings(texture_size=512, quality=1, ao=True, height=True, repack_uvs=False, export_obj=True,
                                export_fbx=True, normal_y=direction)
        out[direction] = bake(folder / "high.glb", folder / "low.obj", folder / "bake_001", settings, threads=2).folder
    assert (out["directx"] / "maps" / "normal_directx.png").is_file()
    assert _read(out["opengl"] / "maps" / "normal.png")[..., 1].std() > 10, "a normal map with something to turn"
    return out


Save = Callable[..., Path]


@pytest.fixture
def saver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bakes: dict[str, Path]) -> Callable[..., Any]:
    """saver(direction) -> (the prop's bake folder, save(engine, stage, format[, collision]) -> the folder it saved into,
    empty before): a project whose prop has that bake, saved by the hub with the real worker in a process of its own."""
    exports = pytest.importorskip("spellcast.exports", reason="the hub's side runs here too")
    from spellcast import paths
    from spellcast.projects import ProjectStore

    monkeypatch.setattr(paths, "venv_python", lambda _venv: Path(sys.executable))

    def make(direction: str) -> tuple[Path, Save]:
        store = ProjectStore(tmp_path / direction / "projects", tmp_path / direction / "exports")
        store.create_project("P")
        pid = store.add_prop("P", "Box")["id"]
        root = store.prop_dir("P", pid)
        shutil.copytree(bakes[direction], root / "projection" / "bake_001")
        (root / "mesh").mkdir()
        shutil.copyfile(bakes[direction].parent / "high.glb", root / "mesh" / "mesh.glb")
        store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
        maps = [m for m in MAP_IDS if (root / "projection/bake_001/maps" / f"{m}.png").is_file()]
        store.apply_stage_patch("P", pid, "projection", {
            "glb": "projection/bake_001/projection.glb", "fbx": "projection/bake_001/projection.fbx",
            "obj": "projection/bake_001/export/projection.obj", "source_mesh": "mesh/mesh.glb", "stale": False,
            "maps": [{"id": m, "path": f"projection/bake_001/maps/{m}.png"} for m in maps]})
        exporter = exports.Exporter(store, exports.run_export_worker, lambda _fmt: None)

        def save(engine: str | None, stage: str, fmt: str, collision: bool = False) -> Path:
            store.patch_project("P", {"export": {"engine": engine, "collision": collision}})
            folder = store.export_dir(store.get_project("P")) / "Box"
            shutil.rmtree(folder, ignore_errors=True)
            saved = exporter.save_prop("P", pid, stage, fmt)
            assert sorted(saved.answer(False)["files"]) == sorted(p.name for p in folder.iterdir())
            assert saved.warnings == []
            return folder

        return root / "projection" / "bake_001", save

    return make


def _files(folder: Path) -> set[str]:
    return {p.name for p in folder.iterdir()}


def _maps(name: str, *maps: str) -> set[str]:
    return {f"{name}_{m}.png" for m in maps}


UNREAL = ("basecolor", "normal_directx", "orm", "height")
UNITY = ("basecolor", "normal", "metallic", "roughness", "ao", "height")


def test_every_map_an_engine_asks_for_is_one_the_worker_knows() -> None:
    from spellcast import engines

    assert all(set(save.maps) <= set(LOOSE_MAPS) for save in engines.ENGINES.values())


def test_an_opengl_bake_saved_for_unreal_is_a_directx_bake(saver: Any, bakes: dict[str, Path]) -> None:
    (bake_dir, save), (_dir, save_directx) = saver("opengl"), saver("directx")
    folder, meant = save("unreal", "projection", "fbx"), save_directx("unreal", "projection", "fbx")
    assert _files(folder) == _files(meant) == {"L_Box.fbx"} | _maps("L_Box", *UNREAL)
    directx = (bakes["directx"] / "maps" / "normal_directx.png").read_bytes()
    assert (meant / "L_Box_normal_directx.png").read_bytes() == directx == _contents(meant / "L_Box.fbx")["normal"]
    embedded, own = _contents(folder / "L_Box.fbx"), _contents(meant / "L_Box.fbx")
    assert embedded.keys() == own.keys()
    for key in embedded:
        assert np.array_equal(_pixels(embedded[key]), _pixels(own[key])), key
    assert (folder / "L_Box_normal_directx.png").read_bytes() == embedded["normal"]
    for key in ("basecolor", "orm", "height"):
        assert (folder / f"L_Box_{key}.png").read_bytes() == (bake_dir / "maps" / f"{key}.png").read_bytes()

    # The OBJ: the same map, and every one the bake's own OBJ comes with
    as_ever = _files(save(None, "projection", "obj"))
    folder = save("unreal", "projection", "obj")
    assert _files(folder) == as_ever | {"L_Box_normal_directx.png"} and {"L_Box_orm.png", "L_Box_height.png"} <= as_ever
    assert np.array_equal(_read(folder / "L_Box_normal_directx.png"), _pixels(directx))
    mtl = (folder / "L_Box.mtl").read_text(encoding="utf-8")
    assert "norm L_Box_normal_directx.png" in mtl.splitlines() and "L_Box_normal.png" not in mtl


def test_a_directx_bake_saved_for_unity_is_an_opengl_bake(saver: Any) -> None:
    bake_dir, save = saver("directx")
    normal = (bake_dir / "maps" / "normal.png").read_bytes()
    folder = save("unity", "projection", "fbx")
    assert _files(folder) == {"L_Box.fbx"} | _maps("L_Box", *UNITY)
    assert (folder / "L_Box_normal.png").read_bytes() == normal
    assert np.array_equal(_pixels(_contents(folder / "L_Box.fbx")["normal"]), _pixels(normal))
    data = (folder / "L_Box.fbx").read_bytes()
    assert b"L_Box_normal.png" in data and b"normal_directx" not in data
    as_ever = _files(save(None, "projection", "obj"))
    folder = save("unity", "projection", "obj")
    assert _files(folder) == as_ever
    assert "norm L_Box_normal.png" in (folder / "L_Box.mtl").read_text(encoding="utf-8").splitlines()


def test_a_per_vertex_bake_says_so(tmp_path: Path) -> None:
    """The bake.json the hub reads its warning from is the one the bake program writes."""
    exports = pytest.importorskip("spellcast.exports", reason="the hub's side runs here too")
    for basis in ("mikk", "per_vertex"):
        (tmp_path / basis).mkdir()
        folder = _bake_box(tmp_path / basis, alpha=False, tangent_basis=basis)
        assert exports._per_vertex({"dir": folder}) is (basis == "per_vertex")


def test_a_high_poly_saved_for_unreal_and_unity(saver: Any) -> None:
    _bake_dir, save = saver("opengl")
    folder = save("unreal", "mesh", "fbx")
    assert _files(folder) == {"H_Box.fbx"} | _maps("H_Box", "basecolor", "normal_directx", "orm")
    assert np.array_equal(_read(folder / "H_Box_normal_directx.png"), _turned(_tilted()))
    folder = save("unity", "mesh", "fbx")
    assert _files(folder) == {"H_Box.fbx"} | _maps("H_Box", *(m for m in UNITY if m != "height"))
    assert np.array_equal(_read(folder / "H_Box_normal.png"), _tilted())
    assert "H_Box_normal_directx.png" in _files(save("unreal", "mesh", "obj"))


@pytest.mark.parametrize("direction", ["opengl", "directx"])
def test_a_painted_normal_map_is_right_in_both_directions(saver: Any, tmp_path: Path, direction: str) -> None:
    bake_dir, save = saver(direction)
    for engine in ("unreal", "unity", None):            # (kept from before the painting: made again)
        save(engine, "projection", "fbx")
    painted = np.random.default_rng(9).integers(0, 256, (512, 512, 4), np.uint8)
    painted[..., 3] = 255
    painted.tofile(tmp_path / "paint.rgba")
    request = tmp_path / "repaint.json"
    request.write_text(json.dumps({"cmd": "repaint", "dir": str(bake_dir), "rgba": str(tmp_path / "paint.rgba"),
                                   "width": 512, "height": 512, "map": "normal"}), encoding="utf-8")
    assert export_worker.main([str(request)], io.StringIO()) == 0
    normal = painted[..., :3]
    for engine, name, meant in (("unity", "normal", normal), ("unreal", "normal_directx", _turned(normal)),
                                (None, None, normal if direction == "opengl" else _turned(normal))):
        folder = save(engine, "projection", "fbx")
        assert np.array_equal(_pixels(_contents(folder / "L_Box.fbx")["normal"]), meant), engine
        if name:
            assert np.array_equal(_read(folder / f"L_Box_{name}.png"), meant), engine
    for engine, name, meant in (("unity", "normal", normal), ("unreal", "normal_directx", _turned(normal))):
        assert np.array_equal(_read(save(engine, "projection", "obj") / f"L_Box_{name}.png"), meant), engine
    document, binary = parse(save("unreal", "projection", "glb") / "L_Box.glb")         # glTF's is OpenGL's
    shown = image_bytes(document, binary, document["materials"][0]["normalTexture"]["index"])
    assert np.array_equal(_pixels(shown), normal)
