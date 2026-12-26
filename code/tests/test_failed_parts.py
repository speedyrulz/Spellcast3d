"""One part of a job or a check goes wrong and the rest stands: a clean mesh whose unwrap fails, two warnings for one
prop, a mesh finished after a cancel, a bigger model file that appears during a download, a proxy that answers with no
HTTP, a firewall that refuses a download, a port that is taken. The tools are stand-ins: these run on every system.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import socket
import sys
import threading
import types
import urllib.error
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from spellcast import jobs, model_downloads, paths, projects
from spellcast.adapters.base import StageError
from spellcast.adapters.imesh import ImeshAdapter
from spellcast.adapters.lato2 import Lato2Adapter
from spellcast.adapters.triflow import TriflowAdapter
from spellcast.install import models, preflight

if str(paths.LAUNCHERS) not in sys.path:     # the launchers import their siblings as top-level modules
    sys.path.insert(0, str(paths.LAUNCHERS))


def _retopo_job(tmp_path: Path, adapter: Any, sizes: list[float], answer: Callable[[jobs.Job, httpx.Request], Any],
                unwrap: Any = None) -> tuple[jobs.Job, list[dict[str, Any]]]:
    """A retopology job of one prop, run -> (the job, the prop's clean meshes). `answer` is the tool."""
    store = projects.ProjectStore(tmp_path / "projects")
    project = store.create_project("P")["id"]
    prop_id = store.add_prop(project, "Barrel")["id"]
    mesh = store.prop_dir(project, prop_id) / "mesh" / "mesh.glb"
    mesh.parent.mkdir(parents=True, exist_ok=True)
    mesh.write_bytes(b"glTF")
    store.apply_stage_patch(project, prop_id, "mesh", {"glb": "mesh/mesh.glb"})
    job = jobs.Job("j1", "retopo", adapter.tool_id, project, [prop_id], {"sizes": sizes}, status=jobs.RUNNING)

    async def run() -> None:
        async def tool(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=answer(job, request) or {})

        async with httpx.AsyncClient(transport=httpx.MockTransport(tool)) as client:
            queue = jobs.JobQueue(None, store, types.SimpleNamespace(get=lambda: {}), {adapter.tool_id: adapter}, client)
            if unwrap is not None:
                queue._unwrap = unwrap
            process = types.SimpleNamespace(base_url="http://127.0.0.1:1", alive=lambda: True, state="ready",
                                            tool_id=adapter.tool_id, proc=None, fault=None, faulted=asyncio.Event())
            await queue._run_prop(job, adapter, process, prop_id)

    asyncio.run(run())
    return job, store.get_prop(project, prop_id)["retopo"].get("variants") or []


def _triangles(job: jobs.Job, request: httpx.Request) -> dict[str, Any]:
    if not request.url.path.endswith("/retopo"):
        return {}
    out = json.loads(request.content)["out_path"]
    Path(out).write_text("v 0 0 0\n", encoding="utf-8")
    return {"obj_path": out, "vertices": 1, "faces": 1, "seconds": 1}


@pytest.mark.parametrize("adapter", [Lato2Adapter, TriflowAdapter])
@pytest.mark.parametrize("failing", [1, 2])
def test_a_failed_unwrap_costs_its_own_size_alone(tmp_path: Path, adapter: Any, failing: int) -> None:
    calls: list[Path] = []

    async def unwrap(job: Any, src: Path, dst: Path, leniency: float, prop_id: str) -> dict[str, Any]:
        calls.append(src)
        if len(calls) == failing:
            raise StageError("Instant Meshes is not responding.")
        dst.write_text("v 0 0 0\n", encoding="utf-8")
        return {"vertices": 1, "faces": 1, "has_uv": True, "seconds": 1}

    job, variants = _retopo_job(tmp_path, adapter(), [1, 4], _triangles, unwrap)
    kept, lost = ((4, "1k") if failing == 1 else (1, "4k"))
    assert not job.errors and [mesh["size"] for mesh in variants] == [kept]
    assert list(job.warnings.values()) == [f"{lost} vertices: Instant Meshes is not responding."]


def test_when_every_unwrap_fails_the_prop_says_why(tmp_path: Path) -> None:
    async def unwrap(*_args: Any) -> dict[str, Any]:
        raise StageError("Instant Meshes is not responding.")

    job, variants = _retopo_job(tmp_path, Lato2Adapter(), [1, 4], _triangles, unwrap)
    assert list(job.errors.values()) == ["Instant Meshes is not responding."] and not variants


def test_a_mesh_instant_meshes_finished_after_a_cancel_counts_as_made(tmp_path: Path) -> None:
    def solve(job: jobs.Job, request: httpx.Request) -> dict[str, Any]:
        job.cancel_requested = True         # the artist presses Cancel meanwhile: a solve can't be stopped
        Path(json.loads(request.content)["dst"]).write_text("v 0 0 0\n", encoding="utf-8")
        return {"vertices": 2000, "faces": 2000, "has_uv": True, "seconds": 1}

    job, variants = _retopo_job(tmp_path, ImeshAdapter(), [2], solve)
    assert len(variants) == 1 and list(job.ended.values()) == ["done"] and job.cut_short == 0


def test_a_deleted_prop_whose_tool_cannot_come_back_is_cancelled_not_failed(tmp_path: Path) -> None:
    """The tool is gone and does not start again: of the props still to make, the one the artist deleted meanwhile is
    cancelled (nothing is left to show an error on), the other says why it was not made."""
    store = projects.ProjectStore(tmp_path / "projects")
    project = store.create_project("P")["id"]
    kept, deleted = (store.add_prop(project, name)["id"] for name in ("Barrel", "Crate"))
    store.delete_prop(project, deleted)
    adapter = ImeshAdapter()
    job = jobs.Job("j1", "retopo", adapter.tool_id, project, [deleted, kept], {}, status=jobs.RUNNING)

    async def no_tool(*_args: Any) -> None:
        return None

    async def run() -> None:
        async with httpx.AsyncClient() as client:
            queue = jobs.JobQueue(types.SimpleNamespace(stop=no_tool), store, types.SimpleNamespace(get=lambda: {}),
                                  {adapter.tool_id: adapter}, client)
            queue._restart_tool = no_tool
            process = types.SimpleNamespace(alive=lambda: False, state="error", tool_id=adapter.tool_id, proc=None,
                                            fault=None, faulted=asyncio.Event())
            await queue._run_props(job, adapter, process)

    asyncio.run(run())
    assert job.ended == {deleted: "cancelled", kept: "failed"} and list(job.errors) == [kept] and job.done == 2


def test_a_second_warning_of_a_prop_comes_after_its_first() -> None:
    job = jobs.Job("j1", "images", "qwen", "P", ["a", "b"], {})
    job.warn("a", "An example picture was left out.")
    job.warn("a", "It stopped early.")
    job.warn("b", "It stopped early.")
    assert job.to_dict()["warnings"] == {"a": "An example picture was left out. It stopped early.",
                                         "b": "It stopped early."}


def test_a_bigger_flux3_file_put_there_during_its_download_does_not_break_the_status(tmp_path: Path) -> None:
    async def run() -> None:
        download = model_downloads.BackgroundDownload("flux3", "Q4_K_M", tmp_path)
        download._wanted = model_downloads.missing("flux3", "Q4_K_M", tmp_path)     # as start() has it
        download._task = asyncio.create_task(asyncio.sleep(30))
        try:
            before = download.snapshot()
            sizes = list(models.FLUX3_DENOISERS)
            name, (size, _sha) = models.flux3_denoiser(sizes[sizes.index("Q4_K_M") + 1])
            with open(tmp_path / name, "wb") as file:
                file.truncate(size)
            after = download.snapshot()
        finally:
            download._task.cancel()
        assert before["downloading"] and after["downloading"] and 0 < after["total_bytes"] < before["total_bytes"]

    asyncio.run(run())


def test_a_server_that_answers_with_no_http_is_not_reachable() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)

        def answer() -> None:
            caller, _ = server.accept()
            with caller:
                caller.recv(4096)
                caller.sendall(b"garbage\r\n\r\n")

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        assert "garbage" in preflight._reachable(f"http://127.0.0.1:{server.getsockname()[1]}/")
        thread.join(5)


def test_a_connection_the_firewall_refuses_is_not_a_folder_that_cannot_be_written() -> None:
    qwen_download = importlib.import_module("qwen_download")
    refused = OSError("x.gguf could not be downloaded")
    refused.__cause__ = urllib.error.URLError(PermissionError(13, "access to a socket was forbidden"))
    refused.__cause__.__context__ = PermissionError(13, "access to a socket was forbidden")
    assert not qwen_download.access_denied(refused)
    assert qwen_download.access_denied(PermissionError(13, "Access is denied"))


def test_a_launcher_whose_port_is_taken_can_say_so() -> None:
    """uvicorn turns the refused port into sys.exit, which the launchers' own words about it have to catch."""
    uvicorn = importlib.import_module("uvicorn")
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        with pytest.raises((OSError, SystemExit)):      # what the launchers catch
            uvicorn.run(lambda *_: None, host="127.0.0.1", port=taken.getsockname()[1], log_level="critical")
    for name in ("qwen_server", "lato2_server", "triflow_server"):
        source = (paths.LAUNCHERS / f"{name}.py").read_text(encoding="utf-8")
        assert "except (OSError, SystemExit):" in source, name


def test_a_job_that_ended_stays_listed_however_long_the_queue_is(tmp_path: Path) -> None:
    """The page reads how a job ended at its next poll: only ended jobs count towards the ones kept, not the queue."""
    queue = jobs.JobQueue(None, projects.ProjectStore(tmp_path / "projects"), None, {}, None)

    def add(name: str, status: str) -> None:
        queue._jobs[name] = jobs.Job(name, "mesh", "pixal3d", "P", [], {}, status=status)

    add("failed", jobs.ERROR)
    for n in range(jobs.JOB_HISTORY + 10):
        add(f"waiting{n}", jobs.QUEUED)
    queue._prune()
    assert queue.get("failed")["status"] == jobs.ERROR and len(queue.list()) == jobs.JOB_HISTORY + 11
    for n in range(jobs.JOB_HISTORY):
        add(f"done{n}", jobs.DONE)
    queue._prune()                                  # the oldest ended one goes, and nothing that waits
    listed = {job["id"] for job in queue.list()}
    assert "failed" not in listed and "done0" in listed and len(listed) == 2 * jobs.JOB_HISTORY + 10


def test_a_long_job_stays_listed_when_many_later_ones_ended_before_it(tmp_path: Path) -> None:
    """The artist cancels a long queue while its first job runs: that one ends last, so it is the last to go."""
    queue = jobs.JobQueue(None, projects.ProjectStore(tmp_path / "projects"), None, {}, None)
    for n in range(jobs.JOB_HISTORY + 11):
        queue._jobs[f"j{n}"] = jobs.Job(f"j{n}", "mesh", "pixal3d", "P", [], {}, status=jobs.QUEUED)
    for n in (*range(1, jobs.JOB_HISTORY + 11), 0):
        queue._finish(queue._jobs[f"j{n}"], jobs.CANCELLED, "")
    queue._prune()
    assert queue.get("j0") and len(queue.list()) == jobs.JOB_HISTORY and "j1" not in {j["id"] for j in queue.list()}
