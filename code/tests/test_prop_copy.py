"""A prop duplicated (spellcast/propcopy.py, projectroutes.py): the copy has all the original has and shares nothing
with it, no other prop's saved files are touched by it, nothing writes into the prop meanwhile while every other
request goes on, and when it fails nothing is left behind. These run on every system.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import threading
from collections import namedtuple
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import exports, projects, propcopy, server, space
from spellcast.jobs import QUEUED, RUNNING, Job
from spellcast.projects import (DEFAULT_RETOPO_METHOD, PROJECT_FILE, ProjectError, ProjectStore, mesh_fresh,
                                omnitexture_fresh, retopo_fresh)
from spellcast.server import PROJECT_BUSY, create_app
from spellcast.settings import SettingsStore
from test_prop_names import name_as_before

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
FILES = {"images/upload_001.png": PNG, "images/upload_002.png": PNG + b"2", "reference/reference_001.png": PNG,
         "mesh/mesh.glb": b"model", "mesh/import_001/textures/wood.tmp.png": b"the artist's own",
         "omnitexture/ot_001/textured.glb": b"painted", "omnitexture/given/front-0123.png": PNG,
         "retopo/2k/retopo.obj": b"v 0 0 0\n", "projection/bake_001/projection.glb": b"bake",
         "projection/bake_001/maps/basecolor.png": PNG, "thumbs/images.webp": b"small", "thumbs/mesh.webp": b"3d",
         "projection/lods/1k/bake_001/projection.glb": b"LOD", "projection/lods/1k/bake_001/maps/basecolor.png": PNG}
NOT_COPIED = {"export_cache/mesh/fbx/H_Crate.fbx": b"converted", "mesh/mesh.j1.partial.glb": b"half",
              "mesh/mesh.j1.partial.detail.npz": b"half", "projection/bake_002.tmp/projection.glb": b"half",
              "mesh/mesh.glb.12.34.tmp": b"half", "omnitexture/ot_001/sheet.99.tmp.png": b"half",
              "retopo/retopo.tmp77.obj": b"half", f"{server.PAINT_TEMP}ab12.rgba": b"pixels",
              f"{server.PAINT_TEMP}ab12.rgba.json": b"{}", projects.DELETED_RECORD: b"{}"}
# (a copy is told from its original by these alone)
OWN = ("id", "name", "created")


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    return store


@pytest.fixture
def client(store: ProjectStore, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)


def _prop(store: ProjectStore, name: str = "Barrel") -> str:
    """A prop of the project "P" with a result in every stage and a viewer open on it -> its id."""
    prop_id = store.add_prop("P", name)["id"]
    _write(store.prop_dir("P", prop_id), {**FILES, **NOT_COPIED})
    with store._editing("P") as data:
        prop = next(p for p in data["props"] if p["id"] == prop_id)
        prop["images"].update(candidates=["images/upload_001.png", "images/upload_002.png"],
                              chosen="images/upload_001.png", references=["reference/reference_001.png"])
        prop["images"]["settings"]["prompt"] = "an old barrel"
        prop["placement"], prop["height_m"] = {"position": [0.0, 0.5, 0.0], "rotation": [0.0, 90.0, 0.0]}, 1.2
        prop["omnitexture"]["settings"].update(chosen=True, examples={"front": "omnitexture/given/front-0123.png"})
    store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb", "source": "images/upload_001.png"})
    store.apply_stage_patch("P", prop_id, "omnitexture", {"glb": "omnitexture/ot_001/textured.glb",
                                                          "source_mesh": "mesh/mesh.glb"})
    store.apply_stage_patch("P", prop_id, "retopo", {
        "obj": "retopo/2k/retopo.obj", "source": "mesh/mesh.glb", "method": DEFAULT_RETOPO_METHOD,
        "session_id": "viewer1", "session_source": "mesh/mesh.glb"})
    store.apply_stage_patch("P", prop_id, "projection", {"glb": "projection/bake_001/projection.glb", "stale": False})
    store.apply_stage_patch("P", prop_id, "projection", {"lods": [
        {"size": 1, "of": "projection/bake_001/projection.glb", "source_retopo": "retopo/1k/retopo.obj",
         "glb": "projection/lods/1k/bake_001/projection.glb", "fbx": None, "obj": None, "stats": {},
         "maps": [{"id": "basecolor", "label": "Base colour", "path": "projection/lods/1k/bake_001/maps/basecolor.png",
                   "colorspace": "srgb"}]}]})
    with store._editing("P") as data:
        prop = next(p for p in data["props"] if p["id"] == prop_id)
        prop["thumbs"] = {"images": {"path": "thumbs/images.webp", "v": 1, "of": "images/upload_001.png"},
                          "mesh": {"path": "thumbs/mesh.webp", "v": 1}}
    return prop_id


def _read(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _names(store: ProjectStore) -> list[str]:
    return [p["name"] for p in store.get_project("P")["props"]]


def _url(prop_id: str) -> str:
    return f"/api/projects/P/props/{prop_id}/duplicate"


def _nothing_left(store: ProjectStore, *props: str) -> None:
    """The project has these props and no other files: not one half copied."""
    root = store.project_dir("P")
    assert [p["id"] for p in store.get_project("P")["props"]] == list(props)
    assert sorted(f.name for f in (root / "props").iterdir()) == sorted(props)
    assert not (root / "deleted").exists() or not any((root / "deleted").iterdir())


def _link(link: Path, target: Path) -> None:
    """A link to a folder: a junction on Windows, which needs no rights there."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


# ---- what the copy is -------------------------------------------------------------------------------

def test_the_copy_has_all_the_original_has(store: ProjectStore, client: TestClient) -> None:
    first, barrel, last = _prop(store, "Crate"), _prop(store), _prop(store, "Lamp")
    before = store.get_prop("P", barrel)
    answer = client.post(_url(barrel))
    assert answer.status_code == 200, answer.text
    made = answer.json()
    assert [p["id"] for p in store.get_project("P")["props"]] == [first, barrel, made["id"], last]
    assert made == store.get_prop("P", made["id"]) and store.get_prop("P", barrel) == before
    assert made["name"] == "Barrel 2" and made["id"] != barrel and made["draft"] is False

    # the viewer open on the original, with its strokes, stays the original's; all else is the same
    assert before["retopo"]["session_id"] == "viewer1" and made["retopo"]["session_id"] is None
    assert "session_source" not in made["retopo"]
    expected = {**before, **{key: made[key] for key in OWN}, "retopo": {**before["retopo"], "session_id": None}}
    del expected["retopo"]["session_source"]
    assert made == expected
    assert (made["height_m"], made["placement"]) == (1.2, before["placement"])

    folder = store.prop_dir("P", made["id"])
    assert _read(folder) == FILES
    assert [store.projection_files("P", made, lod)["glb"].read_bytes() for lod in made["projection"]["lods"]] == [b"LOD"]
    assert _read(store.prop_dir("P", barrel)) == {**FILES, **NOT_COPIED}
    assert not any((store.project_dir("P") / "deleted").iterdir())
    for fresh in (mesh_fresh, omnitexture_fresh, retopo_fresh):
        assert fresh(made) is fresh(before), fresh.__name__
    assert mesh_fresh(made) and omnitexture_fresh(made) and retopo_fresh(made)
    assert client.get(f"/files/P/props/{made['id']}/{made['images']['chosen']}").content == PNG


def test_the_two_share_nothing(store: ProjectStore) -> None:
    barrel = _prop(store)
    made = propcopy.duplicate_prop(store, "P", barrel)["id"]
    model = store.prop_dir("P", made) / "mesh" / "mesh.glb"
    with open(model, "r+b") as file:                    # as the workers write into a file in place
        file.write(b"other")
    store.patch_prop("P", made, {"images": {"settings": {"prompt": "a new barrel"}}, "height_m": 3})
    store.remove_references("P", made)
    assert _read(store.prop_dir("P", barrel)) == {**FILES, **NOT_COPIED}
    assert store.get_prop("P", barrel)["images"]["settings"]["prompt"] == "an old barrel"
    assert store.get_prop("P", barrel)["height_m"] == 1.2
    store.delete_prop("P", barrel)
    assert model.read_bytes() == b"other" and store.get_prop("P", made)["name"] == "Barrel 2"


def test_links_in_the_prop_are_not_followed(store: ProjectStore, tmp_path: Path) -> None:
    barrel = _prop(store)
    outside = tmp_path / "elsewhere"
    _write(outside, {"big.bin": b"x" * 5000})
    _link(store.prop_dir("P", barrel) / "mesh" / "linked", outside)
    if os.name != "nt":
        (store.prop_dir("P", barrel) / "linked.bin").symlink_to(outside / "big.bin")
    made = propcopy.duplicate_prop(store, "P", barrel)["id"]
    assert _read(store.prop_dir("P", made)) == FILES
    assert not os.path.lexists(store.prop_dir("P", made) / "mesh" / "linked")
    assert _read(outside) == {"big.bin": b"x" * 5000}


def test_a_linked_folder_of_the_project_is_refused(store: ProjectStore, tmp_path: Path) -> None:
    barrel = _prop(store)
    (tmp_path / "elsewhere").mkdir()
    _link(store.project_dir("P") / "deleted", tmp_path / "elsewhere")
    with pytest.raises(ProjectError, match="link to another place") as refused:
        propcopy.duplicate_prop(store, "P", barrel)
    assert refused.value.status_code == 409 and _names(store) == ["Barrel"]
    assert not any((tmp_path / "elsewhere").iterdir())


def test_long_paths(store: ProjectStore) -> None:
    """A path that fits in props/ and not in deleted/, on Windows, and one far over the limit."""
    barrel = _prop(store)
    source = store.prop_dir("P", barrel)
    short = 255 - len(str(source.resolve() / "mesh" / "import_001")) - 5
    long = {f"mesh/import_001/{'n' * max(20, min(short, 200))}.bin": b"1",
            f"mesh/import_001/{'a' * 100}/{'b' * 100}/{'c' * 60}.png": b"2"}
    for name, data in long.items():
        file = space._long(source / name)
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, "wb") as out:
            out.write(data)
    made = store.prop_dir("P", propcopy.duplicate_prop(store, "P", barrel)["id"])
    for name, data in long.items():
        with open(space._long(made / name), "rb") as file:
            assert file.read() == data
    for folder in (source, made):               # (pytest could not remove them on Windows)
        shutil.rmtree(space._long(folder / "mesh" / "import_001"))


def test_the_long_form_of_a_windows_path() -> None:
    assert space._extended("C:\\P\\props") == "\\\\?\\C:\\P\\props"
    assert space._extended("\\\\pc\\share\\P") == "\\\\?\\UNC\\pc\\share\\P"
    assert space._extended("\\\\?\\C:\\P") == "\\\\?\\C:\\P"


# ---- its name and the export folders ----------------------------------------------------------------

def test_the_names_count_on(store: ProjectStore) -> None:
    barrel = store.add_prop("P", "Barrel")["id"]
    second = propcopy.duplicate_prop(store, "P", barrel)
    third = propcopy.duplicate_prop(store, "P", second["id"])
    fourth = propcopy.duplicate_prop(store, "P", barrel)
    assert (second["name"], third["name"], fourth["name"]) == ("Barrel 2", "Barrel 3", "Barrel 4")
    assert _names(store) == ["Barrel", "Barrel 4", "Barrel 2", "Barrel 3"]


@pytest.mark.parametrize("names, of, made", [
    (["Barrel", "Barrel"], 0, "Barrel 3"),              # "Barrel 2" would take the second one's folder
    (["Barrel", "Barrel"], 1, "Barrel 3"),
    (["Barrel", "barrel_2"], 0, "Barrel 3"),            # Windows takes them for one folder
    (["Barrel", "BARREL 2", "Barrel", "Barrel"], 0, "Barrel 5"),
    (["Prop 1", "Prop 2", "Prop 3"], 0, "Prop 4"),
    (["Chair 1950"], 0, "Chair 1950 2"),
    (["L\u00e2mpara"], 0, "L\u00e2mpara 2"),
    (["???"], 0, "??? 2"), (["\U0001fa91", "2"], 0, "\U0001fa91 3"), (["42"], 0, "42 2"), (["CON"], 0, "CON 2"),
    (["\u0958" * 80], 0, None), (["B" * 80], 0, "B" * 58 + " 2"), (["B" * 80, "B" * 60], 0, "B" * 58 + " 2"),
])
def test_no_other_props_export_folder_moves(store: ProjectStore, names: list[str], of: int, made: str | None) -> None:
    ids = [store.add_prop("P", f"prop {i}")["id"] for i in range(len(names))]
    name_as_before(store, "P", dict(zip(ids, names)))   # (these may share one)
    before = exports.file_stems(store.get_project("P")["props"])
    for _ in range(3):
        copied = propcopy.duplicate_prop(store, "P", ids[of])
        assert made is None or copied["name"] == made
        assert len(copied["name"]) <= projects.MAX_PROP_NAME
        now = exports.file_stems(store.get_project("P")["props"])
        assert {prop_id: now[prop_id] for prop_id in before} == before
        assert now[copied["id"]] == exports.file_stem(copied["name"])
        before, made = now, None


# ---- when it cannot be done -------------------------------------------------------------------------

def test_a_draft_and_an_unknown_prop_are_refused(store: ProjectStore, client: TestClient) -> None:
    draft = store.ensure_draft("P")["id"]
    answer = client.post(_url(draft))
    assert (answer.status_code, answer.json()["detail"]) == (409, propcopy.NOTHING_YET)
    with pytest.raises(ProjectError, match="nothing to duplicate"):
        propcopy.duplicate_prop(store, "P", draft)
    assert client.post(_url("p_abcdef")).status_code == 404
    assert client.post("/api/projects/Q/props/p_abcdef/duplicate").status_code == 404
    _nothing_left(store, draft)


def test_a_disk_without_room_is_said_before_anything_is_copied(store: ProjectStore, client: TestClient,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    barrel = _prop(store)
    _write(store.prop_dir("P", barrel), {"mesh/detail.npz": b"x" * 3 * 1024 ** 2})
    monkeypatch.setattr(propcopy.shutil, "disk_usage", lambda _p: namedtuple("Usage", "free")(1024 ** 2))
    monkeypatch.setattr(propcopy.shutil, "copy2", lambda *_a: pytest.fail("copied"))
    answer = client.post(_url(barrel))
    assert answer.status_code == 507
    assert "its files take 3 MB, and 1 MB is free" in answer.json()["detail"]
    _nothing_left(store, barrel)


@pytest.mark.parametrize("error, status, words", [
    (errno.ENOSPC, 507, "is full, so this prop was not duplicated"), (errno.EACCES, 409, "Close any program")])
def test_a_copy_that_fails_halfway_leaves_nothing(store: ProjectStore, client: TestClient, error: int, status: int,
                                                  words: str, monkeypatch: pytest.MonkeyPatch) -> None:
    barrel = _prop(store)
    copy2, copied = shutil.copy2, []

    def fails(src: Any, dst: Any, **kwargs: Any) -> Any:
        if len(copied) == 5:
            raise OSError(error, os.strerror(error), str(src))
        copied.append(dst)
        return copy2(src, dst, **kwargs)

    monkeypatch.setattr(propcopy.shutil, "copy2", fails)
    answer = client.post(_url(barrel))
    assert answer.status_code == status and words in answer.json()["detail"]
    assert str(store.root) not in answer.json()["detail"]
    _nothing_left(store, barrel)
    monkeypatch.undo()
    assert client.post(_url(barrel)).status_code == 200         # (nothing stays locked)


@pytest.mark.parametrize("held", [False, True])
def test_a_project_that_cannot_be_saved_leaves_nothing(store: ProjectStore, held: bool,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """held: the folder cannot be renamed back either (a virus scanner reads it)."""
    barrel = _prop(store)
    before = (store.project_dir("P") / PROJECT_FILE).read_bytes()
    rename, renamed = propcopy._rename, []

    def rename_once(src: Path, dst: Path) -> None:
        if held and renamed:
            raise PermissionError(13, "Access is denied")
        renamed.append(dst)
        rename(src, dst)

    def full(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(propcopy, "_rename", rename_once)
    monkeypatch.setattr(projects, "atomic_write_json", full)
    with pytest.raises(ProjectError, match="is full"):
        propcopy.duplicate_prop(store, "P", barrel)
    monkeypatch.undo()
    assert renamed and (store.project_dir("P") / PROJECT_FILE).read_bytes() == before
    _nothing_left(store, barrel)


def test_what_a_crash_leaves_is_a_leftover_the_clean_up_takes(store: ProjectStore, client: TestClient,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    barrel = _prop(store)
    monkeypatch.setattr(propcopy, "_add", lambda *_a: (_ for _ in ()).throw(KeyboardInterrupt()))
    monkeypatch.setattr(propcopy.shutil, "rmtree", lambda *_a, **_k: None)       # the hub is gone: nobody tidies up
    with pytest.raises(KeyboardInterrupt):
        propcopy.duplicate_prop(store, "P", barrel)
    monkeypatch.undo()
    (left,) = (store.project_dir("P") / "deleted").iterdir()
    assert _read(left) == FILES
    match = space._FOLDER.fullmatch(left.name)
    assert match and match["leftover"] and match["prop"] != barrel
    used = client.get("/api/projects/P/space").json()
    assert used["leftovers"] == {"count": 1, "bytes": sum(map(len, FILES.values()))} and used["deleted"] == []
    assert client.post(f"/api/projects/P/deleted/{left.name}/restore").status_code == 404
    assert client.post("/api/projects/P/space/clear", json={"deleted": True}).json() == {"removed": [], "left": 0}
    _nothing_left(store, barrel)


# ---- while it copies ----------------------------------------------------------------------------------

class Copying:
    """A duplicate that stops in the middle of its files until go()."""

    def __init__(self, client: TestClient, monkeypatch: pytest.MonkeyPatch, prop_id: str):
        self.begun, self._go = threading.Event(), threading.Event()
        copy2 = shutil.copy2

        def waits(src: Any, dst: Any, **kwargs: Any) -> Any:
            self.begun.set()
            assert self._go.wait(30)
            return copy2(src, dst, **kwargs)

        monkeypatch.setattr(propcopy.shutil, "copy2", waits)
        self.client = client
        self.pool = ThreadPoolExecutor(4)
        self.answer = self.send("POST", _url(prop_id))
        assert self.begun.wait(30)

    def send(self, method: str, url: str, **kwargs: Any) -> "Future[Any]":
        return self.pool.submit(self.client.request, method, url, **kwargs)

    def go(self) -> Any:
        self._go.set()
        return self.answer.result(30)


@pytest.fixture
def copying(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], Copying]]:
    begun: list[Copying] = []

    def start(prop_id: str) -> Copying:
        begun.append(Copying(client, monkeypatch, prop_id))
        return begun[-1]

    yield start
    for one in begun:
        one._go.set()
        one.pool.shutdown()


def test_nothing_writes_into_the_prop_meanwhile_and_the_rest_goes_on(store: ProjectStore, client: TestClient,
                                                                     copying: Callable[[str], Copying]) -> None:
    barrel, other = _prop(store), _prop(store, "Crate")
    hub = client.app.state.hub  # type: ignore[attr-defined]
    copy = copying(barrel)
    prop = f"/api/projects/P/props/{barrel}"
    refused = [
        ("POST", _url(barrel), {}), ("DELETE", prop, {}),
        ("POST", "/api/jobs", {"json": {"stage": "mesh", "project": "P", "prop_ids": [barrel]}}),
        ("POST", f"{prop}/omnitexture/fade", {"json": {"glb": "omnitexture/ot_001/textured.glb", "fade": 2}}),
        ("POST", f"{prop}/omnitexture/hide", {"json": {"glb": "x", "views": True, "hidden": True}}),
        ("POST", f"{prop}/omnitexture/own", {}), ("POST", f"{prop}/omnitexture/remove", {"json": {"glb": "x"}}),
        ("POST", f"{prop}/omnitexture/step", {"json": {"glb": ""}}),
        ("PUT", f"{prop}/omnitexture/examples/back", {"content": PNG}),
        ("DELETE", f"{prop}/omnitexture/examples/front", {}),
        ("POST", f"{prop}/images/upload", {"files": {"file": ("a.png", PNG)}}),
        ("POST", f"{prop}/images/references", {"files": {"file": ("a.png", PNG)}}),
        ("DELETE", f"{prop}/images/references", {}), ("DELETE", f"{prop}/reference", {}),
        ("POST", f"{prop}/images/viewport", {"files": {"file": ("a.png", PNG)}}),
    ]
    for method, url, kwargs in refused:
        answer = client.request(method, url, **kwargs)
        assert answer.status_code == 409 and answer.json()["detail"].startswith("This prop is being duplicated."), url
    several = client.post("/api/jobs", json={"stage": "mesh", "project": "P", "prop_ids": [other, barrel]})
    assert several.json()["detail"].startswith("One of these props is being duplicated.")
    # not the project's folder either, nor its leftovers: this copy is one until it is done
    for answer in (client.post("/api/projects/P/rename", json={"name": "Q"}),
                   client.post("/api/projects/P/space/clear", json={"deleted": True})):
        assert (answer.status_code, answer.json()["detail"]) == (409, PROJECT_BUSY)
    # a wrong request gets the answer it always got
    for wrong in ({"prop_ids": 7}, {"project": ["P"], "prop_ids": [barrel]}):
        assert client.post("/api/jobs", json=wrong).status_code == 400

    # what a painting or a brush sends waits: refused, the page would give the strokes up
    paint = copy.send("PUT", f"{prop}/mesh/shape", params={"glb": "mesh/mesh.glb", "vertices": 1}, content=b"\0" * 24)
    # every other request is answered at once
    assert client.get("/api/projects/P").status_code == 200
    assert client.patch(f"/api/projects/P/props/{other}", json={"name": "Box"}).status_code == 200
    assert client.post(f"/api/projects/P/props/{other}/images/upload",
                       files={"file": ("a.png", PNG)}).status_code == 200
    assert not paint.done() and not copy.answer.done()

    answer = copy.go()
    assert answer.status_code == 200, answer.text
    assert paint.result(30).status_code != 409
    assert _read(store.prop_dir("P", answer.json()["id"])) == FILES
    assert _names(store) == ["Barrel", "Barrel 2", "Box"]
    assert not hub.copying and not hub.busy_projects()
    assert client.request("DELETE", prop).status_code == 200


def test_an_accept_in_the_viewer_is_refused_meanwhile(store: ProjectStore, client: TestClient,
                                                      copying: Callable[[str], Copying],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    hub = client.app.state.hub  # type: ignore[attr-defined]
    monkeypatch.setattr(hub, "adapter", lambda _tool: None)
    barrel = _prop(store)
    copying(barrel)
    answer = client.post("/api/imesh/session/viewer1/save", json={"project": "P", "prop_id": barrel})
    assert answer.status_code == 409 and "is being duplicated" in answer.json()["detail"]


def test_a_prop_that_changed_meanwhile_is_not_duplicated(store: ProjectStore,
                                                         copying: Callable[[str], Copying]) -> None:
    barrel = _prop(store)
    copy = copying(barrel)
    store.patch_prop("P", barrel, {"height_m": 7})
    answer = copy.go()
    assert (answer.status_code, answer.json()["detail"]) == (409, propcopy.CHANGED)
    assert store.get_prop("P", barrel)["height_m"] == 7
    _nothing_left(store, barrel)


def test_what_the_page_does_by_itself_does_not_stop_it(store: ProjectStore,
                                                       copying: Callable[[str], Copying]) -> None:
    """The page draws the prop's small picture anew and opens its viewer meanwhile."""
    barrel = _prop(store)
    copy = copying(barrel)
    store.set_thumb("P", barrel, "mesh", PNG)           # (another file type: the older file goes)
    store.apply_stage_patch("P", barrel, "retopo", {"session_id": "viewer2", "session_source": "mesh/mesh.glb"})
    made = copy.go()
    assert made.status_code == 200, made.text
    assert set(made.json()["thumbs"]) == {"images"} and made.json()["retopo"]["session_id"] is None
    assert store.get_prop("P", barrel)["retopo"]["session_id"] == "viewer2"


def test_a_prop_deleted_or_put_to_work_meanwhile_is_not_duplicated(store: ProjectStore, client: TestClient,
                                                                   copying: Callable[[str], Copying]) -> None:
    """A job that was being sent as the copy began: it is found at the end."""
    hub = client.app.state.hub  # type: ignore[attr-defined]
    barrel, crate = _prop(store), _prop(store, "Crate")
    copy = copying(barrel)
    hub.jobs._jobs["j1"] = Job("j1", "mesh", "pixal3d", "P", [barrel], {}, status=QUEUED)
    answer = copy.go()
    assert answer.status_code == 409 and "is being worked on" in answer.json()["detail"]
    del hub.jobs._jobs["j1"]
    _nothing_left(store, barrel, crate)
    copy = copying(crate)
    if os.name != "nt":                                 # (Windows keeps a folder whose file is being read)
        store.delete_prop("P", crate)
        assert copy.go().status_code == 404
        assert _names(store) == ["Barrel"] and len(list((store.project_dir("P") / "deleted").iterdir())) == 1


@pytest.mark.parametrize("busy, words", [
    (lambda hub, prop: hub.jobs._jobs.update(j1=Job("j1", "images", "qwen", "P", [prop], {}, status=RUNNING)),
     "being worked on"),
    (lambda hub, prop: hub.fading.add(("P", prop)), "is being changed"),
    (lambda hub, prop: hub.painting.update([("P", prop)]), "is being painted on"),
    (lambda hub, prop: hub.importing.update(["P"]), "still working on this project"),
])
def test_a_prop_at_work_is_refused(store: ProjectStore, client: TestClient, busy: Callable[[Any, str], None],
                                   words: str) -> None:
    barrel = _prop(store)
    busy(client.app.state.hub, barrel)  # type: ignore[attr-defined]
    answer = client.post(_url(barrel))
    assert answer.status_code == 409 and words in answer.json()["detail"]
    _nothing_left(store, barrel)
    client.app.state.hub.jobs._jobs.clear()  # type: ignore[attr-defined]


def test_a_job_on_its_way_into_the_queue_is_waited_for(store: ProjectStore, client: TestClient,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The queue reads the project first, which can take a while: the job counts from the moment it was sent."""
    hub = client.app.state.hub  # type: ignore[attr-defined]
    barrel, crate = _prop(store), _prop(store, "Crate")
    reading, read = threading.Event(), threading.Event()

    class Slow:
        def get_project(self, _project: str) -> None:
            reading.set()
            assert read.wait(30)
            raise ProjectError("Not this time.", 404)

    monkeypatch.setattr(hub.jobs, "store", Slow())
    monkeypatch.setattr(hub.jobs, "_stage_tools", {"mesh": ("pixal3d",)})
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(client.post, "/api/jobs", json={"stage": "mesh", "project": "P", "prop_ids": [barrel]})
        try:
            assert reading.wait(30)
            answer = client.post(_url(barrel))
            assert answer.status_code == 409 and "is being worked on" in answer.json()["detail"]
            assert client.post(_url(crate)).status_code == 200      # (another prop's job is no matter)
        finally:
            read.set()
        assert job.result(30).status_code == 404
    assert client.post(_url(barrel)).status_code == 200             # that job was refused: nothing is left of it


def test_a_job_on_another_prop_does_not_matter(store: ProjectStore, client: TestClient) -> None:
    hub = client.app.state.hub  # type: ignore[attr-defined]
    barrel, crate = _prop(store), _prop(store, "Crate")
    hub.jobs._jobs["j1"] = Job("j1", "mesh", "pixal3d", "P", [crate], {}, status=RUNNING)
    assert client.post(_url(barrel)).status_code == 200
    del hub.jobs._jobs["j1"]


def test_an_older_version_can_open_the_project(store: ProjectStore) -> None:
    """A duplicate has the keys any prop has, no new ones."""
    barrel = _prop(store)
    propcopy.duplicate_prop(store, "P", barrel)
    original, made = json.loads((store.project_dir("P") / PROJECT_FILE).read_text(encoding="utf-8"))["props"]
    assert set(made) == set(original) and set(made["retopo"]) <= set(original["retopo"])
