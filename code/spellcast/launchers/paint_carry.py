"""The artist's painting of one bake, put onto the next bake of the same prop (bake_worker.py, between the bake and the
moment its folder counts as finished).

The painting is what differs between a map of the old bake (maps/<map>.png) and the copy kept of it before it was first
painted (maps/<map>.unpainted.png; projects.py unpainted_name). It fits another bake only where both have the same UVs
at every corner of every triangle: that is read from the two GLBs, never told from the settings (a clean mesh can be
made again under its old name). A painting on the normal map needs the same normals and tangents besides.

What was painted is copied, the difference is not added: on new colours an opaque stroke stays the colour it was painted
in. Another texture size (they are powers of two) averages or enlarges the painted pixels alone, in linear light for
colours, so no edge of a stroke takes a halo from what lies beside it. The work is done tile by tile: a 4096 px map in
floats would take gigabytes.

The new bake is changed in place, so this must run before its folder gets its final name. Every file that shows a
painted map follows it as when a stroke is saved (export_worker.py), and the new bake's own maps are kept beside the
painted ones: the painting can be put onto the bake after it in the same way.
"""

from __future__ import annotations

import hashlib
import json
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from export_worker import PAINTED_MAPS, _bake_maps, _fbx_with_maps, _png
from spellbake import BakeError, glb, replace_files
from spellbake.bake import BakeCancelled
from spellbake.sampling import linear_to_srgb8, srgb_to_linear, unorm8

TILE = 512                              # of the larger map, a side
COLOURS = ("basecolor", "emissive")     # stored as sRGB: mixed in linear light
# The base colour under the painting differs by this much of 255 on average: the artist is told (a soft edge or a light
# stroke has the old colours in it). Another size or quality of the same colours stays under 5.
CHANGED = 25.0

LAYOUT = "its UVs are laid out in another way, as after another clean mesh, another Repack UVs or a smaller texture"
NOT_KEPT = "there is no copy of the {words} map from before it was painted"
COPY_BROKEN = "the copy of the {words} map from before it was painted is damaged or was changed"
MAP_BROKEN = "the painted {words} map is missing or damaged"
NO_MAP = "the new bake has no {words} map"
OTHER_NORMALS = "the painting on the normal map needs the hard edges and tangents it was painted on"
NO_AO = "the new bake has no ambient occlusion, which was painted on"


def carry(old: Path, new: Path, known: dict[str, Any], or_replace: bool, progress: Callable[[float, str], None],
          cancelled: Callable[[], bool]) -> dict[str, Any]:
    """The painting of the bake in `old` onto the finished bake in `new` -> {"maps": {map: SHA-256 of the copy kept of
    the new bake's own}, "lost": [what was not kept and why], "changed": the colours under it are others,
    "dimmed": painted glow is less bright}.

    known: {map: SHA-256 of its unpainted copy, or None: not recorded (an older version's), or False: there is none} of
    the maps the project knows to be painted. A map painted but not recorded (the hub stopped in between) has its
    copy, so it is found all the same. With something that cannot be kept BakeError, unless `or_replace`: the artist
    agreed to lose what does not fit."""
    lost: list[str] = []
    painted: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for kind in PAINTED_MAPS:
        _check(cancelled)
        progress(0.0, "Reading your painting…")
        try:
            pair = _painting(old / "maps", kind, known)
        except _Unkept as reason:
            lost.append(str(reason))
            continue
        if pair is not None:
            painted[kind] = pair
    was, now = (_Model((folder / "projection.glb").read_bytes()) for folder in (old, new)) if painted else (None, None)
    if painted and not was.same_layout(now):
        lost.append(LAYOUT)
        painted.clear()
    if "normal" in painted and not was.same_frames(now):
        lost.append(OTHER_NORMALS)
        del painted["normal"]
    if "orm" in painted and was.occlusion and not now.occlusion:
        colour, own = painted["orm"]
        if not np.array_equal(colour[..., 0], own[..., 0]):
            lost.append(NO_AO)
            painted["orm"] = (np.concatenate([own[..., :1], colour[..., 1:]], -1), own)
    for kind in [kind for kind in painted if not (new / "maps" / f"{kind}.png").is_file()]:
        lost.append(NO_MAP.format(words=PAINTED_MAPS[kind]["words"]))
        del painted[kind]
    if lost and not or_replace:
        raise BakeError(f"Your painting does not fit the new bake: {'; '.join(lost)}. To bake without it, switch Keep "
                        f"my painting off.")       # (the hub adds that nothing was replaced)
    info: dict[str, Any] = {"maps": {}, "lost": lost, "changed": False, "dimmed": False}
    if painted:
        _put_on(painted, new, was.glow / now.glow if now.glow else 1.0, info, progress, cancelled)
    return info


class _Unkept(Exception):
    """A painted map whose painting cannot be told from the bake under it."""


def _check(cancelled: Callable[[], bool]) -> None:
    if cancelled():
        raise BakeCancelled


def _painting(maps: Path, kind: str, known: dict[str, Any]) -> tuple[np.ndarray, np.ndarray] | None:
    """(the map as painted, the bake's own), RGB, or None when nothing is painted on it. Raises _Unkept."""
    words = PAINTED_MAPS[kind]["words"]
    copy = maps / f"{kind}.unpainted.png"
    digest = known.get(kind)
    if digest is False or not copy.is_file():
        if kind in known:
            raise _Unkept(NOT_KEPT.format(words=words))
        return None
    own = _pixels(copy)
    if own is None or (isinstance(digest, str) and _digest(copy) != digest):
        raise _Unkept(COPY_BROKEN.format(words=words))
    colour = _pixels(maps / f"{kind}.png")
    if colour is None:
        raise _Unkept(MAP_BROKEN.format(words=words))
    if colour.shape != own.shape:
        raise _Unkept(COPY_BROKEN.format(words=words))
    return None if np.array_equal(colour, own) else (colour, own)


def _pixels(path: Path) -> np.ndarray | None:
    """The map's colour (H x W x 3), or None when it is no picture the artist paints on."""
    try:
        with Image.open(path) as image:
            image.load()
            return np.asarray(image)[..., :3] if image.mode in ("RGB", "RGBA") else None
    except (OSError, SyntaxError, ValueError):      # (Pillow raises any of them for a damaged file)
        return None


def _digest(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class _Model:
    """What a bake's GLB (spellbake.glb.write_glb's: one primitive, plain accessors) says of where a painting lies."""

    def __init__(self, data: bytes) -> None:
        size = struct.unpack_from("<I", data, 12)[0]
        gltf = json.loads(data[20:20 + size])
        primitive = gltf["meshes"][0]["primitives"][0]
        material = gltf["materials"][0]
        at = 20 + size + 8

        def read(index: int) -> np.ndarray:
            accessor = gltf["accessors"][index]
            start = gltf["bufferViews"][accessor["bufferView"]].get("byteOffset", 0) + accessor.get("byteOffset", 0)
            width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[accessor["type"]]
            kind = {5126: "<f4", 5125: "<u4"}[accessor["componentType"]]
            return np.frombuffer(data, kind, accessor["count"] * width, at + start).reshape(-1, width)

        faces = read(primitive["indices"]).reshape(-1)
        # At every triangle's corners: another hard edge angle orders and splits the vertices in another way.
        self.corners = {key: read(index)[faces] for key, index in primitive["attributes"].items()}
        self.basis = ((material.get("extras") or {}).get("spellcast") or {}).get("tangent_basis")
        self.occlusion = "occlusionTexture" in material
        glow = (material.get("extensions") or {}).get("KHR_materials_emissive_strength") or {}
        self.glow = float(max(material.get("emissiveFactor") or [0.0]) * glow.get("emissiveStrength", 1.0))

    def _same(self, other: _Model, *keys: str) -> bool:
        return all(key in self.corners and key in other.corners
                   and np.array_equal(self.corners[key], other.corners[key]) for key in keys)

    def same_layout(self, other: _Model) -> bool:
        return self._same(other, "TEXCOORD_0", "POSITION")

    def same_frames(self, other: _Model) -> bool:
        return self.basis == other.basis and self._same(other, "NORMAL", "TANGENT")


def _put_on(painted: dict[str, tuple[np.ndarray, np.ndarray]], new: Path, glow: float, info: dict[str, Any],
            progress: Callable[[float, str], None], cancelled: Callable[[], bool]) -> None:
    """The paintings into the maps, GLB and FBX of the bake in `new`."""
    maps, model_file, fbx_file = new / "maps", new / "projection.glb", new / "projection.fbx"
    model = model_file.read_bytes()
    embedded = fbx_file.read_bytes() if fbx_file.is_file() else None
    kinds = list(painted)
    for number, kind in enumerate(kinds):
        def report(share: float) -> None:
            _check(cancelled)
            progress((number + share) / len(kinds), "Keeping your painting…")

        report(0.0)
        colour, own = painted.pop(kind)         # (freed with the turn: a 4096 px map each)
        file = maps / f"{kind}.png"
        with Image.open(file) as image:
            result = np.array(image)
        info["changed"] |= _blend(colour, own, result, kind, glow if kind == "emissive" else 1.0, info,
                                  lambda share: report(0.5 * share))
        del colour, own
        kept = maps / f"{kind}.unpainted.png"
        replace_files({kept: file.read_bytes()})
        info["maps"][kind] = _digest(kept)
        png = _png(result)
        files, pictures = _bake_maps(maps, kind, result, png)
        report(0.8)
        replace_files(files)
        slot, *also = PAINTED_MAPS[kind]["slots"]
        model = glb.set_texture_image(model, png, slot, also=tuple(also))
        if embedded is not None:
            embedded = _fbx_with_maps(embedded, PAINTED_MAPS[kind]["fbx"], pictures) or embedded
    _check(cancelled)
    replace_files({model_file: model, **({fbx_file: embedded} if embedded is not None else {})})


def _blend(colour: np.ndarray, own: np.ndarray, out: np.ndarray, kind: str, glow: float, info: dict[str, Any],
           report: Callable[[float], None]) -> bool:
    """The painting (`colour` where it is not `own`) into the new bake's map `out`, whose alpha stays -> whether the
    base colour under it is another now. `glow`: the old bake's emissive strength by the new one's."""
    before, after = own.shape[0], out.shape[0]
    if max(before, after) % min(before, after) or own.shape[:2] != (before, before) or out.shape[:2] != (after, after):
        raise ValueError(f"a painting of {own.shape[1]} x {before} pixels does not fit a map of {after}")
    srgb = kind in COLOURS
    bigger, smaller = max(1, after // before), max(1, before // after)
    step = max(1, TILE // bigger)               # of the old map
    difference, count = 0.0, 0

    def decode(pixels: np.ndarray) -> np.ndarray:
        return srgb_to_linear(pixels) * np.float32(glow) if srgb else pixels.astype(np.float32) / 255.0

    encode = linear_to_srgb8 if srgb else unorm8
    for row in range(0, before, step):
        report(row / before)
        for column in range(0, before, step):
            tile = np.s_[row:row + step, column:column + step]
            mask = colour[tile] != own[tile]
            if not mask.any():
                continue
            if kind != "orm":                   # (its three maps are painted each on its own)
                mask = np.broadcast_to(mask.any(-1, keepdims=True), mask.shape)
            target = out[row * bigger // smaller:(row + step) * bigger // smaller,
                         column * bigger // smaller:(column + step) * bigger // smaller, :3]
            if glow > 1.0 and (decode(colour[tile])[mask] > 1.004).any():
                info["dimmed"] = True
            if kind == "basecolor":
                under = _means(target, bigger) - _means(own[tile], smaller)
                where = _means(mask, smaller)[..., 0] > 0
                difference += float(np.abs(under).max(-1)[where].sum())
                count += int(where.sum())
            if bigger > 1:
                values = _enlarged(colour, own, row, column, step, bigger, decode, kind == "orm")
                where = _repeated(mask, bigger)
                target[where] = encode(values[where])
            elif smaller > 1:
                share = _means(mask, smaller)
                values = _means(decode(colour[tile]) * mask, smaller)       # the painted pixels' part of the mean ...
                values += (1.0 - share) * (srgb_to_linear(target) if srgb else target.astype(np.float32) / 255.0)
                where = share > 0
                target[where] = encode(values[where])                       # ... the new bake shows through the rest
            elif glow == 1.0:
                target[mask] = colour[tile][mask]
            else:
                target[mask] = encode(decode(colour[tile])[mask])
    return count > 0 and difference / count > CHANGED


def _means(pixels: np.ndarray, factor: int) -> np.ndarray:
    """The mean of each `factor` x `factor` pixels."""
    if factor == 1:
        return pixels.astype(np.float32)
    h, w = pixels.shape[0] // factor, pixels.shape[1] // factor
    return pixels.reshape(h, factor, w, factor, -1).mean((1, 3), dtype=np.float32)


def _repeated(pixels: np.ndarray, factor: int) -> np.ndarray:
    return pixels.repeat(factor, 0).repeat(factor, 1)


def _enlarged(colour: np.ndarray, own: np.ndarray, row: int, column: int, step: int, factor: int,
              decode: Callable[[np.ndarray], np.ndarray], apart: bool) -> np.ndarray:
    """The painted pixels of one tile `factor` times as large: bilinear between painted pixels alone, each old pixel's
    mean kept (made small again it is the same), and never beyond the painted pixels around it."""
    side = own.shape[0]
    rows, columns = (np.clip(np.arange(start - 1, min(start + step, side) + 1), 0, side - 1) for start in (row, column))
    around = np.ix_(rows, columns)              # the tile and one pixel around it
    pixels = colour[around]
    mask = pixels != own[around]
    if not apart:
        mask = np.broadcast_to(mask.any(-1, keepdims=True), mask.shape)
    values = decode(pixels)
    weight = _bilinear(mask.astype(np.float32), factor)
    smooth = _bilinear(values * mask, factor) / np.maximum(weight, 1e-6)
    low, high = np.where(mask, values, np.inf), np.where(mask, values, -np.inf)
    for axis in (0, 1):
        low = np.minimum(np.minimum(_shifted(low, axis, 0), _shifted(low, axis, 1)), _shifted(low, axis, 2))
        high = np.maximum(np.maximum(_shifted(high, axis, 0), _shifted(high, axis, 1)), _shifted(high, axis, 2))
    smooth += _repeated(values[1:-1, 1:-1] - _means(smooth, factor), factor)
    return np.clip(smooth, _repeated(low, factor), _repeated(high, factor))


def _shifted(pixels: np.ndarray, axis: int, by: int) -> np.ndarray:
    """The pixels one before (0), of (1) and one after (2) those that have a neighbour on both sides."""
    size = pixels.shape[axis] - 2
    return pixels[by:by + size] if axis == 0 else pixels[:, by:by + size]


def _bilinear(pixels: np.ndarray, factor: int) -> np.ndarray:
    """All but the outermost pixels, `factor` times as large."""
    for axis in (0, 1):
        at = (np.arange((pixels.shape[axis] - 2) * factor, dtype=np.float32) + 0.5) / factor + 0.5
        first = at.astype(np.intp)
        share = (at - first).reshape((-1, 1, 1) if axis == 0 else (1, -1, 1))
        pixels = np.take(pixels, first, axis) * (1 - share) + np.take(pixels, first + 1, axis) * share
    return pixels
