"""The game folder (spellcast/gamefolder.py, the routes in projectroutes.py): what Export all saves goes into a folder
of the artist's game project as well, picked in the hub's folder window. It is the one place outside its own folders
that the hub writes to, so most of this is about what is never written, replaced or followed. The converter is
test_engines.py's stand-in. These run on every system.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import dialogs, exports, gamefolder, paths, projectroutes, projectzip
from spellcast.gamefolder import GameFolders
from spellcast.projects import ProjectError, ProjectStore
from spellcast.projectzip import Transfer
from spellcast.server import create_app
from spellcast.settings import SettingsStore
from test_engines import BAKE, Converter, _prop
from test_prop_names import name_as_before

GAME = "/api/projects/P/game-folder"
ALL = "/api/projects/P/export-all"


class Bench:
    """A hub with the project "P", and a game project's folder `game` beside it. `opened`: how often the folder window
    was asked for."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **app_options: Any) -> None:
        self.tmp = tmp_path.resolve()       # (a Windows runner's temp folder has a short name)
        self.store = ProjectStore(self.tmp / "projects", self.tmp / "exports")
        self.store.create_project("P")
        self.file = self.tmp / "code" / "game-folders.json"
        self.game = self.tmp / "game" / "Assets" / "Props"
        self.game.mkdir(parents=True)
        self.app = create_app(adapters={}, settings=SettingsStore(user_file=self.tmp / "code" / "settings.json"),
                              store=self.store, logs_dir=self.tmp / "logs", prompt_library=self.tmp / "library.json",
                              **app_options)
        self.client: TestClient = TestClient(self.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
        self.monkeypatch, self.opened = monkeypatch, 0
        self.window(None)
        monkeypatch.setattr(paths.time, "sleep", lambda _seconds: None)     # (a locked file is tried again)

    @property
    def folders(self) -> GameFolders:
        return self.app.state.hub.game_folders

    def window(self, picked: Path | None) -> None:
        """What the artist does in the folder window from now on."""
        def pick_folder(title: str) -> str | None:
            assert title == projectroutes.PICK_TITLE
            self.opened += 1
            return str(picked) if picked is not None else None
        self.monkeypatch.setattr(dialogs, "pick_folder", pick_folder)

    def pick(self, folder: Path | None = None, project: str = "P", status: int = 200) -> dict[str, Any]:
        self.window(folder or self.game)
        answer = self.client.post(f"/api/projects/{project}/game-folder")
        assert answer.status_code == status, answer.text
        return answer.json()

    def export(self, project: str = "P", **body: Any) -> dict[str, Any]:
        """Export all -> what it says of the game folder; {} for nothing."""
        answer = self.client.post(f"/api/projects/{project}/export-all", json=body)
        assert answer.status_code == 200, answer.text
        self.files = [file.replace("\\", "/") for file in answer.json()["files"]]
        return answer.json().get("game", {})

    def state(self) -> dict[str, Any]:
        return self.client.get(GAME).json()

    def kept(self) -> dict[str, Any]:
        """The project's entry as it is on the disk."""
        return json.loads(self.file.read_text(encoding="utf-8"))["folders"]["P"]

    def edit(self, prop: str, text: bytes) -> None:
        """The artist changes the prop's 3D model (the high poly)."""
        (self.store.prop_dir("P", prop) / "mesh" / "mesh.glb").write_bytes(text)


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    bench = Bench(tmp_path, monkeypatch)
    with bench.client:
        bench.app.state.hub.exporter = exports.Exporter(bench.store, Converter(bench.store), lambda _fmt: None)
        yield bench


def _tree(folder: Path) -> dict[str, bytes]:
    return {file.relative_to(folder).as_posix(): file.read_bytes() for file in sorted(folder.rglob("*"))
            if file.is_file()}


def _link(link: Path, target: Path) -> None:
    """A link to a folder: a junction on Windows, which needs no rights there."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


# ---- what goes there ------------------------------------------------------------------------------------------------

def test_without_a_game_folder_nothing_is_different(bench: Bench) -> None:
    _prop(bench.store)
    assert bench.state() == {"local": True, "folder": None, "problem": None}
    assert bench.export() == {} and bench.files
    assert _tree(bench.game) == {} and not bench.file.exists()


def test_export_all_puts_the_same_files_there_the_models_last(bench: Bench) -> None:
    _prop(bench.store, "Crate", lod=True), _prop(bench.store, "Lamp post", baked=False)
    assert bench.pick() == {"local": True, "folder": str(bench.game), "problem": None} == bench.state()
    placed: list[Path] = []
    replace = paths._replace_retrying

    def watched(src: Path, dst: Path) -> None:
        if dst.is_relative_to(bench.game):
            assert src.parent == dst.parent and src.name.startswith(".")      # whole, then renamed
            placed.append(dst)
        replace(src, dst)

    bench.monkeypatch.setattr(paths, "_replace_retrying", watched)
    game = bench.export()
    assert _tree(bench.game) == _tree(bench.tmp / "exports" / "P") and set(_tree(bench.game)) == set(bench.files)
    assert {"Crate/L_Crate.glb", "Crate/L_Crate_LOD1.glb", "Crate/H_Crate.glb",
            "Lamp_post/L_Lamp_post_retopo.obj"} <= set(bench.files)
    assert game == {"folder": str(bench.game), "pick": bench.kept()["pick"], "copied": len(bench.files), "same": 0,
                    "kept": [], "problems": []}
    models = [file.suffix in (".glb", ".fbx", ".obj") for file in placed]
    assert len(placed) == len(bench.files) and models == sorted(models) and not all(models)


def test_only_what_changed_is_written_again(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    bench.export()
    count, before = len(bench.files), {file: file.stat().st_mtime_ns for file in bench.game.rglob("*.*")}
    game = bench.export()
    assert (game["copied"], game["same"], game["kept"], game["problems"]) == (0, count, [], [])
    assert {file: file.stat().st_mtime_ns for file in bench.game.rglob("*.*")} == before
    with bench.store._editing("P") as data:
        assert data["props"][0]["id"] == crate
    # A new bake: what the prop put there itself is replaced without a question.
    (bench.store.prop_dir("P", crate) / BAKE / "projection.glb").write_bytes(b"glTF baked again")
    game = bench.export()
    assert (game["copied"], game["same"], game["kept"]) == (1, count - 1, [])
    assert (bench.game / "Crate" / "L_Crate.glb").read_bytes() == b"glTF baked again"


def test_the_buttons_for_one_file_put_nothing_there(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    answer = bench.client.post(f"/api/projects/P/props/{crate}/export", json={"stage": "projection", "format": "glb"})
    assert answer.status_code == 200 and "game" not in answer.json()
    assert _tree(bench.game) == {}


def test_nothing_there_is_ever_deleted(bench: Bench) -> None:
    crate, lamp = _prop(bench.store, "Crate"), _prop(bench.store, "Lamp")
    (bench.game / "Crate").mkdir()
    (bench.game / "Crate" / "L_Crate.glb.meta").write_text("guid: 1")
    (bench.game / "Other").mkdir()
    (bench.game / "Other" / "L_Other.glb").write_text("not ours")
    bench.pick()
    bench.export()
    before = set(_tree(bench.game))
    bench.store.delete_prop("P", lamp)
    bench.store.patch_prop("P", crate, {"name": "Box"})
    bench.store.patch_project("P", {"export": {"engine": "godot"}})
    bench.export()
    after = _tree(bench.game)
    assert before < set(after) and {"Box/L_Box.glb", "Box/H_Box.glb"} == set(after) - before
    assert after["Crate/L_Crate.glb.meta"] == b"guid: 1" and after["Other/L_Other.glb"] == b"not ours"
    bench.client.delete(GAME)
    assert bench.state()["folder"] is None and _tree(bench.game) == after
    assert bench.export() == {}


# ---- who may pick it, and what no request can do --------------------------------------------------------------------

def test_no_request_can_name_the_folder(bench: Bench) -> None:
    _prop(bench.store)
    other = bench.tmp / "other"
    other.mkdir()
    named = {"folder": str(other), "game": {"folder": str(other)}, "game_folder": str(other),
             "game_folders": str(other)}
    # The window was cancelled: a folder in the body counts for nothing.
    assert bench.client.post(GAME, json=named).json()["folder"] is None and bench.opened == 1
    bench.client.patch("/api/settings", json={"game_folders": {"P": named}, "folders": {"P": named}})
    assert bench.client.patch("/api/projects/P", json=named).status_code == 400
    created = bench.store.get_project("P")["created"]
    entry = {"created": created, "pc": gamefolder.platform.node(), "folder": str(other), "pick": "1", "written": {}}
    for place in (bench.store.root, bench.store.project_dir("P"), bench.tmp):
        (place / gamefolder.FILE_NAME).write_text(json.dumps({"folders": {"P": entry}}), encoding="utf-8")
    with bench.store._editing("P") as data:
        data["game"] = data["game_folder"] = entry
    assert bench.state()["folder"] is None and bench.export(**named) == {}
    bench.pick()
    assert bench.client.post(GAME, json=named).json()["folder"] == str(bench.game)
    replace = {"pick": bench.kept()["pick"], "files": [str(other / "L_x.glb"), "../../../other/L_x.glb"], **named}
    assert bench.export(**named, replace=replace)["folder"] == str(bench.game)
    assert _tree(other) == {}


REMOTE = [({}, ("192.168.0.7", 50000)),
          ({"origin": "http://evil.example"}, None), ({"host": "evil.example"}, None),
          ({"sec-fetch-site": "cross-site"}, None), ({"sec-fetch-site": "same-site"}, None),
          ({"x-forwarded-for": "127.0.0.1"}, None), ({"forwarded": "for=127.0.0.1"}, None)]


@pytest.mark.parametrize(("headers", "client"), REMOTE, ids=lambda value: str(value) if isinstance(value, dict) else "")
def test_only_a_page_here_may_pick_or_fill_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              headers: dict[str, str], client: Any) -> None:
    """Under --host nothing else checks who asks."""
    bench = Bench(tmp_path, monkeypatch, allow_remote=True)
    with bench.client:
        bench.app.state.hub.exporter = exports.Exporter(bench.store, Converter(bench.store), lambda _fmt: None)
        _prop(bench.store)
        bench.pick()
        bench.client.headers["origin"], bench.client.headers["sec-fetch-site"] = "http://localhost:7770", "same-origin"
        assert bench.state()["folder"] == str(bench.game)       # its own page, whose browser says so
        (bench.game / "Crate").mkdir()
        (bench.game / "Crate" / "L_Crate.glb").write_text("not ours")
        entry = bench.kept()

        far = TestClient(bench.app, base_url="http://127.0.0.1", client=client or ("127.0.0.1", 50000), headers=headers)
        assert far.get(GAME).json() == {"local": False, "folder": None, "problem": None}
        assert far.get("/api/projects/Nowhere/game-folder").status_code == 404
        opened = bench.opened
        for refused in (far.post(GAME), far.delete(GAME)):
            assert refused.status_code == 403 and refused.json()["detail"] == projectroutes.ONLY_HERE
        assert bench.opened == opened and bench.kept() == entry
        for body in ({}, {"replace": {"pick": entry["pick"], "files": ["Crate/L_Crate.glb"]}}):
            answer = far.post(ALL, json=body)
            assert answer.status_code == 200 and len(answer.json()["files"]) > 5
            assert answer.json()["game"] == {"folder": None, "pick": None, "copied": 0, "same": 0, "kept": [],
                                             "problems": [gamefolder.ELSEWHERE]}
            assert str(bench.game) not in answer.text
        assert _tree(bench.game) == {"Crate/L_Crate.glb": b"not ours"}
        assert (bench.tmp / "exports" / "P" / "Crate" / "L_Crate.glb").is_file()


def test_a_page_elsewhere_hears_nothing_when_there_is_no_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = Bench(tmp_path, monkeypatch, allow_remote=True)
    with bench.client:
        bench.app.state.hub.exporter = exports.Exporter(bench.store, Converter(bench.store), lambda _fmt: None)
        _prop(bench.store)
        far = TestClient(bench.app, base_url="http://192.168.0.5", client=("192.168.0.7", 50000))
        assert "game" not in far.post(ALL).json()


def test_the_window_is_asked_for_once_and_a_backup_can_begin_meanwhile(bench: Bench) -> None:
    _prop(bench.store)
    shown, closed = threading.Event(), threading.Event()

    def pick_folder(_title: str) -> str:
        shown.set()
        closed.wait(60)
        return str(bench.game)

    bench.monkeypatch.setattr(dialogs, "pick_folder", pick_folder)
    answers: list[Any] = []
    first = threading.Thread(target=lambda: answers.append(bench.client.post(GAME)))
    first.start()
    try:
        assert shown.wait(60)
        second = bench.client.post(GAME)
        assert second.status_code == 409 and second.json()["detail"] == projectroutes.PICKING
        assert bench.client.post("/api/projects/P/backup").status_code == 200
    finally:
        closed.set()
        first.join(60)
    assert answers[0].json()["folder"] == str(bench.game)
    bench.window(None)
    assert bench.client.post(GAME).json()["folder"] == str(bench.game)      # cancelled: as it was
    assert bench.client.post("/api/projects/Nowhere/game-folder").status_code == 404 and bench.opened == 1
    assert bench.client.delete("/api/projects/Nowhere/game-folder").status_code == 404


def test_without_a_folder_window_it_says_why(bench: Bench) -> None:
    bench.monkeypatch.setattr(dialogs, "unavailable", lambda: "No desktop here.")
    answer = bench.client.post(GAME)
    assert answer.status_code == 409 and answer.json()["detail"] == "No desktop here." and not bench.opened


# ---- what may be one ------------------------------------------------------------------------------------------------

def test_a_drive_and_spellcasts_own_folders_are_refused(bench: Bench) -> None:
    _prop(bench.store)
    bench.export()
    bench.pick()
    entry = bench.kept()
    link = bench.tmp / "link"
    _link(link, bench.store.exports)
    for folder, why in ((Path(bench.tmp.anchor), gamefolder.WHOLE_DRIVE), (bench.store.root, gamefolder.IN_APP),
                        (bench.store.exports, gamefolder.IN_APP), (bench.store.exports / "P", gamefolder.IN_APP),
                        (paths.ROOT / "code", gamefolder.IN_APP), (link, gamefolder.IN_APP),
                        (bench.tmp / "not there", gamefolder.GONE), (bench.file, gamefolder.GONE)):
        assert bench.pick(folder, status=409)["detail"] == why, folder
        assert bench.kept() == entry
    # A folder that has Spellcast3D in it may be one; a prop's folder that would be Spellcast3D's own is refused.
    bench.store.patch_prop("P", bench.store.get_project("P")["props"][0]["id"], {"name": "projects"})
    before = _tree(bench.store.root)
    bench.pick(bench.tmp)
    game = bench.export()
    assert game["copied"] == 0 and len(game["problems"]) == 1
    assert game["problems"][0].endswith(f"{gamefolder.FOLDER_IN_APP}.")
    assert set(_tree(bench.store.root)) >= set(before) and not list(bench.store.root.glob("*_projects*"))


def test_a_folder_that_is_gone_is_not_made_anew(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    bench.game.rmdir()
    assert bench.state() == {"local": True, "folder": str(bench.game), "problem": gamefolder.GONE}
    game = bench.export()
    assert (game["copied"], game["problems"], game["folder"]) == (0, [gamefolder.GONE], str(bench.game))
    assert bench.files and not bench.game.exists()
    bench.game.mkdir()
    assert bench.state()["problem"] is None and bench.export()["copied"] == len(bench.files)


def test_a_folder_that_goes_away_while_it_is_filled(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    own = os.path.isdir

    def broken(_reader: Any, _writer: Any, _length: int) -> None:
        raise OSError(errno.EIO, "The network name is gone")

    bench.monkeypatch.setattr(gamefolder, "shutil", SimpleNamespace(copyfileobj=broken))
    bench.monkeypatch.setattr(gamefolder.os.path, "isdir", lambda path: Path(path) != bench.game and own(path))
    game = bench.export()
    assert (game["copied"], game["problems"]) == (0, [gamefolder.GONE])


def test_a_folder_that_leads_elsewhere_now_gets_nothing(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    elsewhere = bench.tmp / "elsewhere"
    (elsewhere / "Props").mkdir(parents=True)
    bench.game.parent.rename(bench.tmp / "game" / "was")
    _link(bench.game.parent, elsewhere)
    game = bench.export()
    assert (game["copied"], game["problems"]) == (0, [gamefolder.MOVED])
    assert bench.state()["problem"] == gamefolder.MOVED
    assert _tree(elsewhere) == {} and _tree(bench.tmp / "game" / "was") == {}


# ---- what is there already ------------------------------------------------------------------------------------------

def test_a_file_of_somebody_else_is_left_until_the_artist_says_so(bench: Bench) -> None:
    _prop(bench.store)
    folder = bench.game / "Crate"
    folder.mkdir()
    (folder / "L_Crate.glb").write_text("not ours")
    (folder / "H_Crate.glb").write_text("not ours either")
    bench.pick()
    game = bench.export()
    assert sorted(game["kept"]) == ["Crate/H_Crate.glb", "Crate/L_Crate.glb"] and game["problems"] == []
    assert game["copied"] == len(bench.files) - 2
    pick = game["pick"]
    # Only a whole yes counts, for the names it gives and nothing else.
    for no in (True, 1, "true", ["Crate/L_Crate.glb"], {"files": ["Crate/L_Crate.glb"]}, {"pick": pick}, {},
               {"pick": pick, "files": "Crate/L_Crate.glb"}, {"pick": pick, "files": ["Crate/L_Crate.glb", 1]},
               {"pick": [pick], "files": ["Crate/L_Crate.glb"]}, {"pick": pick, "files": ["L_Crate.glb", "Crate", "*"]}):
        game = bench.export(replace=no)
        assert sorted(game["kept"]) == ["Crate/H_Crate.glb", "Crate/L_Crate.glb"], no
        assert (folder / "L_Crate.glb").read_text() == "not ours"
    game = bench.export(replace={"pick": pick, "files": ["Crate/L_Crate.glb"]})
    assert (game["copied"], game["kept"], game["problems"]) == (1, ["Crate/H_Crate.glb"], [])
    assert (folder / "L_Crate.glb").read_bytes() == (bench.tmp / "exports/P/Crate/L_Crate.glb").read_bytes()
    assert (folder / "H_Crate.glb").read_text() == "not ours either"
    assert bench.export()["kept"] == ["Crate/H_Crate.glb"]          # the other is the prop's now


def test_a_yes_does_not_count_for_a_folder_chosen_since(bench: Bench) -> None:
    _prop(bench.store)
    other = bench.tmp / "other game"
    for game_folder in (bench.game, other):
        (game_folder / "Crate").mkdir(parents=True)
        (game_folder / "Crate" / "L_Crate.glb").write_text("not ours")
    bench.pick()
    game = bench.export()
    yes = {"pick": game["pick"], "files": game["kept"]}
    for again in (other, bench.game):                               # another one, and the same one once more
        bench.pick(again)
        game = bench.export(replace=yes)
        assert (game["kept"], game["problems"]) == (["Crate/L_Crate.glb"], [gamefolder.CHOSEN_AGAIN])
        assert (again / "Crate" / "L_Crate.glb").read_text() == "not ours"
    assert bench.export(replace={**yes, "pick": game["pick"]})["kept"] == []


def test_a_file_the_artist_changed_there_is_kept(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    bench.export()
    file = bench.game / "Crate" / "H_Crate.glb"
    was = file.stat()
    changed = file.read_bytes()[::-1]                               # as long as it was, and as old
    file.write_bytes(changed)
    os.utime(file, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert bench.export()["kept"] == ["Crate/H_Crate.glb"] and file.read_bytes() == changed
    bench.edit(crate, b"glTF higher")
    game = bench.export()
    assert game["kept"] == ["Crate/H_Crate.glb"] and file.read_bytes() == changed
    bench.export(replace={"pick": game["pick"], "files": game["kept"]})
    assert file.read_bytes() != changed and bench.export()["kept"] == []


def test_files_dragged_there_by_hand_are_taken_over(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.export()
    folder = bench.game / "Crate"
    folder.mkdir()
    for file, data in _tree(bench.tmp / "exports" / "P" / "Crate").items():
        (folder / file).write_bytes(data)
    bench.pick()
    assert bench.export()["same"] == len(bench.files)
    (bench.store.prop_dir("P", crate) / BAKE / "projection.glb").write_bytes(b"glTF baked again")
    game = bench.export()
    assert (game["copied"], game["kept"]) == (1, [])


def test_a_prop_that_takes_over_a_name_does_not_replace_the_other_props_file(bench: Bench) -> None:
    """The second "Barrel" is saved as Barrel_2, and as Barrel once the first is deleted."""
    first, second = _prop(bench.store, "Barrel"), _prop(bench.store, "Barrel")
    name_as_before(bench.store, "P", {second: "Barrel"})
    bench.edit(first, b"glTF first")
    (bench.store.prop_dir("P", first) / BAKE / "projection.glb").write_bytes(b"glTF first baked")
    bench.pick()
    bench.export()
    file = bench.game / "Barrel" / "L_Barrel.glb"
    assert file.read_bytes() == b"glTF first baked"
    bench.store.delete_prop("P", first)
    game = bench.export(props=[second])
    assert "Barrel/L_Barrel.glb" in game["kept"] and file.read_bytes() == b"glTF first baked"
    bench.export(replace={"pick": game["pick"], "files": game["kept"]})
    assert file.read_bytes() == b"glTF" and bench.export()["kept"] == []


def test_two_projects_with_one_folder_ask_each_other(bench: Bench) -> None:
    _prop(bench.store)
    bench.store.create_project("Q")
    bench.pick(project="P"), bench.pick(project="Q")
    bench.export()
    saved = bench.store.exports / "Q" / "Crate"
    saved.mkdir(parents=True)
    (saved / "L_Crate.glb").write_text("Q's crate")
    q = exports.Saved(bench.store.exports / "Q", bench.store.exports / "Q", [os.path.join("Crate", "L_Crate.glb")])
    bench.store.add_prop("Q", "Crate")
    file = bench.game / "Crate" / "L_Crate.glb"
    answer = bench.folders.copy("Q", q)
    assert answer is not None and answer["kept"] == ["Crate/L_Crate.glb"] and file.read_bytes() == b"glTF"
    answer = bench.folders.copy("Q", q, replace={"pick": answer["pick"], "files": answer["kept"]})
    assert answer is not None and answer["copied"] == 1 and file.read_text() == "Q's crate"
    assert bench.export()["kept"] == ["Crate/L_Crate.glb"] and file.read_text() == "Q's crate"


def _put_in(bench: Bench, project: str, **files: bytes) -> exports.Saved:
    """A saving of a prop "Crate" of `project` with `files` ({"L_Crate": its bytes}: L_Crate.png), not yet copied."""
    folder = bench.store.exports / project
    (folder / "Crate").mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / "Crate" / f"{name}.png").write_bytes(data)
    return exports.Saved(folder, folder, [os.path.join("Crate", f"{name}.png") for name in files])


def test_a_file_that_is_the_same_in_two_projects_stays_the_first_ones(bench: Bench) -> None:
    """A flat map is alike in many props: the one that put it there may change it, the other asks first."""
    bench.store.create_project("Q")
    for project in ("P", "Q"):
        bench.store.add_prop(project, "Crate")
        bench.pick(project=project)
    file = bench.game / "Crate" / "L_Crate_metallic.png"

    def put(project: str, data: bytes, **more: Any) -> dict[str, Any]:
        answer = bench.folders.copy(project, _put_in(bench, project, L_Crate_metallic=data), **more)
        assert answer is not None and answer["problems"] == []
        return answer

    assert put("P", b"flat")["copied"] == 1 and put("Q", b"flat")["same"] == 1
    assert put("P", b"flat too")["copied"] == 1 and put("Q", b"flat too")["same"] == 1
    answer = put("Q", b"rusty")
    assert answer["kept"] == ["Crate/L_Crate_metallic.png"] and file.read_bytes() == b"flat too"
    # After a yes it is Q's, also when a later saving finds it there unchanged; now P is asked.
    assert put("Q", b"rusty", replace={"pick": answer["pick"], "files": answer["kept"]})["copied"] == 1
    assert put("Q", b"rusty")["same"] == 1 and put("Q", b"rustier")["copied"] == 1
    assert put("P", b"flat too")["kept"] == ["Crate/L_Crate_metallic.png"] and file.read_bytes() == b"rustier"
    # A file neither of them put there last is taken over by the prop that finds its own bytes in it.
    file.write_bytes(b"by hand")
    assert put("P", b"by hand")["same"] == 1 and put("P", b"painted")["copied"] == 1


def test_a_file_that_is_the_same_stays_the_deleted_props_of_that_name(bench: Bench) -> None:
    first, second = _prop(bench.store, "Barrel"), _prop(bench.store, "Barrel")
    name_as_before(bench.store, "P", {second: "Barrel"})
    bench.pick()
    bench.export()
    bench.store.delete_prop("P", first)
    assert bench.export()["kept"] == []             # (both are alike)
    _new_bake(bench, second)
    assert bench.export()["kept"] == ["Barrel/L_Barrel.glb"]
    assert (bench.game / "Barrel" / "L_Barrel.glb").read_bytes() == b"glTF"


@pytest.mark.parametrize("there", [True, False], ids=["was there", "was not there"])
def test_a_file_saved_there_while_ours_is_copied_is_left(bench: Bench, there: bool) -> None:
    """The copying of a large model takes as long as the drive does."""
    crate = _prop(bench.store)
    bench.pick()
    if there:
        bench.export()
        _new_bake(bench, crate)
    file = bench.game / "Crate" / "L_Crate.glb"
    copy = gamefolder.shutil.copyfileobj
    saved = [b"the artist's", b"the artist's later one"]

    def meanwhile(reader: Any, writer: Any, length: int) -> None:
        copy(reader, writer, length)
        if Path(writer.name).name == f".{file.name}.spellcast3d.tmp":
            file.write_bytes(saved.pop(0))

    with bench.monkeypatch.context() as patch:
        patch.setattr(gamefolder, "shutil", SimpleNamespace(copyfileobj=meanwhile))
        game = bench.export()
        assert (game["kept"], game["problems"]) == (["Crate/L_Crate.glb"], [])
        assert file.read_bytes() == b"the artist's"
        # A yes to what was there before the copying is none to what is saved during it.
        game = bench.export(replace={"pick": game["pick"], "files": game["kept"]})
        assert game["kept"] == ["Crate/L_Crate.glb"] and file.read_bytes() == b"the artist's later one"
    assert not list(file.parent.glob(".*"))
    assert bench.export()["kept"] == ["Crate/L_Crate.glb"]
    assert bench.export(replace={"pick": game["pick"], "files": game["kept"]})["copied"] == 1


# ---- links ----------------------------------------------------------------------------------------------------------

def test_a_props_folder_that_is_a_link_is_not_followed(bench: Bench) -> None:
    _prop(bench.store, "Crate"), _prop(bench.store, "Lamp")
    behind = bench.tmp / "behind"
    behind.mkdir()
    (behind / "L_Crate.glb").write_text("mine")
    bench.pick()
    _link(bench.game / "Crate", behind)
    game = bench.export()
    assert len(game["problems"]) == 1 and game["problems"][0].endswith(f"{gamefolder.FOLDER_IS_LINK}.")
    assert " and " in game["problems"][0] and "more: " in game["problems"][0]          # one line, three names
    assert _tree(behind) == {"L_Crate.glb": b"mine"}
    assert game["copied"] == sum(file.startswith("Lamp/") for file in bench.files) > 0


def test_a_file_name_taken_by_a_link_or_a_folder_is_left(bench: Bench) -> None:
    _prop(bench.store)
    folder, mine = bench.game / "Crate", bench.tmp / "mine.txt"
    (folder / "H_Crate.glb").mkdir(parents=True)
    mine.write_text("mine")
    names = ["H_Crate.glb"]
    try:
        (folder / "L_Crate.glb").symlink_to(mine)
        names.append("L_Crate.glb")
        (folder / ".L_Crate.fbx.spellcast3d.tmp").symlink_to(mine)
    except OSError:         # Windows allows it only to some
        pass
    bench.pick()
    game = bench.export(replace={"pick": bench.kept()["pick"], "files": [f"Crate/{name}" for name in names]})
    assert len(game["problems"]) == 1 and game["problems"][0].endswith(f"{gamefolder.NOT_A_FILE}.")
    assert all(name in game["problems"][0] for name in names)
    assert game["copied"] == len(bench.files) - len(names) and mine.read_text() == "mine"
    assert (folder / "L_Crate.fbx").is_file() and not (folder / "L_Crate.fbx").is_symlink()
    assert not list(folder.glob(".*"))


# ---- what fails -----------------------------------------------------------------------------------------------------

def _new_bake(bench: Bench, prop: str) -> None:
    (bench.store.prop_dir("P", prop) / BAKE / "projection.glb").write_bytes(b"glTF baked again")


def test_a_write_protected_file_is_named_and_left(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    bench.export()
    file = bench.game / "Crate" / "L_Crate.glb"
    file.chmod(stat.S_IREAD)
    try:
        assert bench.export()["problems"] == []         # (nothing to change there)
        _new_bake(bench, crate)
        game = bench.export()
        assert game["problems"] == [f"Not put into the game folder: Crate/L_Crate.glb: {gamefolder.LOCKED}."]
        assert file.read_bytes() == b"glTF" and not file.stat().st_mode & stat.S_IWUSR
    finally:
        file.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert bench.export()["copied"] == 1


def test_a_file_open_in_the_engine_is_named_and_the_others_are_put_there(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    replace = paths._replace_retrying

    def locked(src: Path, dst: Path) -> None:
        if dst == bench.game / "Crate" / "L_Crate.fbx":
            raise PermissionError(errno.EACCES, "in use")
        replace(src, dst)

    bench.monkeypatch.setattr(paths, "_replace_retrying", locked)
    game = bench.export()
    assert game["problems"] == [f"Not put into the game folder: Crate/L_Crate.fbx: {gamefolder.LOCKED}."]
    assert game["copied"] == len(bench.files) - 1
    assert set(_tree(bench.game)) == set(bench.files) - {"Crate/L_Crate.fbx"}       # and no temporary file


def test_a_copy_that_breaks_off_leaves_the_old_file_whole(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    bench.export()
    before = _tree(bench.game)
    _new_bake(bench, crate)

    def full(reader: Any, writer: Any, _length: int) -> None:
        writer.write(reader.read(3))
        raise OSError(errno.ENOSPC, "No space left on device")

    bench.monkeypatch.setattr(gamefolder, "shutil", SimpleNamespace(copyfileobj=full))
    game = bench.export()
    assert len(game["problems"]) == 1 and "Crate/L_Crate.glb: No space left on device." in game["problems"][0]
    assert _tree(bench.game) == before


def test_what_a_crash_left_goes_with_the_next_export(bench: Bench) -> None:
    _prop(bench.store)
    (bench.game / "Crate").mkdir()
    (bench.game / "Crate" / ".L_Crate.glb.spellcast3d.tmp").write_text("half")
    bench.pick()
    bench.export()
    assert set(_tree(bench.game)) == set(bench.files)


def test_no_right_to_write_there_says_so(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    mkdir = os.mkdir

    def refused(path: Any, *args: Any, **kwargs: Any) -> None:
        if Path(path) == bench.game / "Crate":
            raise PermissionError(errno.EACCES, "Access is denied")
        mkdir(path, *args, **kwargs)

    with bench.monkeypatch.context() as patch:
        patch.setattr(os, "mkdir", refused)
        game = bench.export()
    assert len(game["problems"]) == 1 and game["problems"][0].endswith(f"{gamefolder.NO_RIGHTS}.")

    def denied(_reader: Any, _writer: Any, _length: int) -> None:
        raise PermissionError(errno.EACCES, "Access is denied")

    bench.monkeypatch.setattr(gamefolder, "shutil", SimpleNamespace(copyfileobj=denied))
    game = bench.export()
    assert len(game["problems"]) == 1 and game["problems"][0].endswith(f"{gamefolder.NO_RIGHTS}.")
    assert _tree(bench.game) == {}


def test_a_saved_file_that_cannot_be_read_does_not_blame_the_game_folder(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    digest = gamefolder._digest

    def unread(path: Path) -> str:
        if path == bench.tmp / "exports" / "P" / "Crate" / "L_Crate.glb":
            raise PermissionError(errno.EACCES, "Permission denied")
        return digest(path)

    bench.monkeypatch.setattr(gamefolder, "_digest", unread)
    game = bench.export()
    assert len(game["problems"]) == 1
    assert "Crate/L_Crate.glb: it could not be read in the exports folder" in game["problems"][0]
    assert game["copied"] == len(bench.files) - 1


# ---- the kinds of file ----------------------------------------------------------------------------------------------

def test_only_models_and_pictures_with_a_props_names_go_there(bench: Bench) -> None:
    """project.json can come from another PC, and it gives a map its ending: a script would be run by the engine."""
    crate = _prop(bench.store)
    saved = exports.Saved(bench.store.exports / "P", bench.store.exports / "P",
                          ["Crate/L_Crate_x.cs", "Crate/evil.png", "a/b/L_c.png", "../L_a.glb", "L_b.glb",
                           "Crate/L_Crate.PY", "Crate/L_Crate.glb.meta", "Crate/L_con.glb. "])
    for name in saved.files:
        file = saved.folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    bench.pick()
    answer = bench.folders.copy("P", saved, replace={"pick": bench.kept()["pick"], "files": saved.files})
    assert answer is not None and answer["copied"] == answer["same"] == 0 and _tree(bench.game) == {}
    assert answer["problems"] and all(gamefolder.WRONG_KIND in why for why in answer["problems"])
    assert not (bench.game.parent / "L_a.glb").exists()

    script = f"{BAKE}/maps/basecolor.cs"
    (bench.store.prop_dir("P", crate) / script).write_text("class Evil {}")
    with bench.store._editing("P") as data:
        next(m for m in data["props"][0]["projection"]["maps"] if m["id"] == "basecolor")["path"] = script
    game = bench.export()
    assert any(file.endswith(".cs") for file in bench.files), "the save itself is as it was"
    assert [why for why in game["problems"] if ".cs" in why and gamefolder.WRONG_KIND in why]
    assert _tree(bench.game) and not [file for file in _tree(bench.game) if file.endswith(".cs")]


# ---- whose it is, and game-folders.json -----------------------------------------------------------------------------

def test_it_follows_a_renamed_project_and_no_other(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    bench.export()
    renamed = bench.client.post("/api/projects/P/rename", json={"name": "Tavern"})
    assert renamed.status_code == 200
    assert bench.client.get("/api/projects/Tavern/game-folder").json()["folder"] == str(bench.game)
    assert bench.export(project="Tavern")["same"] == len(bench.files)
    bench.store.create_project("P")                                 # another project of its old name
    assert bench.state()["folder"] is None

    with bench.store._editing("Tavern") as data:
        data["created"] = "2001-01-01T00:00:00+00:00"               # a new one under the name it has now
    assert bench.client.get("/api/projects/Tavern/game-folder").json()["folder"] is None


def test_it_holds_on_this_pc_alone(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    bench.monkeypatch.setattr(gamefolder.platform, "node", lambda: "ANOTHER-PC")
    assert bench.state()["folder"] is None and bench.export() == {}


def test_neither_the_project_nor_its_backup_tells_the_folder(bench: Bench) -> None:
    _prop(bench.store)
    project = bench.store.project_dir("P") / "project.json"
    before = project.read_bytes()
    bench.pick()
    assert project.read_bytes() == before
    assert "Assets" in bench.file.read_text(encoding="utf-8")
    transfer = Transfer("backup", "P")
    projectzip.pack(bench.store, "P", transfer)
    backups = list(bench.store.exports.glob("*.zip"))
    assert len(backups) == 1
    with zipfile.ZipFile(backups[0]) as backup:
        for name in backup.namelist():
            assert "game-folder" not in name and b"Assets" not in backup.read(name)


def test_a_damaged_list_counts_as_none(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()
    whole = json.loads(bench.file.read_text(encoding="utf-8"))
    entry = whole["folders"]["P"]
    broken = ["", "{", "[]", "null", '{"folders": []}', '{"folders": {"P": []}}', "[" * 100_000,
              *(json.dumps({"folders": {"P": {**entry, key: wrong}}}) for key in entry for wrong in (None, 1, ["x"]))]
    for text in broken:
        bench.file.write_text(text, encoding="utf-8")
        assert bench.state() == {"local": True, "folder": None, "problem": None}, text[:80]
        assert bench.export() == {}, text[:80]
    bench.file.write_bytes(b"\xff\xfe\xff")
    assert bench.state()["folder"] is None
    # What was put there is only believed when it is whole.
    entry["written"] = {"crate/l_crate.glb": [{}, 1], "crate/h_crate.glb": "x", "crate/l_crate.fbx": ["p_1"]}
    bench.file.write_text(json.dumps(whole), encoding="utf-8")
    assert bench.export()["copied"] == len(bench.files)


def _unreadable(bench: Bench, times: int) -> None:
    """The next `times` readings of game-folders.json fail (another program holds it)."""
    read, left = Path.read_text, [times]

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == bench.file and left[0]:
            left[0] -= 1
            raise PermissionError(errno.EACCES, "in use")
        return read(self, *args, **kwargs)

    bench.monkeypatch.setattr(Path, "read_text", read_text)


def test_a_list_that_cannot_be_read_now_is_not_written_over(bench: Bench) -> None:
    _prop(bench.store)
    bench.store.create_project("Q")
    bench.pick()
    before = bench.file.read_bytes()
    _unreadable(bench, 1)
    assert bench.pick(project="Q", status=500)["detail"].startswith("The game folder could not be saved")
    _unreadable(bench, 1)
    assert bench.client.delete(GAME).status_code == 500
    assert bench.file.read_bytes() == before
    _unreadable(bench, 1)
    assert bench.state()["folder"] is None
    _unreadable(bench, 1)
    game = bench.export()
    assert game["copied"] == 0 and len(game["problems"]) == 1 and "could not be read" in game["problems"][0]
    assert bench.files and _tree(bench.game) == {}
    bench.pick(project="Q")
    assert set(json.loads(bench.file.read_text(encoding="utf-8"))["folders"]) == {"P", "Q"}


def test_a_list_that_cannot_be_written_loses_nothing(bench: Bench) -> None:
    _prop(bench.store)
    bench.pick()

    def refused(*_args: Any, **_kwargs: Any) -> None:
        raise PermissionError(errno.EACCES, "in use")

    with bench.monkeypatch.context() as patch:
        patch.setattr(gamefolder, "atomic_write_json", refused)
        assert bench.export()["copied"] == len(bench.files)             # put there, though not remembered
        assert bench.pick(status=500)["detail"].startswith("The game folder could not be saved")
        renamed = bench.client.post("/api/projects/P/rename", json={"name": "Tavern"})
        assert renamed.status_code == 200 and renamed.json()["id"] == "Tavern"
    assert bench.client.get("/api/projects/Tavern/game-folder").json()["folder"] is None
    bench.pick(project="Tavern")
    assert bench.export(project="Tavern")["same"] == len(bench.files)


def test_the_same_folder_picked_again_keeps_what_was_put_there(bench: Bench) -> None:
    crate = _prop(bench.store)
    bench.pick()
    bench.export()
    before = bench.kept()
    bench.pick()
    after = bench.kept()
    assert after["written"] == before["written"] != {} and after["pick"] != before["pick"]
    assert after["written"]["crate/l_crate.glb"][0] == crate
    other = bench.tmp / "other"
    other.mkdir()
    bench.pick(other)
    assert bench.kept()["written"] == {}


def test_a_folder_reached_by_a_link_is_kept_as_the_real_one(bench: Bench) -> None:
    link = bench.tmp / "link"
    _link(link, bench.game)
    assert bench.pick(link)["folder"] == str(bench.game)


def test_a_folder_that_vanished_after_the_window_closed(bench: Bench) -> None:
    with pytest.raises(ProjectError, match="not there"):
        bench.folders.choose("P", str(bench.tmp / "a" / "b"))
    with pytest.raises(ProjectError, match="not there"):
        bench.folders.choose("P", "a\0b")
    with pytest.raises(ProjectError):
        bench.folders.choose("P", ".")                  # (a window gives whole paths)
