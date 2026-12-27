"""Collision for the engine a project is made for (project.json "export": {"collision"}, spellcast/engines.py): which
file of a prop gets it, what the worker is asked for that, and that nothing is asked while it is off or the engine takes
none. The converter is a stand-in; the real one is tested in tests/bake/test_collision.py and test_engine_maps.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import test_engines
from spellcast import engines, exports, projects, projectzip
from spellcast.projects import ProjectStore
from spellcast.projectzip import Transfer
from spellcast.server import create_app
from spellcast.settings import SettingsStore
from test_engines import BAKE, PLACED, UNITY, UNREAL, _names, _prop, store  # noqa: F401  (store: a fixture)

CARRIER = {"unreal": "fbx", "unity": "fbx", "godot": "glb"}


class Converter(test_engines.Converter):
    """... which refuses what export_worker.py does, and writes Unity's second file."""

    def __call__(self, src: Path, outputs: dict[str, Path], name: str, placement: Any = None,
                 files: dict[str, str] | None = None, **extra: Any) -> dict[str, Any]:
        engine = extra.get("collision")
        assert engine is None or (engine in CARRIER and src.suffix == ".glb" and set(outputs) == {CARRIER[engine]})
        assert "glb" not in outputs or placement is not None or engine == "godot"
        result = super().__call__(src, outputs, name, placement, files, **extra)
        if engine == "unity":
            second = f"{name}_collision.fbx"
            (outputs["fbx"] / second).write_bytes(b"made of parts")
            result["fbx"]["files"].insert(1, second)
        return result

    def collided(self) -> list[str]:
        """The files the calls since asked collision for, and forget them."""
        return [name for name, extra in self.told() if "collision" in extra]


@pytest.fixture
def converter(store: ProjectStore) -> Converter:
    return Converter(store)


@pytest.fixture
def exporter(store: ProjectStore, converter: Converter) -> exports.Exporter:
    return exports.Exporter(store, converter, lambda _fmt: None)


@pytest.fixture
def client(store: ProjectStore, tmp_path: Path) -> Any:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def _pick(store: ProjectStore, engine: str | None, collision: bool = True) -> None:
    export = {"engine": engine, "collision": collision, "high": True}
    assert store.patch_project("P", {"export": export})["export"] == export


def _skip_retopo(store: ProjectStore, pid: str) -> None:
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": []}}})


# ---- which file, and what is asked ----------------------------------------------------------------------------

@pytest.mark.parametrize("engine", list(CARRIER))
@pytest.mark.parametrize("directx", [False, True])
@pytest.mark.parametrize("placement", [None, PLACED])
def test_the_bake_gets_it_and_neither_its_lod_nor_the_high_poly(store: ProjectStore, converter: Converter,
                                                                exporter: exports.Exporter, engine: str, directx: bool,
                                                                placement: Any) -> None:
    pid = _prop(store, directx=directx, lod=True)
    store.patch_prop("P", pid, {"placement": placement})
    before = store.get_prop("P", pid)
    _pick(store, engine, False)
    without = _names(exporter.save_all("P"))
    plain = {asked[2]: asked for asked in converter.asked}
    converter.asked.clear()
    _pick(store, engine)
    saved = exporter.save_all("P")
    assert _names(saved) == sorted([*without, *(["L_Crate_collision.fbx"] if engine == "unity" else [])])
    assert saved.warnings == [] and saved.props == 1 and store.get_prop("P", pid) == before

    # The bake's own FBX cannot carry it, nor a copy of its GLB: made from that GLB, with the normal map of the
    # engine's direction. The LOD and the high poly are what they were without, so the kept files do.
    own = {"normal_directx": "normal_directx.png"} if directx else {}
    extra = {("unreal", False): {"flip_normal": True, "maps": ["normal_directx"]},
             ("unity", True): {}}.get((engine, directx), own)
    assert converter.asked == [(f"{BAKE}/projection.glb", [CARRIER[engine]], "L_Crate", placement, {},
                                {**extra, "collision": engine})]
    if placement is not None:       # ... as it is asked for a moved prop anyway
        assert plain["L_Crate"][:5] == converter.asked[0][:5] and plain["L_Crate"][5] == extra
    converter.asked.clear()
    assert _names(exporter.save_all("P")) == _names(saved) and converter.asked == [], "kept while nothing changes"


@pytest.mark.parametrize("engine", list(CARRIER))
def test_the_high_poly_gets_it_where_no_bake_is_saved(store: ProjectStore, converter: Converter,
                                                      exporter: exports.Exporter, engine: str) -> None:
    """Never baked, its retopology skipped (the bake is kept, but not saved) or its bake's file gone: the same with
    Export all and with every button."""
    _pick(store, engine)
    fmt = CARRIER[engine]
    unbaked, skipped, lost = _prop(store, "Unbaked", baked=False), _prop(store, "Skipped"), _prop(store, "Lost")
    baked = _prop(store, "Baked")
    _skip_retopo(store, skipped)
    (store.prop_dir("P", lost) / BAKE / "projection.glb").unlink()
    exporter.save_all("P")
    asked = {"unreal": {"flip_normal": True, "maps": UNREAL}, "unity": {"maps": UNITY}, "godot": {}}[engine]
    told = dict(converter.told())
    for name in ("Unbaked", "Skipped", "Lost"):
        assert told[f"H_{name}.{fmt}"] == {**asked, "collision": engine}
    assert "collision" in told[f"L_Baked.{fmt}"] and "collision" not in told.get(f"H_Baked.{fmt}", {})
    assert {name for name in told if name.startswith("L_")} == {f"L_Baked.{fmt}"}
    for pid in (unbaked, skipped, lost, baked):
        for stage in ("mesh", "high"):
            exporter.save_prop("P", pid, stage, fmt)
    assert converter.told() == [], "a button saves what Export all did"
    # A button names its file: the bake kept beside a skipped retopology has it as well
    exporter.save_prop("P", skipped, "projection", fmt)
    assert converter.collided() == [f"L_Skipped.{fmt}"]
    # Baked after its high poly was saved with it: the high poly is saved again without
    _skip_retopo(store, baked)
    exporter.save_all("P", [baked])
    assert converter.collided() == [f"H_Baked.{fmt}"]
    store.patch_prop("P", baked, {"retopo": {"settings": {"sizes": [22]}}})
    exporter.save_all("P", [baked])
    assert converter.collided() == []
    if engine == "godot":       # (a GLB without it is a copy of the prop's own)
        assert test_engines._text(store, "H_Baked.glb", "Baked") == "glTF high"
    else:
        assert "collision" not in _source(store, baked, "mesh", fmt)


def _source(store: ProjectStore, pid: str, stage: str, fmt: str) -> dict[str, Any]:
    """What the files kept for `stage` were made from."""
    file = store.prop_dir("P", pid) / exports.CACHE_FOLDER / stage / fmt / "source.json"
    return json.loads(file.read_text(encoding="utf-8"))["source"]


@pytest.mark.parametrize("engine", [None, *engines.ENGINES])
def test_a_button_gets_it_with_the_format_that_carries_it(store: ProjectStore, converter: Converter,
                                                          exporter: exports.Exporter, engine: str | None) -> None:
    pid = _prop(store, lod=True)
    bare = _prop(store, "Lamp", baked=False)
    _pick(store, engine)
    for fmt in exports.EXPORT_FORMATS:
        carried = CARRIER.get(engine or "") == fmt
        names = _names(exporter.save_prop("P", pid, "projection", fmt))
        assert converter.collided() == ([f"L_Crate.{fmt}"] if carried else [])
        assert ("L_Crate_collision.fbx" in names) is (carried and engine == "unity")
        assert "L_Crate_LOD1_collision.fbx" not in names and f"L_Crate_LOD1.{fmt}" in names
        exporter.save_prop("P", pid, "mesh", fmt)
        assert converter.collided() == []
        exporter.save_prop("P", bare, "mesh", fmt)
        assert converter.collided() == ([f"H_Lamp.{fmt}"] if carried else [])


@pytest.mark.parametrize("engine", list(CARRIER))
def test_every_save_says_that_a_prop_is_too_flat_for_it(store: ProjectStore, engine: str) -> None:
    """Not only the one that makes the files: kept ones have no collision either."""

    class Flat(Converter):
        def __call__(self, src: Path, outputs: dict[str, Path], name: str, *args: Any, **extra: Any) -> dict[str, Any]:
            result = super().__call__(src, outputs, name, *args, **extra)
            if "collision" in extra:
                result["warnings"].append(f"{name} is saved without collision")
            return result

    converter = Flat(store)
    exporter = exports.Exporter(store, converter, lambda _fmt: None)
    pid = _prop(store, "Poster", baked=False)
    _pick(store, engine)
    words = ["H_Poster is saved without collision"]
    assert exporter.save_prop("P", pid, "mesh", CARRIER[engine]).warnings == words
    assert len(converter.asked) == 1
    assert exporter.save_all("P").warnings == words == exporter.save_all("P").warnings
    assert exporter.save_prop("P", pid, "mesh", CARRIER[engine]).warnings == words
    assert len(converter.asked) == 1, "all from the kept files"
    _pick(store, engine, False)
    assert exporter.save_all("P").warnings == [] == exporter.save_all("P").warnings


def test_a_kept_files_warnings_are_its_own(store: ProjectStore) -> None:
    """In all formats the worker makes several at once: said once by a save of them, by each FBX and OBJ of them later,
    and not by the GLB, which such a warning is not about."""

    class Warns(test_engines.Converter):
        def __call__(self, *args: Any, **extra: Any) -> dict[str, Any]:
            return {**super().__call__(*args, **extra), "warnings": ["No room for this map", "No room for this map"]}

    converter = Warns(store)
    exporter = exports.Exporter(store, converter, lambda _fmt: None)
    pid = _prop(store, "Lamp", baked=False)
    store.patch_prop("P", pid, {"placement": PLACED})
    for _ in range(2):
        assert exporter.save_all("P").warnings == ["No room for this map"]
    told = {fmt: exporter.save_prop("P", pid, "mesh", fmt).warnings for fmt in exports.EXPORT_FORMATS}
    assert told == {"glb": [], "fbx": ["No room for this map"], "obj": ["No room for this map"]}
    assert len(converter.asked) == 1
    # Something else in its place is no reason to fail
    file = store.prop_dir("P", pid) / exports.CACHE_FOLDER / "mesh" / "fbx" / "source.json"
    kept = json.loads(file.read_text(encoding="utf-8"))
    for wrong in (None, "words", 1, [1]):
        file.write_text(json.dumps({**kept, "warnings": wrong}), encoding="utf-8")
        assert exporter.save_prop("P", pid, "mesh", "fbx").warnings == []


# ---- off, and for whom there is none ----------------------------------------------------------------------------

@pytest.mark.parametrize("engine", [None, "blender"])
@pytest.mark.parametrize("directx", [False, True])
@pytest.mark.parametrize("placement", [None, PLACED])
def test_on_for_all_formats_and_blender_nothing_changes(store: ProjectStore, converter: Converter,
                                                        exporter: exports.Exporter, engine: str | None, directx: bool,
                                                        placement: Any) -> None:
    """The requests, the kept files' keys and the files. (What they are without it: test_engines.py.)"""
    pid = _prop(store, directx=directx, lod=True)
    bare = _prop(store, "Lamp", baked=False)
    for prop in (pid, bare):
        store.patch_prop("P", prop, {"placement": placement})
    runs = []
    asked: list[Any] = []
    for collision in (False, True):
        _pick(store, engine, collision)
        names = _names(exporter.save_all("P"))
        if not collision:
            asked, converter.asked = converter.asked, []
        buttons = [_names(exporter.save_prop("P", prop, stage, fmt)) for prop in (pid, bare)
                   for stage in exports.EXPORT_STAGES if (prop, stage) != (bare, "projection")
                   for fmt in exports.EXPORT_FORMATS]
        keys = {file.relative_to(store.root).as_posix(): json.loads(file.read_text(encoding="utf-8"))
                for file in store.root.rglob(f"{exports.CACHE_FOLDER}/**/source.json")}
        if collision:
            assert converter.asked == [], "what was kept without it is good"
            for prop in (pid, bare):
                for file in (store.prop_dir("P", prop) / exports.CACHE_FOLDER).rglob("source.json"):
                    file.unlink()
            assert _names(exporter.save_all("P")) == names
            assert converter.asked == asked and not any("collision" in one[5] for one in asked)
        converter.asked = []
        runs.append((names, buttons, keys))
    assert runs[0] == runs[1]


@pytest.mark.parametrize("engine", list(engines.ENGINES))
def test_without_it_an_engines_requests_name_none(store: ProjectStore, converter: Converter,
                                                  exporter: exports.Exporter, engine: str) -> None:
    pid = _prop(store, directx=True, lod=True)
    store.patch_prop("P", pid, {"placement": PLACED})
    _pick(store, engine, False)
    exporter.save_all("P")
    assert converter.asked and converter.collided() == []
    kept = [json.loads(file.read_text(encoding="utf-8"))["source"] for file in store.root.rglob("source.json")]
    assert kept and not any("collision" in source for source in kept)
    assert engines.what({"engine": engine, "collision": False}) == engines.ENGINES[engine]


def test_switching_makes_the_right_files_again(store: ProjectStore, converter: Converter,
                                               exporter: exports.Exporter) -> None:
    pid = _prop(store)

    def told(engine: str | None, collision: bool) -> list[tuple[str, dict[str, Any]]]:
        _pick(store, engine, collision)
        exporter.save_prop("P", pid, "projection", "fbx")
        return converter.told()

    assert told("unity", True) == [("L_Crate.fbx", {"collision": "unity"})]
    assert _source(store, pid, "projection", "fbx")["collision"] == "unity"
    assert told("unreal", True) == [("L_Crate.fbx", {"flip_normal": True, "maps": ["normal_directx"],
                                                     "collision": "unreal"})]
    assert told("unreal", False) == [("L_Crate.fbx", {"flip_normal": True, "maps": ["normal_directx"]})]
    assert told("unity", False) == [("L_Crate.fbx", {})]
    assert "collision" not in _source(store, pid, "projection", "fbx")
    assert told(None, True) == [] == told(None, False)
    # What an earlier save left in the folder stays there
    folder = store.export_dir(store.get_project("P")) / "Crate"
    assert (folder / "L_Crate_collision.fbx").read_bytes() == b"made of parts"


# ---- the choice ---------------------------------------------------------------------------------------------------

def test_it_is_kept_with_the_engine_and_each_key_alone(client: TestClient, store: ProjectStore) -> None:
    def patched(**export: Any) -> dict[str, Any]:
        answer = client.patch("/api/projects/P", json={"export": export})
        assert answer.status_code == 200, answer.text
        return answer.json()["export"]

    assert store.get_project("P")["export"] == {"engine": None, "collision": False, "high": True}, "off until it is asked for"
    assert patched(collision=True) == {"engine": None, "collision": True, "high": True}
    assert patched(engine="godot") == {"engine": "godot", "collision": True, "high": True}
    assert patched(engine="blender") == {"engine": "blender", "collision": True, "high": True}, "kept for the next engine"
    assert patched(collision=False) == {"engine": "blender", "collision": False, "high": True}
    assert patched(engine="unity", collision=True) == patched() == {"engine": "unity", "collision": True, "high": True}
    before = store.get_project("P")
    for wrong in (1, 0, 1.0, None, "true", "", "unity", [], [True], {}):
        answer = client.patch("/api/projects/P", json={"export": {"engine": "godot", "collision": wrong}})
        assert answer.status_code == 400, wrong
        assert "collision" in answer.json()["detail"] and "Unreal, Unity, Godot or Blender" in answer.json()["detail"]
    assert store.get_project("P") == before
    assert ProjectStore(store.root).get_project("P")["export"] == {"engine": "unity", "collision": True, "high": True}


@pytest.mark.parametrize("kept", [1, 0, 1.0, None, "true", [], {}])
def test_a_hand_edited_one_is_off(store: ProjectStore, kept: Any) -> None:
    file = store.project_dir("P") / projects.PROJECT_FILE
    for export, read in (({"engine": "unity", "collision": kept}, {"engine": "unity", "collision": False, "high": True}),
                         ({"engine": "unity"}, {"engine": "unity", "collision": False, "high": True}),
                         ({"engine": kept, "collision": True, "high": True}, {"engine": None, "collision": True, "high": True})):
        data = json.loads(file.read_text(encoding="utf-8"))
        file.write_text(json.dumps({**data, "export": export}), encoding="utf-8")
        shown = store.get_project("P")["export"]
        assert shown == read and type(shown["collision"]) is bool


def test_one_saving_can_name_it(client: TestClient, store: ProjectStore, converter: Converter) -> None:
    """The Export page saves prop by prop: all as it began, whatever another tab switches meanwhile."""
    pid = _prop(store)
    client.app.state.hub.exporter = exports.Exporter(store, converter, lambda _fmt: None)  # type: ignore[attr-defined]

    def saved(**export: Any) -> list[str]:
        answer = client.post("/api/projects/P/export-all", json={"props": [pid], "export": export})
        assert answer.status_code == 200, answer.text
        assert set(answer.json()) == {"folder", "folder_path", "files", "opened", "props", "warnings"}
        return sorted(Path(file.replace("\\", "/")).name for file in answer.json()["files"])

    _pick(store, "unity", False)
    assert "L_Crate_collision.fbx" in saved(engine="unity", collision=True)
    assert "L_Crate_collision.fbx" not in saved()
    _pick(store, "unity")
    assert "L_Crate_collision.fbx" in saved() and "L_Crate_collision.fbx" in saved(engine="unity")
    assert "L_Crate_collision.fbx" not in saved(engine="unity", collision=False)
    assert store.get_project("P")["export"] == {"engine": "unity", "collision": True, "high": True}
    answer = client.post("/api/projects/P/export-all", json={"props": [pid], "export": {"collision": 1}})
    assert answer.status_code == 400 and "collision" in answer.json()["detail"]
    one = client.post(f"/api/projects/P/props/{pid}/export", json={"stage": "projection", "format": "fbx"}).json()
    assert one["shown"] == "L_Crate.fbx" and "L_Crate_collision.fbx" in one["files"] and one["warnings"] == []


def test_it_survives_a_backup(store: ProjectStore, tmp_path: Path) -> None:
    _prop(store)
    _pick(store, "godot")
    made = projectzip.pack(store, "P", Transfer("backup", "P"))
    other = ProjectStore(tmp_path / "other", tmp_path / "other_exports")
    projectzip.unpack(other, Path(made["path"]), Transfer("open"))
    assert other.get_project("P")["export"] == {"engine": "godot", "collision": True, "high": True}
