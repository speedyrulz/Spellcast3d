"""project.json on the disk: a save reaches the disk before it takes the file's name, the version before it is kept as
project.json.bak and a file that cannot be read falls back on it, a project that cannot be read at all is listed with
why, and a file read again is parsed again only when its bytes changed. The store alone: these run on every system.
"""

from __future__ import annotations

import json
import logging
import os
import zipfile
from pathlib import Path
from typing import Any

import pytest

from spellcast import paths, projects
from spellcast.projects import PROJECT_BACKUP, PROJECT_BROKEN, PROJECT_FILE, ProjectError, ProjectStore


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
