"""Omni-Texture on models it did not make (launchers/omnitexture_model.py): an imported model keeps its UVs and its
texture's size, so offset or tiled UVs are painted as the texture's REPEAT wrap reads them, and what cannot be painted
is refused in words the artist can act on. Instant Meshes venv."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

import omnitexture_worker as w
import test_omnitexture_worker as boxes
from spellbake import BakeError, glb
from test_omnitexture_worker import FACES, RES, SIZE, centre_texels, island, lens_at_front, solid

RED = (255, 0, 0)


def moved_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str,
              uvs: dict[str, tuple[float, float, float, float]]) -> w.Prop:
    """The box loaded, its faces `uvs` given those UV rectangles instead of their islands."""
    places = {list(FACES).index(face): rect for face, rect in uvs.items()}
    with monkeypatch.context() as patched:
        patched.setattr(boxes, "island", lambda i: places.get(i, island(i)))
        model = boxes.box(tmp_path / f"{name}.glb")
    work = tmp_path / name
    work.mkdir()
    return w.Prop(model, work, SIZE)


def offset(face: str, du: float, dv: float) -> tuple[float, float, float, float]:
    u0, v0, u1, v1 = island(list(FACES).index(face))
    return u0 + du, v0 + dv, u1 + du, v1 + dv


@pytest.mark.parametrize("faces", [list(FACES), ["+Z"]], ids=["every island", "the front's alone"])
def test_uvs_a_tile_away_are_painted_where_the_texture_wraps_to(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                faces: list[str]) -> None:
    """Offset UVs look right in the viewer (REPEAT), so they must be painted as if they lay in the texture."""
    plain = moved_box(tmp_path, monkeypatch, "plain", {})
    moved = moved_box(tmp_path, monkeypatch, "moved", {face: offset(face, 2.0, -1.0) for face in faces})
    try:
        assert np.array_equal(moved.texel, plain.texel)
        assert np.abs(moved.point - plain.point).max() < 1e-5
        ours, theirs = moved.sight(0), plain.sight(0)
        assert np.array_equal(ours.texel, theirs.texel), "a view reads the same texels"
        red = solid(tmp_path / "red.png", RED)
        assert moved.project(0, red, agree=False)["painted"] == plain.project(0, red, agree=False)["painted"] > 0
        assert np.array_equal(moved.paint, plain.paint)
        assert (moved.paint[centre_texels(moved, "+Z")] == RED).all()
    finally:
        plain.close()
        moved.close()


def test_a_repaint_shows_an_offset_models_texture_as_it_wraps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plain = moved_box(tmp_path, monkeypatch, "plain", {})
    moved = moved_box(tmp_path, monkeypatch, "moved", {face: offset(face, -1.0, -1.0) for face in FACES})
    try:
        noise = np.random.default_rng(3).integers(0, 256, (RES * RES, 3), np.uint8)
        answers: list[dict[str, Any]] = []
        for prop in (plain, moved):
            prop.paint[:] = noise
            answers.append(prop.look(lens_at_front(prop, centre_texels(prop, "+Z"), prop.work)[0]))
        first, second = (np.asarray(Image.open(a["viewport"]).convert("RGB"), int) for a in answers)
        assert answers[0]["seen"] == answers[1]["seen"] and answers[0]["masked"] == answers[1]["masked"]
        assert np.abs(first - second).max() <= 1
    finally:
        plain.close()
        moved.close()


@pytest.mark.parametrize("rect", [(-3.0, -3.0, -1.0, -1.0), (-0.5, -0.5, 0.5, 0.5)],
                         ids=["2 x 2 tiles outside the map", "one island across four tiles"])
def test_a_face_that_crosses_tiles_covers_all_of_the_texture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                             rect: tuple) -> None:
    tiled = moved_box(tmp_path, monkeypatch, "tiled", {"+Z": rect})
    try:
        assert len(tiled.texel) == RES * RES
        front = boxes.SPIN @ np.array((0.0, 0.0, 1.0))
        assert np.abs(tiled.point @ front - 1.0).max() < 1e-5, "the first faces over a texel stand for it"
        assert tiled.project(0, solid(tmp_path / "red.png", RED), agree=False)["painted"] > 0.9 * RES * RES
    finally:
        tiled.close()


@pytest.mark.parametrize("away", [0.0, 2.0], ids=["the rest in the texture", "the rest two tiles away"])
def test_a_part_that_repeats_the_texture_very_often_leaves_the_rest_paintable(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, away: float) -> None:
    """A trim or a floor tiled 100 times: too much to raster tile by tile, so its first tile alone is."""
    plain = moved_box(tmp_path, monkeypatch, "plain", {})
    tiled = moved_box(tmp_path, monkeypatch, "tiled", {
        **{face: offset(face, away, 0.0) for face in FACES}, "-Z": (away, 0.0, away + 100.0, 0.02)})
    try:
        assert np.isin(centre_texels(plain, "+Z"), tiled.texel).all()
        assert tiled.project(0, solid(tmp_path / "red.png", RED), agree=False)["painted"] > 0
    finally:
        plain.close()
        tiled.close()


def test_a_model_that_repeats_too_often_as_a_whole_is_still_painted(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    tiled = moved_box(tmp_path, monkeypatch, "tiled", {face: (1.0, 1.0, 6.0, 6.0) for face in FACES})
    try:
        assert tiled.project(0, solid(tmp_path / "red.png", RED), agree=False)["painted"] > 0
    finally:
        tiled.close()


def test_uvs_without_any_area_are_refused_in_plain_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(BakeError, match="cover none of its colour texture"):
        moved_box(tmp_path, monkeypatch, "refused", {face: (0.5, 0.5, 0.5, 0.5) for face in FACES}).close()


def test_a_colour_texture_that_is_not_square_is_named_with_a_remedy(tmp_path: Path) -> None:
    model = boxes.box(tmp_path / "box.glb")
    wide = tmp_path / "wide.png"
    Image.new("RGB", (RES * 2, RES), boxes.GREY).save(wide)
    model.write_bytes(glb.set_base_color_image(model.read_bytes(), wide.read_bytes()))
    with pytest.raises(BakeError, match=rf"{RES * 2} x {RES}.*Resize it to a square and import the model again"):
        w.Prop(model, tmp_path, SIZE).close()
