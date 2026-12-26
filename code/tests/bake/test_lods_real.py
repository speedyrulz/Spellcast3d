"""A prop with three clean meshes baked by a real job: the hub's queue and process manager, the Instant Meshes launcher
in a process of its own, a bake_worker.py per bake, then the files saved for a game engine by the real converter. The
hub's side alone is in tests/test_lods.py (a stand-in tool); here the pictures are looked at.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("httpx", reason="the hub's side runs here too")
pytest.importorskip("fastapi")
pytest.importorskip("instant_meshes_brush.uv", reason="the low polys are written by instant_meshes_brush.uv")

from bakecheck import bakecheck as bc  # noqa: E402
from bakecheck import fixtures as fx  # noqa: E402
from spellcast import exports, lods, paths, projects  # noqa: E402
from spellcast.adapters.imesh import ImeshAdapter  # noqa: E402
from spellcast.jobs import JobQueue  # noqa: E402
from spellcast.projects import ProjectStore  # noqa: E402

SUBDIVISIONS = {0.64: 3, 0.16: 2, 0.1: 1}         # the size of a clean mesh (thousands of vertices): its icosphere's
SIZES = list(SUBDIVISIONS)


class Imesh(ImeshAdapter):
    """The real adapter, whose tool is there: this venv runs it."""

    def install_status(self) -> dict[str, Any]:
        return {"status": "installed", "reason": ""}


def _error(scene: Any, glb: Path) -> tuple[int, float]:
    """(the triangles of a baked model, how far its colours are from the high poly's own, on average 0..1)."""
    baked = bc.read_glb(glb)
    face, bary = bc.sample_surface(baked.mesh, 4000, np.random.default_rng(1))
    corners = baked.mesh.faces[face]
    points = np.einsum("ij,ijk->ik", bary, baked.mesh.pos[corners])
    uv = np.einsum("ij,ijk->ik", bary, baked.mesh.uv[corners])
    seen = bc.bilinear(baked.images["baseColor"][..., :3] / 255.0, uv)
    ray = points / np.linalg.norm(points, axis=1, keepdims=True)
    meant = scene.colour(ray * scene.radius(ray)[:, None])
    return len(baked.mesh.faces), float(np.abs(seen - meant).mean())


def test_a_prop_with_three_sizes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_core = pytest.importorskip("test_core")
    monkeypatch.setattr(paths, "venv_python", lambda _venv: Path(sys.executable))
    monkeypatch.setattr(paths, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(paths, "IMESH_DIR", tmp_path)
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    pid = store.add_prop("P", "Ball")["id"]
    folder = store.prop_dir("P", pid)

    scene = bc.SphereScene()
    (folder / "mesh").mkdir(parents=True)
    fx._grid_sphere(scene, folder / "mesh" / "mesh.glb", nt=64, nphi=128, tex=(512, 256))
    variants = []
    for size, subdivisions in SUBDIVISIONS.items():
        points, faces = bc.icosphere(subdivisions)
        low = f"retopo/{projects.retopo_size_name(size)}/retopo.obj"
        (folder / low).parent.mkdir(parents=True)
        fx._write_packed_low(folder / low, points * scene.radius(points)[:, None], faces, 512)
        variants.append({"size": size, "obj": low, "stats": {"vertices": len(points), "has_uv": True}})
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": SIZES}}, "projection": {"settings": {
        "lods": True, "texture_size": 512, "quality": 1, "ao": False}}})
    store.apply_stage_patch("P", pid, "retopo", {"variants": variants, "method": projects.DEFAULT_RETOPO_METHOD,
                                                 "source": "mesh/mesh.glb", "picked": SIZES[0]})

    async def job(params: dict[str, Any] | None = None) -> dict[str, Any]:
        adapters = {paths.IMESH: Imesh()}
        async with test_core.manager(tmp_path, adapters) as pm:
            queue = JobQueue(pm, store, pm.settings, adapters, pm.client)
            queue.start()
            try:
                queued, deadline = await queue.submit("projection", "P", [pid], params), time.monotonic() + 240
                while queue.get(queued["id"])["status"] not in ("done", "error", "cancelled"):
                    assert time.monotonic() < deadline, queue.get(queued["id"])
                    await asyncio.sleep(0.1)
                return queue.get(queued["id"])
            finally:
                await queue.close()

    ended = asyncio.run(job())
    assert ended["status"] == "done" and not ended["errors"] and not ended["warnings"], ended
    prop = store.get_prop("P", pid)
    main = prop["projection"]
    assert lods.lods_missing(prop, folder) == [] and [entry["size"] for entry in main["lods"]] == SIZES[1:]
    shown = [_error(scene, folder / bake["glb"]) for bake in (main, *main["lods"])]
    assert [faces for faces, _ in shown] == [1280, 320, 80]
    assert all(error < 0.01 for _, error in shown), shown

    # One LOD is lost and baked again: beside the painted bake, with its settings, and nothing else is touched
    basecolor = next(m["path"] for m in main["maps"] if m["id"] == "basecolor")
    (folder / basecolor).write_bytes(b"painted")
    store.set_painted("P", pid, main["glb"], "basecolor")
    before = {p: p.read_bytes() for p in (folder / main["glb"]).parent.rglob("*") if p.is_file()}
    kept = main["lods"][0]
    (folder / main["lods"][1]["glb"]).unlink()
    store.patch_prop("P", pid, {"projection": {"settings": {"texture_size": 4096}}})
    ended = asyncio.run(job({"only_lods": [pid]}))
    assert ended["status"] == "done" and not ended["warnings"], ended
    again = store.get_prop("P", pid)["projection"]
    assert {p: p.read_bytes() for p in (folder / main["glb"]).parent.rglob("*") if p.is_file()} == before
    assert again["glb"] == main["glb"] and again["painted"] and again["stale"] is False
    assert again["lods"][0] == kept and again["lods"][1]["glb"] == "projection/lods/0.1k/bake_002/projection.glb"
    assert bc.read_glb(folder / again["lods"][1]["glb"]).images["baseColor"].shape[0] == 512

    # Saved: every LOD whole, in each format, its FBX and OBJ naming their own maps
    exporter = exports.Exporter(store, exports.run_export_worker, lambda _fmt: None)
    out = store.export_dir(store.get_project("P")) / "Ball"
    for fmt in ("glb", "fbx", "obj"):
        saved = exporter.save_prop("P", pid, "projection", fmt)
        assert len(saved.warnings) == 1 and "painted" in saved.warnings[0], saved.warnings
    for number in (1, 2):
        name = f"L_Ball_LOD{number}"
        assert f"{name}_basecolor.png".encode() in (out / f"{name}.fbx").read_bytes()
        assert f"{name}_basecolor.png" in (out / f"{name}.mtl").read_text(encoding="utf-8")
        assert len(bc.read_obj(out / f"{name}.obj").faces) == [320, 80][number - 1]
        assert bc.read_glb(out / f"{name}.glb").images["baseColor"].shape[:2] == (512, 512)
