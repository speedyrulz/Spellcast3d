"""project.json on the disk: a save reaches the disk before it takes the file's name, the version before it is kept as
project.json.bak and a file that cannot be read falls back on it, a project that cannot be read at all is listed with
why, and a file read again is parsed again only when its bytes changed. Then the folders: a prop or project moves whole
or not at all, and its name is one that opens again. The store alone: these run on every system.
"""

from __future__ import annotations

import errno
import itertools
import json
import logging
import os
import zipfile
from pathlib import Path
from typing import Any

import pytest

from spellcast import exports, paths, projects
from spellcast.projects import PROJECT_BACKUP, PROJECT_BROKEN, PROJECT_FILE, ProjectError, ProjectStore, safe_name


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "projects", tmp_path / "exports")


def _named(store: ProjectStore, project: str, *names: str) -> str:
    """A prop named one name after the other (one save per name) -> its id."""
    prop_id = store.add_prop(project, names[0])["id"]
    for name in names[1:]:
        store.patch_prop(project, prop_id, {"name": name})
    return prop_id


def _names(data: dict[str, Any]) -> list[str]:
    return [p["name"] for p in data["props"] if not p["draft"]]


def test_a_save_reaches_the_disk_before_it_takes_its_name(store: ProjectStore,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    store.create_project("P")
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(paths.os, "fsync", lambda fd: events.append("fsync") or real_fsync(fd))
    monkeypatch.setattr(paths.os, "replace",
                        lambda src, dst: events.append(f"replace {Path(src).name} -> {Path(dst).name}")
                        or real_replace(src, dst))
    store.add_prop("P", "Barrel")
    renames = [e for e in events if e.startswith("replace")]
    assert renames[0] == f"replace {PROJECT_FILE} -> {PROJECT_BACKUP}"           # the version before is kept
    assert renames[1].startswith("replace ") and renames[1].endswith(f" -> {PROJECT_FILE}")
    assert events.index("fsync") < events.index(renames[1])                     # the text is on the disk first
    # A file that is no record of the artist's work is not flushed (a progress file is rewritten every second).
    events.clear()
    paths.write_text_atomic(store.root / "progress.json", "{}")
    assert "fsync" not in events


def test_a_file_that_cannot_be_read_falls_back_on_the_version_before_it(store: ProjectStore,
                                                                        caplog: pytest.LogCaptureFixture) -> None:
    store.create_project("P")
    prop_id = _named(store, "P", "Barrel", "Old barrel")
    folder = store.project_dir("P")
    backup = json.loads((folder / PROJECT_BACKUP).read_text(encoding="utf-8"))
    assert [p["name"] for p in backup["props"] if p["id"] == prop_id] == ["Barrel"]   # before the last save
    (folder / PROJECT_FILE).write_bytes(b"\0" * 4096)              # a power cut: the name stayed, the text did not
    with caplog.at_level(logging.WARNING, logger="spellcast.projects"):
        data = store.get_project("P")
    assert _names(data) == ["Barrel"]                              # the last change is lost, the project is not
    assert "cannot be read" in caplog.text and PROJECT_BACKUP in caplog.text
    assert (folder / PROJECT_BROKEN).read_bytes() == b"\0" * 4096   # kept, for whoever wants to look at it
    assert json.loads((folder / PROJECT_FILE).read_text(encoding="utf-8"))["props"] == backup["props"]
    # It goes on from there as any project does.
    store.patch_prop("P", prop_id, {"name": "Barrel again"})
    assert _names(store.get_project("P")) == ["Barrel again"]


def test_a_save_cut_between_its_two_renames_still_opens(store: ProjectStore) -> None:
    store.create_project("P")
    _named(store, "P", "Barrel", "Crate")
    folder = store.project_dir("P")
    (folder / PROJECT_FILE).unlink()                               # moved to the backup, the new one not in place yet
    assert store.project_dir("P") == folder
    assert [p["id"] for p in store.list_projects()] == ["P"]
    assert _names(store.get_project("P")) == ["Barrel"]
    assert (folder / PROJECT_FILE).is_file() and not (folder / PROJECT_BROKEN).exists()


def test_a_project_that_cannot_be_read_is_listed_with_why_and_never_opened_first(store: ProjectStore) -> None:
    store.create_project("Good")
    _named(store, "Good", "Barrel")
    store.create_project("Broken")
    _named(store, "Broken", "Crate", "Box")
    folder = store.project_dir("Broken")
    (folder / PROJECT_FILE).write_text('{"name": "Broken", "props": [', encoding="utf-8")   # half written
    (folder / PROJECT_BACKUP).write_bytes(b"")
    store.open_project("Good")
    listed = {p["id"]: p for p in store.list_projects()}
    assert set(listed) == {"Good", "Broken"}                       # it does not vanish from the list
    assert listed["Broken"]["damaged"] and "cannot be read" in listed["Broken"]["damaged"]
    assert "damaged" not in listed["Good"]
    with pytest.raises(ProjectError) as raised:
        store.open_project("Broken")
    assert raised.value.status_code == 500 and PROJECT_BACKUP in str(raised.value)
    # Spellcast3D starts with a project it can open, even when the damaged one was opened last.
    store._set_last_opened("Broken")
    assert store.open_last()["id"] == "Good"


def test_a_file_is_parsed_again_only_when_its_bytes_changed(store: ProjectStore,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    store.create_project("P")
    prop_id = _named(store, "P", "Barrel")
    calls: list[str] = []
    real = projects._normalize
    monkeypatch.setattr(projects, "_normalize", lambda data, name: calls.append(name) or real(data, name))
    first = store.get_project("P")
    assert store.get_project("P") == first and calls == ["P"]       # the same bytes: no second parse
    first["props"][0]["name"] = "changed by the caller"              # each caller has a copy of its own
    assert store.get_prop("P", prop_id)["name"] == "Barrel"
    # Edited outside the hub, to just as many bytes: read again, whatever the file's time says.
    file = store.project_dir("P") / PROJECT_FILE
    text = file.read_text(encoding="utf-8")
    file.write_text(text.replace('"Barrel"', '"Crate!"'), encoding="utf-8")
    assert len(file.read_text(encoding="utf-8")) == len(text)
    assert store.get_prop("P", prop_id)["name"] == "Crate!" and calls == ["P", "P"]
    # A save is read again too.
    store.patch_prop("P", prop_id, {"name": "Box"})
    assert store.get_prop("P", prop_id)["name"] == "Box"


def test_only_the_projects_read_last_are_kept_in_memory(store: ProjectStore) -> None:
    for n in range(projects.READ_CACHE_PROJECTS + 3):
        store.create_project(f"P{n}")
    store.list_projects()
    assert len(store._cache) == projects.READ_CACHE_PROJECTS
    store.get_project("P0")
    assert next(reversed(store._cache)) == "P0"


def test_a_backup_that_cannot_be_moved_never_stops_a_save(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target, keep = tmp_path / "x.json", tmp_path / "x.json.bak"
    target.write_text("old", encoding="utf-8")
    real = os.replace

    def locked_backup(src: Any, dst: Any) -> None:
        if Path(dst) == keep:
            raise PermissionError("in use")
        real(src, dst)

    monkeypatch.setattr(paths.os, "replace", locked_backup)
    monkeypatch.setattr(paths.time, "sleep", lambda s: None)
    paths.write_text_atomic(target, "new", durable=True, keep=keep)
    assert target.read_text(encoding="utf-8") == "new" and not keep.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.json"]          # no temp file stays behind


def _zipped(tmp_path: Path, spoil: Any) -> Path:
    path = tmp_path / "chair.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("chair.obj", "v 0 0 0\n" * 500)
    data = bytearray(path.read_bytes())
    spoil(data)
    path.write_bytes(data)
    return path


def _spoil_contents(data: bytearray) -> None:
    data[45:50] = b"\xff" * 5


def _spoil_checksum(data: bytearray) -> None:
    for at in (14, data.index(b"PK\x01\x02") + 16):
        data[at] ^= 0xFF


def _deflate64(data: bytearray) -> None:
    for at in (8, data.index(b"PK\x01\x02") + 10):
        data[at] = 9


@pytest.mark.parametrize("spoil, words", [(_spoil_contents, "is damaged"), (_spoil_checksum, "is damaged"),
                                          (_deflate64, "packed in a way Spellcast3D cannot read")])
def test_a_zip_that_cannot_be_unpacked_is_said(tmp_path: Path, spoil: Any, words: str) -> None:
    path = _zipped(tmp_path, spoil)
    (tmp_path / "out").mkdir()
    with path.open("rb") as src, pytest.raises(ProjectError, match=words):
        projects.save_model_files(tmp_path / "out", [("chair.zip", src)])


# ---- props and projects that move, and their names -----------------------------------------------

def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _hold(monkeypatch: pytest.MonkeyPatch, folder: Path, name: str) -> None:
    """The file `name` of `folder` is open in another program, as on Windows: neither can its folder be renamed nor
    the file be deleted."""
    rename, unlink = os.rename, os.unlink

    def held_rename(src: Any, dst: Any, **kwargs: Any) -> None:
        if Path(src) == folder:
            raise PermissionError(13, "Access is denied")
        rename(src, dst, **kwargs)

    def held_unlink(path: Any, **kwargs: Any) -> None:
        if os.path.basename(path) == name:
            raise PermissionError(13, "used by another process")
        unlink(path, **kwargs)

    monkeypatch.setattr(os, "rename", held_rename)
    monkeypatch.setattr(os, "unlink", held_unlink)
    monkeypatch.setattr(projects.time, "sleep", lambda _seconds: None)


def _crate(store: ProjectStore) -> tuple[str, list[str]]:
    """The project "P" with a prop that has files -> (its id, the files)."""
    store.create_project("P")
    prop_id = store.add_prop("P", "Crate")["id"]
    for name in ("images/upload_001.png", "images/upload_002.png", "mesh/mesh.glb", "thumbs/images.png"):
        file = store.prop_dir("P", prop_id) / name
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(name.encode())
    return prop_id, _files(store.prop_dir("P", prop_id))


def test_a_prop_with_an_open_file_is_deleted_and_brought_back_whole_or_not_at_all(
        store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    prop_id, files = _crate(store)
    folder, deleted = store.prop_dir("P", prop_id), store.project_dir("P") / "deleted"
    with monkeypatch.context() as held:
        _hold(held, folder, "upload_002.png")
        with pytest.raises(ProjectError, match="has one of its files open") as e:
            store.delete_prop("P", prop_id)
        assert e.value.status_code == 409
    assert _files(folder) == files and not list(deleted.iterdir()) and store.get_prop("P", prop_id)

    name = store.delete_prop("P", prop_id)
    with monkeypatch.context() as held:
        _hold(held, deleted / name, "upload_002.png")
        with pytest.raises(ProjectError, match="has one of its files open") as e:
            store.restore_prop("P", name)
        assert e.value.status_code == 409
    assert _files(deleted / name) == sorted([*files, "deleted-prop.json"]) and not folder.exists()
    assert store.restore_prop("P", name)["id"] == prop_id and _files(folder) == files


def test_a_prop_stays_where_it_is_when_the_project_cannot_be_saved(store: ProjectStore,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """A full drive, say: a prop that is still listed keeps its files, a deleted one its entry."""
    prop_id, files = _crate(store)
    folder, deleted = store.prop_dir("P", prop_id), store.project_dir("P") / "deleted"
    real = projects.atomic_write_json

    def full(path: Path, *args: Any, **kwargs: Any) -> None:
        if path.name == PROJECT_FILE:
            raise OSError(28, "No space left on device")
        real(path, *args, **kwargs)

    with monkeypatch.context() as drive:
        drive.setattr(projects, "atomic_write_json", full)
        with pytest.raises(OSError):
            store.delete_prop("P", prop_id)
    assert store.get_prop("P", prop_id) and _files(folder) == files and not list(deleted.iterdir())

    name = store.delete_prop("P", prop_id)
    with monkeypatch.context() as drive:
        drive.setattr(projects, "atomic_write_json", full)
        with pytest.raises(OSError):
            store.restore_prop("P", name)
    assert store.prop_deleted("P", prop_id) and not folder.exists()
    assert store.restore_prop("P", name)["name"] == "Crate" and _files(folder) == files


def test_an_empty_project_with_an_open_file_is_tidied_away_whole_or_not_at_all(
        store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    left, opened = store.create_project()["id"], store.create_project()["id"]
    files = _files(store.root / left)
    with monkeypatch.context() as held:
        _hold(held, store.root / left, PROJECT_FILE)
        store.tidy_untitled(keep=opened)
    assert _files(store.root / left) == files and not list((store.root / ".trash").iterdir())
    store.tidy_untitled(keep=opened)
    (gone,) = (store.root / ".trash").iterdir()
    assert _files(gone) == files and not (store.root / left).exists()


def test_a_name_that_starts_with_a_device_name_makes_a_project_that_opens(store: ProjectStore) -> None:
    store.create_project("Tavern")
    store.add_prop("Tavern", "Barrel")
    renamed = store.rename_project("Tavern", "Aux.Props")
    assert renamed["id"] == "Aux_Props" and _names(store.get_project("Aux_Props")) == ["Barrel"]
    assert store.create_project("Con. Art")["id"] == "Con_ Art"
    assert not any(p.get("damaged") for p in store.list_projects())
    assert store.rename_project("Aux_Props", "Tavern")["id"] == "Tavern"


def test_a_name_keeps_the_marks_on_its_letters() -> None:
    for name in ("\u0939\u093f\u0928\u094d\u0926\u0940", "\u0e15\u0e49\u0e19\u0e44\u0e21\u0e49",
                 "\u09ac\u09be\u0982\u09b2\u09be", "\u05e9\u05b8\u05c1\u05dc\u05d5\u05b9\u05dd"):
        assert safe_name(name) == name and exports.file_stem(name) == name
    # A mark on no letter goes with what it was on: an emoji ends in an invisible one.
    assert safe_name("\u2764\ufe0f") == "" and safe_name("Castle \u2764\ufe0f\u0301") == "Castle"


def test_a_safe_name_is_safe_as_it_is(store: ProjectStore) -> None:
    """project_dir opens only a folder whose name safe_name leaves alone, so it must leave its own names alone."""
    parts = ("con", "AUX", "nul", "com1", "x", " ", ".", "..", "_", ":", "\u0301", "\ufe0f", "\u093f", "\u0939",
             "\u2764", "e", "project", "\u00e9", "\u200d", "7" * 57)
    for made in itertools.product(parts, repeat=4):
        name = safe_name("".join(made))
        assert safe_name(name) == name, made
    for name in ("con project", f"Aux.{'x' * 55} project", f"Aux.{'x' * 56} project"):     # there may be such folders
        assert safe_name(name) == name


def test_opening_the_last_project_reads_each_project_once(store: ProjectStore,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    for n in range(projects.READ_CACHE_PROJECTS + 4):
        store.create_project(f"P{n}")
    empty = store.create_project()["id"]
    store.open_project("P0")
    read: list[str] = []
    real = projects._normalize
    monkeypatch.setattr(projects, "_normalize", lambda data, name: (read.append(name), real(data, name))[1])
    assert ProjectStore(store.root).open_last()["id"] == "P0"
    assert not (store.root / empty).exists()                # tidied away all the same
    assert len(read) <= projects.READ_CACHE_PROJECTS + 6    # each once, and the one that opens once more


def test_a_bake_of_a_clean_mesh_that_is_no_longer_picked_is_out_of_date(store: ProjectStore) -> None:
    """The artist picks another size while the bake runs: its files did not change, the prop's clean mesh did."""
    store.create_project("P")
    prop_id = store.add_prop("P", "Crate")["id"]
    for name in ("mesh/mesh.glb", "retopo/2k/retopo.obj", "retopo/8k/retopo.obj"):
        file = store.prop_dir("P", prop_id) / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
    store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("P", prop_id, {"retopo": {"settings": {"sizes": [2, 8], "method": "imesh"}}})
    store.apply_stage_patch("P", prop_id, "retopo", {
        "variants": [{"size": size, "obj": f"retopo/{size}k/retopo.obj", "stats": {"vertices": size * 1000}}
                     for size in (2, 8)], "method": "imesh", "source": "mesh/mesh.glb"})
    bake = {"glb": "projection/bake_001/projection.glb", "source_mesh": "mesh/mesh.glb",
            "source_retopo": store.get_prop("P", prop_id)["retopo"]["obj"], "stale": False}
    assert store.apply_stage_patch("P", prop_id, "projection", bake)["projection"]["stale"] is False
    other = 8 if "2k" in bake["source_retopo"] else 2
    store.pick_retopo("P", prop_id, other)
    assert store.apply_stage_patch("P", prop_id, "projection", bake)["projection"]["stale"] is True
    again = {**bake, "source_retopo": f"retopo/{other}k/retopo.obj"}
    assert store.apply_stage_patch("P", prop_id, "projection", again)["projection"]["stale"] is False


def test_a_prop_goes_and_comes_back_when_deleted_lies_on_another_drive(
        store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """A folder linked to another drive cannot be renamed into: it is copied, as before."""
    prop_id, files = _crate(store)
    folder = store.prop_dir("P", prop_id)
    rename = os.rename

    def across(src: Any, dst: Any, **kwargs: Any) -> None:
        if Path(src).is_dir():
            raise OSError(errno.EXDEV, "another drive")
        rename(src, dst, **kwargs)

    monkeypatch.setattr(os, "rename", across)
    name = store.delete_prop("P", prop_id)
    assert not folder.exists()
    store.restore_prop("P", name)
    assert _files(folder) == files
