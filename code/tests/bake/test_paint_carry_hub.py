"""A painted prop baked again through the whole hub: strokes over HTTP, jobs, the Instant Meshes launcher in a process of
its own, the real baker. What may be kept, and when, is in tests/test_keep_painting.py; every map and size in
test_paint_carry.py."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pytest

pytest.importorskip("httpx", reason="the hub's side runs here too")
pytest.importorskip("fastapi")
pytest.importorskip("instant_meshes_brush.uv", reason="the low polys are written by instant_meshes_brush.uv")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from bakecheck import bakecheck as bc  # noqa: E402
from bakecheck import fixtures as fx  # noqa: E402
from spellcast import paths, projects  # noqa: E402
from spellcast.projects import ProjectStore  # noqa: E402
from spellcast.server import create_app  # noqa: E402
from spellbake import glb  # noqa: E402
from test_lods_real import Imesh  # noqa: E402
from test_paint_carry import _png  # noqa: E402

LOW = "retopo/0.64k/retopo.obj"
RED = (200, 40, 40)


class Page:
    """What the page does with one prop."""

    def __init__(self, client: TestClient, store: ProjectStore, pid: str) -> None:
        self.client, self.store, self.pid = client, store, pid
        self.folder = store.prop_dir("P", pid)

    @property
    def bake(self) -> dict[str, Any]:
        return self.store.get_prop("P", self.pid)["projection"]

    def map(self, kind: str) -> np.ndarray:
        with Image.open((self.folder / self.bake["glb"]).parent / "maps" / f"{kind}.png") as image:
            return np.asarray(image.convert("RGBA"))

    def paint(self, kind: str, pixels: np.ndarray) -> None:
        side, url = pixels.shape[0], f"/api/projects/P/props/{self.pid}/projection/paint"
        on = {"glb": self.bake["glb"], "map": kind}
        version = self.client.get(url, params=on).headers["X-Map-Version"]
        answer = self.client.put(url, content=pixels.tobytes(),
                                 params={"width": side, "height": side, "version": version, **on})
        assert answer.status_code == 200, answer.text

    def job(self, params: dict[str, Any] | None = None, **settings: Any) -> dict[str, Any]:
        self.store.patch_prop("P", self.pid, {"projection": {"settings": settings}})
        body = {"stage": "projection", "project": "P", "prop_ids": [self.pid], "params": params}
        queued, deadline = self.client.post("/api/jobs", json=body).json(), time.monotonic() + 600
        while (now := self.client.get(f"/api/jobs/{queued['id']}").json())["status"] not in ("done", "error", "cancelled"):
            assert time.monotonic() < deadline, now
            time.sleep(0.1)
        return now


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Page]:
    test_core = pytest.importorskip("test_core")
    monkeypatch.setattr(paths, "venv_python", lambda _venv: Path(sys.executable))
    monkeypatch.setattr(paths, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(paths, "IMESH_DIR", tmp_path)
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    pid = store.add_prop("P", "Ball")["id"]
    folder, scene = store.prop_dir("P", pid), bc.SphereScene()
    (folder / "mesh").mkdir(parents=True)
    fx._grid_sphere(scene, folder / "mesh" / "mesh.glb", nt=64, nphi=128, tex=(512, 256))
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": [0.64]}}, "projection": {"settings": {
        "texture_size": 512, "quality": 1, "ao": False, "repack_uvs": False}}})
    _clean_mesh(store, pid, 512)
    app = create_app(adapters={paths.IMESH: Imesh()}, settings=test_core.make_settings(tmp_path), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield Page(client, store, pid)


def _clean_mesh(store: ProjectStore, pid: str, gap: int) -> None:
    """Its clean mesh, under the same name every time; `gap`: the texture size its UV islands were packed for."""
    scene, low = bc.SphereScene(), store.prop_dir("P", pid) / LOW
    low.parent.mkdir(parents=True, exist_ok=True)
    points, faces = bc.icosphere(3)
    fx._write_packed_low(low, points * scene.radius(points)[:, None], faces, gap)
    store.apply_stage_patch("P", pid, "retopo", {
        "variants": [{"size": 0.64, "obj": LOW, "stats": {"vertices": len(points), "has_uv": True}}],
        "method": projects.DEFAULT_RETOPO_METHOD, "source": "mesh/mesh.glb", "picked": 0.64})


def test_a_painted_prop_baked_again_through_the_hub(page: Page) -> None:
    assert page.job()["status"] == "done"
    own, orm = page.map("basecolor"), page.map("orm")
    stroke = np.s_[200:260, 100:400]
    colour, rough = own.copy(), orm.copy()
    colour[stroke][..., :3] = RED
    rough[stroke][..., 1] = 9
    page.paint("basecolor", colour)
    page.paint("orm", rough)

    # Larger, and finer
    ended = page.job(texture_size=1024, quality=2)
    assert ended["status"] == "done" and not ended["warnings"], ended
    assert page.bake["glb"] == "projection/bake_002/projection.glb"
    assert page.bake["painted_maps"] == {"basecolor": "kept", "orm": "kept"} and page.bake["stale"] is False
    now, new = page.map("basecolor"), page.map("basecolor.unpainted")
    large = np.s_[400:520, 200:800]
    assert now.shape[0] == 1024 and (now[large][..., :3] == RED).all()
    assert (page.map("orm")[large][..., 1] == 9).all()
    outside = np.ones(now.shape[:2], bool)
    outside[large] = False
    assert np.array_equal(now[outside], new[outside]) and not np.array_equal(now, new)
    model = bc.read_glb(page.folder / page.bake["glb"])
    assert np.array_equal(model.images["baseColor"][..., :3], now[..., :3])

    # Painted on again, and back to the first size: the first strokes are what they were
    now = now.copy()
    now[600:700, 300:500, :3] = (10, 90, 220)
    page.paint("basecolor", now)
    assert page.job(texture_size=512, quality=1)["status"] == "done"
    small = page.map("basecolor")
    assert (small[stroke][..., :3] == RED).all() and (small[300:350, 150:250, :3] == (10, 90, 220)).all()
    outside = np.ones(small.shape[:2], bool)
    outside[stroke] = outside[300:350, 150:250] = False
    assert np.array_equal(small[outside], own[outside])

    # Another picture on the 3D model: the strokes stay, and the artist is told
    grey = np.full((8, 8, 3), 250, np.uint8)
    mesh = page.folder / "mesh" / "mesh.glb"
    mesh.write_bytes(glb.set_texture_image(mesh.read_bytes(), _png(grey), "baseColorTexture"))
    page.store.apply_stage_patch("P", page.pid, "mesh", {"glb": "mesh/mesh.glb"})
    _clean_mesh(page.store, page.pid, 512)      # (made again, and the very same)
    # (the bake kept beside it is the larger one: its painting is on this one too, but not as sharp)
    ended = page.job()
    assert ended["status"] == "error" and "it is deleted when the prop is baked again" in ended["errors"][page.pid]
    ended = page.job({"replace_other": {page.pid: page.bake["previous"]["painted"]}})
    assert ended["status"] == "done" and "colours under it changed" in ended["warnings"][page.pid]
    assert (page.map("basecolor")[stroke][..., :3] == RED).all()

    # The clean mesh made again with other UVs, under its old name: nothing goes without a yes
    _clean_mesh(page.store, page.pid, 128)
    before = page.bake
    files = {p: p.read_bytes() for p in (page.folder / before["glb"]).parent.rglob("*") if p.is_file()}
    # (the bake before has it as it was painted, over the colours of then: that one is asked about first)
    ended = page.job()
    assert ended["status"] == "error" and "it is deleted when the prop is baked again" in ended["errors"][page.pid]
    yes = {"replace_other": {page.pid: before["previous"]["painted"]}}
    ended = page.job(yes)
    assert ended["status"] == "error" and "UVs" in ended["errors"][page.pid]
    assert "keeps its painted bake" in ended["errors"][page.pid] and page.bake == before
    assert {p: p.read_bytes() for p in (page.folder / before["glb"]).parent.rglob("*") if p.is_file()} == files
    ended = page.job(yes | {"replace_painting": {page.pid: before["painted"]}})
    assert ended["status"] == "done" and "Your painting was not kept" in ended["warnings"][page.pid]
    assert "painted" not in page.bake and not list(page.folder.glob("projection/*/maps/*.unpainted.png.tmp"))
    assert not list((page.folder / "projection").glob("*.tmp"))


def test_the_two_bakes_of_a_prop_through_the_hub(page: Page) -> None:
    """Back to the bake before, painted there, forward and baked again: every pixel stays with its bake (otherbake.py)."""
    def other() -> None:
        leave, want = page.bake["glb"], page.bake["previous"]["glb"]
        answer = page.client.post(f"/api/projects/P/props/{page.pid}/projection/other-bake", json={"leave": leave, "want": want})
        assert answer.status_code == 200 and answer.json()["projection"]["glb"] == want, answer.text

    def folders() -> list[str]:
        return sorted(p.name for p in (page.folder / "projection").iterdir())

    def files(number: int) -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in (page.folder / f"projection/bake_{number:03d}").rglob("*") if p.is_file()}

    assert page.job()["status"] == "done"
    colour = page.map("basecolor").copy()
    colour[200:260, 100:400, :3] = RED
    page.paint("basecolor", colour)
    assert page.job(texture_size=1024)["status"] == "done"
    first, second = files(1), files(2)
    other()
    assert np.array_equal(page.map("basecolor"), colour) and page.bake["settings"]["texture_size"] == 512
    rough = page.map("orm").copy()
    rough[300:340, 100:200, 1] = 9
    page.paint("orm", rough)
    assert files(2) == second and first[page.folder / "projection/bake_001/maps/basecolor.png"] in files(1).values()
    first = files(1)
    other()
    assert page.bake["glb"].startswith("projection/bake_002/") and page.bake["settings"]["texture_size"] == 1024

    # The older one has painting of its own now: it goes with a yes alone
    ended = page.job()
    assert ended["status"] == "error" and "it is deleted when the prop is baked again" in ended["errors"][page.pid]
    assert folders() == ["bake_001", "bake_002"] and files(1) == first and files(2) == second
    other()                                             # ... or it is the one that is kept
    ended = page.job()
    assert ended["status"] == "done" and not ended["warnings"], ended
    assert folders() == ["bake_001", "bake_003"] and files(1) == first, "the launcher left the older number alone"
    assert set(page.bake["painted_maps"]) == {"basecolor", "orm"} and page.map("orm")[320, 150, 1] == 9
