"""What the artist's PC hands the hub: a folder of pictures to import (propfiles.py, its route), the folder the
dialog names (dialogs.py), a settings.json another program saved (settings.py) and a drive too full for a tool's log
(procman.py). These run on every system.
"""

from __future__ import annotations

import errno
import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from spellcast import dialogs, procman, propfiles
from spellcast.projects import ProjectStore
from spellcast.server import create_app
from spellcast.settings import SettingsStore

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("Demo")
    return store


def _pictures(folder: Path, *names: str) -> Path:
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(PNG)
    return folder


# ---- import folder -------------------------------------------------------------------------------

def test_the_picked_folder_names_the_pictures_that_are_only_a_side(store: ProjectStore, tmp_path: Path) -> None:
    """The artist picks the folder "knight" itself, not the one it is in."""
    folder = _pictures(tmp_path / "knight", "front.png", "back.png", "left.png", "right.png", "barrel.png",
                       "elf/front.png", "elf/back.png")
    made = propfiles.import_prop_folder(store, "Demo", folder)
    assert made["skipped"] == [] and [(p["name"], p["sides"]) for p in made["props"]] == [
        ("Knight", ["back", "front", "left", "right"]), ("Barrel", []), ("Elf", ["back", "front"])]
    knight = store.get_prop("Demo", made["props"][0]["id"])
    assert [v["view"] for v in knight["images"]["views"]] == ["front", "left", "back", "right"]


def test_a_folders_pictures_are_read_a_prop_at_a_time(store: ProjectStore, tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """A folder of more pictures than an import takes: no more are read than become props, and none ahead of its
    prop."""
    monkeypatch.setattr(propfiles, "MAX_FOLDER_PROPS", 2)
    folder = _pictures(tmp_path / "art", *(f"thing{n}.png" for n in range(5)))
    read: list[tuple[str, int]] = []
    real = Path.read_bytes

    def read_bytes(path: Path) -> bytes:
        if path.parent == folder:
            read.append((path.name, len(store.get_project("Demo")["props"])))
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    made = propfiles.import_prop_folder(store, "Demo", folder)
    assert [p["name"] for p in made["props"]] == ["Thing0", "Thing1"]
    assert made["skipped"] == [f"Thing{n}: more than 2 props in one go" for n in (2, 3, 4)]
    assert read == [("thing0.png", 0), ("thing1.png", 1)]


def test_a_folder_says_which_files_it_left_out(store: ProjectStore, tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _pictures(tmp_path / "art", "crate.png", "gone.png", "orc_back.png", "orc_front.png", "sub/big.png")
    (folder / "empty.png").write_bytes(b"")
    (folder / "text.png").write_bytes(b"no picture")
    with open(folder / "sub" / "big.png", "r+b") as file:
        file.truncate(propfiles.MAX_UPLOAD_BYTES + 1)
    real = Path.read_bytes

    def read_bytes(path: Path) -> bytes:                # gone since the folder was looked through
        if path.name in ("gone.png", "orc_back.png"):
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    made = propfiles.import_prop_folder(store, "Demo", folder)
    assert [(p["name"], p["sides"]) for p in made["props"]] == [("Crate", []), ("Orc", ["front"])]
    assert sorted(made["skipped"]) == [
        "empty.png: empty", "gone.png: could not be read (No such file or directory)",
        "orc_back.png: could not be read (No such file or directory)",
        f"sub/big.png: bigger than {propfiles.MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
        "text.png: not a PNG, JPG or WebP picture"]
    assert [p["name"] for p in store.get_project("Demo")["props"]] == ["Crate", "Orc"]
    assert not (store.project_dir("Demo") / "deleted").exists()         # no empty prop was made and removed


def test_a_project_is_not_renamed_while_a_folder_is_imported(store: ProjectStore, tmp_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _pictures(tmp_path / "art", "barrel.png", "crate.png", "knight.png")
    importing, go_on = threading.Event(), threading.Event()
    real = store.add_images

    def add_images(*args: Any) -> dict[str, Any]:
        importing.set()
        go_on.wait(20)
        return real(*args)

    monkeypatch.setattr(store, "add_images", add_images)
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1:7770", client=("127.0.0.1", 5000)) as client:
        answers: list[Any] = []
        worker = threading.Thread(target=lambda: answers.append(
            client.post("/api/projects/Demo/import-folder", json={"folder": str(folder)})))
        worker.start()
        try:
            assert importing.wait(20)
            assert client.post("/api/projects/Demo/rename", json={"name": "Castle"}).status_code == 409
        finally:
            go_on.set()
            worker.join(20)
        assert answers[0].status_code == 200 and len(answers[0].json()["props"]) == 3
        assert client.post("/api/projects/Demo/rename", json={"name": "Castle"}).status_code == 200


# ---- the folder dialog ---------------------------------------------------------------------------

def test_the_folder_dialog_writes_its_answer_as_utf8() -> None:
    """Windows PowerShell writes to a pipe in the console's code page (437, 850...) unless told otherwise."""
    script = dialogs._SCRIPT
    assert "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false" in script
    assert script.index("[Console]::OutputEncoding") < script.index("[Console]::Out.Write")


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
def test_a_folder_with_letters_outside_the_code_page_is_picked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "M\u00f6bel \u6728"
    folder.mkdir()
    monkeypatch.delenv("SPELLCAST_NO_EXPLORER", raising=False)
    monkeypatch.setattr(dialogs, "_SCRIPT", dialogs._SCRIPT.split("Add-Type", 1)[0]     # (without the dialog)
                        + "[Console]::Out.Write($env:SPELLCAST_DIALOG_TITLE)")
    assert dialogs.pick_folder(str(folder)) == str(folder)


# ---- settings.json -------------------------------------------------------------------------------

@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252", "utf-16"])
def test_settings_saved_in_a_windows_encoding_are_read(tmp_path: Path, encoding: str) -> None:
    """Notepad's ANSI, and what PowerShell 5.1 writes with > or Set-Content."""
    file = tmp_path / "settings.json"
    text = json.dumps({"open_browser": False, "note": "M\u00fcller"}, ensure_ascii=False)
    file.write_bytes(text.encode(encoding))
    settings = SettingsStore(user_file=file)
    assert settings.warnings == []
    assert settings.get()["open_browser"] is False and settings.get()["note"] == "M\u00fcller"
    settings.patch({"imesh": {"threads": 4}})                   # a change keeps the others
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert saved["note"] == "M\u00fcller" and saved["imesh"] == {"threads": 4}


def test_settings_that_are_no_text_are_set_aside(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_bytes(b"\xff\xfe\x00")                           # half of a UTF-16 file
    settings = SettingsStore(user_file=file)
    assert settings.get()["open_browser"] is True
    assert len(settings.warnings) == 1 and "UTF-8" in settings.warnings[0]
    assert (tmp_path / "settings.json.broken").read_bytes() == b"\xff\xfe\x00"


# ---- a tool's log on a full drive ----------------------------------------------------------------

def test_a_tools_output_is_read_on_when_its_log_cannot_be_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """The drive is full for a moment: the tool goes on (more output than a pipe holds), its live log too, a fatal
    line is still noticed, and the log goes on once there is room."""
    class FullForAMoment(io.StringIO):
        text, full = "", True

        def write(self, text: str) -> int:
            if self.full:
                FullForAMoment.full = False
                raise OSError(errno.ENOSPC, "No space left on device")
            FullForAMoment.text += text
            return len(text)

    class Adapter:
        tool_id = display_name = "fake"

    seen: list[str] = []
    monkeypatch.setattr(procman.toolwatch.FatalLines, "seen", staticmethod(lambda _fatal, line: seen.append(line)))
    child = subprocess.Popen([sys.executable, "-c", "for i in range(20000): print('step', i, flush=not i)"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        tool = procman.ToolProcess(Adapter())                   # type: ignore[arg-type]
        assert child.stdout is not None
        pump = procman._OutputPump(tool, child.stdout, FullForAMoment())
        pump.start()
        assert child.wait(20) == 0
        pump.join(20)
    finally:
        child.kill()
        child.wait()
    assert not pump.is_alive() and tool.lines[-1] == "step 19999"
    assert (seen[0], len(seen)) == ("step 0", 20000)
    assert "step 0\n" not in FullForAMoment.text and FullForAMoment.text.endswith(" step 19999\n")


def test_a_project_is_not_renamed_while_an_omnitexture_of_it_is_changed(store: ProjectStore, tmp_path: Path) -> None:
    """A fade or a picture taken off is no job, yet it writes into the project's folder."""
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1:7770", client=("127.0.0.1", 5000)) as client:
        hub = app.state.hub
        hub.fading.add(("Demo", "p_00000001"))
        assert hub.busy_projects() == {"Demo"}
        assert client.post("/api/projects/Demo/rename", json={"name": "Other"}).status_code == 409
        hub.fading.clear()
        assert client.post("/api/projects/Demo/rename", json={"name": "Other"}).status_code == 200
