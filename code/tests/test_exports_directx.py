"""A bake made for DirectX engines saved by the hub (spellcast/exports.py): what is converted from the bake's GLB,
which always holds the OpenGL normal map, is converted with the bake's own DirectX one. Hub venv."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from spellcast import exports
from spellcast.engines import Save
from test_projection_hub import FakeConverter


def test_a_moved_props_fbx_is_converted_with_the_bakes_directx_normal_map(tmp_path: Path) -> None:
    given: list[Path | None] = []
    fake = FakeConverter()

    def converter(*args: Any, normal_directx: Path | None = None) -> dict[str, Any]:
        given.append(normal_directx)
        return fake(*args)

    class Store:
        def prop_dir(self, project: str, prop_id: str) -> Path:
            return tmp_path

    for name in ("projection.glb", "normal.png", "normal_directx.png"):
        (tmp_path / name).write_bytes(name.encode())
    baked: dict[str, Any] = {"dir": tmp_path, "glb": tmp_path / "projection.glb", "fbx": None, "obj": None,
                             "maps": [("normal", tmp_path / "normal.png")]}
    exporter = exports.Exporter(Store(), converter, lambda fmt: None)

    def save(maps: list[tuple[str, Path]]) -> None:
        saved = exports.Saved(tmp_path / "out", tmp_path / "out")
        prop = {"id": "a", "placement": {"move": [0, 1, 0], "turn": [0, 0, 0, 1]}}
        exporter._save_bake("p", prop, baked | {"maps": maps}, "L_Crate", Save(formats=("fbx",)), saved)

    save(baked["maps"])
    assert given == [None], "an OpenGL bake: the GLB's own map"
    directx = baked["maps"] + [("normal_directx", tmp_path / "normal_directx.png")]
    save(directx)
    assert given == [None, tmp_path / "normal_directx.png"], "the cache made without it is made again"
    save(directx)
    assert len(given) == 2, "and kept after that"
