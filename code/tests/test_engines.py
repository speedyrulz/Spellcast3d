"""The engine a project's files are made for (spellcast/engines.py): project.json "export", and what exports.py saves for
each. Without one everything is as it was before there was a choice, which is tested first. The converter is a stand-in
that writes down what it is asked; the real one is tested in tests/bake/test_engine_maps.py. These run on every system.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from spellcast import engines, exports, projects, projectzip
from spellcast.projects import DEFAULT_RETOPO_METHOD, ProjectStore
from spellcast.projectzip import Transfer
from spellcast.server import create_app
from spellcast.settings import SettingsStore

BAKE, LOD = "projection/bake_001", "projection/lods/4k/bake_001"
MAPS = ("basecolor", "normal", "roughness", "metallic", "ao", "orm", "height")
UNREAL = ["basecolor", "normal_directx", "orm", "emissive", "opacity", "height"]
UNITY = ["basecolor", "normal", "metallic", "roughness", "ao", "emissive", "opacity", "height"]
PLACED = {"move": [0.0, 1.0, 0.0], "turn": [0.0, 0.0, 0.0, 1.0]}
MODEL_MAPS = ("basecolor", "normal", "roughness", "metallic", "ao")        # of the stand-in's every GLB


class Converter:
    """Stands in for exports.run_export_worker: writes files with the names the worker gives them. `asked`: what every
    call was, whole - (file, formats, name, placement, map files renamed, and the further keywords)."""

    def __init__(self, store: ProjectStore) -> None:
        self.asked: list[tuple[Any, ...]] = []
        self.root = store.root

    def __call__(self, src: Path, outputs: dict[str, Path], name: str, placement: Any = None,
                 files: dict[str, str] | None = None, **extra: Any) -> dict[str, Any]:
        self.asked.append(("/".join(src.relative_to(self.root).parts[3:]), sorted(outputs), name, placement, files,
                           {k: v.name if isinstance(v, Path) else v for k, v in extra.items()}))
        directx = extra.get("flip_normal") or "normal_directx" in extra
        maps = {("normal_directx" if directx and m == "normal" else m) for m in MODEL_MAPS}
        maps |= {"orm"} & set(extra.get("maps", ()))
        result: dict[str, Any] = {"warnings": []}
        for fmt, folder in outputs.items():
            beside = sorted(maps - {"orm"} if fmt == "obj" else maps & set(extra.get("maps", ())) if fmt == "fbx" else ())
            made = [f"{name}.{fmt}", *([f"{name}.mtl"] if fmt == "obj" else []), *(f"{name}_{m}.png" for m in beside)]
            folder.mkdir(parents=True, exist_ok=True)
            for file in made:
                (folder / file).write_bytes(f"made {file}".encode())
            result[fmt] = {"files": made}
        return result

    def told(self) -> list[tuple[str, dict[str, Any]]]:
        """(name.format, the further keywords) of the calls since, and forget them."""
        asked, self.asked = self.asked, []
        return [(f"{name}.{'+'.join(formats)}", extra) for _src, formats, name, _placement, _files, extra in asked]


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    return store


@pytest.fixture
def converter(store: ProjectStore) -> Converter:
    return Converter(store)


@pytest.fixture
def exporter(store: ProjectStore, converter: Converter) -> exports.Exporter:
    return exports.Exporter(store, converter, lambda _fmt: None)


def _write_bake(root: Path, folder: str, directx: bool, basis: str, own: tuple[str, ...]) -> dict[str, Any]:
    """The files of a bake in the prop's folder `root` -> what project.json says of them."""
    maps = [*MAPS, *(["normal_directx"] if directx else [])]
    named = "normal_directx" if directx else "normal"
    files = {"projection.glb": "glTF", "projection.fbx": "FBX", "export/projection.obj": "mtllib projection.mtl\nv 1 0 0\n",
             "export/projection.mtl": f"newmtl projection\nmap_Kd ../maps/basecolor.png\nnorm ../maps/{named}.png\n",
             "bake.json": json.dumps({"settings": {"tangent_basis": basis}}), **{f"maps/{m}.png": f"own {m}" for m in maps}}
    for file, text in files.items():
        (root / folder / file).parent.mkdir(parents=True, exist_ok=True)
        (root / folder / file).write_bytes(text.encode())
    return {"glb": f"{folder}/projection.glb", "fbx": f"{folder}/projection.fbx" if "fbx" in own else None,
            "obj": f"{folder}/export/projection.obj" if "obj" in own else None,
            "maps": [{"id": m, "path": f"{folder}/maps/{m}.png"} for m in maps]}


def _prop(store: ProjectStore, name: str = "Crate", baked: bool = True, directx: bool = False, basis: str = "mikk",
          lod: bool = False, own: tuple[str, ...] = ("fbx", "obj")) -> str:
    """A prop with a 3D model and clean meshes, baked (with a LOD, if asked)."""
    pid = store.add_prop("P", name)["id"]
    root = store.prop_dir("P", pid)
    (root / "mesh").mkdir(parents=True, exist_ok=True)
    (root / "mesh" / "mesh.glb").write_bytes(b"glTF high")
    variants = []
    for size in (22, 4):
        low = f"retopo/{size}k/retopo.obj"
        (root / low).parent.mkdir(parents=True)
        (root / low).write_bytes(b"v 0 0 0\n")
        variants.append({"size": size, "obj": low, "stats": {"has_uv": True}})
    store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("P", pid, {"retopo": {"settings": {"sizes": [22, 4]}}, "projection": {"settings": {"lods": lod}}})
    store.apply_stage_patch("P", pid, "retopo", {"variants": variants, "method": DEFAULT_RETOPO_METHOD,
                                                 "source": "mesh/mesh.glb", "picked": 22})
    if baked:
        made = _write_bake(root, BAKE, directx, basis, own)
        store.apply_stage_patch("P", pid, "projection", {**made, "source_mesh": "mesh/mesh.glb", "stats": {},
                                                         "source_retopo": variants[0]["obj"], "stale": False})
        if lod:
            store.apply_stage_patch("P", pid, "projection", {"lods": [
                {**_write_bake(root, LOD, directx, basis, own), "size": 4, "of": made["glb"],
                 "source_retopo": variants[1]["obj"], "stats": {}}]})
    return pid


def _pick(store: ProjectStore, engine: str | None) -> None:
    assert store.patch_project("P", {"export": {"engine": engine}})["export"] == _export(engine)


def _export(engine: str | None) -> dict[str, Any]:
    """project.json "export" with that engine and nothing else picked."""
    return {"engine": engine, "collision": False, "high": True}


def _names(saved: exports.Saved) -> list[str]:
    return sorted(Path(file.replace("\\", "/")).name for file in saved.answer(False)["files"])


def _with(name: str, *endings: str) -> list[str]:
    return [f"{name}{ending}" if ending.startswith(".") else f"{name}_{ending}.png" for ending in endings]


def _text(store: ProjectStore, name: str, prop: str = "Crate") -> str:
    return (store.export_dir(store.get_project("P")) / prop / name).read_text(encoding="utf-8")


# ---- all formats: as ever -------------------------------------------------------------------------------------

@pytest.mark.parametrize("directx", [False, True])
@pytest.mark.parametrize("placement", [None, PLACED])
def test_without_an_engine_the_worker_is_asked_what_it_always_was(store: ProjectStore, converter: Converter,
                                                                  exporter: exports.Exporter, directx: bool,
                                                                  placement: Any) -> None:
    """The requests, the files and the caches' keys, written out as they were before there was a choice."""
    pid = _prop(store, directx=directx, lod=True, basis="per_vertex")
    store.patch_prop("P", pid, {"placement": placement})
    maps = [*MAPS, *(["normal_directx"] if directx else [])]
    saved = exporter.save_all("P")
    assert saved.warnings == []
    assert _names(saved) == sorted([
        *_with("H_Crate", ".glb", ".fbx", ".obj", ".mtl", *MODEL_MAPS),
        *_with("L_Crate", ".glb", ".fbx", ".obj", ".mtl", *maps),
        *_with("L_Crate_LOD1", ".glb", ".fbx", ".obj", ".mtl", *maps)])

    def bake(folder: str, name: str) -> tuple[Any, ...]:
        if placement is None:
            renamed = {f"maps/{m}.png": f"{name}_{m}.png" for m in maps}
            return f"{folder}/projection.fbx", ["fbx"], name, None, renamed, {}
        extra = {"normal_directx": "normal_directx.png"} if directx else {}
        return f"{folder}/projection.glb", ["fbx", "glb"], name, placement, {}, extra

    model = ("mesh/mesh.glb", ["fbx", "obj"] if placement is None else ["fbx", "glb", "obj"], "H_Crate", placement, {}, {})
    assert converter.asked == [bake(BAKE, "L_Crate"), bake(LOD, "L_Crate_LOD1"), model]

    root = store.prop_dir("P", pid)
    stat = (root / "mesh" / "mesh.glb").stat()
    key = {"file": "mesh/mesh.glb", "size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "name": "H_Crate", "version": 2,
           **({} if placement is None else {"placement": placement})}
    cache = root / exports.CACHE_FOLDER
    assert (cache / "mesh" / "fbx" / "source.json").read_text(encoding="utf-8") \
        == json.dumps({"source": key, "files": ["H_Crate.fbx"]})
    own = json.loads((cache / "projection" / "fbx" / "source.json").read_text(encoding="utf-8"))["source"]
    assert set(own) == {"file", "size", "mtime_ns", "name", "version", *(["files"] if placement is None else ["placement"]),
                        *(["normal_directx"] if directx and placement else [])}
    # The files kept by the save before are good for this one, and for each button
    converter.asked.clear()
    assert _names(exporter.save_all("P")) == _names(saved)
    for stage in exports.EXPORT_STAGES:
        for fmt in exports.EXPORT_FORMATS:
            exporter.save_prop("P", pid, stage, fmt)
    assert converter.asked == []


# ---- an engine's files ------------------------------------------------------------------------------------------

LOOSE = {"unreal": ("basecolor", "normal_directx", "orm", "height"),
         "unity": ("basecolor", "normal", "metallic", "roughness", "ao", "height")}


@pytest.mark.parametrize("engine", ["unreal", "unity"])
@pytest.mark.parametrize("directx", [False, True])
def test_unreal_and_unity_get_an_fbx_and_loose_maps(store: ProjectStore, converter: Converter,
                                                    exporter: exports.Exporter, engine: str, directx: bool) -> None:
    pid = _prop(store, directx=directx, lod=True)
    before = store.get_prop("P", pid)
    _pick(store, engine)
    saved = exporter.save_all("P")
    loose = LOOSE[engine]
    assert _names(saved) == sorted([*_with("L_Crate", ".fbx", *loose), *_with("L_Crate_LOD1", ".fbx", *loose),
                                    *_with("H_Crate", ".fbx", *(m for m in loose if m != "height"))])
    assert saved.warnings == [] and saved.props == 1
    assert store.get_prop("P", pid) == before, "a choice of the saving alone"

    fits = directx is (engine == "unreal")          # the bake's own FBX has the direction asked for
    model = {"unreal": {"flip_normal": True, "maps": UNREAL}, "unity": {"maps": UNITY}}[engine]
    bake = {} if fits or engine == "unity" else {"flip_normal": True, "maps": ["normal_directx"]}
    sources = [asked[0] for asked in converter.asked]
    own = "projection.fbx" if fits else "projection.glb"
    assert sources == [f"{BAKE}/{own}", f"{LOD}/{own}", "mesh/mesh.glb"]
    assert converter.told() == [("L_Crate.fbx", bake), ("L_Crate_LOD1.fbx", bake), ("H_Crate.fbx", model)]
    # The maps are the bake's own, painted or not; the one it lacks is the worker's
    normal = "normal_directx" if engine == "unreal" else "normal"
    assert _text(store, "L_Crate_basecolor.png") == "own basecolor"
    assert _text(store, f"L_Crate_{normal}.png") == (f"own {normal}" if directx or engine == "unity"
                                                     else "made L_Crate_normal_directx.png")
    exporter.save_all("P")
    assert converter.asked == [], "kept while nothing changes"


@pytest.mark.parametrize("engine", ["godot", "blender"])
def test_godot_and_blender_get_the_glb_alone(store: ProjectStore, converter: Converter, exporter: exports.Exporter,
                                             engine: str) -> None:
    pid = _prop(store, directx=True, lod=True)
    _pick(store, engine)
    assert _names(exporter.save_all("P")) == ["H_Crate.glb", "L_Crate.glb", "L_Crate_LOD1.glb"]
    assert converter.asked == []
    store.patch_prop("P", pid, {"placement": PLACED})
    assert _names(exporter.save_all("P")) == ["H_Crate.glb", "L_Crate.glb", "L_Crate_LOD1.glb"]


def test_switching_makes_the_kept_conversions_again_and_no_bake(store: ProjectStore, converter: Converter,
                                                                exporter: exports.Exporter) -> None:
    pid = _prop(store)
    before = store.get_prop("P", pid)
    for engine, asked in (("unreal", {"flip_normal": True, "maps": UNREAL}), ("unity", {"maps": UNITY}), (None, {})):
        _pick(store, engine)
        exporter.save_prop("P", pid, "mesh", "fbx")
        assert converter.told() == [("H_Crate.fbx", asked)]
    assert store.get_prop("P", pid) == before
    # What another engine's save left in the folder stays there
    assert {"H_Crate_orm.png", "H_Crate_metallic.png", "H_Crate_normal_directx.png"} \
        <= {f.name for f in (store.export_dir(store.get_project("P")) / "Crate").iterdir()}


@pytest.mark.parametrize("engine", [None, *engines.ENGINES])
def test_a_clean_mesh_alone_is_an_obj_for_every_engine(store: ProjectStore, exporter: exports.Exporter,
                                                       engine: str | None) -> None:
    _prop(store, baked=False)
    _pick(store, engine)
    assert "L_Crate_retopo.obj" in _names(exporter.save_all("P"))


@pytest.mark.parametrize("engine", [None, *engines.ENGINES])
@pytest.mark.parametrize("directx", [False, True])
def test_every_save_button_saves_the_format_it_names(store: ProjectStore, converter: Converter,
                                                     exporter: exports.Exporter, engine: str | None,
                                                     directx: bool) -> None:
    pid = _prop(store, directx=directx)
    maps = [*MAPS, *(["normal_directx"] if directx else [])]
    _pick(store, engine)

    def saved(stage: str, fmt: str) -> list[str]:
        one = exporter.save_prop("P", pid, stage, fmt)
        assert one.shown == f"{'L_' if stage == 'projection' else 'H_'}Crate.{fmt}"
        return _names(one)

    loose = LOOSE.get(engine or "", ())
    assert (saved("mesh", "glb"), saved("projection", "glb")) == (["H_Crate.glb"], ["L_Crate.glb"])
    assert converter.asked == []
    assert saved("projection", "fbx") == sorted(_with("L_Crate", ".fbx", *loose))
    assert saved("high", "fbx") == sorted(_with("H_Crate", ".fbx", *(m for m in loose if m != "height")))
    converter.asked.clear()

    turned = engine == "unreal" and not directx or engine == "unity" and directx
    extra = {"flip_normal": True} if engine == "unreal" else {}
    made = {*maps, "normal_directx"} if turned and engine == "unreal" else maps
    assert saved("projection", "obj") == sorted(_with("L_Crate", ".obj", ".mtl", *made)), "every map it always had"
    assert converter.told() == ([("L_Crate.obj", extra)] if turned else [])
    assert _text(store, "L_Crate_orm.png") == "own orm" and _text(store, "L_Crate_height.png") == "own height"
    if turned and not directx:
        assert _text(store, "L_Crate_normal_directx.png") == "made L_Crate_normal_directx.png"
    saved("high", "obj")
    assert converter.told() == [("H_Crate.obj", extra)]


def test_a_moved_prop_and_a_bake_without_the_formats_are_converted_for_the_engine(
        store: ProjectStore, converter: Converter, exporter: exports.Exporter) -> None:
    moved, bare = _prop(store, directx=True), _prop(store, "Lamp", own=())
    store.patch_prop("P", moved, {"placement": PLACED})
    _pick(store, "unreal")
    assert _names(exporter.save_prop("P", moved, "projection", "fbx")) == sorted(_with("L_Crate", ".fbx", *LOOSE["unreal"]))
    assert converter.told() == [("L_Crate.fbx", {"normal_directx": "normal_directx.png"})]
    exporter.save_prop("P", moved, "projection", "glb")
    exporter.save_prop("P", moved, "mesh", "glb")
    # ... a moved prop's GLB as ever, with the keywords it always had
    assert converter.told() == [("L_Crate.glb", {"normal_directx": "normal_directx.png"}), ("H_Crate.glb", {})]
    exporter.save_prop("P", bare, "projection", "obj")
    assert converter.told() == [("L_Lamp.obj", {"flip_normal": True})]
    _pick(store, "unity")
    exporter.save_prop("P", moved, "projection", "fbx")
    assert converter.told() == [("L_Crate.fbx", {})]
    assert _text(store, "L_Crate_normal.png") == "own normal"


def test_a_per_vertex_bake_is_saved_and_said_once(store: ProjectStore, exporter: exports.Exporter) -> None:
    pid = _prop(store, basis="per_vertex", lod=True)
    good = _prop(store, "Lamp")
    assert exporter.save_all("P").warnings == []
    for engine, name in engines.NAMES.items():
        _pick(store, engine)
        saved = exporter.save_all("P")
        (words,) = saved.warnings
        assert words.startswith("Crate: ") and "MikkTSpace" in words and "bake it again" in words and name in words
        assert any(file.endswith(f"L_Crate.{'glb' if engine in ('godot', 'blender') else 'fbx'}") for file in saved.files)
        assert exporter.save_prop("P", pid, "projection", "glb").warnings == [words]
        assert exporter.save_prop("P", pid, "mesh", "glb").warnings == []           # the high poly is no bake
        assert exporter.save_prop("P", good, "projection", "glb").warnings == []
    bake_json = store.prop_dir("P", pid) / BAKE / "bake.json"
    (store.prop_dir("P", pid) / LOD / "bake.json").unlink()
    for damaged in ("{", "[]", '{"settings": []}', "{}"):
        bake_json.write_text(damaged, encoding="utf-8")
        assert exporter.save_all("P").warnings == []


# ---- the choice ---------------------------------------------------------------------------------------------------

def test_the_choice_is_the_projects(store: ProjectStore, tmp_path: Path) -> None:
    assert store.get_project("P")["export"] == _export(None)
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        for engine in (*engines.ENGINES, None, "unreal"):
            answer = client.patch("/api/projects/P", json={"export": {"engine": engine}})
            assert answer.status_code == 200 and answer.json()["export"] == _export(engine)
        before = store.get_project("P")
        for wrong in ({"engine": "cry"}, {"engine": True}, {"engine": 0}, {"engine": ["unreal"]}, {"engine": {}},
                      {"engine": ""}, {"motor": "unreal"}, {"engine": "unity", "motor": None}, None, "unreal", ["engine"]):
            answer = client.patch("/api/projects/P", json={"export": wrong})
            assert answer.status_code == 400 and answer.json()["detail"], wrong
        assert "Unreal, Unity, Godot or Blender" in client.patch("/api/projects/P",
                                                                 json={"export": {"engine": "cry"}}).json()["detail"]
        assert store.get_project("P") == before
        # The rest of the project's settings and the choice leave each other alone; {} changes nothing
        assert client.patch("/api/projects/P", json={"ui": {"stage": "mesh"}, "export": {}}).json()["export"] \
            == _export("unreal")
        assert client.patch("/api/projects/P", json={"refine": {"faces": 300000}}).json()["export"] == _export("unreal")
    assert ProjectStore(store.root).get_project("P")["export"] == _export("unreal")
    store.create_project("Q")
    assert store.get_project("Q")["export"] == _export(None), "each project starts with all formats"


def test_asking_for_the_choice_is_no_change(store: ProjectStore) -> None:
    """The page asks so whenever its window gets the focus: the project keeps its date and its backup."""
    _pick(store, "unity")
    _pick(store, "godot")
    folder = store.project_dir("P")
    kept = {name: (folder / name).read_bytes() for name in (projects.PROJECT_FILE, projects.PROJECT_BACKUP)}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(projects, "now_iso", lambda: "2099-01-01T00:00:00")
        assert store.patch_project("P", {"export": {}})["export"] == _export("godot")
        assert {name: (folder / name).read_bytes() for name in kept} == kept
        assert store.patch_project("P", {"export": {"engine": None}})["updated"] == "2099-01-01T00:00:00"
    with pytest.raises(projects.ProjectError):
        store.patch_project("Nowhere", {"export": {}})


def test_one_saving_can_name_what_it_is_for(store: ProjectStore, tmp_path: Path) -> None:
    """The Export page saves prop by prop: all for the engine it began with, whatever another tab picks meanwhile."""
    first, second = _prop(store, "Crate"), _prop(store, "Lamp")
    _pick(store, "godot")
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        def saved(**body: Any) -> list[str]:
            answer = client.post("/api/projects/P/export-all", json=body)
            assert answer.status_code == 200, answer.text
            return sorted(Path(file.replace("\\", "/")).name for file in answer.json()["files"])

        app.state.hub.exporter = exports.Exporter(store, Converter(store), lambda _fmt: None)
        assert saved(props=[first], export={"engine": "godot"}) == ["H_Crate.glb", "L_Crate.glb"]
        _pick(store, "blender")
        assert "L_Lamp.fbx" in saved(props=[second], export={"engine": "unreal"})
        assert "L_Lamp.glb" not in saved(props=[second], export={"engine": "unreal"})
        assert saved(props=[second], export={}) == saved(props=[second]) == ["H_Lamp.glb", "L_Lamp.glb"]
        assert store.get_project("P")["export"] == _export("blender")
        for wrong in ({"engine": "cry"}, {"motor": None}, "unreal", ["engine"]):
            answer = client.post("/api/projects/P/export-all", json={"props": [first], "export": wrong})
            assert answer.status_code == 400 and "Unreal, Unity, Godot or Blender" in answer.json()["detail"], wrong


@pytest.mark.parametrize("kept", [None, "unity", [], {}, {"engine": "cry"}, {"engine": ["unreal"]}, {"engine": 3},
                                  {"collision": 1}])
def test_an_older_or_hand_edited_project_is_for_all_formats(store: ProjectStore, kept: Any) -> None:
    file = store.project_dir("P") / projects.PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    data.pop("export", None)
    if kept is not None:
        data["export"] = kept
    file.write_text(json.dumps(data), encoding="utf-8")
    assert store.get_project("P")["export"] == _export(None)
    assert engines.what(store.get_project("P")["export"]) == engines.Save()
    assert engines.export_settings({"engine": "godot", "later": 1}) == _export("godot")


def test_the_choice_survives_a_backup(store: ProjectStore, tmp_path: Path) -> None:
    _prop(store)
    _pick(store, "unity")
    made = projectzip.pack(store, "P", Transfer("backup", "P"))
    other = ProjectStore(tmp_path / "other", tmp_path / "other_exports")
    projectzip.unpack(other, Path(made["path"]), Transfer("open"))
    assert other.get_project("P")["export"] == _export("unity")


# ---- "Also save the high poly" ------------------------------------------------------------------------------------

def test_without_the_high_poly_a_baked_prop_saves_its_low_poly_alone(store: ProjectStore,
                                                                      exporter: exports.Exporter) -> None:
    _prop(store, "Crate", lod=True)
    _prop(store, "Plain", baked=False)                  # no bake: it keeps its H_ files, never nothing
    assert store.patch_project("P", {"export": {"engine": "godot", "high": False}})["export"]["high"] is False
    assert _names(exporter.save_all("P")) == ["H_Plain.glb", "L_Crate.glb", "L_Crate_LOD1.glb", "L_Plain_retopo.obj"]
    assert _names(exporter.save_all("P", export={"high": True})) \
        == ["H_Crate.glb", "H_Plain.glb", "L_Crate.glb", "L_Crate_LOD1.glb", "L_Plain_retopo.obj"]
    exporter.save_all("P")
    kept = store.export_dir(store.get_project("P")) / "Crate" / "H_Crate.glb"
    assert kept.is_file(), "an H_ file of an earlier save is not deleted"


def test_a_bake_that_cannot_be_saved_leaves_the_high_poly(store: ProjectStore, converter: Converter) -> None:
    """The bake has no FBX of its own, and the program that makes one is missing."""
    def can_convert(fmt: str) -> None:
        raise projects.ProjectError(f"No {fmt} here.", 409)

    _prop(store, own=())
    store.patch_project("P", {"export": {"high": False}})
    saved = exports.Exporter(store, converter, can_convert).save_all("P")
    assert "H_Crate.glb" in _names(saved) and saved.warnings


def test_one_prop_asked_for_alone_is_named_as_in_a_saving_of_all(store: ProjectStore,
                                                                  exporter: exports.Exporter) -> None:
    _prop(store, "Barrel")
    second = _prop(store, "Barrel")
    _pick(store, "godot")
    saved = exporter.save_all("P", [second])
    assert _names(saved) == ["H_Barrel_2.glb", "L_Barrel_2.glb"]
    assert all(file.startswith("Barrel_2") for file in saved.files)


def test_an_older_project_saves_the_high_poly_and_a_backup_keeps_the_switch(store: ProjectStore,
                                                                            tmp_path: Path) -> None:
    file = store.project_dir("P") / projects.PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    data["export"] = {"engine": "unity", "collision": False}
    file.write_text(json.dumps(data), encoding="utf-8")
    assert store.get_project("P")["export"]["high"] is True
    assert engines.what(store.get_project("P")["export"]).high
    for wrong in (0, None, "no"):
        with pytest.raises(projects.ProjectError):
            store.patch_project("P", {"export": {"high": wrong}})
    _prop(store)
    store.patch_project("P", {"export": {"high": False}})
    made = projectzip.pack(store, "P", Transfer("backup", "P"))
    other = ProjectStore(tmp_path / "other", tmp_path / "other_exports")
    projectzip.unpack(other, Path(made["path"]), Transfer("open"))
    assert other.get_project("P")["export"]["high"] is False
