"""A night run: 3D models, clean meshes and bakes queued at once, each job after the ones before it (jobs.py, chain.py;
the page's side is static/js/stages/onego.js, tested in tests/web/forall.test.mjs). The hub runs them end to end on the
stand-in tools: the order, a prop that fails or is stopped in one step and what the later steps then leave alone.

Run with the hub venv:  <venv>\\Scripts\\python.exe -m pytest code\\tests -q
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path
from typing import Any, AsyncIterator

import pytest
from fastapi.testclient import TestClient

from spellcast import chain, multiview, paths
from spellcast import jobs as jobs_mod
from spellcast.adapters import pixal3d
from spellcast.adapters.base import StageError
from spellcast.jobs import Job, JobError, JobQueue
from spellcast.procman import ProcessManager
from spellcast.projects import ProjectStore
from spellcast.server import create_app
from test_core import PNG, fake_adapters, make_settings, manager
from test_mesh_batch import Pixal3DOnFake
from test_projection_hub import FakeImesh, give_bake
from test_retopo_hub import FakeRetopo

TRIFLOW, LATO2, IMESH = paths.TRIFLOW, paths.LATO2, paths.IMESH
FINISHED = ("done", "error", "cancelled")


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pixal3d, "POLL_INTERVAL", 0.05)
    monkeypatch.setattr(jobs_mod, "WORK_DIR_RETRY", 0.1)
    monkeypatch.setattr(multiview, "available", lambda *args: True)


class Retopo(FakeRetopo):
    """The stand-in, which fails for the props named in `fails`."""

    fails: tuple[str, ...] = ()

    async def run_stage(self, ctx: Any, prop: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        made = await super().run_stage(ctx, prop, params)
        if prop["name"] in self.fails:
            raise StageError("The mesh has holes.")
        return made


class Project:
    """Project "P": props by name, and what the hub has of them."""

    def __init__(self, tmp_path: Path):
        self.store = ProjectStore(tmp_path / "projects")
        self.store.create_project("P")
        self.ids: dict[str, str] = {}

    def add(self, name: str, picture: bytes = b"", method: str = TRIFLOW, sizes: tuple[float, ...] = (2,)) -> str:
        pid = self.ids[name] = self.store.add_prop("P", name)["id"]
        self.store.add_image("P", pid, PNG + picture)
        self.store.patch_prop("P", pid, {"retopo": {"settings": {"method": method, "sizes": list(sizes)}}})
        return pid

    def older(self, name: str, *stages: str) -> None:
        """Gives a prop results of an earlier day."""
        pid = self.ids[name]
        folder = self.store.prop_dir("P", pid)
        for rel in ("mesh/mesh.glb", "retopo/2k/old.obj"):
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(b"older")
        if "mesh" in stages:
            self.store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb", "source": "images/older.png"})
        if "retopo" in stages:
            self.store.apply_stage_patch("P", pid, "retopo", {
                "variants": [{"size": 2, "obj": "retopo/2k/old.obj", "stats": {"has_uv": True}}],
                "method": self.of(name)["retopo"]["settings"]["method"], "source": "mesh/mesh.glb"})
        if "projection" in stages:
            give_bake(self.store, "P", pid)

    def of(self, name: str) -> dict[str, Any]:
        return self.store.get_prop("P", self.ids[name])

    def names(self, prop_ids: list[str]) -> list[str]:
        return [next(name for name, pid in self.ids.items() if pid == prop_id) for prop_id in prop_ids]


class Hub:
    def __init__(self, project: Project, queue: JobQueue, pm: ProcessManager, adapters: dict[str, Any]):
        self.project, self.queue, self.pm, self.adapters = project, queue, pm, adapters

    async def night(self, *steps: tuple[str, str, list[str]]) -> list[str]:
        """Queues a run as the page does: every job after all the ones before it -> their ids."""
        run: list[str] = []
        for stage, tool, names in steps:
            job = await self.queue.submit(stage, "P", [self.project.ids[n] for n in names], None, tool, list(run))
            assert job["after"] == run and job["skipped"] == []
            run.append(job["id"])
        return run

    async def ended(self, *job_ids: str, timeout: float = 120.0) -> list[dict[str, Any]]:
        deadline = time.monotonic() + timeout
        while not all(self.queue.get(i)["status"] in FINISHED for i in job_ids):
            assert time.monotonic() < deadline, self.queue.list()
            await asyncio.sleep(0.02)
        return [self.queue.get(i) for i in job_ids]

    async def begun(self, job_id: str, timeout: float = 60.0) -> None:
        deadline = time.monotonic() + timeout
        while self.queue.get(job_id)["status"] != "running":
            assert time.monotonic() < deadline, self.queue.get(job_id)
            await asyncio.sleep(0.02)

    def retopoed(self) -> list[str]:
        return self.project.names([pid for tool in (TRIFLOW, LATO2) for pid, _params in self.adapters[tool].calls])

    async def baked(self) -> list[str]:
        """The props Instant Meshes was asked to bake, in that order (none while it never ran)."""
        if self.pm.status(IMESH)["state"] != "ready":
            return []
        asked = (await self.pm.client.get(f"{self.pm.get(IMESH).base_url}/fake/bakes")).json()
        return self.project.names([next(pid for pid in self.project.ids.values() if pid in Path(bake["request"]["low"]).parts)
                                   for bake in asked])


@contextlib.asynccontextmanager
async def hub(tmp_path: Path, project: Project, *fake_args: str) -> AsyncIterator[Hub]:
    adapters = {"pixal3d": Pixal3DOnFake(tmp_path, *fake_args), IMESH: FakeImesh(tmp_path),
                LATO2: Retopo(LATO2, tmp_path), TRIFLOW: Retopo(TRIFLOW, tmp_path)}
    async with manager(tmp_path, adapters) as pm:
        queue = JobQueue(pm, project.store, pm.settings, adapters, pm.client)
        queue.start()
        try:
            yield Hub(project, queue, pm, adapters)
        finally:
            await queue.close()


def test_a_run_goes_from_pictures_to_bakes_and_leaves_what_failed_alone(tmp_path: Path) -> None:
    """Crate's new 3D model fails, Torn's clean mesh does. Both have results of an earlier day, which no later step may
    read or replace; neither fails a second time."""
    project = Project(tmp_path)
    project.add("Barrel")
    project.add("Crate", b"FAKE_ERROR:The shape could not be blocked out.")
    project.add("Lamp", method=LATO2)
    project.add("Torn")
    for name in ("Crate", "Torn"):
        project.older(name, "mesh", "retopo", "projection")
    project.add("Vase")
    project.older("Vase", "mesh")                   # its 3D model is there: it lacks the rest
    everyone = ["Barrel", "Crate", "Lamp", "Torn", "Vase"]
    crate = project.of("Crate")

    async def main() -> None:
        async with hub(tmp_path, project, "--part-seconds", "0.02") as h:
            h.adapters[TRIFLOW].fails = ("Torn",)
            run = await h.night(("mesh", "pixal3d", everyone[:4]), ("retopo", TRIFLOW, ["Barrel", "Crate", "Torn", "Vase"]),
                                ("retopo", LATO2, ["Lamp"]), ("projection", IMESH, everyone))
            mesh, triflow, lato2, bake = await h.ended(*run)
            assert [job["status"] for job in (mesh, triflow, lato2, bake)] == ["error", "error", "done", "done"]
            assert list(mesh["errors"]) == [project.ids["Crate"]]
            assert triflow["errors"] == {project.ids["Torn"]: "The mesh has holes."}
            assert bake["errors"] == {} and bake["warnings"] == {}
            assert triflow["progress"]["message"] == "1 of 3 props failed. Each prop shows what went wrong."
            assert project.names(triflow["skipped"]) == ["Crate"] and project.names(bake["skipped"]) == ["Crate", "Torn"]
            assert project.names(bake["prop_ids"]) == ["Barrel", "Lamp", "Vase"] and len(bake["props"]) == 3
            assert bake["progress"]["done"] == bake["progress"]["total"] == 3
            assert h.retopoed() == ["Barrel", "Torn", "Vase", "Lamp"]
            assert await h.baked() == ["Barrel", "Lamp", "Vase"]

    asyncio.run(main())
    for name in ("Barrel", "Lamp", "Vase"):
        prop = project.of(name)
        assert prop["retopo"]["accepted"] and prop["retopo"]["source"] == prop["mesh"]["glb"], name
        assert prop["projection"]["glb"] and not prop["projection"]["stale"], name
        assert prop["projection"]["source_retopo"] == prop["retopo"]["obj"], name
    assert {stage: project.of("Crate")[stage] for stage in ("mesh", "retopo", "projection")} == \
        {stage: crate[stage] for stage in ("mesh", "retopo", "projection")}
    assert project.of("Torn")["projection"]["stale"] is True        # (of its older 3D model, and said to be)


def test_only_one_step_stopped_the_later_ones_leave_its_props_out(tmp_path: Path) -> None:
    """The 3D models are stopped before one is made: the clean mesh of a prop that needed none goes on."""
    project = Project(tmp_path)
    for name in ("Crate", "Barrel", "Vase"):
        project.add(name)
    project.older("Crate", "mesh", "retopo")
    project.older("Vase", "mesh")

    async def main() -> None:
        async with hub(tmp_path, project, "--part-seconds", "2") as h:      # (11 steps: nothing is made for 20 s)
            run = await h.night(("mesh", "pixal3d", ["Crate", "Barrel"]), ("retopo", TRIFLOW, ["Crate", "Barrel", "Vase"]),
                                ("projection", IMESH, ["Crate", "Barrel", "Vase"]))
            await h.begun(run[0])
            h.queue.cancel(run[0])
            mesh, retopo, bake = await h.ended(*run)
            assert (mesh["status"], retopo["status"], bake["status"]) == ("cancelled", "done", "done")
            assert project.names(retopo["skipped"]) == project.names(bake["skipped"]) == ["Crate", "Barrel"]
            assert h.retopoed() == ["Vase"] and await h.baked() == ["Vase"]

            # With no prop left, a job ends without starting its tool, and none of its props failed.
            await h.pm.stop(TRIFLOW)
            again = await h.night(("mesh", "pixal3d", ["Crate"]), ("retopo", TRIFLOW, ["Crate"]), ("projection", IMESH, ["Crate"]))
            await h.begun(again[0])
            h.queue.cancel(again[0])
            for job in (await h.ended(*again))[1:]:
                assert (job["status"], job["prop_ids"], job["props"], job["errors"]) == ("cancelled", [], {}, {})
                assert job["progress"]["message"] == chain.NOTHING_LEFT and job["skipped"] == [project.ids["Crate"]]
            assert h.pm.status(TRIFLOW)["state"] == "stopped" and h.retopoed() == ["Vase"]

    asyncio.run(main())
    assert (project.store.prop_dir("P", project.ids["Crate"]) / "retopo/2k/old.obj").read_bytes() == b"older"


def test_the_whole_run_is_stopped_from_its_first_job(tmp_path: Path) -> None:
    """As the page does it (js/chain.js): the last job first, so that none begins meanwhile."""
    project = Project(tmp_path)
    project.add("Vase")
    project.older("Vase", "mesh")

    async def main() -> None:
        async with hub(tmp_path, project, "--part-seconds", "2") as h:
            run = await h.night(("mesh", "pixal3d", ["Vase"]), ("retopo", TRIFLOW, ["Vase"]), ("projection", IMESH, ["Vase"]))
            await h.begun(run[0])
            for job_id in reversed(run):
                h.queue.cancel(job_id)
            assert [h.queue.get(i)["status"] for i in run[1:]] == ["cancelled", "cancelled"]
            assert [job["status"] for job in await h.ended(*run)] == ["cancelled"] * 3
            assert h.retopoed() == [] and await h.baked() == []

    asyncio.run(main())


def test_more_sizes_typed_in_meanwhile_leave_the_pick_to_the_artist(tmp_path: Path) -> None:
    project = Project(tmp_path)
    pid = project.add("Vase")

    async def main() -> None:
        async with hub(tmp_path, project, "--part-seconds", "0.2") as h:
            run = await h.night(("mesh", "pixal3d", ["Vase"]), ("retopo", TRIFLOW, ["Vase"]), ("projection", IMESH, ["Vase"]))
            project.store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": [2, 4]}}})
            mesh, retopo, bake = await h.ended(*run)
            assert (mesh["status"], retopo["status"], bake["status"]) == ("done", "done", "cancelled")
            assert bake["skipped"] == [pid] and await h.baked() == []

    asyncio.run(main())
    assert len(project.of("Vase")["retopo"]["variants"]) == 2


def test_a_job_builds_only_on_jobs_of_its_project_that_the_hub_knows(tmp_path: Path) -> None:
    project = Project(tmp_path)
    pid = project.add("Vase")
    jobs = {"j_1": Job("j_1", "mesh", "pixal3d", "P", [pid], {}), "j_2": Job("j_2", "mesh", "pixal3d", "Other", ["x"], {})}
    assert chain.jobs_before(None, jobs, "P") == () and chain.jobs_before(["j_1", "j_1"], jobs, "P") == (jobs["j_1"],)
    for wrong in ("j_1", ["j_2"], ["gone"], [1], {}):
        with pytest.raises(ValueError, match="same project"):
            chain.jobs_before(wrong, jobs, "P")

    async def main() -> None:
        async with hub(tmp_path, project) as h:
            with pytest.raises(JobError, match="same project"):
                await h.queue.submit("mesh", "P", [pid], after=["gone"])
            assert h.queue.list() == []

    asyncio.run(main())


def test_a_prop_an_earlier_job_left_out_is_left_out_as_well() -> None:
    """...although that job, which was left fewer props, went well."""
    first = Job("j_1", "retopo", TRIFLOW, "P", ["a"], {}, status="done", done=1, ended={"a": "done"}, skipped=["b"])
    then = Job("j_2", "omnitexture", "qwen", "P", ["a", "b", "c"], {}, after=(first,))
    chain.leave_out(then, {})
    assert (then.prop_ids, then.skipped) == (["a", "c"], ["b"])         # (c: no job before it was to make it)
    assert then.to_dict()["after"] == ["j_1"]


def test_a_clean_mesh_of_an_older_model_is_not_baked(tmp_path: Path) -> None:
    """A retopology queued before the run read the older 3D model; the run's new one put its clean mesh out of date."""
    project = Project(tmp_path)
    for name in ("Vase", "Lamp"):
        project.add(name)
        project.older(name, "mesh", "retopo")
    project.store.apply_stage_patch("P", project.ids["Vase"], "mesh", {"glb": "mesh/mesh.glb", "source": "images/new.png"})
    props = {name: project.of(name) for name in ("Vase", "Lamp")}
    assert props["Vase"]["retopo"]["accepted"] and props["Vase"]["retopo"]["stale"]
    first = Job("j_1", "mesh", "pixal3d", "P", [], {}, status="done")
    bake = Job("j_2", "projection", IMESH, "P", [project.ids["Vase"], project.ids["Lamp"]], {}, after=(first,))
    chain.leave_out(bake, {prop["id"]: prop for prop in props.values()})
    assert (project.names(bake.prop_ids), project.names(bake.skipped)) == (["Lamp"], ["Vase"])


def test_the_route_takes_the_jobs_before(tmp_path: Path) -> None:
    app = create_app(adapters=fake_adapters(tmp_path), settings=make_settings(tmp_path),
                     store=ProjectStore(tmp_path / "projects"), logs_dir=tmp_path / "logs")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.post("/api/projects", json={"name": "P"}).raise_for_status()
        pid = client.post("/api/projects/P/props", json={"name": "Vase"}).json()["id"]
        body = {"stage": "mesh", "project": "P", "prop_ids": [pid]}
        refused = client.post("/api/jobs", json={**body, "after": ["gone"]})
        assert refused.status_code == 400 and refused.json()["detail"] == chain.NOT_AFTER
        first = client.post("/api/jobs", json=body).json()
        assert client.post("/api/jobs", json={**body, "after": [first["id"]]}).json()["after"] == [first["id"]]
