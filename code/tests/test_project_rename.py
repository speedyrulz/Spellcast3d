"""A project gets another name (POST /api/projects/{project}/rename): what the hub and Instant Meshes' launcher know of it
goes along, and a project that gets the old name has none of it. (The page: web/rename.test.mjs.)"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spellcast.jobs import RUNNING, Job
from spellcast.projects import ProjectStore
from spellcast.server import create_app
from spellcast.settings import SettingsStore
from test_projection_hub import launcher  # noqa: F401 (a fixture)


def test_its_ended_jobs_and_saved_models_follow_it(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects", exports=tmp_path / "exports")
    store.create_project("Demo")
    pid = store.add_prop("Demo", "Crate")["id"]
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        def jobs(project: str) -> list[tuple[str, str]]:
            return [(job["id"], job["project"]) for job in client.get(f"/api/jobs?project={project}").json()]

        job = Job(id="j_1", stage="mesh", tool="pixal3d", project="Demo", prop_ids=[pid], params={}, status=RUNNING)
        app.state.hub.jobs._jobs[job.id] = job
        assert client.post("/api/projects/Demo/rename", json={"name": "Tavern"}).status_code == 409
        job.status = "error"
        saved = tmp_path / "exports" / "Demo" / "Crate" / "H_Crate.glb"
        saved.parent.mkdir(parents=True)
        saved.write_bytes(b"x")
        renamed = client.post("/api/projects/Demo/rename", json={"name": "Tavern"}).json()
        assert (renamed["id"], renamed["exports_followed"]) == ("Tavern", True)
        store.create_project("Demo")            # another one gets the old name
        assert (jobs("Tavern"), jobs("Demo")) == ([("j_1", "Tavern")], [])

        # A folder of the new name is there already: the saved models stay where they are, and the answer says so.
        (tmp_path / "exports" / "Inn").mkdir()
        renamed = client.post("/api/projects/Tavern/rename", json={"name": "Inn"}).json()
        assert (renamed["id"], renamed["exports_followed"]) == ("Inn", False)
        assert (tmp_path / "exports" / "Tavern" / "Crate" / "H_Crate.glb").is_file()


def test_a_viewer_session_and_its_strokes_stay_with_a_renamed_project_and_no_copy_gets_them(
        launcher: tuple[Any, TestClient, Path, Any],  # noqa: F811
        monkeypatch: pytest.MonkeyPatch) -> None:
    module, _client, prop_dir, _workers = launcher

    class Session:
        ready, closed, last_used = True, False, 0.0

        def __init__(self, sid: str) -> None:
            self.id = sid

        async def load_mesh(self, *_args: Any, **_more: Any) -> None:
            pass

    class Registry(dict[str, Any]):
        max_sessions = 8

        async def create(self) -> Session:
            made = Session(f"s{len(self) + 1}")
            self[made.id] = made
            return made

        async def close_session(self, sid: str) -> None:
            self[sid] = None

    monkeypatch.setattr(module.server, "read_source", lambda src: "source", raising=False)
    monkeypatch.setattr(module.assets, "solver_mesh", lambda source: ([], []), raising=False)
    app = FastAPI()
    module.add_spellcast_routes(app, Registry())
    client = TestClient(app)

    def opened(project: Path, reuse: str | None = None) -> tuple[str, bool, str | None]:
        got = client.post("/spellcast/session", json={
            "src": str(project / "props" / prop_dir.name / "mesh" / "mesh.glb"), "reuse": reuse})
        assert got.status_code == 200, got.text
        return got.json()["session_id"], got.json()["reused"], got.json()["replaced"]

    demo = prop_dir.parents[1]
    assert opened(demo) == ("s1", False, None)
    tavern = demo.rename(demo.with_name("Tavern"))
    assert opened(tavern, "s1") == ("s1", True, None)
    assert opened(tavern, "s1") == ("s1", True, None)
    # A copy of the folder, made by hand, names the same session: it gets one of its own.
    copied = shutil.copytree(tavern, tavern.with_name("Tavern copy"))
    assert opened(copied, "s1")[1:] == (False, "mesh_changed")
    # Renamed, and its model made again: the strokes fit a mesh that is gone.
    sid = opened(tavern)[0]
    inn = tavern.rename(tavern.with_name("Inn"))
    (inn / "props" / prop_dir.name / "mesh" / "mesh.glb").write_bytes(b"another")
    assert opened(inn, sid)[1:] == (False, "mesh_changed")
