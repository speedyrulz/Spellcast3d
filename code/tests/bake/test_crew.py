"""What a bake leaves behind when it goes wrong: a worker that hangs, shared memory that runs out, a bake that is
cancelled; and two materials whose meaning the baked files must keep (cutouts with cutoffs of their own, a glow the
file has switched off)."""

from __future__ import annotations

import io
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("instant_meshes_brush.assets", reason="the baker reads models with instant_meshes_brush")

from spellbake import crew, glb, highpoly, importer  # noqa: E402  (conftest.py: launchers/ on sys.path)

LAUNCHERS = Path(crew.__file__).resolve().parents[1]
posix_only = pytest.mark.skipif(os.name == "nt", reason="signals and /dev/shm")


@posix_only
def test_a_worker_that_hangs_does_not_hang_the_bake() -> None:
    workers = crew.Crew(1)
    os.kill(workers.workers[0].pid, signal.SIGSTOP)
    worker = workers.workers[0]
    with pytest.raises(crew.CrewError, match="did not answer"):
        workers.everyone({"band": 0}, timeout=0.5)
    closing = threading.Thread(target=workers.close, daemon=True)
    closing.start()
    closing.join(10)
    try:
        assert not closing.is_alive() and worker.poll() is not None
    finally:
        if worker.poll() is None:
            worker.kill()


@posix_only
def test_shared_memory_that_is_not_there_is_an_error_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(fd: int, start: int, size: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "posix_fallocate", full)
    before = set(os.listdir("/dev/shm")) if os.path.isdir("/dev/shm") else set()
    with pytest.raises(crew.CrewError, match="No space left"):
        crew.arrays_block([((16, 16), "float32")])
    with pytest.raises(crew.CrewError, match="No space left"):
        crew.share({"rows": np.zeros(64)})
    if os.path.isdir("/dev/shm"):
        assert not {name for name in set(os.listdir("/dev/shm")) - before if name.startswith("psm_")}


@pytest.mark.skipif(not os.path.isdir("/dev/shm"), reason="Linux's shared memory")
def test_a_cancelled_bake_gives_its_shared_memory_back() -> None:
    sys.path.insert(0, str(LAUNCHERS))
    import imesh_server

    program = (f"import sys, time; sys.path.insert(0, {str(LAUNCHERS)!r}); from spellbake import crew; "
               "block, _ = crew.arrays_block([((1024,), 'float32')]); print(block.name, flush=True); time.sleep(60)")
    proc = subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout is not None
    block = Path("/dev/shm") / proc.stdout.readline().strip()
    assert block.is_file()
    imesh_server._kill_tree(proc)
    assert proc.poll() is not None
    for _ in range(100):                    # (the resource tracker removes it once the bake is gone)
        if not block.exists():
            break
        time.sleep(0.05)
    assert not block.exists()


def _png(colour: tuple[int, ...]) -> glb.Texture:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGBA" if len(colour) == 4 else "RGB", (16, 16), colour).save(out, "PNG")
    return glb.Texture(out.getvalue(), "t")


def _quad(x: float, material: int) -> glb.Primitive:
    corners = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], "f4")
    return glb.Primitive(positions=np.c_[corners + [x, 0], np.zeros(4)].astype("f4"), uv=corners, material=material,
                         normals=np.tile([[0, 0, 1]], (4, 1)).astype("f4"), faces=np.array([[0, 1, 2], [0, 2, 3]]))


def test_cutouts_keep_their_own_cutoffs_under_the_baked_one(tmp_path: Path) -> None:
    """The bake writes one cutoff, the lowest: what a material with a higher one cuts away lies below it too."""
    glb.write_glb(tmp_path / "high.glb", [_quad(0, 0), _quad(1, 1)], [
        glb.Material(name="a", base_color=_png((255, 0, 0, 255)), alpha_mode="MASK", alpha_cutoff=0.2),
        glb.Material(name="b", base_color=_png((0, 255, 0, 128)), alpha_mode="MASK", alpha_cutoff=0.8)], name="h")
    a, b = highpoly.load(tmp_path / "high.glb").materials
    assert a.base_color_factor[3] == 1.0 and b.base_color_factor[3] == pytest.approx(0.25)


@pytest.mark.parametrize("factor", [(0.0, 0.0, 0.0), (0.5, 0.5, 0.5)])
def test_an_imported_glb_glows_as_its_file_says(tmp_path: Path, factor: tuple[float, float, float]) -> None:
    glb.write_glb(tmp_path / "in.glb", [_quad(0, 0)], [glb.Material(
        name="m", base_color=_png((90, 90, 90)), emissive=_png((255, 120, 0)), emissive_factor=factor)], name="x")
    importer.import_model(tmp_path / "in.glb", tmp_path / "out.glb")
    [material] = highpoly.load(tmp_path / "out.glb").materials
    assert tuple(material.emissive_factor) == pytest.approx(factor)
