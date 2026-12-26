"""A real bake saved by the hub (spellcast/exports.py) with collision, through the real worker, for each engine: the
parts are where the engine looks for them, and the prop itself and its maps are what they are without. What the hub asks
for is tested in tests/test_exports_collision.py, the parts and their files in test_collision.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from test_collision import _models, _nodes
from test_engine_maps import _files, _pixels, bakes, saver  # noqa: F401  (two fixtures)
from test_fbx import _child, _contents, _parse
from test_glb import accessor, image_bytes, parse, validate


def _mesh(path: Path) -> dict[str, np.ndarray]:
    """The render mesh of an FBX, corner by corner."""
    objects = next(node for node in _parse(path) if node[0] == "Objects")[2]
    mesh = next(node for node in objects if node[0] == "Geometry")

    def layer(name: str, values: str) -> np.ndarray:
        return np.asarray(_child(_child(mesh, f"LayerElement{name}"), values)[1][0])

    indices = np.asarray(_child(mesh, "PolygonVertexIndex")[1][0])
    points = np.asarray(_child(mesh, "Vertices")[1][0]).reshape(-1, 3)
    assert np.array_equal(np.flatnonzero(indices < 0), np.arange(2, len(indices), 3)), "triangles"
    return {"positions": points[np.where(indices < 0, ~indices, indices)],
            "uvs": layer("UV", "UV").reshape(-1, 2)[layer("UV", "UVIndex")],
            **{name: layer(name, f"{name}s").reshape(-1, 3) for name in ("Normal", "Tangent", "Binormal")}}


@pytest.mark.parametrize("engine", ["unreal", "unity", "godot"])
@pytest.mark.parametrize("direction", ["opengl", "directx"])
def test_a_bake_is_saved_with_the_engines_collision(saver: Any, tmp_path: Path, engine: str,  # noqa: F811
                                                    direction: str) -> None:
    _bake_dir, save = saver(direction)
    fmt = "glb" if engine == "godot" else "fbx"
    name = f"L_Box.{fmt}"
    plain = {file.name: file.read_bytes() for file in save(engine, "projection", fmt).iterdir()}
    (tmp_path / name).write_bytes(plain[name])
    folder = save(engine, "projection", fmt, True)
    assert _files(folder) == plain.keys() | ({"L_Box_collision.fbx"} if engine == "unity" else set())
    # (the PNG the bake did not have, its normal map turned for Unreal, is made anew either way)
    assert all((folder / file).read_bytes() == data for file, data in plain.items() if file.endswith(".png"))

    if engine == "godot":
        parts = _nodes(folder / name)
        validate(folder / name)
        (old, old_binary), (new, new_binary) = parse(tmp_path / name), parse(folder / name)
        before, after = (document["meshes"][0]["primitives"] for document in (old, new))
        assert before == after and old["materials"] == new["materials"]
        for key in [*before[0]["attributes"].values(), before[0]["indices"]]:
            assert np.array_equal(accessor(old, old_binary, key), accessor(new, new_binary, key))
        for index in range(len(old["images"])):
            assert image_bytes(old, old_binary, index) == image_bytes(new, new_binary, index)
        points = accessor(new, new_binary, after[0]["attributes"]["POSITION"])
    else:
        models = _models(folder / name)
        assert [model[0] for model in models] == ["L_Box", *(["UCX_L_Box_00"] if engine == "unreal" else [])]
        parts = models[1:] if engine == "unreal" else _models(folder / "L_Box_collision.fbx")
        before, after = _mesh(tmp_path / name), _mesh(folder / name)
        for key, values in before.items():
            np.testing.assert_allclose(after[key], values, atol=1e-6, err_msg=key)
        pictures = _contents(tmp_path / name), _contents(folder / name)
        assert pictures[0].keys() == pictures[1].keys() and "normal" in pictures[0]
        assert all(np.array_equal(_pixels(pictures[0][key]), _pixels(pictures[1][key])) for key in pictures[0])
        points = models[0][1]
    # The bake is a box: one part, the box itself
    assert [part[0] for part in parts] == [{"unreal": "UCX_L_Box_00", "unity": "L_Box_collision_00",
                                            "godot": "L_Box_collision_00-convcolonly"}[engine]]
    assert len(parts[0][1]) == 8 and len(parts[0][2]) == 12
    np.testing.assert_allclose([parts[0][1].min(0), parts[0][1].max(0)], [points.min(0), points.max(0)], atol=1e-6)

    # The high poly of a prop with a bake has none
    high = {file.name: file.read_bytes() for file in save(engine, "high", fmt, True).iterdir()}
    assert f"H_Box.{fmt}" in high and not any("collision" in file for file in high)
    assert b"collision" not in high[f"H_Box.{fmt}"] and b"UCX_" not in high[f"H_Box.{fmt}"]
