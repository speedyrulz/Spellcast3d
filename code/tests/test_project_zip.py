"""A project backed up as one zip and opened again (spellcast/projectzip.py, ziproutes.py, projectpaths.py): the backup
has every file of the project or there is none, nothing changes the project meanwhile, and a zip somebody else made can
neither write outside its own new folder nor name a file outside it. These run on every system.
"""

from __future__ import annotations

import ast
import datetime
import errno
import io
import json
import os
import re
import struct
import threading
import time
import tracemalloc
import zipfile
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast import dialogs, exports, floor, projectpaths, projects, projectzip, propcopy, server, space, ziproutes
from spellcast.jobs import QUEUED, Job
from spellcast.projects import (PROJECT_BACKUP, PROJECT_BROKEN, PROJECT_FILE, ProjectError, ProjectStore, mesh_fresh,
                                omnitexture_fresh, retopo_fresh)
from spellcast.projectzip import Cancelled, Transfer
from spellcast.server import PROJECT_BUSY, create_app
from spellcast.settings import SettingsStore

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
WEBP = b"RIFF\0\0\0\0WEBP" + b"small"
# Every kind of file a prop's entry can name (_entry), and some it does not.
FILES = {
    "images/upload_001.png": PNG, "images/upload_002.png": PNG + b"2", "reference/reference_001.png": PNG,
    "viewport/viewport.png": PNG, "sketch/sketch.png": PNG,
    "mesh/mesh.glb": b"model" * 100, "mesh/mesh.detail.npz": b"detail", "mesh/unsculpted.glb": b"as made",
    "mesh/unrefined.glb": b"before", "mesh/unrefined.detail.npz": b"its detail", "mesh/refined-1.glb": b"first pass",
    "mesh/refined-1.detail.npz": b"its detail", "mesh/import_001/Wood Fass/textures/h\u00f6lzern.tmp.png": PNG,
    "omnitexture/ot_001/omnitexture.glb": b"painted", "omnitexture/ot_001/front/view.png": PNG,
    "omnitexture/ot_001/front/projected.png": PNG, "omnitexture/ot_001/front/layer.webp": WEBP,
    "omnitexture/ot_001/sheet_0/sheet.png": PNG, "omnitexture/ot_002/omnitexture.glb": b"painted again",
    "omnitexture/ot_002/retouch/projected.png": PNG, "omnitexture/ot_002/retouch/layer.webp": WEBP,
    "omnitexture/given/front-0123.png": PNG,
    "retopo/2k/retopo.obj": b"v 0 0 0\n" * 50, "retopo/lato2/retopo.obj": b"v 1 0 0\n",
    "projection/bake_001/projection.glb": b"bake", "projection/bake_001/projection.fbx": b"bake",
    "projection/bake_001/projection.obj": b"bake", "projection/bake_001/maps/basecolor.png": PNG,
    "retopo/1k/retopo.obj": b"v 2 0 0\n", "projection/lods/1k/bake_002/projection.glb": b"LOD",
    "projection/lods/1k/bake_002/projection.fbx": b"LOD", "projection/lods/1k/bake_002/export/projection.obj": b"LOD",
    "projection/lods/1k/bake_002/maps/basecolor.png": PNG,
    "thumbs/images.webp": WEBP, "thumbs/mesh.webp": WEBP,
}
# In the project's folder and never in a backup.
LEFT_OUT = {
    "deleted/p_00dead_20261201-101010/images/upload_001.png": PNG, "temp/mesh-j1/work.bin": b"scratch",
    PROJECT_BACKUP: b"{}", PROJECT_BROKEN: b"{", "notes.txt": b"the artist's",
}
LEFT_OUT_OF_A_PROP = {
    "export_cache/mesh/fbx/H_Crate.fbx": b"converted", "mesh/mesh.j1.partial.glb": b"half",
    "mesh/mesh.glb.12.34.tmp": b"half", f"{server.PAINT_TEMP}ab12.rgba": b"pixels",
}


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("Tavern")
    return store


@pytest.fixture
def other(tmp_path: Path) -> ProjectStore:
    """The projects of another PC."""
    return ProjectStore(tmp_path / "other" / "projects", tmp_path / "other" / "exports")


@pytest.fixture
def client(store: ProjectStore, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def _hub(client: TestClient) -> Any:
    return client.app.state.hub                     # type: ignore[attr-defined]


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)


def _read(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _entry() -> dict[str, dict[str, Any]]:
    """What the stages' results say in project.json, with every key that holds a path (the tools' adapters, server.py's
    import and projects.py write these)."""
    layer, picture = "omnitexture/ot_002/retouch/layer.webp", "omnitexture/ot_002/retouch/projected.png"
    first, second = "omnitexture/ot_001/omnitexture.glb", "omnitexture/ot_002/omnitexture.glb"
    front = "omnitexture/ot_001/front"
    kept = {"size": 2, "obj": "retopo/lato2/retopo.obj", "stats": {"vertices": 2000}}
    signature = "views:front:images/upload_001.png:0,0,512,512|back:images/upload_002.png:*"
    return {
        "images": {"candidates": ["images/upload_001.png", "images/upload_002.png"], "chosen": "images/upload_001.png",
                   "references": ["reference/reference_001.png"],
                   "views": [{"view": "front", "src": "images/upload_001.png", "rect": [0, 0, 512, 512]},
                             {"view": "back", "src": "images/upload_002.png", "rect": None}]},
        "mesh": {"glb": "mesh/mesh.glb", "source": signature, "geometry": "pixal3d",
                 "detail": {"file": "mesh/mesh.detail.npz", "faces": 9}, "sculpted": 5,
                 "unsculpted": "mesh/unsculpted.glb", "unrefined": "mesh/unrefined.glb",
                 "refined": {"passes": [1536, 1536], "sides": ["front", "front"], "current": 2, "kept": [
                     {"glb": "mesh/refined-1.glb", "detail": {"file": "mesh/refined-1.detail.npz", "faces": 3}}, None],
                     "before": {"detail": {"file": "mesh/unrefined.detail.npz", "faces": 2}}}},
        "omnitexture": {"glb": second, "source_mesh": "mesh/mesh.glb", "views": [f"{front}/view.png"],
                        "projected": [f"{front}/projected.png"], "layers": [f"{front}/layer.webp"],
                        "sheets": [{"folder": "omnitexture/ot_001/sheet_0", "views": [front]}],
                        "steps": [first, second, projects.TAKEN_OFF],
                        "repaints": [{"glb": second, "under": first, "picture": picture, "layer": layer, "fade": 1.0}],
                        "bases": [{"glb": first, "views": [{"folder": front, "picture": f"{front}/projected.png",
                                                            "layer": f"{front}/layer.webp"}],
                                   "hidden": True, "shown": second}]},
        "retopo": {"obj": "retopo/2k/retopo.obj", "source": "mesh/mesh.glb", "method": "triflow",
                   "session_id": "viewer1", "session_source": "mesh/mesh.glb",
                   "variants": [{"size": 1, "obj": "retopo/1k/retopo.obj", "stats": {"vertices": 1000}},
                                {"size": 2, "obj": "retopo/2k/retopo.obj", "stats": {"vertices": 2000}}],
                   "kept": {"lato2": {"obj": "retopo/lato2/retopo.obj", "source": "mesh/mesh.glb", "method": "lato2",
                                      "variants": [kept]}}},
        "projection": {"glb": "projection/bake_001/projection.glb", "fbx": "projection/bake_001/projection.fbx",
                       "obj": "projection/bake_001/projection.obj", "source_mesh": "mesh/mesh.glb",
                       "source_detail": "mesh/mesh.detail.npz", "source_retopo": "retopo/2k/retopo.obj",
                       "unpainted": {"of": "projection/bake_001/projection.glb", "sha256": {}},
                       "low_remade": "projection/bake_001/projection.glb",
                       "maps": [{"id": "basecolor", "label": "Base color",
                                 "path": "projection/bake_001/maps/basecolor.png"}],
                       "lods": [{"size": 1, "of": "projection/bake_001/projection.glb",
                                 "source_retopo": "retopo/1k/retopo.obj", "stats": {},
                                 "glb": "projection/lods/1k/bake_002/projection.glb",
                                 "fbx": "projection/lods/1k/bake_002/projection.fbx",
                                 "obj": "projection/lods/1k/bake_002/export/projection.obj",
                                 "maps": [{"id": "basecolor", "label": "Base color",
                                           "path": "projection/lods/1k/bake_002/maps/basecolor.png"}]}]},
    }


def _prop(store: ProjectStore, name: str = "Barrel", project: str = "Tavern") -> str:
    """A prop with a result in every stage -> its id."""
    prop_id = store.add_prop(project, name)["id"]
    _write(store.prop_dir(project, prop_id), {**FILES, **LEFT_OUT_OF_A_PROP})
    with store._editing(project) as data:
        prop = next(p for p in data["props"] if p["id"] == prop_id)
        for stage, block in _entry().items():
            prop[stage].update(block)
        prop["images"]["settings"]["prompt"] = "an old barrel, \u6a3d"
        prop["omnitexture"]["settings"].update(chosen=True, examples={"front": "omnitexture/given/front-0123.png"})
        prop["placement"], prop["height_m"] = {"move": [0.0, 0.5, 0.0], "turn": [0.0, 0.0, 0.0, 1.0]}, 1.2
        prop["thumbs"] = {"images": {"path": "thumbs/images.webp", "v": 1,
                                     "of": projects.thumb_signature(prop["images"])},
                          "mesh": {"path": "thumbs/mesh.webp", "v": 1}}
    return prop_id


@pytest.fixture
def barrel(store: ProjectStore) -> str:
    prop_id = _prop(store)
    _write(store.project_dir("Tavern"), LEFT_OUT)
    return prop_id


def _pack(store: ProjectStore, project: str = "Tavern", transfer: Transfer | None = None) -> Path:
    return Path(projectzip.pack(store, project, transfer or Transfer("backup", project))["path"])


def _open(store: ProjectStore, zip_file: Path, transfer: Transfer | None = None) -> dict[str, Any]:
    return projectzip.unpack(store, zip_file, transfer or Transfer("open"))


def _names(zip_file: Path) -> set[str]:
    with zipfile.ZipFile(zip_file) as archive:
        return {name for name in archive.namelist() if not name.endswith("/")}


def _nothing_packed(store: ProjectStore) -> None:
    assert not store.exports.exists() or not list(store.exports.iterdir())


def _tree(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")} if folder.exists() else set()


def _until(done: Callable[[], Any], seconds: float = 10.0) -> Any:
    end = time.monotonic() + seconds
    while not (answer := done()):
        assert time.monotonic() < end, "it never came"
        time.sleep(0.01)
    return answer


def _ended(client: TestClient) -> dict[str, Any]:
    def ended() -> Any:
        now = client.get("/api/transfer").json()
        return now if now["state"] != "running" else None
    return _until(ended)


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


# ---- there and back -----------------------------------------------------------------------------------

def test_a_backup_opened_on_another_pc_is_the_same_project(store: ProjectStore, other: ProjectStore,
                                                             barrel: str) -> None:
    lamp = _prop(store, "Lamp \u263c")
    draft = store.ensure_draft("Tavern")["id"]
    store.patch_project("Tavern", {"ui": {"stage": "mesh"}, "refine": {"faces": 300000}})
    before, on_disk = store.get_project("Tavern"), _read(store.project_dir("Tavern"))
    transfer = Transfer("backup", "Tavern")
    made = projectzip.pack(store, "Tavern", transfer)
    path = Path(made["path"])
    assert path.parent == store.exports and path.name == made["file"] == f"Tavern {datetime.date.today()}.zip"
    assert made["bytes"] == path.stat().st_size and transfer.done == transfer.total > 0
    assert store.get_project("Tavern") == before and _read(store.project_dir("Tavern")) == on_disk
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None and archive.comment.decode().startswith("Spellcast3D ")
        for info in archive.infolist():
            assert info.compress_type == (0 if info.filename.endswith(("/", ".png", ".webp", ".npz")) else 8)

    opening = Transfer("open")
    assert _open(other, path, opening) == {"project": "Tavern", "name": "Tavern", "wanted": "Tavern", "renamed": False}
    assert opening.done == opening.total > 0
    after = other.get_project("Tavern")
    for prop in before["props"]:            # (the viewer stays with the PC it is open on)
        prop["retopo"].update(session_id=None)
        prop["retopo"].pop("session_source", None)
    assert after == before
    for prop_id in (barrel, lamp):
        assert _read(other.prop_dir("Tavern", prop_id)) == FILES
        for fresh in (mesh_fresh, omnitexture_fresh, retopo_fresh):
            assert fresh(other.get_prop("Tavern", prop_id)) is fresh(store.get_prop("Tavern", prop_id))
    assert other.prop_dir("Tavern", draft).is_dir()
    assert sorted(f.name for f in other.project_dir("Tavern").iterdir()) == [PROJECT_FILE, "props"]
    assert [f.name for f in other.root.iterdir()] == ["Tavern"]


def test_opened_twice_it_is_another_project(store: ProjectStore, barrel: str) -> None:
    path = _pack(store)
    before = _read(store.project_dir("Tavern"))
    assert _open(store, path) == {"project": "Tavern (2)", "name": "Tavern (2)", "wanted": "Tavern", "renamed": True}
    assert _open(store, path)["name"] == "Tavern (3)"
    assert _read(store.project_dir("Tavern")) == before
    assert {p["name"] for p in store.list_projects()} == {"Tavern", "Tavern (2)", "Tavern (3)"}
    assert _read(store.prop_dir("Tavern (2)", barrel)) == FILES
    assert _pack(store).name == f"Tavern {datetime.date.today()} (2).zip"


def test_names_that_are_taken_or_long(store: ProjectStore, other: ProjectStore) -> None:
    long = "B" * projects.MAX_PROJECT_NAME
    store.create_project(long)
    path = _pack(store, long)
    assert _open(other, path)["name"] == long
    second = _open(other, path)["name"]
    assert second == "B" * (projects.MAX_PROJECT_NAME - 4) + " (2)" and other.get_project(second)["name"] == second
    (other.root / "TAVERN").mkdir()                 # Windows takes it for the same folder, project or not
    assert _open(other, _pack(store))["name"] == "Tavern (2)"
    assert not any((other.root / "TAVERN").iterdir())


def test_an_untitled_project_takes_the_zips_name(store: ProjectStore, other: ProjectStore) -> None:
    project = store.create_project()["id"]
    _prop(store, project=project)
    path = _pack(store, project)
    assert path.name == f"Untitled {datetime.date.today()}.zip"
    renamed = path.with_name("My castle.zip")
    path.rename(renamed)
    assert _open(other, renamed) == {"project": "My castle", "name": "My castle", "wanted": "My castle",
                                     "renamed": False}
    assert other.get_project("My castle")["untitled"] is False
    path = renamed.rename(renamed.with_name("...zip"))
    assert _open(other, path)["name"] == "Backup"


def test_a_project_whose_folder_was_renamed_by_hand(store: ProjectStore, other: ProjectStore, barrel: str) -> None:
    os.rename(store.root / "Tavern", store.root / "Inn")
    path = _pack(store, "Inn")
    assert path.name.startswith("Inn ") and _open(other, path)["name"] == "Inn"


def test_what_is_left_out(store: ProjectStore, barrel: str) -> None:
    expected = {"Tavern/project.json"} | {f"Tavern/props/{barrel}/{name}" for name in FILES}
    assert _names(_pack(store)) == expected


def test_a_folder_no_entry_has_is_in_it(store: ProjectStore, other: ProjectStore, barrel: str) -> None:
    """After project.json fell back on the version before, that can be the newest prop."""
    _write(store.project_dir("Tavern") / "props" / "p_0b0b0b", {"images/upload_001.png": PNG})
    _open(other, _pack(store))
    assert _read(other.root / "Tavern" / "props" / "p_0b0b0b") == {"images/upload_001.png": PNG}


def test_a_file_an_entry_names_goes_in_whatever_it_is_called(store: ProjectStore, barrel: str) -> None:
    _write(store.prop_dir("Tavern", barrel), {"mesh/odd.tmp.glb": b"named"})
    with store._editing("Tavern") as data:
        data["props"][0]["mesh"]["glb"] = "mesh/odd.tmp.glb"
    assert f"Tavern/props/{barrel}/mesh/odd.tmp.glb" in _names(_pack(store))


@pytest.mark.parametrize("stamp", [0, 86400, 8589934592])            # 1970, and after the last year a zip can say
def test_a_file_with_any_date(store: ProjectStore, barrel: str, stamp: int) -> None:
    os.utime(store.prop_dir("Tavern", barrel) / "mesh" / "mesh.glb", (stamp, stamp))
    assert f"Tavern/props/{barrel}/mesh/mesh.glb" in _names(_pack(store))


def test_long_paths(store: ProjectStore, other: ProjectStore, barrel: str) -> None:
    name = f"mesh/import_001/{'a' * 100}/{'b' * 100}/{'c' * 60}.png"
    file = space._long(store.prop_dir("Tavern", barrel) / name)
    os.makedirs(os.path.dirname(file))
    with open(file, "wb") as out:
        out.write(PNG)
    path = _pack(store)
    assert f"Tavern/props/{barrel}/{name}" in _names(path)
    if os.name != "nt" or projectzip._long_paths():
        _open(other, path)
        with open(space._long(other.prop_dir("Tavern", barrel) / name), "rb") as opened:
            assert opened.read() == PNG
    for folder in (store, other):           # (pytest could not remove them on Windows)
        projectzip.shutil.rmtree(space._long(folder.root), ignore_errors=True)


def test_paths_too_long_for_this_windows_are_said(store: ProjectStore, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.name != "nt":
        monkeypatch.setattr(projectzip, "os", type("Nt", (), {"name": "nt", "path": os.path}))
    monkeypatch.setattr(projectzip, "_long_paths", lambda: False)
    projectzip._check_lengths(store, "Tavern", ["props/p_abcdef/mesh/mesh.glb"])
    with pytest.raises(ProjectError, match="short path such as C:"):
        projectzip._check_lengths(store, "Tavern", [f"props/p_abcdef/{'a' * 200}/{'b' * 40}"])
    monkeypatch.setattr(projectzip, "_long_paths", lambda: True)
    projectzip._check_lengths(store, "Tavern", [f"props/p_abcdef/{'a' * 200}/{'b' * 40}"])


# ---- a backup is whole, or there is none --------------------------------------------------------------

def test_links_are_refused_where_a_file_would_be_missing(store: ProjectStore, barrel: str, tmp_path: Path) -> None:
    folder = store.prop_dir("Tavern", barrel)
    _write(tmp_path / "elsewhere", {"mesh.glb": b"x"})
    _link(folder / "export_cache" / "linked", tmp_path / "elsewhere")          # (no part of a backup)
    assert not any("linked" in name for name in _names(_pack(store)))
    # Whether an entry names it or not, as the textures an imported model came with.
    linked = folder / "mesh" / "import_001" / "Wood Fass" / "more textures"
    _link(linked, tmp_path / "elsewhere")
    for named in ("mesh/mesh.glb", "mesh/import_001/Wood Fass/more textures/mesh.glb"):
        with store._editing("Tavern") as data:
            data["props"][0]["mesh"]["glb"] = named
        with pytest.raises(ProjectError, match=r'more textures"\) is a link to another place'):
            _pack(store)
    assert len(list(store.exports.iterdir())) == 1
    with store._editing("Tavern") as data:
        data["props"][0]["mesh"]["glb"] = "mesh/mesh.glb"
    if os.name == "nt":
        os.rmdir(linked)
    else:
        linked.unlink()
    second = store.add_prop("Tavern", "Lamp")["id"]
    os.rmdir(store.prop_dir("Tavern", second))
    _link(store.prop_dir("Tavern", second), tmp_path / "elsewhere")
    with pytest.raises(ProjectError, match=second):
        _pack(store)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such files")
@pytest.mark.parametrize("name", ["mesh/a:b.png", "mesh/import_001/WOOD FASS/TEXTURES/h\u00d6lzern.tmp.png",
                                  "mesh/con.png", "mesh/back\\slash.png"])
def test_a_name_that_could_not_be_opened_again_is_said(store: ProjectStore, barrel: str, name: str) -> None:
    _write(store.prop_dir("Tavern", barrel), {name: PNG})
    if "\\" in name:
        # (Linux's own backslash is a folder's mark in every zip: another file, or the same one)
        with pytest.raises(ProjectError):
            _pack(store)
    else:
        with pytest.raises(ProjectError, match="Rename that file"):
            _pack(store)
    _nothing_packed(store)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such names")
def test_a_name_that_is_no_text_is_said(store: ProjectStore, barrel: str) -> None:
    folder = os.fsencode(store.prop_dir("Tavern", barrel) / "mesh" / "import_001")
    try:
        with open(folder + b"/h\xf6lz.png", "wb") as out:
            out.write(PNG)
    except OSError:
        pytest.skip("this file system takes no such name")
    with pytest.raises(ProjectError, match=r"import_001/h\?lz\.png\" could not be opened again. Rename that file"):
        _pack(store)
    _nothing_packed(store)


@pytest.mark.parametrize("folders", [60, 61])
def test_what_is_packed_can_be_opened_however_deep(store: ProjectStore, other: ProjectStore, barrel: str,
                                                   folders: int) -> None:
    """The longest name there may be counts the project's own folder in the zip: Tavern/props/<id>/a/a/.../f."""
    name = "a/" * folders + "f"
    _write(store.prop_dir("Tavern", barrel), {name: PNG})
    if folders == 60:
        _open(other, _pack(store))
        assert _read(other.prop_dir("Tavern", barrel))[name] == PNG
    else:
        with pytest.raises(ProjectError, match="Rename that file"):
            _pack(store)
        _nothing_packed(store)


Change = Callable[[ProjectStore, str], None]


def _new_model(store: ProjectStore, prop_id: str) -> None:
    (store.prop_dir("Tavern", prop_id) / "mesh" / "mesh.glb").write_bytes(b"another model" * 50)


def _same_size(store: ProjectStore, prop_id: str) -> None:
    file = store.prop_dir("Tavern", prop_id) / "retopo" / "2k" / "retopo.obj"
    file.write_bytes(b"w" + file.read_bytes()[1:])
    os.utime(file, (5, 5))


def _entry_alone(store: ProjectStore, prop_id: str) -> None:
    store.patch_prop("Tavern", prop_id, {"name": "Another"})


def _gone(store: ProjectStore, prop_id: str) -> None:
    (store.prop_dir("Tavern", prop_id) / "retopo" / "2k" / "retopo.obj").unlink()


@pytest.mark.parametrize("change", [_new_model, _same_size, _entry_alone, _gone,
                                    lambda store, prop_id: store.delete_prop("Tavern", prop_id)])
@pytest.mark.parametrize("late", [False, True])
def test_a_project_that_changed_all_the_same_makes_no_backup(store: ProjectStore, barrel: str, change: Change,
                                                             late: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another program did it, or a hub started twice: the hub's own requests are refused."""
    step = "_check_written" if late else "_write_zip"
    real = getattr(projectzip, step)

    def meanwhile(*args: Any) -> Any:
        change(store, barrel)
        return real(*args)

    monkeypatch.setattr(projectzip, step, meanwhile)
    with pytest.raises(ProjectError, match="changed while it was backed up"):
        _pack(store)
    _nothing_packed(store)


def test_what_the_page_does_by_itself_does_no_harm(store: ProjectStore, other: ProjectStore, barrel: str,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    real = projectzip._write_zip

    def meanwhile(*args: Any) -> Any:
        store.set_thumb("Tavern", barrel, "mesh", PNG)                  # thumbs/mesh.webp becomes thumbs/mesh.png
        store.set_thumb("Tavern", barrel, "images", WEBP + b"longer",
                        of=projects.thumb_signature(store.get_prop("Tavern", barrel)["images"]))
        store.apply_stage_patch("Tavern", barrel, "retopo", {"session_id": "v2", "session_source": "mesh/mesh.glb"})
        store.patch_project("Tavern", {"ui": {"stage": "retopo"}})
        store.ensure_draft("Tavern")
        return real(*args)

    store.ensure_draft("Tavern")
    monkeypatch.setattr(projectzip, "_write_zip", meanwhile)
    _open(other, _pack(store))
    prop = other.get_prop("Tavern", barrel)
    assert set(prop["thumbs"]) == {"images"}                            # the page draws the other one again
    files = _read(other.prop_dir("Tavern", barrel))
    assert files.pop("thumbs/images.webp") == WEBP + b"longer"
    assert files == {k: v for k, v in FILES.items() if not k.startswith("thumbs/")}


def test_a_disk_without_room(store: ProjectStore, client: TestClient, barrel: str,
                             monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(projectzip.shutil, "disk_usage", lambda _p: namedtuple("Usage", "free")(2 * 1024 ** 2))
    answer = client.post("/api/projects/Tavern/backup")
    assert answer.status_code == 507 and "2 MB is free" in answer.json()["detail"]
    assert client.get("/api/transfer").json() is None
    _nothing_packed(store)
    monkeypatch.undo()
    assert client.post("/api/projects/Tavern/backup").status_code == 200        # (nothing stays locked)
    assert _ended(client)["state"] == "done"


@pytest.mark.parametrize("error, words", [(errno.ENOSPC, "is full"), (errno.EACCES, "Close any program")])
def test_a_disk_that_fills_up_leaves_no_zip(store: ProjectStore, client: TestClient, barrel: str, error: int,
                                            words: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def fails(self: Any) -> None:
        raise OSError(error, os.strerror(error))

    monkeypatch.setattr(projectzip._Steady, "sync", fails)
    assert client.post("/api/projects/Tavern/backup").status_code == 200
    ended = _ended(client)
    assert ended["state"] == "failed" and words in ended["error"] and ended["result"] is None
    _nothing_packed(store)
    assert client.post("/api/transfer/show").status_code == 409


def test_a_zip_that_is_not_whole_on_the_disk_is_no_backup(store: ProjectStore, barrel: str,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    real = projectzip._write_file
    monkeypatch.setattr(projectzip, "_write_file", lambda *a: real(*a) + a[1].endswith("project.json"))
    with pytest.raises(ProjectError, match="could not be written whole"):
        _pack(store)
    _nothing_packed(store)


# ---- while it runs ------------------------------------------------------------------------------------

@pytest.fixture
def held(client: TestClient, barrel: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    """A backup of Tavern that is packing, and goes on once the event is set."""
    begun, go = threading.Event(), threading.Event()
    real = projectzip._write_file

    def waits(archive: Any, member: str, src: Any, transfer: Transfer) -> int:
        begun.set()
        while not go.wait(0.01):
            transfer.check()
        return real(archive, member, src, transfer)

    monkeypatch.setattr(projectzip, "_write_file", waits)
    answer = client.post("/api/projects/Tavern/backup")
    assert answer.status_code == 200, answer.text
    assert (answer.json()["state"], answer.json()["kind"], answer.json()["project"]) == ("running", "backup", "Tavern")
    assert begun.wait(10)
    yield go
    go.set()


def test_nothing_changes_the_project_meanwhile(store: ProjectStore, client: TestClient, barrel: str,
                                               held: threading.Event) -> None:
    prop = f"/api/projects/Tavern/props/{barrel}"
    before = store.get_project("Tavern")["props"], _tree(store.project_dir("Tavern"))
    asked = [("DELETE", prop, None), ("PATCH", prop, {"name": "x"}), ("POST", f"{prop}/duplicate", None),
             ("POST", "/api/projects/Tavern/rename", {"name": "Inn"}), ("POST", "/api/projects/Tavern/props", {}),
             ("POST", "/api/projects/Tavern/deleted/p_00dead_20261201-101010/restore", None),
             ("DELETE", "/api/projects/Tavern/deleted/p_00dead_20261201-101010", None),
             ("POST", "/api/projects/Tavern/space/clear", {"deleted": True, "export_cache": True}),
             ("POST", f"{prop}/images/select", {"path": "images/upload_002.png"}),
             ("POST", f"{prop}/images/remove", {"path": "images/upload_002.png"}),
             ("PUT", f"{prop}/images/views", {"views": []}), ("POST", f"{prop}/images/upload", None),
             ("POST", f"{prop}/omnitexture/step", {"glb": ""}),
             ("POST", f"{prop}/omnitexture/fade", {"glb": "omnitexture/ot_002/omnitexture.glb", "fade": 2}),
             ("PUT", f"{prop}/omnitexture/mask?glb=x", None), ("POST", f"{prop}/retopo/pick", {"size": 2}),
             ("POST", f"{prop}/mesh/import", None), ("POST", "/api/projects/Tavern/export-all", {}),
             ("DELETE", "/api/projects/TAVERN/props/p_abcdef", None),           # (one project, for Windows)
             ("POST", "/api/projects/Tavern/import-folder", {"folder": str(store.root)}),
             ("POST", "/api/jobs", {"stage": "mesh", "project": "Tavern", "prop_ids": [barrel]}),
             ("POST", "/api/imesh/session/viewer1/save", {"project": "Tavern", "prop_id": barrel})]
    for method, url, body in asked:
        answer = client.request(method, url, json=body)
        if "imesh" in url:
            assert answer.status_code in (404, 409), answer.text        # (404: this hub has no Instant Meshes)
            continue
        assert (answer.status_code, answer.json()["detail"]) == (409, ziproutes.BEING_BACKED_UP), url
    assert (store.get_project("Tavern")["props"], _tree(store.project_dir("Tavern"))) == before

    # The page goes on: what it reads, its small pictures, the stage it shows, another project.
    assert client.get("/api/projects/Tavern").status_code == 200
    assert client.get(f"/files/Tavern/props/{barrel}/mesh/mesh.glb").status_code == 200
    assert client.patch("/api/projects/Tavern", json={"ui": {"stage": "mesh"}}).status_code == 200
    assert client.put(f"{prop}/thumbs/mesh", content=PNG).status_code == 200
    assert client.post("/api/projects/Tavern/draft").status_code == 200
    store.create_project("Inn")
    assert client.post("/api/projects/Inn/props", json={}).status_code == 200
    # One at a time.
    for url in ("/api/projects/Tavern/backup", "/api/projects/Inn/backup", "/api/open-backup"):
        answer = client.post(url)
        assert (answer.status_code, answer.json()["detail"]) == (409, ziproutes.ONE_AT_A_TIME)
    assert client.get("/api/transfer").json()["state"] == "running"
    assert client.post("/api/transfer/show").status_code == 409

    held.set()
    ended = _ended(client)
    assert (ended["state"], ended["error"], ended["phase"]) == ("done", None, "packing")
    assert ended["done"] == ended["total"] and Path(ended["result"]["path"]).is_file()
    assert client.request("PATCH", prop, json={"name": "x"}).status_code == 200


def test_every_route_that_changes_a_project_is_refused_unless_it_is_known(client: TestClient) -> None:
    """A route added later is refused by itself; one that no longer exists leaves the list."""
    routes = {(method, route.path) for route in client.app.routes              # type: ignore[attr-defined]
              for method in getattr(route, "methods", None) or ()}
    assert ziproutes.HARMLESS <= routes
    app_routes = [route for route in client.app.routes if hasattr(route, "dependant")]      # type: ignore[attr-defined]
    assert len(app_routes) > 60 and all(route.dependencies for route in app_routes)


def test_the_page_knows_the_refusal_by_its_words() -> None:
    """actions.js keeps what is typed meanwhile, and sends it again, when a refusal begins like this."""
    page = (Path(server.__file__).parent / "static" / "js" / "actions.js").read_text(encoding="utf-8")
    (words,) = re.findall(r"const backingUp = .*?/\^(.+?)/\.test", page)
    assert ziproutes.BEING_BACKED_UP.startswith(words)


def test_a_painting_waits_for_the_backup(store: ProjectStore, client: TestClient, barrel: str, held: threading.Event,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    shaped: list[bool] = []

    def sculpt(*_args: Any) -> dict[str, Any]:
        shaped.append(held.is_set())
        return {}

    monkeypatch.setattr(store, "sculpt", sculpt)
    monkeypatch.setattr(store, "_sculpted_model", lambda *_a: Path())
    with ThreadPoolExecutor(1) as pool:
        saving = pool.submit(client.put, f"/api/projects/Tavern/props/{barrel}/mesh/shape?glb=mesh/mesh.glb&vertices=3",
                             content=b"\0" * 72)
        time.sleep(0.3)
        assert not saving.done() and not shaped
        held.set()
        assert saving.result(10).status_code == 200
    assert shaped == [True] and _ended(client)["state"] == "done"


def test_a_cancelled_backup_leaves_nothing(store: ProjectStore, client: TestClient, barrel: str,
                                           held: threading.Event) -> None:
    assert [f.name for f in store.exports.iterdir() if projectzip._PART.fullmatch(f.name)]
    began = time.monotonic()
    assert client.post("/api/transfer/cancel").status_code == 200
    ended = _ended(client)
    assert time.monotonic() - began < 1.5
    assert (ended["state"], ended["error"], ended["result"]) == ("cancelled", None, None)
    _nothing_packed(store)
    assert client.post("/api/transfer/cancel").json() == ended                  # nothing runs: no error
    assert client.delete(f"/api/projects/Tavern/props/{barrel}").status_code == 200


def test_the_hub_closing_cancels(store: ProjectStore, barrel: str, tmp_path: Path,
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(_archive: Any, _member: str, _src: Any, transfer: Transfer) -> int:
        while True:
            transfer.check()
            time.sleep(0.01)

    monkeypatch.setattr(projectzip, "_write_file", waits)
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.post("/api/projects/Tavern/backup")
        _until(lambda: client.get("/api/transfer").json()["phase"] == "packing")
        began = time.monotonic()
    assert time.monotonic() - began < 5 and app.state.hub.transfers.last.state == "cancelled"
    _nothing_packed(store)


def test_cancelled_while_it_waits_for_another_projects_save(store: ProjectStore, client: TestClient,
                                                            barrel: str) -> None:
    hub = _hub(client)
    client.portal.call(hub.export_lock.acquire)                                 # type: ignore[union-attr]
    assert client.post("/api/projects/Tavern/backup").json()["phase"] == "checking"
    time.sleep(0.1)
    assert client.get("/api/transfer").json()["state"] == "running"
    client.post("/api/transfer/cancel")
    assert _ended(client)["state"] == "cancelled" and not hub.importing["Tavern"] and hub.backing_up is None
    assert not hub.import_lock.locked()
    client.portal.call(_release, hub)                                           # type: ignore[union-attr]
    client.post("/api/projects/Tavern/backup")
    assert _ended(client)["state"] == "done"


async def _release(hub: Any) -> None:
    hub.export_lock.release()


async def _back_up_and_cancel_at_once(hub: Any) -> Any:
    await hub.transfers.back_up("Tavern")
    hub.transfers.cancel()
    await hub.transfers.task
    return hub.transfers


def test_cancelled_before_it_begins(store: ProjectStore, client: TestClient, barrel: str) -> None:
    transfers = client.portal.call(_back_up_and_cancel_at_once, _hub(client))   # type: ignore[union-attr]
    assert transfers.last.state == "cancelled" and not transfers.taken
    _nothing_packed(store)


@pytest.mark.parametrize("busy", ["job", "submitting", "fading", "importing", "painting", "changing"])
def test_a_project_at_work_is_not_backed_up(store: ProjectStore, client: TestClient, barrel: str, busy: str,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    hub = _hub(client)
    monkeypatch.setattr(ziproutes, "SETTLED_WITHIN", 0.1)
    if busy == "job":
        job = Job(id="j_1", stage="mesh", tool="pixal3d", project="Tavern", prop_ids=[barrel], params={})
        assert job.status == QUEUED
        hub.jobs._jobs[job.id] = job
    elif busy == "fading":
        hub.fading.add(("Tavern", barrel))
    elif busy == "changing":
        hub.changing["tavern"] += 1
    else:
        getattr(hub, busy)["Tavern" if busy == "importing" else ("Tavern", barrel)] += 1
    for name in ("Tavern", "TAVERN") if os.name == "nt" else ("Tavern",):
        answer = client.post(f"/api/projects/{name}/backup")
        assert (answer.status_code, answer.json()["detail"]) == (409, PROJECT_BUSY)
    assert client.get("/api/transfer").json() is None and hub.backing_up is None
    _nothing_packed(store)


def test_a_change_on_its_way_is_waited_for(store: ProjectStore, client: TestClient, barrel: str,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    real, begun = store.patch_prop, threading.Event()

    def slowly(*args: Any) -> Any:
        begun.set()
        time.sleep(0.4)
        return real(*args)

    monkeypatch.setattr(store, "patch_prop", slowly)
    with ThreadPoolExecutor(1) as pool:
        saving = pool.submit(client.patch, f"/api/projects/Tavern/props/{barrel}", json={"name": "Renamed"})
        assert begun.wait(5)
        assert client.post("/api/projects/Tavern/backup").status_code == 200
        assert saving.result(5).status_code == 200
    ended = _ended(client)
    assert ended["state"] == "done"
    with zipfile.ZipFile(ended["result"]["path"]) as archive:
        assert json.loads(archive.read("Tavern/project.json"))["props"][0]["name"] == "Renamed"


def test_an_unknown_project(client: TestClient) -> None:
    assert client.post("/api/projects/Nowhere/backup").status_code == 404
    assert client.post("/api/projects/..%5CNowhere/backup").status_code == 404
    assert client.get("/api/transfer").json() is None
    assert client.post("/api/transfer/cancel").json() is None


def test_the_finished_backup_is_shown(store: ProjectStore, client: TestClient, barrel: str,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[Any] = []
    _hub(client).show_in_explorer = lambda path, select: shown.append((path, select)) or True
    assert client.post("/api/transfer/show").status_code == 409
    client.post("/api/projects/Tavern/backup")
    path = Path(_ended(client)["result"]["path"])
    assert client.post("/api/transfer/show").status_code == 409                 # (no windows in the tests)
    monkeypatch.delenv("SPELLCAST_NO_EXPLORER")
    assert client.post("/api/transfer/show").json() == {"ok": True} and shown == [(path, True)]
    path.unlink()
    assert client.post("/api/transfer/show").status_code == 404


# ---- what a crash leaves ------------------------------------------------------------------------------

def test_leftovers_go_at_the_next_start_and_nothing_else_does(store: ProjectStore, tmp_path: Path, barrel: str) -> None:
    ours = [store.root / ".import-0123456789ab", store.exports / ".backup-0123456789ab.part"]
    theirs = [store.root / ".import-mine", store.root / ".import-0123456789ab2", store.root / ".trash",
              store.exports / "Tavern 2026-12-01.zip", store.exports / ".backup-0123456789ab.part.txt",
              store.exports / "backup-0123456789ab.part", store.exports / "Tavern"]
    _write(ours[0], {"project.json": b"{}", "props/p_abcdef/mesh/mesh.glb": b"half"})
    store.exports.mkdir()
    ours[1].write_bytes(b"half")
    for path in theirs:
        if path.suffix in (".zip", ".txt", ".part"):
            path.write_bytes(b"x")
        else:
            _write(path, {"keep.txt": b"x"})
    _write(tmp_path / "elsewhere", {"keep.txt": b"x"})
    link = store.root / ".import-aaaaaaaaaaaa"
    _link(link, tmp_path / "elsewhere")
    assert projectzip.sweep(store) == 2
    assert not any(path.exists() for path in ours) and all(path.exists() for path in theirs)
    assert (tmp_path / "elsewhere" / "keep.txt").exists() and os.path.lexists(link)
    ours[1].write_bytes(b"half")
    _write(ours[0], {"project.json": b"{}"})
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert not any(path.exists() for path in ours)
        assert [p["id"] for p in client.get("/api/projects").json()] == ["Tavern"]


# ---- opening: the routes ------------------------------------------------------------------------------

def test_a_backup_is_picked_and_opened(store: ProjectStore, client: TestClient, barrel: str,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    path = _pack(store)
    monkeypatch.setattr(dialogs, "pick_zip", lambda: None)
    assert client.post("/api/open-backup").json() == {"cancelled": True}
    assert client.get("/api/transfer").json() is None
    monkeypatch.setattr(dialogs, "pick_zip", lambda: str(path))
    begun = client.post("/api/open-backup").json()
    assert (begun["kind"], begun["project"], begun["state"]) == ("open", "", "running")
    ended = _ended(client)
    assert ended["id"] == begun["id"] and (ended["state"], ended["phase"]) == ("done", "unpacking")
    assert ended["result"] == {"project": "Tavern (2)", "name": "Tavern (2)", "wanted": "Tavern", "renamed": True}
    assert client.get("/api/projects/Tavern (2)").json()["props"][0]["id"] == barrel
    assert client.post("/api/transfer/show").status_code == 409


def test_no_window_can_be_shown(store: ProjectStore, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dialogs, "unavailable", lambda: "no desktop")
    answer = client.post("/api/open-backup")
    assert answer.status_code == 409 and str(store.root) in answer.json()["detail"]
    monkeypatch.undo()

    def broken() -> None:
        raise dialogs.DialogError("powershell is blocked")

    monkeypatch.setattr(dialogs, "pick_zip", broken)
    answer = client.post("/api/open-backup")
    assert answer.status_code == 409 and "unpack its zip" in answer.json()["detail"]
    assert not _hub(client).transfers.picking
    far = TestClient(client.app, base_url="http://127.0.0.1", client=("192.168.0.7", 50000))
    answer = far.post("/api/open-backup")
    assert answer.status_code == 409 and "on the computer Spellcast3D runs on" in answer.json()["detail"]


def test_one_window_at_a_time(client: TestClient, barrel: str, monkeypatch: pytest.MonkeyPatch) -> None:
    shown, close = threading.Event(), threading.Event()
    monkeypatch.setattr(dialogs, "pick_zip", lambda: (shown.set(), close.wait(10), "nowhere.zip")[2])
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.post, "/api/open-backup")
        assert shown.wait(5)
        answer = client.post("/api/open-backup")
        assert (answer.status_code, answer.json()["detail"]) == (409, ziproutes.PICKING)
        assert client.post("/api/projects/Tavern/backup").status_code == 200    # (no transfer runs yet)
        assert _ended(client)["state"] == "done"
        close.set()
        assert first.result(10).json()["kind"] == "open"
    ended = _ended(client)
    assert ended["state"] == "failed" and "still there" in ended["error"]


def test_the_window_for_a_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    for words in ("'Choose this folder'", "*.none", "CheckFileExists = $false", "GetDirectoryName"):
        assert words in dialogs._SCRIPT and words not in dialogs._ZIP_SCRIPT
    assert "Write($d.FileName)" in dialogs._ZIP_SCRIPT and "Zip files|*.zip" in dialogs._ZIP_SCRIPT
    monkeypatch.delenv("SPELLCAST_NO_EXPLORER")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(dialogs.shutil, "which", lambda name: name)
    ran: list[Any] = []

    def run(code: int, out: str) -> Callable[..., Any]:
        return lambda argv, **_k: ran.append(argv) or namedtuple("Run", "returncode stdout stderr")(code, out, "")

    monkeypatch.setattr(dialogs.subprocess, "run", run(0, "/home/me/My castle.zip\n"))
    assert dialogs.pick_zip() == "/home/me/My castle.zip"
    monkeypatch.setattr(dialogs.subprocess, "run", run(0 if os.name == "nt" else 1, ""))
    assert dialogs.pick_zip() is None and dialogs.pick_folder() is None
    monkeypatch.setattr(dialogs.subprocess, "run", run(5, ""))
    assert dialogs.pick_folder() is None
    with pytest.raises(dialogs.DialogError):
        dialogs.pick_zip()


# ---- opening: zips made by hand -----------------------------------------------------------------------

def _by_hand(store: ProjectStore, target: Path, outer: str = "Tavern/", slash: str = "/") -> Path:
    """The project's whole folder in a zip, as the Explorer or another program packs it."""
    root = store.project_dir("Tavern")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            info = zipfile.ZipInfo("x")
            info.filename = info.orig_filename = (outer + path.relative_to(root).as_posix()).replace("/", slash) \
                + (slash if path.is_dir() else "")
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, b"" if path.is_dir() else path.read_bytes())
    return target


@pytest.mark.parametrize("outer, slash", [("Tavern/", "/"), ("", "/"), ("Tavern copy/", "\\"), ("./", "/")])
def test_a_project_zipped_by_hand_opens(store: ProjectStore, other: ProjectStore, barrel: str, tmp_path: Path,
                                        outer: str, slash: str) -> None:
    assert _open(other, _by_hand(store, tmp_path / "hand.zip", outer, slash))["name"] == "Tavern"
    files = {name: data for name, data in {**FILES, **LEFT_OUT_OF_A_PROP}.items()
             if not name.startswith("export_cache/")}
    assert _read(other.prop_dir("Tavern", barrel)) == files
    assert sorted(f.name for f in other.project_dir("Tavern").iterdir()) == [PROJECT_FILE, "props"]


def test_names_that_do_not_say_they_are_utf_8(store: ProjectStore, other: ProjectStore, barrel: str,
                                              tmp_path: Path) -> None:
    """As Linux's zip and macOS write them. What is no UTF-8 is read by the rules for such names (cp437)."""
    names = {"mesh/import_001/h\u00f6lz \u6a3d.png": "utf-8", "mesh/import_001/k\u00fcche.png": "cp437"}
    _write(store.prop_dir("Tavern", barrel), dict.fromkeys(names, PNG))
    path = _by_hand(store, tmp_path / "hand.zip")
    raw = bytearray(path.read_bytes())
    for magic, flags, name_at in ((b"PK\x03\x04", 6, 30), (b"PK\x01\x02", 8, 46)):
        at = -1
        while (at := raw.find(magic, at + 1)) >= 0:
            raw[at + flags + 1] &= ~0x08
    old = "k\u00fcche.png".encode()
    assert raw.count(old) == 2
    raw = raw.replace(old, "ku\u00fcche.png".encode("cp437"))            # (as long as it was)
    path.write_bytes(raw)
    with zipfile.ZipFile(path) as archive:
        assert not any(info.flag_bits & 0x800 for info in archive.infolist())
    _open(other, path)
    files = set(_read(other.prop_dir("Tavern", barrel)))
    assert {"mesh/import_001/h\u00f6lz \u6a3d.png", "mesh/import_001/ku\u00fcche.png",
            "mesh/import_001/Wood Fass/textures/h\u00f6lzern.tmp.png"} <= files


def test_what_other_systems_add_is_passed_over(store: ProjectStore, other: ProjectStore, barrel: str) -> None:
    path = _pack(store)
    with zipfile.ZipFile(path, "a") as archive:
        for name in ("__MACOSX/project.json", "__MACOSX/Tavern/._project.json", "Tavern/.DS_Store",
                     "Tavern/props/desktop.ini", "Tavern/props/Thumbs.db/x", "Tavern/props/p_ABCDEF/x.png",
                     "readme.txt"):
            archive.writestr(name, b"x")
    _open(other, path)
    assert [f.name for f in (other.root / "Tavern" / "props").iterdir()] == [barrel]


# ---- opening: zips made to do harm --------------------------------------------------------------------

def _project(**entry: Any) -> dict[str, Any]:
    prop = {"id": "p_abcdef", "name": "Barrel", **entry}
    return {"name": "Evil", "created": "2026-01-01T00:00:00+00:00", "updated": "2026-01-01T00:00:00+00:00",
            "props": [prop]}


def _crafted(target: Path, files: dict[str, bytes] | None = None, data: Any = None, raw: bytes | None = None) -> Path:
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("Evil/project.json", raw if raw is not None else json.dumps(data or _project()))
        archive.writestr("Evil/props/p_abcdef/images/a.png", PNG)
        for name, content in (files or {}).items():
            info = zipfile.ZipInfo("x")
            info.filename = info.orig_filename = name
            archive.writestr(info, content)
    return target


@pytest.fixture
def refused(other: ProjectStore, tmp_path: Path) -> Callable[..., ProjectError]:
    """Opens a zip that must be refused -> the refusal; nothing was written anywhere."""
    other.create_project("Mine")

    def refuse(path: Path, words: str = "") -> ProjectError:
        before = _tree(tmp_path)
        with pytest.raises(ProjectError, match=words) as refusal:
            _open(other, path)
        assert _tree(tmp_path) == before
        assert [p["id"] for p in other.list_projects()] == ["Mine"]
        assert str(refusal.value).isprintable() and len(str(refusal.value)) < 400
        return refusal.value

    return refuse


def test_the_crafted_zip_is_right_but_for_what_is_wrong(other: ProjectStore, tmp_path: Path) -> None:
    assert _open(other, _crafted(tmp_path / "evil.zip"))["name"] == "Evil"
    assert _read(other.prop_dir("Evil", "p_abcdef")) == {"images/a.png": PNG}


BAD_NAMES = ["../evil.txt", "Evil/props/p_abcdef/../../../../evil.txt", "/etc/evil", "C:/evil.txt", "C:evil.txt",
             "\\\\server\\share\\evil", "Evil\\..\\..\\evil.txt", "Evil/props/p_abcdef/a.png:stream",
             "Evil/props/p_abcdef/CON.png", "Evil/props/p_abcdef/nul", "Evil/props/p_abcdef/com1 .txt",
             "Evil/props/p_abcdef/a./b.png", "Evil/props/p_abcdef/.. /b.png", "Evil/props/p_abcdef/a ",
             "Evil/props/p_abcdef//a", "Evil/props/p_abcdef/a\nb", "Evil/props/p_abcdef/a*b",
             "Evil/props/p_abcdef/a\0b.png", "Evil/deleted/../../x", "Evil/props/p_abcdef/" + "n" * 256,
             "Evil/props/p_abcdef/LPT\u00b9", "../", "Evil/props/../../out/", "Evil/props/p_abcdef/" + "a/" * 700 + "f",
             "Evil/props/p_abcdef/" + "a/" * 62 + "f", "Evil/deleted/" + "a/" * 70, "Evil/props/p_abcdef/"
             + f"{'n' * 250}/" * 5 + "f"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_a_name_that_leads_elsewhere(refused: Any, tmp_path: Path, name: str) -> None:
    refused(_crafted(tmp_path / "evil.zip", {name: b"" if name.endswith("/") else b"evil"}), "was not opened")


def test_many_deep_names_take_no_memory(refused: Any, tmp_path: Path) -> None:
    """Every folder of every name kept, half a megabyte of such a zip took four gigabytes."""
    longest = _crafted(tmp_path / "longest.zip", {f"Evil/props/p_abcdef/{n}/{'a/' * 32000}f": b"" for n in range(4)})
    deepest = _crafted(tmp_path / "deepest.zip", {
        f"Evil/props/p_abcdef/{'/'.join(f'{n:05}' + 'x' * 10 for _ in range(60))}/f": b"" for n in range(2000)}
        | {"Evil/props/p_abcdef/images": b""})
    for path, words in ((longest, "was not opened"), (deepest, "as a file and as a folder")):
        tracemalloc.start()
        try:
            refused(path, words)
            assert tracemalloc.get_traced_memory()[1] < 30 * 1024 ** 2
        finally:
            tracemalloc.stop()


def test_a_folder_too_deep_to_remove_does_not_keep_the_hub_from_starting(
        store: ProjectStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    left = store.root / ".import-0123456789ab"
    _write(left, {"project.json": b"{}"})

    def too_deep(*_args: Any, **_more: Any) -> None:
        raise RecursionError

    with monkeypatch.context() as patch:
        patch.setattr(projectzip.shutil, "rmtree", too_deep)
        assert projectzip.sweep(store) == 0
    assert projectzip.sweep(store) == 1 and not left.exists()


@pytest.mark.parametrize("name, words", [
    ("Evil/props/p_abcdef/IMAGES/A.PNG", "one name for Windows"), ("Evil/props/p_abcdef/images/a.png", "twice"),
    ("Evil/props/p_abcdef/images", "as a file and as a folder"),
    ("Evil/props/p_abcdef/Images/a.png/b", "as a file and as a folder")])
def test_two_names_for_one_file(refused: Any, tmp_path: Path, name: str, words: str) -> None:
    refused(_crafted(tmp_path / "evil.zip", {name: b"evil"}), words)


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_other_things_no_backup_has(refused: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    link = _crafted(tmp_path / "link.zip")
    with zipfile.ZipFile(link, "a") as archive:
        info = zipfile.ZipInfo("Evil/props/p_abcdef/link")
        info.external_attr = 0o120777 << 16
        archive.writestr(info, "/etc/passwd")
    refused(link, "a link to another file")
    refused(_crafted(tmp_path / "two.zip", {"Other/project.json": b"{}"}), "more than one project")
    refused(_crafted(tmp_path / "inner.zip", {"project.json": b"{}"}), "more than one project")
    with zipfile.ZipFile(tmp_path / "none.zip", "w") as archive:
        archive.writestr("a/b/project.json", "{}")
    refused(tmp_path / "none.zip", "no Spellcast3D project")
    with zipfile.ZipFile(tmp_path / "empty.zip", "w"):
        pass
    refused(tmp_path / "empty.zip", "no Spellcast3D project")
    (tmp_path / "text.zip").write_bytes(b"not a zip at all")
    refused(tmp_path / "text.zip", "not a zip file")
    (tmp_path / "nothing.zip").write_bytes(b"")
    refused(tmp_path / "nothing.zip", "not a zip file")
    refused(tmp_path / "gone.zip", "still there")
    refused(tmp_path, "could not be opened")
    monkeypatch.setattr(projectzip, "MAX_FILES", 1)
    refused(_crafted(tmp_path / "many.zip", {"Evil/props/p_abcdef/b.png": PNG}), "more than 1 files")
    refused(_crafted(tmp_path / "props.zip", data={"props": [{"id": f"p_{n:06x}"} for n in range(10_001)]}),
            "more than 10,000 props")
    monkeypatch.setattr(projectzip, "MAX_FILES", 100)
    monkeypatch.setattr(projectzip, "MAX_PROJECT_FILE", 20)
    refused(_crafted(tmp_path / "big.zip"), "a project.json of")
    monkeypatch.setattr(projectzip, "MAX_INDEX", 100)
    refused(_crafted(tmp_path / "index.zip"), "damaged")


def _patched(path: Path, name: str, local: int, central: int, value: bytes) -> Path:
    """The zip with `value` in the headers of the file `name`: at `local` in its own, at `central` in the list's."""
    raw = bytearray(path.read_bytes())
    encoded = name.encode()
    for magic, offset, size in ((b"PK\x03\x04", local, 30), (b"PK\x01\x02", central, 46)):
        at = -1
        while (at := raw.find(magic, at + 1)) >= 0:
            if raw[at + size:at + size + len(encoded)] == encoded:
                raw[at + offset:at + offset + len(value)] = value
                break
        assert at >= 0
    path.write_bytes(raw)
    return path


MEMBER = "Evil/props/p_abcdef/images/a.png"


@pytest.mark.parametrize("name", [MEMBER, "Evil/project.json"])
@pytest.mark.parametrize("local, central, value, words", [
    (6, 8, struct.pack("<H", 1), "password"), (8, 10, struct.pack("<H", 9), "Unpack it yourself"),
    (8, 10, struct.pack("<H", 14), "Unpack it yourself"), (14, 16, b"\1\2\3\4", "is damaged"),
    (22, 24, struct.pack("<I", 7), "is damaged"), (22, 24, struct.pack("<I", 9999), "is damaged"),
    (18, 20, struct.pack("<I", 9999), "damaged|could not be opened")])
def test_headers_that_do_not_say_the_truth(refused: Any, tmp_path: Path, name: str, local: int, central: int,
                                           value: bytes, words: str) -> None:
    refused(_patched(_crafted(tmp_path / "evil.zip"), name, local, central, value), words)


def test_a_file_larger_than_it_says_writes_no_more_than_that(refused: Any, tmp_path: Path) -> None:
    """A zip bomb: a megabyte of nothing says it is ten bytes."""
    path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Evil/project.json", json.dumps(_project()))
        archive.writestr(MEMBER, b"\0" * 1024 ** 2)
    refused(_patched(path, MEMBER, 22, 24, struct.pack("<I", 10)), "is damaged")


def test_a_backup_larger_than_the_disk(refused: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _patched(_crafted(tmp_path / "evil.zip"), MEMBER, 22, 24, struct.pack("<I", 3 * 1024 ** 3))
    monkeypatch.setattr(projectzip.shutil, "disk_usage", lambda _p: namedtuple("Usage", "free")(2 * 1024 ** 3))
    assert refused(path, r"take 3\.0 GB, and 2\.0 GB is free").status_code == 507


@pytest.mark.parametrize("cut", [0.1, 0.5, 0.9, 0.99])
def test_a_backup_not_downloaded_to_the_end(refused: Any, store: ProjectStore, barrel: str, cut: float) -> None:
    path = _pack(store)
    whole = path.read_bytes()
    path.write_bytes(whole[:int(len(whole) * cut)])
    refused(path, "not a zip file")


def test_bytes_that_changed_are_found(refused: Any, store: ProjectStore, barrel: str) -> None:
    path = _pack(store)
    whole = bytearray(path.read_bytes())
    whole[whole.index(b"as made"[:0] or PNG) + 20] ^= 1             # in the first picture
    path.write_bytes(whole)
    refused(path, "is damaged")


def _deep(levels: int) -> bytes:
    return b'{"props": ' + b"[" * levels + b"]" * levels + b"}"


@pytest.mark.parametrize("raw", [
    b"", b"[]", b"null", b"{", b"\xff\xfe{}", _deep(900), _deep(200000), b'{"props": [], "x": NaN}',
    b'{"props": [], "x": 1e999}', b'{"props": [], "x": "\\ud800"}', b'{"props": [], "updated": {}}',
    b'{"props": [], "created": 5}', b'{"props": [], "x": ' + b"9" * 5000 + b"}",
    b'{"props": [{"id": "p_abcdef", "name": {}}]}', b'{"props": [{"id": "p_abcdef", "images": {"candidates": [{}],'
    b' "chosen": {}, "views": [{"view": [], "src": {}}]}, "retopo": {"variants": [5], "obj": []}}]}'])
def test_a_project_file_the_hub_could_not_read(other: ProjectStore, tmp_path: Path, raw: bytes) -> None:
    """It is refused, or read without harm: never a project that keeps the list, or itself, from opening."""
    before = _tree(other.root)
    try:
        _open(other, _crafted(tmp_path / "evil.zip", raw=raw))
    except ProjectError as e:
        assert "project.json" in str(e) and _tree(other.root) == before
    else:
        json.dumps(other.get_project(other.list_projects()[0]["id"]), ensure_ascii=False).encode("utf-8")


@pytest.mark.parametrize("levels", [20, 100, 400])
def test_a_project_file_too_deep_for_the_page(client: TestClient, store: ProjectStore, tmp_path: Path,
                                              levels: int) -> None:
    """Python reads it, and the answer to the page could not be made of it."""
    deep: Any = 1
    for _ in range(levels):
        deep = {"a": deep}
    path = _crafted(tmp_path / "evil.zip", data=_project(more=deep))
    if levels == 20:
        _open(store, path)
        assert client.get("/api/projects/Evil").status_code == 200
    else:
        with pytest.raises(ProjectError, match="project.json in this zip is damaged"):
            _open(store, path)
        assert not (store.root / "Evil").exists()


def test_cancelled_while_the_props_folders_are_made(other: ProjectStore, tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    path = _crafted(tmp_path / "many.zip", data={"props": [{"id": f"p_{n:06x}"} for n in range(500)]})
    transfer, made, real = Transfer("open"), [], os.makedirs

    def makes(folder: str, *args: Any, **more: Any) -> None:
        made.append(folder)
        if len(made) == 3:
            transfer.stopped.set()
        real(folder, *args, **more)

    before = _tree(other.root)
    monkeypatch.setattr(projectzip.os, "makedirs", makes)
    with pytest.raises(Cancelled):
        _open(other, path, transfer)
    assert len(made) == 3 and _tree(other.root) == before


BAD_PATHS = ["../../../secrets.txt", "..\\..\\secrets.txt", "/etc/passwd", "C:\\secrets.txt", "C:secrets.txt",
             "\\\\server\\share\\x.glb", "//server/share/x.glb", "mesh/../../p_000000/x", "mesh/NUL", "a:b",
             "mesh/x\0y", "views:front:../../secrets.png:*", "views:front:/etc/passwd:*|back:images/a.png:*",
             "views:../x"]


def _every_path() -> list[tuple[Any, ...]]:
    """Where the full entry holds a path: the keys that lead to it."""
    places: list[tuple[Any, ...]] = []

    def look(value: Any, *keys: Any) -> None:
        held_by = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
        for key, held in held_by:
            look(held, *keys, key)
        if isinstance(value, str) and (value in FILES or value.startswith("views:")
                                       or any(name.startswith(f"{value}/") for name in FILES)):
            places.append(keys)

    look({**_entry(), "thumbs": {"mesh": {"path": "thumbs/mesh.webp"}}})
    entry = _entry()["omnitexture"]
    entry["settings"] = {"examples": {"front": "omnitexture/given/front-0123.png"}}
    look({"omnitexture": {"settings": entry["settings"]}})
    return places


@pytest.mark.parametrize("keys", _every_path(), ids=lambda keys: ".".join(map(str, keys)))
def test_no_path_leads_out_of_the_prop(other: ProjectStore, refused: Any, tmp_path: Path,
                                       keys: tuple[Any, ...]) -> None:
    """Fails for a result key that holds a file and is not in projectpaths.PATH_KEYS."""
    for bad in BAD_PATHS:
        prop = {"id": "p_abcdef", "name": "Barrel", **json.loads(json.dumps(_entry())),
                "thumbs": {"mesh": {"path": "thumbs/mesh.webp"}}}
        prop["omnitexture"]["settings"] = {"examples": {"front": "omnitexture/given/front-0123.png"}}
        at = prop
        for key in keys[:-1]:
            at = at[key]
        at[keys[-1]] = bad
        path = _crafted(tmp_path / "evil.zip", data=_project(**prop))
        refused(path, "was not opened")
        path.unlink()
        # The same project put into projects/ by hand: read, and the path is gone.
        folder = other.root / "Copied"
        _write(folder, {PROJECT_FILE: json.dumps(_project(**prop)).encode()})
        assert bad not in json.dumps(other.get_project("Copied"), ensure_ascii=False).replace("\\\\", "\\")
        assert not any(value == bad for value in _strings(other.get_project("Copied")))
        projectzip.shutil.rmtree(folder)
        other._cache.clear()


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    for held in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from _strings(held)


def test_every_key_of_a_result_is_known_to_be_a_path_or_not() -> None:
    """A stage's result key that is new belongs into projectpaths.PATH_KEYS when it holds a file's path, else here."""
    no_path = {"imported", "geometry", "textured", "sheets", "repaints", "bases", "stale", "stats", "painted", "method",
               "session_id", "accepted", "variants", "maps", "lods", "source_size"}
    for stage, outputs in projects._STAGE_OUTPUTS.items():
        assert not set(outputs) - no_path - projectpaths.PATH_KEYS, stage


def test_every_key_the_code_gives_a_path_is_known() -> None:
    """{"key": ctx.rel(...)}, {"key": f"mesh/..."} and block["key"] = ... in the code that writes results."""
    folder = Path(projects.__file__).parent
    inside = re.compile(r"(images|reference|viewport|mesh|omnitexture|retopo|projection|thumbs)/")
    known = projectpaths.PATH_KEYS | {"retouch", "folder"}

    def is_path(node: ast.expr) -> bool:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            return node.func.attr == "rel" or (node.func.attr == "as_posix" and "relative_to" in ast.dump(node.func))
        if isinstance(node, ast.Constant):
            return isinstance(node.value, str) and inside.match(node.value) is not None
        return isinstance(node, ast.JoinedStr) and bool(node.values) and is_path(node.values[0])

    found, unknown = 0, []
    for file in [folder / "projects.py", folder / "server.py", *(folder / "adapters").glob("*.py")]:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            pairs: list[tuple[Any, Any]] = []
            if isinstance(node, ast.Dict):
                pairs = list(zip(node.keys, node.values))
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript):
                pairs = [(node.targets[0].slice, node.value)]
            for key, value in pairs:
                if isinstance(key, ast.Constant) and isinstance(key.value, str) and is_path(value):
                    found += 1
                    if key.value not in known:
                        unknown.append(f"{file.name}:{value.lineno}: {key.value}")
    assert found >= 5 and not unknown


@pytest.mark.parametrize("block", [
    {"images": {"reference": "PATH", "sketch": "PATH",
                "settings": {"from_viewport": "PATH", "viewport_mask_of": "PATH"}}},
    {"mesh": {"refined": {"kept": ["PATH", None]}}}, {"omnitexture": {"retouch": {"mask": "PATH"}}}])
def test_the_keys_of_older_versions_and_of_jobs_are_checked_too(block: dict[str, Any]) -> None:
    good, bad = (json.loads(json.dumps(block).replace("PATH", path)) for path in ("mesh/a.glb", "../../a.glb"))
    paths = json.dumps(block).count("PATH")
    assert projectpaths.drop_unsafe(good) == [] and len(projectpaths.paths_in(good)) == paths
    assert len(projectpaths.drop_unsafe(bad)) == paths and "../" not in json.dumps(bad)


def test_the_hub_leaves_a_right_entry_as_it_is(store: ProjectStore, barrel: str) -> None:
    prop = store.get_prop("Tavern", barrel)
    copy = json.loads(json.dumps(prop))
    assert projectpaths.drop_unsafe(copy) == [] and copy == prop
    named = projectpaths.paths_in(prop)
    assert {name for name in FILES if name not in named} == {
        "viewport/viewport.png", "sketch/sketch.png", "omnitexture/ot_001/sheet_0/sheet.png",
        "mesh/import_001/Wood Fass/textures/h\u00f6lzern.tmp.png"}


def test_a_damaged_project_does_not_take_the_list_with_it(store: ProjectStore, client: TestClient) -> None:
    _write(store.root, {"Odd/project.json": b'{"props": [{"id": "p_abcdef", "images": {"settings": 5, "views": 7,'
                                            b' "candidates": 5}, "thumbs": {"mesh": 5}}], "updated": 7}',
                        "Worse/project.json": b'{"props": [{"id": "p_abcdef", "retopo": {"variants": 5, "obj": [5],'
                                              b' "settings": {"sizes": {"a": 1}}}, "omnitexture": {"bases": [{"glb":'
                                              b' "a", "views": [{"folder": "a", "picture": 5}]}], "repaints": 5}}]}',
                        "Deep/project.json": _deep(200000)})
    answer = client.get("/api/projects")
    assert answer.status_code == 200 and "Tavern" in {p["id"] for p in answer.json()}


def test_a_saved_maps_name_stays_in_the_export_folder(store: ProjectStore, barrel: str) -> None:
    with store._editing("Tavern") as data:
        maps = data["props"][0]["projection"]["maps"]
        maps += [{**maps[0], "id": "x/../../../../evil"}, {**maps[0], "id": "normal_directx"}, {**maps[0], "id": None}]
    files = store.projection_files("Tavern", store.get_prop("Tavern", barrel))
    assert [name for name, _file in files["maps"]] == ["basecolor", "basecolor", "normal_directx", "basecolor"]


def test_a_bakes_mtl_leads_nowhere(store: ProjectStore, barrel: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved as OBJ, the maps its MTL names are not looked up: Windows would log in to the server in such a name."""
    folder = store.prop_dir("Tavern", barrel) / "projection" / "bake_001"
    lines = ["map_Kd //attacker.invalid/share/x.png", "map_Ks ../../../../../../../etc/passwd",
             "map_Kd maps/basecolor.png"]
    (folder / "projection.mtl").write_text("\n".join(lines), encoding="utf-8")
    store.patch_prop("Tavern", barrel, {"placement": None, "height_m": None})
    touched: list[str] = []
    for name in ("resolve", "stat", "exists", "is_file"):
        def spy(self: Path, *args: Any, _real: Any = getattr(Path, name), **more: Any) -> Any:
            touched.append(str(self))
            return _real(self, *args, **more)

        monkeypatch.setattr(Path, name, spy)
    exports.Exporter(store, lambda *_a, **_k: {}, lambda _fmt: None).save_prop("Tavern", barrel, "projection", "obj")
    monkeypatch.undo()
    assert touched and not any("attacker" in path or "passwd" in path for path in touched)
    (saved,) = store.exports.rglob("*.mtl")
    assert saved.read_text(encoding="utf-8").splitlines()[2] == f"map_Kd {saved.stem}_basecolor.png"


def test_a_projects_file_is_no_page_of_the_hub(store: ProjectStore, client: TestClient, barrel: str) -> None:
    _write(store.prop_dir("Tavern", barrel), {"evil.html": b"<script>fetch('/api/projects')</script>"})
    answer = client.get(f"/files/Tavern/props/{barrel}/evil.html")
    assert answer.headers["content-security-policy"] == "sandbox"


def test_values_that_go_into_saved_files_are_checked(other: ProjectStore, tmp_path: Path) -> None:
    data = _project(placement={"move": [1e300, 0, 0], "turn": [0, 0, 0, 1]}, height_m="5; rm", retopo={
        "session_id": "../../quit", "session_source": "mesh/mesh.glb"})
    data["name"] = "../..\\CON"
    answer = _open(other, _crafted(tmp_path / "evil.zip", data=data))
    assert projects.safe_name(answer["name"]) == answer["name"] and answer["name"] in os.listdir(other.root)
    prop = other.get_prop(answer["project"], "p_abcdef")
    assert prop["placement"] is None and prop["height_m"] is None and prop["retopo"]["session_id"] is None


def test_what_can_be_put_back_stays_on_the_pc_it_was_done_on(store: ProjectStore, other: ProjectStore,
                                                             barrel: str) -> None:
    """All props stood on the floor (floor.py): where they stood before is written back unchecked, so it is not taken
    from a zip. The placements themselves are."""
    with store._editing("Tavern") as data:
        after = data["props"][0]["placement"]
        data[floor.KEY] = {barrel: {"before": None, "after": after}}
    opened = _open(other, _pack(store))["project"]
    assert floor.KEY not in other.get_project(opened) and floor.KEY in store.get_project("Tavern")
    assert other.get_prop(opened, barrel)["placement"] == after


# ---- opening: cut short -------------------------------------------------------------------------------

@pytest.mark.parametrize("at", ["_check_space", "_unpack_file", "_add"])
def test_a_cancelled_opening_leaves_nothing(store: ProjectStore, other: ProjectStore, barrel: str, at: str,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    path, transfer = _pack(store), Transfer("open")
    real = getattr(projectzip, at)

    def cancelled(*args: Any) -> Any:
        transfer.stopped.set()
        return real(*args)

    monkeypatch.setattr(projectzip, at, cancelled)
    if at == "_add":                    # too late: it is a project, whole
        _open(other, path, transfer)
        assert _read(other.prop_dir("Tavern", barrel)) == FILES
        return
    with pytest.raises(Cancelled):
        _open(other, path, transfer)
    assert not _tree(other.root)


@pytest.mark.parametrize("step", ["open", "atomic_write_json", "rename"])
def test_a_disk_that_fills_up_while_opening(store: ProjectStore, other: ProjectStore, barrel: str, step: str,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    path = _pack(store)

    def full(*args: Any, **_kwargs: Any) -> Any:
        if step == "open" and args[1] == "rb":
            return io.open(*args)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(projectzip.os if step == "rename" else projectzip, step, full, raising=False)
    with pytest.raises(ProjectError, match="is full") as refusal:
        _open(other, path)
    assert refusal.value.status_code == 507 and not _tree(other.root)


@pytest.mark.parametrize("times", [3, 10 ** 6])
def test_a_virus_scanner_holds_what_was_just_written(store: ProjectStore, other: ProjectStore, barrel: str, times: int,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    rename, held = os.rename, [times]

    def busy(src: Any, dst: Any) -> None:
        if held[0]:
            held[0] -= 1
            raise PermissionError(errno.EACCES, "Access is denied")
        rename(src, dst)

    path = _pack(store)
    monkeypatch.setattr(projectzip.time, "sleep", lambda _s: None)
    monkeypatch.setattr(projectzip.os, "rename", busy)
    if times == 3:
        assert _open(other, path)["name"] == "Tavern"
        held[0] = 13
        assert _pack(store).is_file()
        return
    for work in (lambda: _open(other, path), lambda: _pack(store)):
        with pytest.raises(ProjectError, match="Access is denied"):
            work()
    assert not _tree(other.root) and list(store.exports.iterdir()) == [path]


@pytest.mark.skipif(os.environ.get("SPELLCAST_BIG_FILES") != "1", reason="writes 4 GB (SPELLCAST_BIG_FILES=1)")
def test_a_file_over_4_gb(store: ProjectStore, other: ProjectStore, barrel: str) -> None:
    big = store.prop_dir("Tavern", barrel) / "mesh" / "big.png"         # (stored: not a byte is spared)
    with open(big, "wb") as out:
        out.truncate(4 * 1024 ** 3 + 5)
    _open(other, _pack(store))
    assert (other.prop_dir("Tavern", barrel) / "mesh" / "big.png").stat().st_size == 4 * 1024 ** 3 + 5


def test_the_copy_of_a_prop_and_a_backup_leave_out_the_same(store: ProjectStore, other: ProjectStore,
                                                            barrel: str) -> None:
    made = propcopy.duplicate_prop(store, "Tavern", barrel)["id"]
    _open(other, _pack(store))
    assert _read(other.prop_dir("Tavern", made)) == _read(other.prop_dir("Tavern", barrel)) == FILES
