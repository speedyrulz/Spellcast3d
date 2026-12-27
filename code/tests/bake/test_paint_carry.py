"""The artist's painting kept when a prop is baked again (launchers/paint_carry.py, through bake_worker.py as Instant
Meshes runs it): the real baker on a small box whose six sides have a UV island each. Strokes are saved into the bake by
the same worker the hub saves them with (export_worker.py)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

import bake_worker
import export_worker
import paint_carry
from spellbake import glb
from spellbake.sampling import srgb_to_linear
from test_export import _box, _png
from test_fbx import _contents
from test_glb import image_bytes, parse, validate

SLOTS = {"basecolor": "baseColorTexture", "orm": "metallicRoughnessTexture", "normal": "normalTexture",
         "emissive": "emissiveTexture"}
RED = (200, 40, 40)


def _model(folder: Path, name: str = "high", colour: Any = (90, 120, 60), glow: float = 2.0,
           orm: tuple[int, int, int] = (255, 180, 30)) -> Path:
    """The high poly: one colour (or a picture), rough and a little metallic, glowing `glow` times a half grey."""
    positions, normals, uvs, faces = _box()
    picture = np.tile(np.array(colour, np.uint8), (8, 8, 1)) if np.ndim(colour) == 1 else np.asarray(colour)
    material = glb.Material(
        name="Box", base_color=glb.Texture(_png(picture), "basecolor"),
        metallic_roughness=glb.Texture(_png(np.tile(np.array(orm, np.uint8), (8, 8, 1))), "orm"), metallic_factor=1.0, roughness_factor=1.0,
        emissive=glb.Texture(_png(np.full((8, 8, 3), 188, np.uint8)), "emissive") if glow else None,
        emissive_factor=(glow,) * 3)
    file = folder / f"{name}.glb"
    glb.write_glb(file, [glb.Primitive(positions, normals, faces, uvs)], [material], name="box")
    return file


def _low(folder: Path, name: str = "low", squeeze: float = 1.0) -> Path:
    """The clean mesh: the same box, its UVs `squeeze` times as wide."""
    positions, _normals, uvs, faces = _box()
    lines = [f"v {x} {y} {z}" for x, y, z in positions] + [f"vt {squeeze * u + 0.02} {v + 0.02}" for u, v in uvs]
    lines += ["f " + " ".join(f"{k + 1}/{k + 1}" for k in face) for face in faces]
    file = folder / f"{name}.obj"
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return file


class Prop:
    """A prop's projection folder, baked and painted as the hub does it."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.out = folder, folder / "projection"
        self.high, self.low = _model(folder), _low(folder)
        self.lines: list[dict[str, Any]] = []

    def dir(self, number: int) -> Path:
        return self.out / f"bake_{number:03d}"

    def bake(self, number: int, painting: dict[str, Any] | None = None, **settings: Any) -> dict[str, Any]:
        """One bake -> the worker's last line."""
        tmp = self.out / f"bake_{number:03d}.tmp"
        tmp.mkdir(parents=True)
        request = {"cmd": "bake", "high": str(self.high), "low": str(self.low), "out_dir": str(tmp),
                   "final_dir": str(self.dir(number)), "threads": 2,
                   "settings": {"texture_size": 512, "quality": 1, "ao": False, "repack_uvs": False, **settings}}
        if painting is not None:
            request["painting"] = {"from": str(self.dir(number - 1)), **painting}
        (tmp / "request.json").write_text(json.dumps(request), encoding="utf-8")
        stdout = io.StringIO()
        code = bake_worker.main([str(tmp / "request.json")], stdout)
        self.lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
        assert (code == 0) is ("result" in self.lines[-1])
        assert not tmp.exists() and self.dir(number).exists() is (code == 0)
        return self.lines[-1]

    def again(self, number: int, *kinds: str, or_replace: bool = False, **settings: Any) -> dict[str, Any]:
        """Baked again with the painting on `kinds` to be kept -> what the worker says of it."""
        last = self.bake(number, {"maps": self.known(number - 1, *kinds), "or_replace": or_replace}, **settings)
        assert "result" in last, last
        return last["result"]["painting"]

    def known(self, number: int, *kinds: str) -> dict[str, Any]:
        return {kind: hashlib.sha256((self.dir(number) / "maps" / f"{kind}.unpainted.png").read_bytes()).hexdigest()
                for kind in kinds}

    def map(self, number: int, name: str = "basecolor") -> np.ndarray:
        with Image.open(self.dir(number) / "maps" / f"{name}.png") as image:
            return np.asarray(image)

    def paint(self, number: int, kind: str, *strokes: tuple[Any, Any]) -> np.ndarray:
        """`strokes` ((rows, columns[, channel]), colour) on the bake's map -> the map as painted."""
        pixels = self.map(number, kind)
        rgba = np.concatenate([pixels[..., :3], pixels[..., 3:] if pixels.shape[2] == 4
                               else np.full((*pixels.shape[:2], 1), 255, np.uint8)], -1)
        for where, colour in strokes:
            rgba[where if len(where) == 3 else (*where, slice(0, 3))] = colour
        raw = self.folder / "paint.rgba"
        rgba.tofile(raw)
        request = self.folder / "paint.json"
        request.write_text(json.dumps({
            "cmd": "repaint", "dir": str(self.dir(number)), "rgba": str(raw), "width": rgba.shape[1],
            "height": rgba.shape[0], "map": kind,
            "unpainted": str(self.dir(number) / "maps" / f"{kind}.unpainted.png")}), encoding="utf-8")
        stdout = io.StringIO()
        assert export_worker.main([str(request)], stdout) == 0, stdout.getvalue()
        return self.map(number, kind)

    def shown(self, number: int, kind: str) -> bytes:
        """The PNG of the map `kind` in the bake's GLB."""
        document, binary = parse(self.dir(number) / "projection.glb")
        material = document["materials"][0]
        slot = {**material, **material["pbrMetallicRoughness"]}[SLOTS[kind]]
        return image_bytes(document, binary, slot["index"])


@pytest.fixture
def prop(tmp_path: Path) -> Prop:
    prop = Prop(tmp_path)
    assert "result" in prop.bake(1)
    return prop


STROKE = np.s_[300:340, 40:120]


def _files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


# ---- kept -------------------------------------------------------------------------------------------------

def test_every_painted_map_goes_onto_a_bake_of_new_colours_and_into_all_its_files(prop: Prop) -> None:
    painted = {"basecolor": prop.paint(1, "basecolor", (STROKE, RED)),
               "orm": prop.paint(1, "orm", ((*STROKE, 1), 12)),
               "normal": prop.paint(1, "normal", (STROKE, (180, 128, 220))),
               "emissive": prop.paint(1, "emissive", (STROKE, (250, 10, 10)))}
    old = _files(prop.dir(1))
    prop.high = _model(prop.folder, "new", colour=(40, 60, 200))
    info = prop.again(2, *painted, normal_y="directx")
    assert _files(prop.dir(1)) == old, "the painted bake itself is only read"
    assert set(info["maps"]) == set(painted) and info["lost"] == [] and info["changed"] is True
    assert info["dimmed"] is False
    plain = Prop(_folder(prop.folder, "plain"))
    plain.high = prop.high
    plain.bake(1, normal_y="directx")
    for kind, before in painted.items():
        now, own = prop.map(2, kind), prop.map(2, f"{kind}.unpainted")
        assert np.array_equal(own, plain.map(1, kind)), "its own map is the bake as it was made"
        assert np.array_equal(now[STROKE], before[STROKE])
        outside = np.ones(now.shape[:2], bool)
        outside[STROKE] = False
        assert np.array_equal(now[outside], own[outside])
        assert prop.shown(2, kind) == (prop.dir(2) / "maps" / f"{kind}.png").read_bytes()
        assert info["maps"] == prop.known(2, *painted)
    assert np.array_equal(prop.map(2, "roughness"), prop.map(2, "orm")[..., 1])
    assert np.array_equal(prop.map(2, "metallic"), prop.map(2, "orm")[..., 2])
    directx, normal = prop.map(2, "normal_directx"), prop.map(2, "normal")
    assert np.array_equal(directx[..., 1], 255 - normal[..., 1]) and np.array_equal(directx[..., 0], normal[..., 0])
    embedded = _contents(prop.dir(2) / "projection.fbx")
    for key, file in (("basecolor", "basecolor"), ("roughness", "roughness"), ("normal", "normal_directx"),
                      ("emissive", "emissive")):
        assert embedded[key] == (prop.dir(2) / "maps" / f"{file}.png").read_bytes(), key
    validate(prop.dir(2) / "projection.glb")
    # The progress only grows, the painting's part at the end of it.
    shares = [line["progress"] for line in prop.lines[:-1]]
    assert shares == sorted(shares) and shares[-1] == 1.0
    assert not list(prop.dir(2).rglob("*.tmp"))


def _folder(parent: Path, name: str) -> Path:
    (parent / name).mkdir()
    return parent / name


def test_a_bake_after_the_next_keeps_it_too_and_the_same_colours_give_no_warning(prop: Prop) -> None:
    painted = prop.paint(1, "basecolor", (STROKE, RED))
    assert prop.again(2, "basecolor", quality=2)["changed"] is False
    more = prop.paint(2, "basecolor", (np.s_[350:380, 60:90], (10, 200, 10)))
    prop.again(3, "basecolor")
    now = prop.map(3)
    assert np.array_equal(now[STROKE], painted[STROKE]) and np.array_equal(now[350:380, 60:90], more[350:380, 60:90])
    assert np.array_equal(now, prop.map(2)), "nothing else changed: the same bake, the same painting"


def test_roughness_painted_leaves_the_new_metallic_alone(prop: Prop) -> None:
    prop.paint(1, "orm", ((*STROKE, 1), 12))
    prop.high = _model(prop.folder, "new", orm=(255, 90, 220))
    prop.again(2, "orm", ao=True)
    orm, own = prop.map(2, "orm"), prop.map(2, "orm.unpainted")
    assert (own[310, 50] == (255, 90, 220)).all()
    assert (orm[..., 1][STROKE] == 12).all()
    assert np.array_equal(orm[..., 0], own[..., 0]) and np.array_equal(orm[..., 2], own[..., 2])
    assert np.array_equal(prop.map(2, "ao"), orm[..., 0])


def test_the_alpha_is_the_new_bakes(tmp_path: Path) -> None:
    prop = Prop(tmp_path)
    see_through = np.full((8, 8, 4), 200, np.uint8)
    prop.high = _model(tmp_path, colour=see_through)
    prop.bake(1)
    prop.paint(1, "basecolor", (STROKE, RED))
    if prop.map(1).shape[2] == 4:
        see_through[..., 3] = 120
    prop.high = _model(tmp_path, colour=see_through)
    prop.again(2, "basecolor")
    now, own = prop.map(2), prop.map(2, "basecolor.unpainted")
    assert now.shape == own.shape and np.array_equal(now[..., 3:], own[..., 3:])
    assert (now[STROKE][..., :3] == RED).all()
    # And from a map with alpha onto one without.
    prop.high = _model(tmp_path, colour=(200, 200, 200))
    prop.again(3, "basecolor")
    assert prop.map(3).shape[2] == 3 and (prop.map(3)[STROKE] == RED).all()


@pytest.mark.parametrize("glow, dimmed", [(4.0, False), (1.0, True)])
def test_painted_glow_shines_as_bright_on_a_bake_of_another_strength(prop: Prop, glow: float, dimmed: bool) -> None:
    faint, bright = np.s_[300:320, 40:120], np.s_[320:340, 40:120]
    prop.paint(1, "emissive", (faint, (90, 40, 20)), (bright, (255, 120, 60)))
    strength = [paint_carry._Model((prop.dir(1) / "projection.glb").read_bytes()).glow]
    prop.high = _model(prop.folder, "new", glow=glow)
    info = prop.again(2, "emissive")
    strength.append(paint_carry._Model((prop.dir(2) / "projection.glb").read_bytes()).glow)
    assert strength[0] != strength[1] or glow == 1.0
    light = [srgb_to_linear(prop.map(n, "emissive")) * strength[n - 1] for n in (1, 2)]
    assert np.abs(light[0][faint] - light[1][faint]).max() < 0.02
    assert info["dimmed"] is (strength[0] / strength[1] > 1.005) and (dimmed or not info["dimmed"])


# ---- another size -----------------------------------------------------------------------------------------

def test_a_larger_bake_and_back_keeps_the_strokes_without_a_halo(prop: Prop) -> None:
    down, across = np.mgrid[0:30, 0:40]
    shaded = np.stack([40 + 6 * down, 250 - 5 * across, 60 + 3 * down + 2 * across], -1)
    painted = prop.paint(1, "basecolor", (STROKE, RED), (np.s_[400:430, 60:100], shaded),
                         (np.s_[511:, 0:9], (1, 2, 3)), (np.s_[0:3, 505:], (250, 250, 250)))
    prop.high = _model(prop.folder, "new", colour=(250, 250, 250))
    assert prop.again(2, "basecolor", texture_size=1024)["changed"] is True
    large, own = prop.map(2), prop.map(2, "basecolor.unpainted")
    assert large.shape[:2] == (1024, 1024) and (large[600:680, 80:240] == RED).all(), "the edge of the stroke too"
    mask = (painted != prop.map(1, "basecolor.unpainted")).any(-1).repeat(2, 0).repeat(2, 1)
    assert np.array_equal(large[~mask], own[~mask]), "nothing beside the strokes"
    prop.again(3, "basecolor", texture_size=512)
    small = prop.map(3)
    mask = mask[::2, ::2]
    error = np.abs(small.astype(int) - painted)[mask]
    assert (small[STROKE] == RED).all() and np.percentile(error, 95) <= 2
    assert np.array_equal(small[~mask], prop.map(3, "basecolor.unpainted")[~mask])


def test_half_painted_pixels_of_a_smaller_bake_mix_paint_and_bake_in_linear_light(prop: Prop) -> None:
    prop.again(2, texture_size=1024)
    prop.paint(2, "basecolor", (np.s_[601:641, 81:121], RED))       # half a pixel off the smaller map's
    prop.again(3, "basecolor", texture_size=512)
    now, own = prop.map(3), prop.map(3, "basecolor.unpainted")
    assert (now[302:320, 42:60] == RED).all()
    light = srgb_to_linear(np.array(RED)) / 2 + srgb_to_linear(own[300, 50]) / 2
    assert np.abs(srgb_to_linear(now[300, 50]) - light).max() < 0.01
    assert np.array_equal(now[299, 40:60], own[299, 40:60])


@pytest.mark.slow
def test_repacked_uvs_fit_from_2048_up_and_not_below(prop: Prop) -> None:
    prop.bake(2, repack_uvs=True, texture_size=2048)
    prop.paint(2, "basecolor", (np.s_[:, 900:1000], RED))
    assert prop.again(3, "basecolor", repack_uvs=True, texture_size=4096)["lost"] == []
    assert (prop.map(3)[:, 1800:2000] == RED).all()
    # A smaller texture gets a layout of its own, wider gaps between the islands.
    last = prop.bake(4, {"maps": prop.known(3, "basecolor"), "or_replace": False}, repack_uvs=True, texture_size=1024)
    assert last["kind"] == "user" and "UVs" in last["error"]


# ---- not kept: never guessed, and nothing replaced ----------------------------------------------------------

def _refused(prop: Prop, words: str, maps: dict[str, Any], number: int = 2, **settings: Any) -> None:
    old = _files(prop.dir(number - 1))
    last = prop.bake(number, {"maps": maps, "or_replace": False}, **settings)
    assert last["kind"] == "user" and words in last["error"], last
    assert _files(prop.dir(number - 1)) == old


def test_a_clean_mesh_made_again_under_its_name_is_noticed(prop: Prop) -> None:
    prop.paint(1, "basecolor", (STROKE, RED))
    prop.low = _low(prop.folder, squeeze=0.9)
    _refused(prop, "UVs", prop.known(1, "basecolor"))
    info = prop.again(2, "basecolor", or_replace=True)
    assert info["maps"] == {} and len(info["lost"]) == 1
    assert not list((prop.dir(2) / "maps").glob("*.unpainted.png"))
    assert not (prop.map(2)[STROKE] == RED).all()


@pytest.mark.parametrize("harm, words", [
    ("missing", "no copy"), ("unknown", "no copy"), ("damaged", "damaged"), ("changed", "changed"),
    ("another size", "damaged"), ("map damaged", "missing or damaged"), ("map missing", "missing or damaged")])
def test_a_painting_that_cannot_be_told_from_the_bake_is_not_guessed(prop: Prop, harm: str, words: str) -> None:
    prop.paint(1, "basecolor", (STROKE, RED))
    prop.paint(1, "normal", (STROKE, (180, 128, 220)))
    known = prop.known(1, "basecolor", "normal")
    maps = prop.dir(1) / "maps"
    copy, own = maps / "basecolor.unpainted.png", maps / "basecolor.png"
    if harm in ("missing", "unknown"):
        known["basecolor"] = False if harm == "unknown" else None
        copy.unlink()
    elif harm == "damaged":
        copy.write_bytes(copy.read_bytes()[:-400])
        known["basecolor"] = None           # (an older version's painting: its copy has no recorded sum)
    elif harm == "changed":
        shutil.copy(own, copy)              # the painting would be gone without a word
    elif harm == "another size":
        Image.new("RGB", (256, 256)).save(copy)
        known["basecolor"] = None
    elif harm == "map damaged":
        own.write_bytes(own.read_bytes()[:-400])
    else:
        own.unlink()
    _refused(prop, words, known)
    last = prop.bake(2, {"maps": known, "or_replace": True})
    info = last["result"]["painting"]
    assert set(info["maps"]) == {"normal"} and len(info["lost"]) == 1, "what fits is kept"
    assert (prop.map(2, "normal")[STROKE] == (180, 128, 220)).all()


def test_strokes_the_project_never_heard_of_are_found_by_their_copy(prop: Prop) -> None:
    # (the hub stopped after the files were written and before project.json was)
    prop.paint(1, "basecolor", (STROKE, RED))
    assert set(prop.again(2)["maps"]) == {"basecolor"} and (prop.map(2)[STROKE] == RED).all()


def test_a_painting_taken_off_again_leaves_a_plain_bake(prop: Prop) -> None:
    own = prop.map(1)
    prop.paint(1, "basecolor", (STROKE, RED))
    prop.paint(1, "basecolor", (np.s_[:, :], own[..., :3]))
    prop.low = _low(prop.folder, squeeze=0.9)       # and nothing to fit
    assert prop.again(2, "basecolor") == {"maps": {}, "lost": [], "changed": False, "dimmed": False}


def test_a_painted_normal_map_needs_the_same_edges_and_tangents(prop: Prop) -> None:
    prop.paint(1, "basecolor", (STROKE, RED))
    assert prop.again(2, "basecolor", tangent_basis="per_vertex", hard_edge_angle=-1)["lost"] == []
    prop.paint(2, "normal", (STROKE, (180, 128, 220)))
    known = prop.known(2, "basecolor", "normal")
    _refused(prop, "tangents", known, 3, tangent_basis="mikk", hard_edge_angle=-1)
    _refused(prop, "edges", known, 3, tangent_basis="per_vertex", hard_edge_angle=0)
    assert prop.again(3, "basecolor", "normal", tangent_basis="per_vertex", hard_edge_angle=-1)["lost"] == []


def test_painted_ao_is_not_lost_on_a_bake_without_it(prop: Prop) -> None:
    prop.again(2, ao=True)
    prop.paint(2, "orm", ((*STROKE, 1), 12))
    assert prop.again(3, "orm")["lost"] == [], "roughness alone does not need it"
    prop.again(4, "orm", ao=True)
    prop.paint(4, "orm", ((*STROKE, 0), 77))
    _refused(prop, "ambient occlusion", prop.known(4, "orm"), 5)
    assert len(prop.again(5, "orm", or_replace=True)["lost"]) == 1
    assert (prop.map(5, "orm")[STROKE] == (255, 12, prop.map(5, "orm.unpainted")[310, 50, 2])).all()


def test_painted_glow_on_a_bake_without_a_glow_map(prop: Prop) -> None:
    prop.paint(1, "emissive", (STROKE, RED))
    prop.high = _model(prop.folder, "dark", glow=0.0)
    _refused(prop, "no emissive map", prop.known(1, "emissive"))


@pytest.mark.parametrize("fault", ["disk full", "cancelled", "memory"])
def test_a_fault_while_the_painting_is_put_on_leaves_the_painted_bake_alone(
        prop: Prop, fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    prop.paint(1, "basecolor", (STROKE, RED))
    prop.paint(1, "orm", ((*STROKE, 1), 12))
    old = _files(prop.dir(1))
    real, calls = paint_carry._bake_maps, []

    def failing(maps: Path, *args: Any) -> Any:
        calls.append(maps)
        if len(calls) == 2:                 # the first map is on, the second is not
            if fault == "cancelled":
                (maps.parent / bake_worker.CANCEL_FILE).write_text("", encoding="utf-8")
            else:
                raise MemoryError if fault == "memory" else OSError(28, "No space left on device")
        return real(maps, *args)

    monkeypatch.setattr(paint_carry, "_bake_maps", failing)
    last = prop.bake(2, {"maps": prop.known(1, "basecolor", "orm"), "or_replace": True})
    assert last["kind"] == {"disk full": "internal", "cancelled": "cancelled", "memory": "user"}[fault], last
    assert [p.name for p in prop.out.iterdir()] == ["bake_001"] and _files(prop.dir(1)) == old
