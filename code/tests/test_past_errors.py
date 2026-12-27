"""Which errors of ended jobs a page that reads a project anew may still show (spellcast/pasterrors.py)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from spellcast import pasterrors
from spellcast.jobs import Job
from spellcast.projects import ProjectStore
from spellcast.server import create_app
from spellcast.settings import SettingsStore

ENDED = 2_000_000_000.0     # when the jobs of these tests ended


def made(store: ProjectStore, pid: str, rel: str, when: float) -> None:
    path = store.prop_dir("Demo", pid) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    os.utime(path, (when, when))


def with_model(store: ProjectStore, name: str, when: float) -> str:
    pid = store.add_prop("Demo", name)["id"]
    made(store, pid, "mesh/mesh.glb", when)
    store.apply_stage_patch("Demo", pid, "mesh", {"glb": "mesh/mesh.glb"})
    return pid


def job(stage: str, props: list[str], tool: str = "pixal3d", **extra: Any) -> dict[str, Any]:
    return {"id": "j_1", "stage": stage, "tool": tool, "status": "error", "prop_ids": props,
            "errors": {pid: "No." for pid in props}, **extra}


def test_a_newer_file_of_the_result_or_of_what_it_is_made_from_silences_an_error(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects")
    store.create_project("Demo")
    old = with_model(store, "Old", ENDED - 100)         # its model was there before the job: the error holds
    new = with_model(store, "New", ENDED + 100)         # a model made or imported since
    bare = store.add_prop("Demo", "Bare")["id"]         # no model at all
    jobs = [job("mesh", [old, new, bare, "p_gone"]), job("retopo", [old, new], tool="triflow"),
            job("projection", [old, new]), {**job("mesh", [old]), "status": "running"},
            {**job("mesh", [old]), "errors": {}, "status": "done"}]
    pasterrors.mark(jobs, store, "Demo", {"j_1": dict.fromkeys([old, new, bare, "p_gone"], ENDED)})
    assert [entry.get("outdated") for entry in jobs] == [[new, "p_gone"], [new], [new], None, None]


def test_a_clean_mesh_accepted_since_and_another_method_silence_a_retopology_error(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects")
    store.create_project("Demo")
    accepted = with_model(store, "Accepted", ENDED - 100)
    switched = with_model(store, "Switched", ENDED - 100)
    store.patch_prop("Demo", accepted, {"retopo": {"settings": {"method": "imesh"}}})
    store.patch_prop("Demo", switched, {"retopo": {"settings": {"method": "lato2"}}})
    made(store, accepted, "retopo/retopo.obj", ENDED + 100)     # as the viewer's Accept writes it
    store.apply_stage_patch("Demo", accepted, "retopo", {"obj": "retopo/retopo.obj", "method": "imesh"})
    jobs = [job("retopo", [accepted, switched], tool="imesh")]
    pasterrors.mark(jobs, store, "Demo", {"j_1": dict.fromkeys([accepted, switched], ENDED)})
    assert jobs[0]["outdated"] == [accepted, switched]


def test_the_job_list_says_it_only_when_asked(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects")
    store.create_project("Demo")
    pid = with_model(store, "A", 1_000_000_000.0)
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        queue = app.state.hub.jobs
        ended = Job(id="j_1", stage="mesh", tool="pixal3d", project="Demo", prop_ids=[pid], params={})
        ended.errors[pid] = "No."
        ended.errors.at[pid] -= 1000            # it failed long before the job was through with its other props
        queue._finish(ended, "error", "1 of 1 props failed.")
        queue._jobs[ended.id] = ended
        assert "outdated" not in client.get("/api/jobs?project=Demo").json()[0]
        assert client.get("/api/jobs?project=Demo&outdated=1").json()[0]["outdated"] == []
        made(store, pid, "mesh/mesh.glb", ended.ended_at - 500)      # made while the job went on with those
        assert client.get("/api/jobs?project=Demo&outdated=1").json()[0]["outdated"] == [pid]
