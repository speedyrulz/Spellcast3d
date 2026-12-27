"""LODs (spellcast/lods.py): the smaller clean meshes baked beside a prop's own bake and saved as L_<prop>_LOD1 ...
What must never happen is tested first of all: a job that bakes LODs does not replace, drop or make fresh the bake the
artist painted, however it ends. Instant Meshes is played by fake_tool.py, in a process of its own. These run on every
system.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import shutil
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import exports, lods, paths, projects, space
from spellcast.adapters import projection
from spellcast.jobs import RUNNING, Job, JobError, JobQueue
from spellcast.projects import DEFAULT_STAGE_SETTINGS, ProjectError, ProjectStore
from spellcast.server import BEING_BAKED, create_app
from spellcast.settings import SettingsStore
from test_core import manager
from test_projection_hub import FakeConverter, FakeImesh
from test_prop_copy import _link

METHOD = projects.DEFAULT_RETOPO_METHOD
SIZES = [22, 4, 2]
PAINTED = b"hours of painting"


# ---- which LODs a prop lacks -------------------------------------------------------------------------

def _variant(size: float, **stats: Any) -> dict[str, Any]:
    return {"size": size, "obj": f"retopo/{projects.retopo_size_name(size)}/retopo.obj",
            "stats": {"vertices": round(1000 * size), "has_uv": True, **stats}}


def _lod(size: float, of: str = "projection/bake_001/projection.glb", **changes: Any) -> dict[str, Any]:
    folder = f"{lods.folder(size)}/bake_001"
    return {"size": size, "of": of, "source_retopo": _variant(size)["obj"], "glb": f"{folder}/projection.glb",
            "fbx": f"{folder}/projection.fbx", "obj": f"{folder}/export/projection.obj",
            "maps": [{"id": "basecolor", "label": "Base colour", "path": f"{folder}/maps/basecolor.png",
                      "colorspace": "srgb"}], "stats": {}, **changes}


def _box(sizes: list[float] = SIZES, picked: float = 22, on: Any = True, made: list[Any] | None = None,
         have: tuple[Any, ...] = (), retopo: dict[str, Any] | None = None, **bake: Any) -> dict[str, Any]:
    """A prop as project.json has it: its boxes `sizes`, the clean meshes `made` (all of them), a bake of the `picked`
    one and the LODs `have`."""
    variants = [v if isinstance(v, dict) else _variant(v) for v in (sizes if made is None else made)]
    return {"id": "p_000001", "name": "Barrel", "mesh": {"glb": "mesh/mesh.glb"},
            "omnitexture": {"glb": None, "settings": {}},
            "retopo": {"obj": _variant(picked)["obj"], "source": "mesh/mesh.glb", "method": METHOD, "stale": False,
                       "accepted": True, "stats": _variant(picked)["stats"], "variants": variants, "kept": {},
                       "settings": {"method": METHOD, "sizes": sizes}, **(retopo or {})},
            "projection": {"settings": {"lods": on}, "glb": "projection/bake_001/projection.glb",
                           "source_mesh": "mesh/mesh.glb", "source_retopo": _variant(picked)["obj"], "stale": False,
                           "lods": [entry if isinstance(entry, dict) else _lod(entry) for entry in have], **bake}}


# (a prop, the sizes lods_missing gives): what the page's lodsMissing (rules.js) must give too. No file is looked at.
CASES: list[tuple[dict[str, Any], list[float]]] = [
    (_box(), [4, 2]),
    (_box(have=(4,)), [2]),
    (_box(have=(2,)), [4]),
    (_box(have=(4, 2)), []),
    (_box(on=False), []),                                               # LODs are off ...
    (_box(on=False, have=(4,)), []),
    (_box(on="yes"), []),
    (_box(on=None), []),
    (_box(picked=4), [2]),                                              # only those smaller than the picked one
    (_box(picked=2), []),
    (_box(sizes=[22]), []),
    (_box(sizes=[0.25, 22, 2]), [2, 0.25]),                              # largest first, whatever the boxes' order
    (_box(sizes=[22, 2], made=[22, 4, 2]), [2]),                        # the 4k box was cleared since
    (_box(made=[22, 2]), [2]),                                          # 4k has no clean mesh yet
    (_box(made=[22, _variant(4, has_uv=False), 2]), [2]),               # ... or one without UVs
    (_box(made=[22, {**_variant(4), "stats": None}, 2]), [4, 2]),       # (one that says nothing of them has some)
    (_box(made=[4, 2]), []),                                            # the picked one is none of its clean meshes
    (_box(glb=None, source_mesh=None, source_retopo=None), [4, 2]),     # not baked yet
    (_box(glb=None, have=(4, 2)), [4, 2]),
    (_box(stale=True, have=(4,)), [2]),                                 # a bake out of date: the same answer
    (_box(glb="projection/bake_002/projection.glb", have=(4, 2)), [4, 2]),      # baked again since: all of them again
    (_box(have=(_lod(4, source_retopo="retopo/lato2/4k/retopo.obj"), 2)), [4]),     # of another clean mesh
    (_box(retopo={"stale": True}), []),                                 # clean meshes to be made again first
    (_box(retopo={"source": "mesh/older.glb"}), []),
    (_box(retopo={"method": "another"}), []),
    (_box(retopo={"obj": None}), []),
]


@pytest.mark.parametrize("prop, missing", CASES)
def test_the_lods_a_prop_lacks(prop: dict[str, Any], missing: list[float]) -> None:
    before = copy.deepcopy(prop)
    assert lods.lods_missing(prop) == missing
    assert prop == before


def test_a_lod_that_lost_a_file_is_missing_for_the_hub(tmp_path: Path) -> None:
    prop = _box(have=(4, 2))
    files = [file for entry in prop["projection"]["lods"] for file in lods._files(entry)]
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_bytes(b"x")
    assert len(files) == 8 and lods.lods_missing(prop, tmp_path) == []
    (tmp_path / prop["projection"]["lods"][1]["maps"][0]["path"]).unlink()
    assert lods.lods_missing(prop, tmp_path) == [2] and lods.lods_missing(prop) == []


def test_lods_are_numbered_by_their_place_among_the_smaller_sizes() -> None:
    def numbers(prop: dict[str, Any]) -> list[tuple[int, float, bool, str]]:
        return [(lod.number, lod.size, lod.entry is not None, lod.why) for lod in lods.to_save(prop)]

    assert numbers(_box(have=(4, 2))) == [(1, 4, True, ""), (2, 2, True, "")]
    assert numbers(_box(have=(2,))) == [(1, 4, False, lods.NOT_BAKED), (2, 2, True, "")]       # 2k stays LOD2
    assert numbers(_box(made=[22, 2], have=(2,)))[0] == (1, 4, False, lods.NO_MESH)
    assert numbers(_box(made=[22, _variant(4, has_uv=False), 2]))[0] == (1, 4, False, lods.NO_UVS)
    assert numbers(_box(on=False, have=(4, 2))) == [] == numbers(_box(sizes=[22]))
    # Out of date and saved all the same: the bake is still the 22k one, whatever was picked since
    picked = _box(have=(4, 2), stale=True)
    picked["retopo"]["obj"] = _variant(4)["obj"]
    assert numbers(picked) == [(1, 4, True, ""), (2, 2, True, "")]


@pytest.mark.parametrize("other", [4, 60])
def test_an_accept_over_the_bakes_clean_mesh_leaves_the_lods_their_numbers(store: ProjectStore, other: float) -> None:
    """The viewer's Accept always writes retopo/retopo.obj, whatever its size: the bake made from the one before it is
    still of the size it was made from, and an engine has its LODs by their numbers."""
    pid = _made(store)

    def accept(size: float) -> dict[str, Any]:
        return store.apply_stage_patch("P", pid, "retopo", {
            "variants": [{**_variant(size), "obj": "retopo/retopo.obj"}], "picked": size, "method": METHOD,
            "source": "mesh/mesh.glb"})

    def numbers() -> list[tuple[int, float, bool]]:
        return [(lod.number, lod.size, lod.entry is not None) for lod in lods.to_save(store.get_prop("P", pid))]

    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": [60, 22, 4]}}})
    accept(22)
    store.apply_stage_patch("P", pid, "projection", {"glb": "projection/bake_001/projection.glb", "source_retopo":
                                                     "retopo/retopo.obj", "source_mesh": "mesh/mesh.glb"})
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": SIZES if other == 4 else [60, 22, 4]}}})
    made = [4, 2] if other == 4 else [4]
    store.apply_stage_patch("P", pid, "projection", {"lods": [_lod(size) for size in made]})
    assert numbers() == [(number, size, True) for number, size in enumerate(made, 1)]
    prop = accept(other)
    assert prop["projection"]["stale"] is True and lods.baked_size(prop) == 22
    # (the 4k LOD is of the clean mesh that was replaced: it is said to be missing, and 2k stays LOD2)
    assert numbers() == ([(1, 4, False), (2, 2, True)] if other == 4 else [(1, 4, True)])
    # The next bake is of the new one
    prop = store.apply_stage_patch("P", pid, "projection", {"glb": "projection/bake_002/projection.glb",
                                                            "source_retopo": "retopo/retopo.obj"})
    assert lods.baked_size(prop) == lods.baked_size(store.get_prop("P", pid)) == other


def test_a_damaged_entry_is_left_out() -> None:
    good = _lod(2)
    bad = [None, "x", {}, {**good, "size": "2"}, {**good, "size": True}, {**good, "glb": None}, {**good, "of": 3},
           {**good, "source_retopo": ""}, {**good, "maps": [{"id": "x"}]}, {**good, "maps": ["x"]}]
    for entry in bad:
        assert lods.normalized([entry]) == []
    assert lods.normalized(None) == lods.normalized({"a": 1}) == lods.normalized("no") == []
    assert lods.normalized([*bad, good, _lod(4), {**good, "glb": "another"}]) == [_lod(4), good]
    assert lods.normalized([{**good, "size": 2.0, "fbx": 7, "maps": None}]) == [{**good, "fbx": None, "maps": []}]


@pytest.fixture(autouse=True)
def _quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(projection, "POLL_SECONDS", 0.02)


# ---- a project with a prop -----------------------------------------------------------------------------

@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    return store


def _made(store: ProjectStore, name: str = "Barrel", on: bool = True, sizes: list[float] = SIZES,
          low: dict[float, str] | None = None) -> str:
    """A prop with a 3D model and clean meshes of `sizes` with UVs, the first one picked; `low`: the text of some."""
    pid = store.add_prop("P", name)["id"]
    folder = store.prop_dir("P", pid)
    (folder / "mesh").mkdir(parents=True, exist_ok=True)
    (folder / "mesh" / "mesh.glb").write_bytes(b"glTF")
    for size in sizes:
        file = folder / _variant(size)["obj"]
        file.parent.mkdir(parents=True)
        file.write_text(f"v {size} 0 0\n{(low or {}).get(size, '')}\n", encoding="utf-8")
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": sizes}}, "projection": {"settings": {"lods": on}}})
    store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(size) for size in sizes], "method": METHOD,
                                                 "source": "mesh/mesh.glb", "picked": sizes[0]})
    return pid


def _write_bake(folder: Path, name: str, **settings: Any) -> dict[str, Any]:
    """The files of a bake -> its patch."""
    for file, data in (("projection.glb", f"glTF {name}"), ("projection.fbx", f"FBX {name}"),
                       ("export/projection.obj", "mtllib projection.mtl\nv 1 0 0\n"),
                       ("export/projection.mtl", "newmtl projection\nmap_Kd ../maps/basecolor.png\n"),
                       ("maps/basecolor.png", f"PNG {name}"),
                       ("bake.json", json.dumps({"version": 1, "stats": {}, "settings": {
                           **projection.bake_settings(settings), "ao_rays": 64, "ring": None}}))):
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        (folder / file).write_bytes(data.encode())
    return {"glb": "projection.glb", "fbx": "projection.fbx", "obj": "export/projection.obj",
            "maps": [{"id": "basecolor", "label": "Base colour", "path": "maps/basecolor.png", "colorspace": "srgb"}]}


def _baked(store: ProjectStore, pid: str, *have: float, paint: bool = True, **settings: Any) -> dict[str, Any]:
    """Give the prop a bake made with `settings`, painted, and the LODs `have` -> the prop."""
    root, size = store.prop_dir("P", pid), store.get_prop("P", pid)["retopo"]["variants"][-1]["size"]

    def files(folder: str, name: str) -> dict[str, Any]:
        patch = _write_bake(root / folder, name, **settings)
        return {**{key: f"{folder}/{patch[key]}" for key in ("glb", "fbx", "obj")},
                "maps": [{**m, "path": f"{folder}/{m['path']}"} for m in patch["maps"]]}

    main = files("projection/bake_001", "own")
    prop = store.apply_stage_patch("P", pid, "projection", {**main, "source_mesh": "mesh/mesh.glb", "stats": {},
                                                            "source_retopo": _variant(size)["obj"], "stale": False})
    if paint:
        (root / "projection/bake_001/maps/basecolor.png").write_bytes(PAINTED)
        prop = store.set_painted("P", pid, main["glb"], "basecolor")
    for size in have:
        prop = store.apply_stage_patch("P", pid, "projection", {"lods": [
            {"size": size, "of": main["glb"], "source_retopo": _variant(size)["obj"], "stats": {},
             **files(f"{lods.folder(size)}/bake_001", f"LOD {size}")}]})
    assert [entry["size"] for entry in prop["projection"]["lods"]] == sorted(have, reverse=True)
    return prop


def _anew(store: ProjectStore, pid: str) -> dict[str, Any]:
    """The parameters of a job that bakes the prop again, the artist having agreed to lose its painting, and
    that of the bake before it."""
    bake = store.get_prop("P", pid)["projection"]
    return {"again": True, "replace_painting": {pid: bake.get("painted")},
            "replace_other": {pid: (bake.get("previous") or {}).get("painted")}}


def _own(prop: dict[str, Any]) -> dict[str, Any]:
    """All that project.json says of the prop's own bake, its painting with it."""
    return {key: value for key, value in prop["projection"].items() if key not in ("lods", "settings")}


def _bytes(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@contextlib.contextmanager
def _untouched(store: ProjectStore, pid: str) -> Iterator[None]:
    """The prop's own bake is byte for byte what it was, and so is all that project.json says of it."""
    folder = store.prop_dir("P", pid) / "projection" / "bake_001"
    own, files, thumb = _own(store.get_prop("P", pid)), _bytes(folder), store.get_prop("P", pid)["thumbs"]
    assert own["painted"] and own["painted_maps"] and files["maps/basecolor.png"] == PAINTED
    yield
    assert _own(store.get_prop("P", pid)) == own and _bytes(folder) == files
    assert store.get_prop("P", pid)["thumbs"] == thumb


# ---- the store -----------------------------------------------------------------------------------------

def test_lods_are_off_in_a_new_prop_and_in_an_older_project(store: ProjectStore) -> None:
    assert DEFAULT_STAGE_SETTINGS["projection"]["lods"] is False
    pid = _made(store)
    assert store.get_prop("P", pid)["projection"]["settings"]["lods"] is True
    store.patch_prop("P", pid, {"projection": {"settings": {"texture_size": 1024}}})
    after = store.add_prop("P", "The next")["projection"]
    assert after["settings"]["texture_size"] == 1024 and after["settings"]["lods"] is False and after["lods"] == []

    file = store.project_dir("P") / projects.PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    del data["props"][0]["projection"]["settings"]["lods"], data["props"][0]["projection"]["lods"]
    data["props"][1]["projection"].update(settings={"lods": "yes"}, lods=[{"size": 2}, "?"], source_size="2",
                                          source_retopo=["?"])
    file.write_text(json.dumps(data), encoding="utf-8")
    for prop in store.get_project("P")["props"]:
        assert prop["projection"]["settings"]["lods"] is False and prop["projection"]["lods"] == []
        assert prop["projection"]["source_size"] is None


def test_a_lod_joins_the_bake_and_changes_nothing_of_it(store: ProjectStore) -> None:
    pid = _made(store)
    main = _baked(store, pid)
    store.apply_stage_patch("P", pid, "projection", {"lods": [_lod(2)]})
    prop = store.apply_stage_patch("P", pid, "projection", {"lods": [_lod(4)]})
    assert prop["projection"]["lods"] == [_lod(4), _lod(2)] and _own(prop) == _own(main)
    again = _lod(2, glb="projection/lods/2k/bake_002/projection.glb")
    prop = store.apply_stage_patch("P", pid, "projection", {"lods": [again]})
    assert prop["projection"]["lods"] == [_lod(4), again]
    # One made beside another bake is none of its LODs
    prop = store.apply_stage_patch("P", pid, "projection", {"lods": [_lod(4, of="projection/bake_009/projection.glb")]})
    assert prop["projection"]["lods"] == [_lod(4), again]

    # A bake out of date stays so, and painted
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    prop = store.apply_stage_patch("P", pid, "projection", {"lods": [_lod(2)]})
    assert prop["projection"]["stale"] is True and prop["projection"]["painted"] == main["projection"]["painted"]


def test_a_new_bake_has_no_lods_yet(store: ProjectStore) -> None:
    pid = _made(store)
    _baked(store, pid, 4, 2)
    prop = store.apply_stage_patch("P", pid, "projection", {"glb": "projection/bake_002/projection.glb",
                                                            "source_retopo": _variant(22)["obj"]})
    assert prop["projection"]["lods"] == [] and lods.lods_missing(prop) == [4, 2]


def test_a_clean_mesh_made_again_loses_its_lod_alone(store: ProjectStore) -> None:
    """It has the file name of the one before it: nothing else tells them apart."""
    pid = _made(store)
    main = _baked(store, pid, 4, 2)
    prop = store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(2)], "method": METHOD,
                                                        "source": "mesh/mesh.glb"})
    assert _own(prop) == _own(main)
    assert [entry["size"] for entry in prop["projection"]["lods"]] == [4] and lods.lods_missing(prop) == [2]


def test_lods_whose_files_are_gone_are_offered_again_as_the_page_reads_the_project(store: ProjectStore) -> None:
    """The page looks at no files: it goes by projection.lods. The bake and its painting stay as they are."""
    pid = _made(store)
    entry = _baked(store, pid, 4, 2)["projection"]["lods"][1]
    assert store.open_project("P")["props"][0]["projection"]["lods"][1] == entry
    lost = store.prop_dir("P", pid) / entry["maps"][0]["path"]
    lost.unlink()

    def sizes(project: dict[str, Any]) -> list[float]:
        return [have["size"] for have in project["props"][0]["projection"]["lods"]]

    with _untouched(store, pid):
        file = store.project_dir("P") / projects.PROJECT_FILE
        before = file.read_bytes()
        assert sizes(store.open_project("P", busy={"P"})) == [4] == sizes(store.open_last(busy={"P"}))
        assert file.read_bytes() == before                      # (a backup may be reading it)
        assert lods.lods_missing(store.open_project("P")["props"][0]) == [2]
        assert sizes(store.get_project("P")) == [4]             # ... and what a change of the prop answers says so too


# ---- jobs ------------------------------------------------------------------------------------------------

@contextlib.asynccontextmanager
async def _queue(store: ProjectStore, tmp_path: Path) -> AsyncIterator[JobQueue]:
    adapters = {paths.IMESH: FakeImesh(tmp_path, "--bake-seconds", "0.05")}
    async with manager(tmp_path, adapters) as pm:
        queue = JobQueue(pm, store, pm.settings, adapters, pm.client)
        queue.start()
        try:
            yield queue
        finally:
            await queue.close()


async def _until(ready: Callable[[], bool], what: Callable[[], Any]) -> None:
    deadline = time.monotonic() + 60
    while not ready():
        assert time.monotonic() < deadline, what()
        await asyncio.sleep(0.02)


async def _ended(queue: JobQueue, job: dict[str, Any]) -> dict[str, Any]:
    await _until(lambda: queue.get(job["id"])["status"] in ("done", "error", "cancelled"), lambda: queue.get(job["id"]))
    return queue.get(job["id"])


async def _bakes(queue: JobQueue) -> list[dict[str, Any]]:
    """What the tool was asked to bake since it started ([] when it is not there)."""
    tool = queue.procman.get(paths.IMESH)
    if not tool.alive():
        return []
    return [bake["request"] for bake in (await queue.client.get(f"{tool.base_url}/fake/bakes")).json()]


def _run(store: ProjectStore, tmp_path: Path, pids: list[str], params: dict[str, Any] | None = None,
         meanwhile: Callable[[JobQueue, dict[str, Any]], Any] | None = None) -> tuple[dict[str, Any], list[Any]]:
    """One bake job -> (how it ended, the folders its bakes went to with their settings)."""
    async def run() -> tuple[dict[str, Any], list[Any]]:
        async with _queue(store, tmp_path) as queue:
            queued = await queue.submit("projection", "P", pids, params)
            if meanwhile is not None:
                await meanwhile(queue, queued)
            job = await _ended(queue, queued)
            return job, await _bakes(queue)

    return asyncio.run(run())


def _folders(bakes: list[dict[str, Any]]) -> list[str]:
    return [Path(bake["out_root"]).as_posix().split("/props/")[1].split("/", 1)[1] for bake in bakes]


def test_a_job_bakes_the_prop_and_then_its_lods(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store)
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and not job["errors"] and not job["warnings"]
    assert _folders(bakes) == ["projection", "projection/lods/4k", "projection/lods/2k"]
    prop = store.get_prop("P", pid)
    main, folder = prop["projection"], store.prop_dir("P", pid)
    assert main["glb"] == "projection/bake_001/projection.glb" and main["source_retopo"] == _variant(22)["obj"]
    assert main["stale"] is False and "painted" not in main
    assert [(e["size"], e["of"], e["source_retopo"], e["glb"]) for e in main["lods"]] == [
        (size, main["glb"], _variant(size)["obj"], f"projection/lods/{size}k/bake_001/projection.glb") for size in (4, 2)]
    assert all((folder / file).is_file() for entry in main["lods"] for file in lods._files(entry))
    assert lods.lods_missing(prop, folder) == []

    # Again, with nothing said: nothing is lacking, and nothing is baked
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and job["warnings"] == {pid: projection.UP_TO_DATE} and bakes == []
    assert store.get_prop("P", pid) == prop


def test_with_lods_off_a_job_does_what_it_always_did(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, on=False)
    for number in (1, 2):
        job, bakes = _run(store, tmp_path, [pid])
        assert job["status"] == "done" and not job["warnings"] and _folders(bakes) == ["projection"]
        prop = store.get_prop("P", pid)
        assert prop["projection"]["glb"] == f"projection/bake_00{number}/projection.glb"
        assert prop["projection"]["lods"] == [] and not (store.prop_dir("P", pid) / lods.FOLDER).exists()


def test_only_the_lods_that_lack_are_baked_beside_a_painted_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store)
    _baked(store, pid, 4, texture_size=1024, quality=3, ray_distance=2.5, normal_y="directx")
    store.patch_prop("P", pid, {"projection": {"settings": {"texture_size": 512}}})
    for params in (None, {"only_lods": [pid]}, {"only_lods": [pid], "again": True}):
        with _untouched(store, pid):
            job, bakes = _run(store, tmp_path, [pid], params)
        assert job["status"] == "done" and not job["warnings"]
        assert _folders(bakes) == ["projection/lods/2k"]
        # ... with the settings the prop's own bake was made with, not those it has now
        assert bakes[0]["settings"] == projection.bake_settings(
            {"texture_size": 1024, "quality": 3, "ray_distance": 2.5, "normal_y": "directx"})
        prop = store.get_prop("P", pid)
        assert [entry["size"] for entry in prop["projection"]["lods"]] == [4, 2]
        assert prop["projection"]["lods"][0]["glb"] == "projection/lods/4k/bake_001/projection.glb"
        (store.prop_dir("P", pid) / prop["projection"]["lods"][1]["glb"]).unlink()      # lost: it lacks again


def test_settings_that_cannot_be_read_are_said(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store)
    _baked(store, pid, 4)
    store.patch_prop("P", pid, {"projection": {"settings": {"texture_size": 512}}})
    (store.prop_dir("P", pid) / "projection/bake_001/bake.json").write_text("{", encoding="utf-8")
    with _untouched(store, pid):
        job, bakes = _run(store, tmp_path, [pid])
    assert job["warnings"] == {pid: projection.OWN_SETTINGS} and bakes[0]["settings"]["texture_size"] == 512


def test_again_bakes_the_prop_anew_and_all_its_lods(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store)
    _baked(store, pid, 4, 2)
    job, bakes = _run(store, tmp_path, [pid], _anew(store, pid))
    assert job["status"] == "done" and _folders(bakes) == ["projection", "projection/lods/4k", "projection/lods/2k"]
    main = store.get_prop("P", pid)["projection"]
    assert main["glb"] == "projection/bake_002/projection.glb" and "painted" not in main and "painted_maps" not in main
    assert [(e["size"], e["of"]) for e in main["lods"]] == [(4, main["glb"]), (2, main["glb"])]


def test_only_lods_never_replaces_the_bake(store: ProjectStore, tmp_path: Path) -> None:
    """Between the click and the prop's turn anything can happen to it: what would then be baked anew was painted."""
    pid = _made(store)
    _baked(store, pid)
    store.patch_prop("P", pid, {"projection": {"settings": {"lods": False}}})       # switched off again
    with _untouched(store, pid):
        job, bakes = _run(store, tmp_path, [pid], {"only_lods": [pid]})
    assert job["warnings"] == {pid: projection.NO_LODS_ASKED} and bakes == []

    store.patch_prop("P", pid, {"projection": {"settings": {"lods": True}}})
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})             # a new 3D model
    store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(size) for size in SIZES], "method": METHOD,
                                                 "source": "mesh/mesh.glb", "picked": 22})
    with _untouched(store, pid):
        job, bakes = _run(store, tmp_path, [pid], {"only_lods": [pid]})
    assert job["errors"] == {pid: projection.OUT_OF_DATE} and bakes == []


@pytest.mark.parametrize("params, words", [({"again": "yes"}, '"again" must be'), ({"only_lods": "p_1"}, '"only_lods"'),
                                           ({"only_lods": [1]}, '"only_lods"')])
def test_the_jobs_parameters_are_checked(store: ProjectStore, tmp_path: Path, params: Any, words: str) -> None:
    pid = _made(store)
    with pytest.raises(JobError, match=words):
        _run(store, tmp_path, [pid], params)


# ---- a job cut short -------------------------------------------------------------------------------------

LACKS_2K = projection.BAKE_KEPT.format(sizes="the LOD of 2k vertices")
LACKS_BOTH = projection.BAKE_KEPT.format(sizes="the LOD of 4k vertices, the LOD of 2k vertices")


async def _at_2k(queue: JobQueue, job: dict[str, Any], turn: str = "(2 of 2)") -> None:
    await _until(lambda: queue.get(job["id"])["progress"]["message"].startswith(f"2k vertices {turn} · "),
                 lambda: queue.get(job["id"]))


@pytest.mark.parametrize("fresh", [True, False])
def test_a_cancel_keeps_the_bake_and_the_lods_made(store: ProjectStore, tmp_path: Path, fresh: bool) -> None:
    pid = _made(store, low={2: "FAKE_HOLD"})
    if fresh:
        _baked(store, pid)

    async def cancel(queue: JobQueue, job: dict[str, Any]) -> None:
        await _at_2k(queue, job, "(2 of 2)" if fresh else "(3 of 3)")
        queue.cancel(job["id"])

    with _untouched(store, pid) if fresh else contextlib.nullcontext():
        job, _ = _run(store, tmp_path, [pid], None, cancel)
    assert job["status"] == "cancelled" and not job["errors"] and job["warnings"] == {pid: LACKS_2K}
    prop = store.get_prop("P", pid)
    assert lods.bake_fresh(prop, store.prop_dir("P", pid)) and lods.lods_missing(prop) == [2]


def test_a_cancel_of_the_bake_itself_says_what_it_always_said(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, low={22: "FAKE_HOLD"})
    _baked(store, pid, 4, 2)

    async def cancel(queue: JobQueue, job: dict[str, Any]) -> None:
        await _until(lambda: "22k vertices (1 of 3)" in queue.get(job["id"])["progress"]["message"],
                     lambda: queue.get(job["id"]))
        queue.cancel(job["id"])

    with _untouched(store, pid):
        job, _ = _run(store, tmp_path, [pid], {"again": True}, cancel)
    assert job["status"] == "cancelled" and not job["errors"] and not job["warnings"]
    assert lods.lods_missing(store.get_prop("P", pid), store.prop_dir("P", pid)) == []


def test_a_hub_that_closes_keeps_what_was_made(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, low={2: "FAKE_HOLD"})
    _baked(store, pid)

    async def run() -> None:
        async with _queue(store, tmp_path) as queue:
            await _at_2k(queue, await queue.submit("projection", "P", [pid]))

    with _untouched(store, pid):
        asyncio.run(run())
    assert lods.lods_missing(ProjectStore(tmp_path / "projects").get_prop("P", pid)) == [2]


def test_a_lod_that_fails_leaves_the_others_and_the_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, low={4: "FAKE_ERROR:The low poly is inside out."})
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and len(bakes) == 3
    assert job["warnings"] == {pid: "LOD of 4k vertices: The low poly is inside out."}
    prop = store.get_prop("P", pid)
    assert lods.bake_fresh(prop) and lods.lods_missing(prop) == [4]

    # Alone it is the job's failure, which says that the bake is as it was
    (store.prop_dir("P", pid) / prop["projection"]["maps"][0]["path"]).write_bytes(PAINTED)
    store.set_painted("P", pid, prop["projection"]["glb"], "basecolor")
    with _untouched(store, pid):
        job, _ = _run(store, tmp_path, [pid])
    assert job["errors"] == {pid: "The low poly is inside out. "
                                  + projection.BAKE_KEPT.format(sizes="the LOD of 4k vertices")}


@pytest.mark.parametrize("fresh", [True, False])
def test_a_tool_that_dies_in_a_lod_goes_on_from_there(store: ProjectStore, tmp_path: Path, fresh: bool) -> None:
    pid = _made(store, low={2: "FAKE_BAKE_DIE_ONCE"})
    if fresh:
        _baked(store, pid)
    params = None if fresh else {"again": True}
    with _untouched(store, pid) if fresh else contextlib.nullcontext():
        job, bakes = _run(store, tmp_path, [pid], params)
    assert job["status"] == "done", job
    assert _folders(bakes) == ["projection/lods/2k"]                    # all the second tool was asked for
    prop, folder = store.get_prop("P", pid), store.prop_dir("P", pid)
    assert lods.lods_missing(prop, folder) == [] and prop["projection"]["glb"] == "projection/bake_001/projection.glb"
    assert sorted(p.name for p in (folder / "projection").iterdir()) == ["bake_001", "lods"]


def test_a_cancel_before_the_second_try_says_what_lacks(store: ProjectStore, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _made(store, low={4: "FAKE_BAKE_DIE"})
    _baked(store, pid)
    restart = JobQueue._restart_tool

    async def cancelled(queue: JobQueue, job: Job, *args: Any) -> Any:
        queue.cancel(job.id)
        return await restart(queue, job, *args)

    monkeypatch.setattr(JobQueue, "_restart_tool", cancelled)
    with _untouched(store, pid):
        job, _ = _run(store, tmp_path, [pid])
    assert job["status"] == "cancelled" and not job["errors"] and job["warnings"] == {pid: LACKS_BOTH}


@pytest.mark.parametrize("fresh, fails", [(False, True), (False, False), (True, False)])
def test_a_prop_deleted_while_its_lods_are_baked_ends_cancelled(store: ProjectStore, tmp_path: Path, fresh: bool,
                                                                fails: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing failed, and there is nothing to say of a prop that is gone."""
    pid = _made(store, low={4: "FAKE_ERROR:Its folder is gone."} if fails else None)
    if fresh:
        _baked(store, pid)
    follow, begun = projection._follow, []

    async def following(ctx: Any, task_url: str) -> Any:
        begun.append(task_url)
        result = await follow(ctx, task_url)            # (no file of it is open then, so that it can go on Windows too)
        if len(begun) == 2:
            await asyncio.to_thread(store.delete_prop, "P", pid)
        return result

    monkeypatch.setattr(projection, "_follow", following)
    job, _ = _run(store, tmp_path, [pid])
    assert store.prop_deleted("P", pid) and len(begun) == 2
    assert (job["status"], job["errors"], job["warnings"]) == ("done", {}, {})
    assert job["props"][pid]["state"] == "cancelled"


def test_a_tool_that_dies_twice_says_what_lacks(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, low={4: "FAKE_BAKE_DIE"})
    _baked(store, pid)
    with _untouched(store, pid):
        job, _ = _run(store, tmp_path, [pid])
    assert job["status"] == "error" and job["errors"][pid].endswith(f" {LACKS_BOTH}")


def test_a_prop_that_changes_meanwhile_gets_no_lod_of_something_else(store: ProjectStore, tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _made(store)
    folder, follow = store.prop_dir("P", pid), projection._follow
    change: list[Callable[[], Any]] = []        # what happens during the second bake of a job (the 4k LOD)
    begun: list[str] = []

    async def following(ctx: Any, task_url: str) -> Any:
        begun.append(task_url)
        if len(begun) == 2:
            change[0]()
        return await follow(ctx, task_url)

    monkeypatch.setattr(projection, "_follow", following)

    # The clean mesh of the LOD: that one is not saved, the next is
    change.append(lambda: (folder / _variant(4)["obj"]).write_text("v 9 9 9 another one\n", encoding="utf-8"))
    job, bakes = _run(store, tmp_path, [pid])
    assert job["warnings"] == {pid: f"LOD of 4k vertices: {projection.LOW_CHANGED}"} and len(bakes) == 3
    assert lods.lods_missing(store.get_prop("P", pid)) == [4]

    # The 3D model: nothing baked from another one than the prop's own bake is kept, and the rest is not begun
    def new_model() -> None:
        (folder / "mesh" / "mesh.glb").write_bytes(b"glTF another model")
        store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    change[0] = new_model
    begun.clear()
    job, bakes = _run(store, tmp_path, [pid], {"again": True})
    assert projection.STOPPED in job["warnings"][pid] and len(bakes) == 2
    main = store.get_prop("P", pid)["projection"]
    assert main["stale"] is True and main["lods"] == [] and main["glb"] == "projection/bake_002/projection.glb"


def test_lods_switched_off_meanwhile_are_not_baked(store: ProjectStore, tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    pid, bake = _made(store), projection._bake

    async def baking(*args: Any, **more: Any) -> Any:
        store.patch_prop("P", pid, {"projection": {"settings": {"lods": False}}})
        return await bake(*args, **more)

    monkeypatch.setattr(projection, "_bake", baking)
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and not job["warnings"] and _folders(bakes) == ["projection"]


# ---- painting while LODs are baked ------------------------------------------------------------------------

def test_strokes_are_saved_while_a_job_leaves_the_bake_alone(store: ProjectStore) -> None:
    """The page sends the last strokes a moment after they are painted: by then "Bake the LODs" may be running."""
    queue = JobQueue(None, store, None, {}, None)       # type: ignore[arg-type]    (only its list of jobs is read)

    def replaced(params: dict[str, Any], saved: set[str] = frozenset()) -> set[str]:       # type: ignore[assignment]
        queue._jobs = {"j": Job(id="j", stage="projection", tool=paths.IMESH, project="P", prop_ids=["a", "b"],
                                params=params, status=RUNNING, saved=set(saved))}
        return queue.bakes_replaced("P")

    assert replaced({}) == replaced({"again": True}) == {"a", "b"}
    assert replaced({"only_lods": ["a"]}) == {"b"}
    assert replaced({"only_lods": ["a"], "again": True}, {"b"}) == set()
    assert queue.bakes_replaced("Q") == set()


def test_a_painting_is_refused_only_while_its_bake_can_go(store: ProjectStore, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1"):
        hub = app.state.hub
        monkeypatch.setattr(hub.procman, "check_available", lambda *_a, **_k: None)

        def work(**params: Any) -> None:
            hub.jobs._jobs["j"] = Job(id="j", stage="projection", tool=paths.IMESH, project="P", prop_ids=["p"],
                                      params=params, status=RUNNING)

        for params in ({}, {"again": True}):
            work(**params)
            with pytest.raises(ProjectError) as refused:
                hub.check_paint("P", "p")
            assert str(refused.value) == BEING_BAKED and refused.value.status_code == 409
        work(only_lods=["p"])
        hub.check_paint("P", "p")
        hub.jobs._jobs.clear()


# ---- folders ---------------------------------------------------------------------------------------------

def test_the_folders_of_sizes_no_longer_wanted_go_with_the_next_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store)
    _baked(store, pid, 4, 2)
    folder = store.prop_dir("P", pid)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x", encoding="utf-8")
    root = folder / lods.FOLDER
    (root / "my notes").mkdir()
    _link(root / "9k", outside)
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": [22, 4]}}})
    names = lambda: sorted(p.name for p in root.iterdir())      # noqa: E731
    lods.tidy(folder, store.get_prop("P", pid))
    assert names() == ["2k", "4k", "9k", "my notes"]            # project.json still names them

    for left in (["2k", "4k", "9k", "my notes"], ["4k", "9k", "my notes"]):     # (the bake before keeps its own LODs)
        job, _ = _run(store, tmp_path, [pid], _anew(store, pid))
        assert job["status"] == "done"
        assert names() == left and (outside / "keep.txt").is_file()

    store.patch_prop("P", pid, {"projection": {"settings": {"lods": False}}})
    for _ in range(2):
        _run(store, tmp_path, [pid])
    assert names() == ["9k", "my notes"] and (outside / "keep.txt").is_file()
    assert store.get_prop("P", pid)["projection"]["lods"] == []


def test_a_lods_folder_that_is_a_link_is_left_alone(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, on=False)
    outside = tmp_path / "outside"
    (outside / "2k").mkdir(parents=True)
    folder = store.prop_dir("P", pid)
    (folder / "projection").mkdir()
    _link(folder / lods.FOLDER, outside)
    lods.tidy(folder, store.get_prop("P", pid))
    assert (outside / "2k").is_dir()


# ---- saving them -----------------------------------------------------------------------------------------

@pytest.fixture
def exporter(store: ProjectStore) -> exports.Exporter:
    return exports.Exporter(store, FakeConverter(), lambda _fmt: None)


def _saved(exporter: exports.Exporter, pid: str) -> tuple[exports.Saved, dict[str, bytes]]:
    """Save all of the prop's files, into a folder that is empty before -> what is said, and its low poly's files."""
    folder = exporter.store.export_dir(exporter.store.get_project("P")) / exporter.store.get_prop("P", pid)["name"]
    shutil.rmtree(folder, ignore_errors=True)
    saved = exporter.save_all("P", [pid])
    return saved, {name: data for name, data in _bytes(folder).items() if name.startswith("L_")}


def _named(*names: str) -> list[str]:
    return sorted(f"{name}{end}" for name in names for end in (".glb", ".fbx", ".obj", ".mtl", "_basecolor.png"))


def test_the_lods_are_saved_beside_the_low_poly(store: ProjectStore, exporter: exports.Exporter) -> None:
    pid = _made(store)
    _baked(store, pid, 4, 2, paint=False)
    saved, files = _saved(exporter, pid)
    assert sorted(files) == _named("L_Barrel", "L_Barrel_LOD1", "L_Barrel_LOD2") and saved.warnings == []
    assert (files["L_Barrel.glb"], files["L_Barrel_LOD1.glb"], files["L_Barrel_LOD2.glb"]) == \
        (b"glTF own", b"glTF LOD 4", b"glTF LOD 2")
    assert files["L_Barrel_LOD2_basecolor.png"] == b"PNG LOD 2"
    assert b"L_Barrel_LOD1.mtl" in files["L_Barrel_LOD1.obj"]
    assert b"L_Barrel_LOD1_basecolor.png" in files["L_Barrel_LOD1.mtl"]
    cache = store.prop_dir("P", pid) / exports.CACHE_FOLDER
    assert {"projection", "projection_4k", "projection_2k"} <= {p.name for p in cache.iterdir()}

    # One format of the bake: the LODs in that format, and the file it shows is the bake
    one = exporter.save_prop("P", pid, "projection", "glb")
    assert one.shown is not None and Path(one.shown).name == "L_Barrel.glb"
    assert [Path(file).name for file in one.files] == ["L_Barrel.glb", "L_Barrel_LOD1.glb", "L_Barrel_LOD2.glb"]


def test_with_lods_off_the_same_files_are_saved_as_ever(store: ProjectStore, exporter: exports.Exporter) -> None:
    plain, other = _made(store, "Plain", on=False), _made(store, "Other", on=False)
    _baked(store, plain, paint=False)
    _baked(store, other, 4, 2)                          # it had some, and was painted
    saved, files = _saved(exporter, plain)
    assert sorted(files) == _named("L_Plain") and saved.warnings == []
    saved, files = _saved(exporter, other)
    assert sorted(files) == _named("L_Other") and saved.warnings == []
    assert {p.name for p in (store.prop_dir("P", other) / exports.CACHE_FOLDER).iterdir()} \
        == {p.name for p in (store.prop_dir("P", plain) / exports.CACHE_FOLDER).iterdir()}


def test_a_lod_that_lacks_leaves_the_others_their_numbers(store: ProjectStore, exporter: exports.Exporter) -> None:
    pid = _made(store)
    _baked(store, pid, 2, paint=False)
    saved, files = _saved(exporter, pid)
    assert sorted(files) == _named("L_Barrel", "L_Barrel_LOD2")
    assert saved.warnings == [f"Barrel: L_Barrel_LOD1 (4k vertices) was not saved. {lods.NOT_BAKED}"]
    lod = store.get_prop("P", pid)["projection"]["lods"][0]
    (store.prop_dir("P", pid) / lod["maps"][0]["path"]).unlink()
    saved, _ = _saved(exporter, pid)
    assert saved.warnings[1] == f"Barrel: L_Barrel_LOD2 (2k vertices) was not saved. {lods.FILES_GONE}"


def test_the_painting_is_said_to_be_on_the_bake_alone_once(store: ProjectStore, exporter: exports.Exporter) -> None:
    pid = _made(store)
    _baked(store, pid, 4, 2)
    saved, files = _saved(exporter, pid)
    assert files["L_Barrel_basecolor.png"] == PAINTED and files["L_Barrel_LOD1_basecolor.png"] == b"PNG LOD 4"
    assert len(saved.warnings) == 1 and "What you painted is on L_Barrel alone" in saved.warnings[0]
    assert len(exporter.save_prop("P", pid, "projection", "glb").warnings) == 1
    bare = _made(store, "Bare")
    _baked(store, bare)                                 # painted, and no LOD is saved: nothing to say of one
    assert not any("painted" in words for words in _saved(exporter, bare)[0].warnings)


def test_a_placement_is_in_every_lod(store: ProjectStore) -> None:
    converter = FakeConverter()
    pid = _made(store)
    _baked(store, pid, 4, 2, paint=False)
    store.patch_prop("P", pid, {"placement": {"move": [0, 1, 0], "turn": [0, 1, 0, 0]}})
    exports.Exporter(store, converter, lambda _fmt: None).save_prop("P", pid, "projection", "glb")
    assert [src.relative_to(store.prop_dir("P", pid)).parts[1:3] for src, _, _ in converter.calls] \
        == [("bake_001", "projection.glb"), ("lods", "4k"), ("lods", "2k")]
    assert converter.placements[0] is not None and converter.placements == [converter.placements[0]] * 3


def test_the_disk_space_counts_the_lods(store: ProjectStore) -> None:
    pid = _made(store)
    _baked(store, pid)
    before = space.size_of(store.prop_dir("P", pid))
    _baked(store, pid, 4)
    folder = store.prop_dir("P", pid) / lods.FOLDER
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    assert size and space.size_of(store.prop_dir("P", pid)) == before + size
