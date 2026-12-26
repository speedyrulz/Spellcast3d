"""Deleted props and disk space (spellcast/space.py, projectroutes.py): what a project uses, and the removal for good.
What must never happen is tested first of all: nothing but a deleted prop's own folder goes, no link is followed, an
open file (as on Windows, acted out) changes nothing, a removal stopped halfway leaves no half prop, and nothing goes
while the project is busy. These run on every system.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import exports, projects, space
from spellcast.jobs import RUNNING, Job
from spellcast.projects import DELETED_RECORD, PROJECT_BACKUP, PROJECT_FILE, ProjectError, ProjectStore
from spellcast.server import PROJECT_BUSY, create_app
from spellcast.settings import SettingsStore

FILES = {"images/upload_001.png": 100, "mesh/mesh.glb": 1000, "thumbs/images.webp": 10,
         "export_cache/mesh/fbx/H_Crate.fbx": 500}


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


def _prop(store: ProjectStore, name: str) -> str:
    """A prop of the project "P" with FILES -> its id."""
    prop_id = store.add_prop("P", name)["id"]
    _write(store.prop_dir("P", prop_id), FILES)
    with store._editing("P") as data:
        prop = next(p for p in data["props"] if p["id"] == prop_id)
        prop["images"].update(candidates=["images/upload_001.png"], chosen="images/upload_001.png")
        prop["thumbs"]["images"] = {"path": "thumbs/images.webp", "v": "1", "of": "images/upload_001.png"}
    return prop_id


def _write(folder: Path, files: dict[str, int]) -> None:
    for name, size in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"x" * size)


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _deleted(store: ProjectStore) -> Path:
    return store.project_dir("P") / "deleted"


def _hold(monkeypatch: pytest.MonkeyPatch, *folders: Path) -> None:
    """A file of each folder is open in another program, as on Windows: the folder cannot be renamed."""
    rename = os.rename

    def held(src: Any, dst: Any, **kwargs: Any) -> None:
        if Path(src) in folders:
            raise PermissionError(13, "Access is denied")
        rename(src, dst, **kwargs)

    monkeypatch.setattr(os, "rename", held)
    monkeypatch.setattr(space.time, "sleep", lambda _seconds: None)


def _link(link: Path, target: Path) -> None:
    """A link to a folder: a junction on Windows, which needs no rights there."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


# ---- the list ---------------------------------------------------------------------------------------

def test_the_list_says_what_each_prop_uses_and_what_was_deleted(store: ProjectStore, client: TestClient) -> None:
    kept, gone, lost = _prop(store, "Crate"), _prop(store, "Barrel"), _prop(store, "Lamp")
    name, no_record = store.delete_prop("P", gone), store.delete_prop("P", lost)
    (_deleted(store) / no_record / DELETED_RECORD).unlink()
    _write(_deleted(store) / f"{gone}_20260101-101112-orphan", {"mesh/mesh.glb": 7})
    _write(store.project_dir("P") / "props" / "p_abcdef", {"mesh/mesh.glb": 40})       # no prop owns it
    _write(_deleted(store) / "my own folder", {"notes.txt": 3})

    used = client.get("/api/projects/P/space").json()
    assert used["props"] == [{"id": kept, "name": "Crate", "draft": False, "bytes": 1610}]
    assert used["export_cache"] == 500 and used["busy"] is None and used["linked"] is False
    assert used["leftovers"] == {"count": 1, "bytes": 7}
    listed = {d["name"]: d for d in used["deleted"]}
    assert set(listed) == {name, no_record}
    barrel = listed[name]
    assert (barrel["prop_name"], barrel["restorable"], barrel["listed"]) == ("Barrel", True, False)
    assert barrel["bytes"] == 1610 + (_deleted(store) / name / DELETED_RECORD).stat().st_size
    assert barrel["deleted_at"][:19].replace("-", "").replace(":", "").replace("T", "-") == name[9:24]
    assert client.get(f"/files/P/{barrel['thumb']}").content == b"x" * 10
    lamp = listed[no_record]
    assert (lamp["prop_name"], lamp["restorable"], lamp["thumb"]) == ("", False, None)
    beside = sum(f.stat().st_size for f in store.project_dir("P").iterdir() if f.is_file())
    assert used["other"] == beside + 40 + 3
    assert used["total"] == sum(f.stat().st_size for f in store.project_dir("P").rglob("*") if f.is_file())
    assert client.get("/api/projects/Nowhere/space").status_code == 404


def test_a_record_from_another_pc_names_no_picture_outside_the_props_folder(store: ProjectStore) -> None:
    name = store.delete_prop("P", _prop(store, "Crate"))
    file = _deleted(store) / name / DELETED_RECORD
    record = json.loads(file.read_text(encoding="utf-8"))
    for path in ("../../project.json", "/etc/passwd", "//192.0.2.1/share/x.png", "C:\\x.png", "", 7, "images/no.png"):
        record["prop"]["thumbs"] = {"images": {"path": path}}
        record["prop"]["images"]["chosen"] = path
        file.write_text(json.dumps(record), encoding="utf-8")
        assert space.usage(store, "P")["deleted"][0]["thumb"] is None, path


def test_a_damaged_record_does_not_stop_the_list(store: ProjectStore, client: TestClient) -> None:
    """Whatever is in one deleted-prop.json, the others are listed, and the bad one can be removed."""
    good, bad = (store.delete_prop("P", _prop(store, n)) for n in ("Crate", "Barrel"))
    file = _deleted(store) / bad / DELETED_RECORD
    record = file.read_text(encoding="utf-8")
    entry = json.loads(record)
    endless = record.replace(f'"index": {entry["index"]}', '"index": 1e999')
    assert endless != record
    entry["prop"]["images"]["chosen"] = "x" * 5000
    entry["prop"]["thumbs"] = {"images": {"path": "\ud800.png"}}
    entry["prop"]["name"] = "Half \ud800"
    for text, restorable in ((endless, False), ("[" * 100_000, False), ("7", False), (json.dumps(entry), True)):
        file.write_text(text, encoding="utf-8")
        answer = client.get("/api/projects/P/space")
        assert answer.status_code == 200, text[:40]
        listed = {d["name"]: d for d in answer.json()["deleted"]}
        assert listed[good]["restorable"] and listed[good]["thumb"]
        assert (listed[bad]["restorable"], listed[bad]["thumb"]) == (restorable, None), text[:40]
    assert client.delete(f"/api/projects/P/deleted/{bad}").json() == {"removed": [bad], "left": 0}


# ---- one deleted prop -------------------------------------------------------------------------------

def test_one_deleted_prop_goes_for_good_and_the_others_stay(store: ProjectStore, client: TestClient) -> None:
    kept, first, second = _prop(store, "Crate"), _prop(store, "Barrel"), _prop(store, "Lamp")
    gone, other = store.delete_prop("P", first), store.delete_prop("P", second)
    saved = store.exports / "P" / "Barrel" / "H_Barrel.glb"
    _write(saved.parent, {saved.name: 5})
    before = _files(_deleted(store) / other), _files(store.prop_dir("P", kept))
    assert client.delete(f"/api/projects/P/deleted/{gone}").json() == {"removed": [gone], "left": 0}
    assert [f.name for f in _deleted(store).iterdir()] == [other]
    assert (_files(_deleted(store) / other), _files(store.prop_dir("P", kept))) == before and saved.is_file()
    assert client.delete(f"/api/projects/P/deleted/{gone}").status_code == 404          # once only
    assert client.post(f"/api/projects/P/deleted/{gone}/restore").status_code == 404
    assert client.post(f"/api/projects/P/deleted/{other}/restore").json()["name"] == "Lamp"


def test_no_other_name_removes_anything(store: ProjectStore, client: TestClient) -> None:
    prop_id = _prop(store, "Crate")
    name = store.delete_prop("P", _prop(store, "Barrel"))
    _write(_deleted(store) / "notes-orphan", {"notes.txt": 3})
    before = _files(store.root)
    bad = ["..", ".", "", "x/y", "p_abc", prop_id, f"../props/{prop_id}", "notes-orphan", f"{name}/images", f"{name}\n",
           f"{name}/", f" {name}", f"{name}.", name.upper(), f"{name}-orphan-orphan", f"{name[:9]}\u0662{name[10:]}",
           f"{prop_id}_20260101-000000", None, 7, [name]]
    for one in bad:
        with pytest.raises(ProjectError) as e:
            space.remove_deleted(store, "P", [name, one])           # not even the good one beside it
        assert e.value.status_code == 404, one
    for url in ("%2e%2e", "p_abc", "x%2Fy", "notes-orphan", f"{name}%0A", f"..%5Cprops%5C{prop_id}"):
        assert client.delete(f"/api/projects/P/deleted/{url}").status_code in (404, 405), url
    for project in ("%2e%2e", "Nowhere", "."):
        assert client.delete(f"/api/projects/{project}/deleted/{name}").status_code in (404, 405)
    assert _files(store.root) == before


def test_a_held_file_changes_nothing(store: ProjectStore, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _prop(store, "Barrel"), _prop(store, "Lamp")
    names = [store.delete_prop("P", first), store.delete_prop("P", second)]
    before = _files(store.root)
    with monkeypatch.context() as held:
        _hold(held, _deleted(store) / names[1])
        answer = client.delete(f"/api/projects/P/deleted/{names[1]}")
        assert answer.status_code == 409 and '"Lamp" has a file open' in answer.json()["detail"]
        assert _files(store.root) == before
        # All of them or none: the one that could go has its name back, and can be restored.
        assert client.post("/api/projects/P/space/clear", json={"deleted": names}).status_code == 409
        assert client.post("/api/projects/P/space/clear", json={"deleted": True}).status_code == 409
        assert _files(store.root) == before
    assert all(d["restorable"] for d in space.usage(store, "P")["deleted"])
    assert store.restore_prop("P", names[0])["name"] == "Barrel"


def test_a_prop_that_cannot_get_its_name_back_is_named(store: ProjectStore, client: TestClient,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """One prop is held, and so is the one renamed before it by then: it is whole, but listed as a leftover now."""
    first, second = (store.delete_prop("P", _prop(store, n)) for n in ("Barrel", "Lamp"))
    files = _files(_deleted(store) / first)
    aside = _deleted(store) / f"{first}-orphan"
    with monkeypatch.context() as held:
        _hold(held, _deleted(store) / second, aside)
        answer = client.post("/api/projects/P/space/clear", json={"deleted": [first, second]})
    assert answer.status_code == 409
    words = answer.json()["detail"]
    assert f'"Barrel" ("{aside.name}")' in words and "no files were deleted" in words and "Lamp" not in words
    assert _files(aside) == files and (_deleted(store) / second).is_dir()
    aside.rename(aside.with_name(aside.name.removesuffix("-orphan")))       # what the words tell the artist to do
    assert store.restore_prop("P", first)["name"] == "Barrel"


def test_a_removal_stopped_halfway_leaves_only_a_leftover(store: ProjectStore, client: TestClient,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    unlink = os.unlink

    def held(path: Any, **kwargs: Any) -> None:
        if os.path.basename(path) == "mesh.glb":
            raise PermissionError(13, "used by another process")
        unlink(path, **kwargs)

    with monkeypatch.context() as opened:
        opened.setattr(os, "unlink", held)
        assert client.delete(f"/api/projects/P/deleted/{name}").json() == {"removed": [name], "left": 1}
    (left,) = _deleted(store).iterdir()
    assert left.name == f"{name}-orphan" and _files(left) == ["mesh/mesh.glb"]
    used = client.get("/api/projects/P/space").json()
    assert used["deleted"] == [] and used["leftovers"] == {"count": 1, "bytes": 1000}
    assert client.post(f"/api/projects/P/deleted/{left.name}/restore").status_code == 404
    assert client.post("/api/projects/P/space/clear", json={"deleted": []}).json() == {"removed": [], "left": 0}
    assert not list(_deleted(store).iterdir())


def test_a_crash_after_the_rename_leaves_a_whole_leftover(store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    files = _files(_deleted(store) / name)
    (_deleted(store) / f"{name}-orphan").mkdir()                    # that name is taken: the next free one

    def closed(*_args: Any, **_kwargs: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as hub:
        hub.setattr(shutil, "rmtree", closed)
        with pytest.raises(KeyboardInterrupt):
            space.remove_deleted(store, "P", [name])
    assert _files(_deleted(store) / f"{name}-1-orphan") == files and not (_deleted(store) / name).exists()
    assert space.usage(store, "P")["leftovers"]["count"] == 2
    space.remove_deleted(store, "P")
    assert not list(_deleted(store).iterdir())


def test_what_a_tool_wrote_after_the_delete_goes_with_its_prop(store: ProjectStore, client: TestClient,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    prop_id = _prop(store, "Barrel")
    name = store.delete_prop("P", prop_id)
    late = store.project_dir("P") / "props" / prop_id
    _write(late, {"mesh/mesh.glb": 9})
    before = _files(store.root)
    with monkeypatch.context() as held:
        _hold(held, late)                                           # the tool still has a file of it open
        assert client.delete(f"/api/projects/P/deleted/{name}").status_code == 409
        assert _files(store.root) == before
    assert client.delete(f"/api/projects/P/deleted/{name}").json() == {"removed": [name], "left": 0}
    assert not late.exists() and not list(_deleted(store).iterdir())


def test_the_only_files_of_a_listed_prop_are_never_removed(store: ProjectStore, client: TestClient) -> None:
    """project.json was damaged right after a delete: its backup lists the prop again, whose files are in deleted/."""
    prop_id = _prop(store, "Barrel")
    name = store.delete_prop("P", prop_id)
    folder = store.project_dir("P")
    assert (folder / PROJECT_BACKUP).is_file()
    (folder / PROJECT_FILE).write_bytes(b"\0" * 100)
    assert [p["id"] for p in store.get_project("P")["props"]] == [prop_id]
    (entry,) = client.get("/api/projects/P/space").json()["deleted"]
    assert entry["listed"] and not entry["restorable"]
    answer = client.delete(f"/api/projects/P/deleted/{name}")
    assert answer.status_code == 409 and "is in the props list" in answer.json()["detail"]
    assert client.post("/api/projects/P/space/clear", json={"deleted": True}).json() == {"removed": [], "left": 0}
    assert "mesh/mesh.glb" in _files(_deleted(store) / name)
    store.delete_prop("P", prop_id)                                 # the way out the message names
    assert store.restore_prop("P", name)["id"] == prop_id and store.prop_dir("P", prop_id).joinpath("mesh").is_dir()


# ---- all of them ------------------------------------------------------------------------------------

def test_all_deleted_props_go_and_nothing_else_does(store: ProjectStore, client: TestClient) -> None:
    kept = _prop(store, "Crate")
    names = [store.delete_prop("P", _prop(store, n)) for n in ("Barrel", "Lamp")]
    _write(_deleted(store) / f"{names[0]}-orphan", {"mesh/mesh.glb": 7})
    _write(_deleted(store) / "my own folder", {"notes.txt": 3})
    _write(store.project_dir("P") / "props" / "p_abcdef", {"mesh/mesh.glb": 40})
    answer = client.post("/api/projects/P/space/clear", json={"deleted": True}).json()
    assert sorted(answer["removed"]) == sorted(names) and answer["left"] == 0
    assert _files(_deleted(store)) == ["my own folder/notes.txt"]
    assert _files(store.project_dir("P") / "props" / "p_abcdef") == ["mesh/mesh.glb"]    # maybe the newest prop
    assert _files(store.prop_dir("P", kept)) == sorted(FILES)


def test_only_the_deleted_props_the_page_named_go(store: ProjectStore, client: TestClient) -> None:
    shown, later = (store.delete_prop("P", _prop(store, n)) for n in ("Barrel", "Lamp"))
    assert client.post("/api/projects/P/space/clear", json={"deleted": [shown]}).json()["removed"] == [shown]
    assert [f.name for f in _deleted(store).iterdir()] == [later]
    for body in ({}, {"deleted": False}, {"deleted": "all"}, {"deleted": 1}, {"export_cache": "yes"}, {"all": True},
                 {"deleted": True, "props": True}, {"deleted": None}):
        assert client.post("/api/projects/P/space/clear", json=body).status_code in (400, 422), body
    assert (_deleted(store) / later).is_dir()


# ---- links ------------------------------------------------------------------------------------------

def test_a_link_goes_and_what_it_leads_to_stays(store: ProjectStore, tmp_path: Path) -> None:
    art = tmp_path / "art"
    _write(art, {"source.blend": 5000})
    prop_id = _prop(store, "Barrel")
    _link(store.prop_dir("P", prop_id) / "art", art)
    name = store.delete_prop("P", prop_id)
    (entry,) = space.usage(store, "P")["deleted"]
    assert entry["bytes"] < 5000                                    # not measured either
    _link(_deleted(store) / "p_abcdef_20260101-000000", art)       # a link called like a deleted prop: none
    _link(_deleted(store) / "p_abcdef_20260101-000000-orphan", art)
    assert len(space.usage(store, "P")["deleted"]) == 1
    with pytest.raises(ProjectError):
        space.remove_deleted(store, "P", ["p_abcdef_20260101-000000"])
    assert space.remove_deleted(store, "P") == {"removed": [name], "left": 0}
    assert _files(art) == ["source.blend"] and not (_deleted(store) / name).exists()


def test_a_deleted_folder_that_is_a_link_is_left_alone(store: ProjectStore, tmp_path: Path) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    elsewhere = tmp_path / "elsewhere"
    _deleted(store).rename(elsewhere)
    _link(_deleted(store), elsewhere)
    before = _files(elsewhere)
    used = space.usage(store, "P")
    assert used["linked"] and used["deleted"] == []
    assert used["total"] == sum(f.stat().st_size for f in store.project_dir("P").iterdir() if f.is_file())
    for names in (None, [name]):
        with pytest.raises(ProjectError, match="is a link") as e:
            space.remove_deleted(store, "P", names)
        assert e.value.status_code == 409
    assert _files(elsewhere) == before


def test_the_export_cache_is_not_reached_through_a_link_or_a_strange_id(store: ProjectStore, tmp_path: Path) -> None:
    linked, inside = _prop(store, "Barrel"), _prop(store, "Lamp")
    art = tmp_path / "art"
    _write(art, {"source.blend": 5, "export_cache/keep.fbx": 5})
    shutil.rmtree(store.prop_dir("P", linked))
    _link(store.prop_dir("P", linked), art)
    shutil.rmtree(store.prop_dir("P", inside) / "export_cache")
    _link(store.prop_dir("P", inside) / "export_cache", art)
    assert space.usage(store, "P")["export_cache"] == 0
    space.clear_export_cache(store, "P")
    assert _files(art) == ["export_cache/keep.fbx", "source.blend"]
    strange: list[Any] = ["../../../art", "..", "", 7]
    assert space._export_caches(store.project_dir("P"), strange) == []


# ---- busy ---------------------------------------------------------------------------------------------

def test_nothing_is_removed_while_the_project_is_busy(store: ProjectStore, client: TestClient) -> None:
    prop_id = _prop(store, "Crate")
    name = store.delete_prop("P", _prop(store, "Barrel"))
    hub = client.app.state.hub                                      # type: ignore[attr-defined]
    before = _files(store.root)

    def refused() -> None:
        for answer in (client.delete(f"/api/projects/P/deleted/{name}"),
                       client.post("/api/projects/P/space/clear", json={"deleted": True}),
                       client.post("/api/projects/P/space/clear", json={"export_cache": True})):
            assert answer.status_code == 409 and answer.json()["detail"] == PROJECT_BUSY
        assert client.get("/api/projects/P/space").json()["busy"] == PROJECT_BUSY
        assert _files(store.root) == before
        assert hub.busy_reason("p") == PROJECT_BUSY and hub.busy_reason("Q") is None    # (Windows: one folder)

    for status in ("queued", RUNNING):
        hub.jobs._jobs["j1"] = Job("j1", "mesh", "pixal3d", "P", [prop_id], {}, status=status)
        refused()
    del hub.jobs._jobs["j1"]
    with hub.importing_into("P"):                                   # an import, a save
        refused()
    hub.fading.add(("P", prop_id))                                  # an Omni-Texture being changed
    refused()
    hub.fading.clear()
    assert client.get("/api/projects/P/space").json()["busy"] is None
    assert client.delete(f"/api/projects/P/deleted/{name}").status_code == 200


def test_a_job_that_began_meanwhile_stops_the_removal(store: ProjectStore) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    before = _files(store.root)

    def busy() -> None:
        assert store._lock._is_owned()                              # type: ignore[attr-defined]
        raise ProjectError(PROJECT_BUSY, 409)

    with pytest.raises(ProjectError, match="still working"):
        space.remove_deleted(store, "P", [name], check=busy)
    assert _files(store.root) == before


def test_the_project_is_not_renamed_during_a_removal(store: ProjectStore, client: TestClient,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    removing, go_on = threading.Event(), threading.Event()
    real = shutil.rmtree

    def slow(*args: Any, **kwargs: Any) -> None:
        removing.set()
        go_on.wait(20)
        real(*args, **kwargs)

    monkeypatch.setattr(space.shutil, "rmtree", slow)
    answers: list[Any] = []
    worker = threading.Thread(target=lambda: answers.append(client.delete(f"/api/projects/P/deleted/{name}")))
    worker.start()
    try:
        assert removing.wait(20)
        assert client.post("/api/projects/P/rename", json={"name": "Castle"}).status_code == 409
        assert client.post("/api/projects/P/props", json={"name": "Lamp"}).status_code == 200    # the store is free
    finally:
        go_on.set()
        worker.join(20)
    assert answers[0].json() == {"removed": [name], "left": 0}
    assert client.post("/api/projects/P/rename", json={"name": "Castle"}).status_code == 200


# ---- the export cache ---------------------------------------------------------------------------------

def test_the_export_cache_is_cleared_and_made_again(store: ProjectStore, client: TestClient) -> None:
    prop_id = _prop(store, "Crate")
    store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb"})
    name = store.delete_prop("P", _prop(store, "Barrel"))
    made: list[str] = []

    def converter(_src: Path, targets: dict[str, Path], stem: str, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        out = {}
        for fmt, folder in targets.items():
            made.append(fmt)
            _write(folder, {f"{stem}.{fmt}": 20})
            out[fmt] = {"files": [f"{stem}.{fmt}"]}
        return out

    exporter = exports.Exporter(store, converter, lambda _fmt: None)
    exporter.save_prop("P", prop_id, "mesh", "fbx")
    exporter.save_prop("P", prop_id, "mesh", "fbx")
    assert made == ["fbx"]
    saved = _files(store.exports)
    assert client.post("/api/projects/P/space/clear", json={"export_cache": True}).json() == {"removed": [], "left": 0}
    assert not (store.prop_dir("P", prop_id) / exports.CACHE_FOLDER).exists() and _files(store.exports) == saved
    assert "mesh/mesh.glb" in _files(store.prop_dir("P", prop_id)) and (_deleted(store) / name).is_dir()
    assert client.get("/api/projects/P/space").json()["export_cache"] == 0
    exporter.save_prop("P", prop_id, "mesh", "fbx")
    assert made == ["fbx", "fbx"]


def test_nothing_is_ever_removed_by_itself(store: ProjectStore, client: TestClient) -> None:
    name = store.delete_prop("P", _prop(store, "Barrel"))
    late = _deleted(store) / f"{name}-orphan"
    _write(late, {"mesh/mesh.glb": 7})
    before = _files(_deleted(store))
    client.get("/api/projects/P")
    client.post("/api/projects/open-last")
    client.get("/api/projects/P/space")
    store.clear_work_dirs()
    store.clear_partial_meshes()
    store.tidy_deleted_props("P", [name[:8]])
    assert _files(_deleted(store)) == before and projects.PROP_ID_RE.match(name[:8])


def test_a_deleted_prop_with_very_long_paths_goes_too(store: ProjectStore) -> None:
    """A texture deep in an imported model's folders: past 260 characters, Windows deletes and measures it only in the
    long form of its path."""
    prop_id = _prop(store, "Barrel")
    deep = store.prop_dir("P", prop_id) / "mesh" / "import_001" / ("a" * 90) / ("b" * 90) / ("c" * 90)
    os.makedirs(space._long(deep))
    with open(space._long(deep / "wood.png"), "wb") as file:
        file.write(b"\0" * 5000)
    name = store.delete_prop("P", prop_id)
    assert space.usage(store, "P")["deleted"][0]["bytes"] >= 5000
    assert space.remove_deleted(store, "P", [name]) == {"removed": [name], "left": 0}
    assert not list(_deleted(store).iterdir())
