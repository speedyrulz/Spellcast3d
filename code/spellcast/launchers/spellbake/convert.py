"""Saving a 3D model (a GLB: the 3D stage's high poly, or a bake) as FBX, and as OBJ + MTL + PNG maps,
for the artist's export folder. launchers/export_worker.py runs convert() in the imesh venv.

The model is read the way the bake reads its high poly (instant_meshes_brush.assets.load_source): node
transforms applied, Y-up metres, the file's own normals, v-up UVs, and every material's maps in the
canonical layout (basecolor RGBA sRGB, normal OpenGL, ORM linear, emissive sRGB), WebP textures
included. Each glTF map goes where the writers expect it:

    glTF                          FBX (fbx.write_fbx_materials)        OBJ (MTL)
    baseColor, sRGB               DiffuseColor, embedded PNG           map_Kd  <name>_basecolor.png
    its alpha (MASK, BLEND)       TransparentColor                     map_d   <name>_opacity.png
    normal, tangent space         NormalMap + MikkTSpace tangents      map_Bump, norm  <name>_normal.png
    metallicRoughness G           ShininessExponent (roughness)        map_Pr  <name>_roughness.png
    metallicRoughness B           ReflectionFactor (metallic)          map_Pm  <name>_metallic.png
    occlusion R                   - (FBX has no AO slot)               <name>_ao.png beside it (MTL has no keyword)
    emissive, sRGB                EmissiveColor + EmissiveFactor       map_Ke + Ke

A glTF factor multiplies its map; FBX and MTL readers take a map instead of the value, so a factor
that is not 1 is folded into the map (in linear light for the colours, the normal scale into the
normals) and the value written beside the map is 1. A quantity without a map is written as its
value. An object-space normal map has no slot in either format and is left out (a warning says so).
With several materials the map files are <name>_<material>_<map>.png.

For a game engine (the hub's engines.py) the normal map can be turned to DirectX, and maps can be written beside the
FBX as well: AO, which it has no slot for, and the packed ORM map some engines read. Its collision (collision.py: a few
convex hulls) goes in the way the engine takes it: in the FBX for Unreal, in the GLB for Godot, a second FBX for Unity.

Everything runs on numpy arrays (no Python loop over vertices or faces) and the maps are encoded on
a thread pool: a Pixal3D model (300k triangles, two 2048 px maps) takes a few seconds.
"""

from __future__ import annotations

import io
import re
import time
from collections.abc import Callable, Collection, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from instant_meshes_brush.assets import AssetError, SourceMesh, load_source
from instant_meshes_brush.materials import ImageError, MaterialSpec

from . import BakeError, fbx, glb
from .collision import convex_parts
from .fbx import FbxMaterial, write_fbx_materials, write_fbx_parts
from .objexport import MtlMaps, MtlMaterial, write_obj_materials
from .sampling import linear_to_srgb8, srgb_to_linear, unorm8
from .tangents import mikk_tangents, normalize

Progress = Callable[[float, str], None]

FORMATS = ("fbx", "obj")
PLACED_FORMATS = ("glb",)       # ... and, for a model with a placement (or Godot's collision), its own with that in it
# The maps convert() can write beside the FBX. Height is a bake's alone: no material of a model has one.
LOOSE_MAPS = ("basecolor", "normal", "normal_directx", "orm", "roughness", "metallic", "ao", "emissive", "opacity",
              "height")
# Whose collision convert() can make: the format it goes with, and how the engine wants each part called - Unreal knows
# "UCX_<mesh>_<number>" in the mesh's own file, Godot a node's "-convcolonly"; Unity has no name for it.
COLLISION = {"unreal": ("fbx", "UCX_{name}_{number:02}"), "unity": ("fbx", "{name}_collision_{number:02}"),
             "godot": ("glb", "{name}_collision_{number:02}-convcolonly")}
PNG_COMPRESS_LEVEL = 6
BAND_ROWS = 256                 # map rows converted at a time: float temporaries stay small at 4096 px
_MTL_UNSAFE = re.compile(r"[^\w\-.]+")


@dataclass
class _Material:
    """One material, ready for both writers: its encoded maps with the factors folded in."""

    name: str                                   # unique, one word (an MTL name)
    pngs: dict[str, bytes] = field(default_factory=dict)    # map -> PNG: basecolor, normal, roughness...
    base_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)   # linear, where no map replaces it
    metallic: float = 1.0
    roughness: float = 1.0
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    emissive_strength: float = 1.0              # the emissive map's multiplier (glTF's emissive strength)
    alpha_mode: str = "OPAQUE"
    double_sided: bool = False
    tangent_normals: bool = False


def _png(image: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(image)).save(buffer, "PNG", compress_level=PNG_COMPRESS_LEVEL)
    return buffer.getvalue()


def _bands(image: np.ndarray, convert: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """``convert`` a band of rows at a time."""
    return np.concatenate([convert(image[row:row + BAND_ROWS]) for row in range(0, len(image), BAND_ROWS)])


def _scaled_colour(image: np.ndarray, factor: np.ndarray) -> np.ndarray:
    """sRGB codes times a linear factor per channel, back to sRGB codes (the image itself when it is 1)."""
    if np.all(factor == 1.0):
        return image
    return _bands(image, lambda rows: linear_to_srgb8(srgb_to_linear(rows) * factor))


def _scaled_data(image: np.ndarray, factor: float) -> np.ndarray:
    if factor == 1.0:
        return image
    return _bands(image, lambda rows: unorm8(rows / 255.0 * factor))


def _scaled_normals(image: np.ndarray, scale: float) -> np.ndarray:
    """glTF's normalTexture.scale folded into the map: x and y scaled, then made unit length again."""
    if scale == 1.0:
        return image

    def convert(rows: np.ndarray) -> np.ndarray:
        vectors = rows.astype(np.float64) / 127.5 - 1.0
        vectors[..., :2] *= scale
        return np.round((normalize(vectors) + 1.0) * 127.5).clip(0, 255).astype(np.uint8)
    return _bands(image, convert)


def _packed_orm(images: Mapping[str, np.ndarray], roughness: float, metallic: float) -> np.ndarray | None:
    """AO, roughness and metallic as the R, G and B of one map, as glTF packs them; what has no map is its plain value
    all over (no AO: 1, unshadowed). None when all three are plain."""
    shape = next((images[key].shape for key in ("roughness", "metallic", "ao") if key in images), None)
    if shape is None:
        return None
    plain = {"ao": 1.0, "roughness": roughness, "metallic": metallic}
    return np.stack([images[key] if key in images else np.full(shape, unorm8(np.float64(value)), np.uint8)
                     for key, value in plain.items()], axis=-1)


def _unique_names(specs: list[MaterialSpec]) -> list[str]:
    names: list[str] = []
    for index, spec in enumerate(specs):
        base = _MTL_UNSAFE.sub("_", spec.name).strip("_.") or f"material_{index + 1}"
        name, number = base, 2
        while name.casefold() in (n.casefold() for n in names):
            name, number = f"{base}_{number}", number + 1
        names.append(name)
    return names


def _material(spec: MaterialSpec, name: str, pool: ThreadPoolExecutor, warn: Callable[[str], None],
              flip_normal: bool = False, orm: bool = False) -> _Material:
    """The material's maps in the writers' layout, factors folded in, PNGs encoded on `pool`; the normal map with its
    green turned over (`flip_normal`: OpenGL to DirectX), and the packed `orm` map too."""
    base = np.asarray(spec.base_color_factor, dtype=np.float64)
    emissive = np.asarray(spec.emissive, dtype=np.float64)
    out = _Material(name=name, base_color=tuple(base.tolist()), metallic=float(spec.metallic),
                    roughness=float(spec.roughness), emissive=tuple(emissive.tolist()),
                    alpha_mode=spec.alpha_mode, double_sided=bool(spec.double_sided))
    if not spec.refs:
        return out
    try:
        maps = spec.canonical(None)
    except ImageError as exc:
        warn(f"The maps of material '{spec.name}' could not be read ({exc}), so it is saved with its plain colours.")
        return out
    images: dict[str, np.ndarray] = {}
    blend = spec.alpha_mode != "OPAQUE"
    if maps.basecolor is not None:
        colour = _scaled_colour(maps.basecolor[..., :3], base[:3])
        if blend:
            alpha = _scaled_data(maps.basecolor[..., 3], float(base[3]))
            images["basecolor"] = np.concatenate([colour, alpha[..., None]], axis=-1)
            images["opacity"] = np.ascontiguousarray(alpha)
        else:
            images["basecolor"] = colour
        out.base_color = (1.0, 1.0, 1.0, 1.0)
    if maps.orm is not None:
        if "roughness" in maps.orm_sources:
            images["roughness"] = _scaled_data(maps.orm[..., 1], out.roughness)
            out.roughness = 1.0
        if "metallic" in maps.orm_sources:
            images["metallic"] = _scaled_data(maps.orm[..., 2], out.metallic)
            out.metallic = 1.0
        if "ao" in maps.orm_sources:
            strength = float(spec.occlusion_strength)
            images["ao"] = _bands(maps.orm[..., 0], lambda rows: unorm8(1.0 + strength * (rows / 255.0 - 1.0)))
        packed = _packed_orm(images, out.roughness, out.metallic) if orm else None
        if packed is not None:
            images["orm"] = packed
    if maps.normal is not None:
        if maps.normal_space == "tangent":
            images["normal"] = _scaled_normals(maps.normal, float(spec.normal_scale))
            if flip_normal:
                images["normal"] = images["normal"].copy()      # (it may be the model's own array)
                images["normal"][..., 1] = 255 - images["normal"][..., 1]
            out.tangent_normals = True
        else:
            warn(f"The object-space normal map of material '{spec.name}' is left out: FBX and OBJ only take "
                 f"tangent-space normal maps.")
    if maps.emissive is not None:
        # A glow brighter than 1 (emissive strength): the map holds colour / peak, the multiplier the peak.
        out.emissive_strength = max(1.0, float(emissive.max()))
        images["emissive"] = _scaled_colour(maps.emissive, emissive / out.emissive_strength)
        out.emissive = (0.0, 0.0, 0.0)
    spec.clear_cache()      # the decoded images are not needed once they are re-encoded
    keys = list(images)
    for key, data in zip(keys, pool.map(_png, (images[k] for k in keys))):
        out.pngs[key] = data
    return out


def _fbx_material(material: _Material) -> FbxMaterial:
    strength = material.emissive_strength
    return {
        "name": material.name,
        "base_color_png": material.pngs.get("basecolor"), "normal_png": material.pngs.get("normal"),
        "roughness_png": material.pngs.get("roughness"), "metallic_png": material.pngs.get("metallic"),
        "emissive_png": material.pngs.get("emissive"),
        "base_color_factor": material.base_color, "metallic_factor": material.metallic,
        "roughness_factor": material.roughness,
        "emissive_factor": (strength,) * 3 if "emissive" in material.pngs else material.emissive,
        "alpha_mode": material.alpha_mode, "double_sided": material.double_sided,
    }


def _map_files(name: str, materials: list[_Material], directx: bool) -> list[dict[str, str]]:
    """Per material, the file name of each of its maps (as the OBJ writes them, beside the model). `directx`: which
    way their normal maps point, and what they are called for it."""
    single = len(materials) == 1
    called = {"normal": "normal_directx"} if directx else {}
    return [{key: f"{name}_{called.get(key, key)}.png" if single else f"{name}_{m.name}_{called.get(key, key)}.png"
             for key in m.pngs} for m in materials]


def _tangents(positions: np.ndarray, normals: np.ndarray, uv: np.ndarray,
              faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """MikkTSpace tangents for the FBX -> (positions, normals, uv, tangents, faces). They are per vertex
    when every corner of a vertex agrees (a mesh split along its UV seams); otherwise every corner
    becomes a vertex of its own (three times the rows, still welded by position in the FBX)."""
    corners = mikk_tangents(positions, normals, uv, faces).corners.reshape(-1, 4)
    per_vertex = np.tile(np.array([1.0, 0.0, 0.0, 1.0]), (len(positions), 1))
    flat = faces.reshape(-1)
    per_vertex[flat] = corners
    if np.abs(per_vertex[flat] - corners).max(initial=0.0) <= 1e-6:
        return positions, normals, uv, per_vertex, faces
    return positions[flat], normals[flat], uv[flat], corners, np.arange(len(flat)).reshape(-1, 3)


Placement = tuple[np.ndarray, np.ndarray, float]      # (rotation 3 x 3, translation, scale): placement_of


def placement_of(value: Any) -> Placement | None:
    """A prop's placement as the hub sends it ({"move": [x, y, z], "turn": [x, y, z, w], a unit quaternion, "scale"?:
    a positive number}; None: the model as it is) -> (rotation 3 x 3, translation, scale): a point p of the model goes
    to scale x (R p + t), in the model's own axes (Y up, its front along +Z). ValueError when it is not one."""
    if value is None:
        return None
    try:
        move = np.asarray(value["move"], dtype=np.float64).reshape(3)
        x, y, z, w = (float(part) for part in value["turn"])
        scale = float(value.get("scale", 1.0))
    except (KeyError, TypeError, ValueError):
        raise ValueError("'placement' must be {'move': [x, y, z], 'turn': [x, y, z, w]}") from None
    length = (x * x + y * y + z * z + w * w) ** 0.5
    if not np.isfinite(move).all() or not np.isfinite(length) or length < 1e-9:
        raise ValueError("'placement' must hold finite numbers and a quaternion that is not zero")
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("the 'scale' of 'placement' must be a positive number")
    x, y, z, w = x / length, y / length, z / length, w / length
    rotation = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    return rotation, move, scale


def _read(src: Path) -> SourceMesh:
    try:
        return load_source(src)
    except AssetError as exc:
        raise BakeError(f"The 3D model {src.name} could not be read: {exc}.") from exc


def _collision(source: SourceMesh, engine: str, name: str, placement: Placement | None,
               warn: Callable[[str], None]) -> list[fbx.Part]:
    """The model's collision parts, named as the engine wants them. They are worked out on the model as it was made and
    placed like its vertices then, so turning a prop does not change them."""
    parts = convex_parts(source.vertices, source.faces)
    if not parts:
        warn(f"{name} is saved without collision: the model is completely flat, and collision needs some thickness.")
    out = []
    for number, (vertices, triangles) in enumerate(parts):
        if placement is not None:
            vertices = (vertices @ placement[0].T + placement[1]) * placement[2]
        out.append((COLLISION[engine][1].format(name=name, number=number), vertices, triangles))
    return out


def output_formats(placement: Placement | None, collision: str | None) -> tuple[str, ...]:
    """What a GLB can be saved as: "glb" too, once something is done to it."""
    return FORMATS if placement is None and collision != "godot" else FORMATS + PLACED_FORMATS


def _renamed_fbx(src: Path, outputs: Mapping[str, str | Path], name: str, files: Mapping[str, str],
                 placement: Placement | None, report: Progress, started: float) -> dict[str, Any]:
    """convert's answer for an FBX of ours (a bake's): the same file as <name>.fbx, its map files named as `files`
    says (fbx.renamed)."""
    if set(outputs) != {"fbx"} or placement is not None:
        raise ValueError("an FBX is only saved again as an FBX under another name, as it is")
    report(0.0, "Saving the FBX…")
    folder = Path(outputs["fbx"])
    folder.mkdir(parents=True, exist_ok=True)
    try:
        data = fbx.renamed(src.read_bytes(), name, files)
    except (OSError, ValueError) as exc:
        raise BakeError(f"The FBX {src.name} could not be read: {exc}.") from exc
    (folder / f"{name}.fbx").write_bytes(data)
    report(1.0, "Saved.")
    return {"fbx": {"files": [f"{name}.fbx"]}, "stats": {"seconds": round(time.perf_counter() - started, 2)},
            "warnings": []}


def convert(src: str | Path, outputs: Mapping[str, str | Path], *, name: str,
            progress: Progress | None = None, placement: Placement | None = None,
            files: Mapping[str, str] | None = None, normal_directx: str | Path | None = None,
            flip_normal: bool = False, maps: Collection[str] = (), collision: str | None = None) -> dict[str, Any]:
    """Save the model ``src`` as each of ``outputs`` ({"fbx" | "obj": folder}), named ``name``:
    <name>.fbx (maps embedded), <name>.obj + <name>.mtl + <name>_<map>.png. The folders are created.
    ``src`` may also be an FBX written by spellbake.fbx (a bake's): it is saved as <name>.fbx alone, the map files it
    names renamed as ``files`` says ({"maps/basecolor.png": "<name>_basecolor.png"}: fbx.renamed).

    ``normal_directx``: a DirectX bake's maps/normal_directx.png. The FBX and OBJ made from its GLB, which holds the
    OpenGL normal map, take this one instead, as the bake's own files do (turning changes no tangent-space map).

    ``flip_normal``: the FBX and OBJ of a model that has its OpenGL normal maps alone get them turned to DirectX (green
    = 255 - green), and called <name>_normal_directx.png. ``maps``: those of LOOSE_MAPS to write beside the FBX, among
    its files; what the model does not have is left out, and "orm" is packed from its roughness, metallic and AO (an
    OBJ made in the same go gets that one too).

    ``placement`` (placement_of): the model is turned, moved and scaled by it in every file (normals only turned) -
    and ``outputs`` may then ask for "glb" too, the model's own GLB with the same done to it (glb.placed).

    ``collision``: the engine (COLLISION) to add collision for, up to 8 convex parts: "unreal" gets them in the FBX,
    "unity" as <name>_collision.fbx among the FBX's files, "godot" in the GLB (which may be asked for without a
    placement then). The other formats are as without it. A completely flat model has none; a warning says so.

    Returns {"<format>": {"files": [names written in its folder]}, "stats": {"vertices", "triangles",
    "materials", "seconds"}, "warnings": [...]}. Raises BakeError, with a message for the artist, when
    the model cannot be read or written."""
    started = time.perf_counter()
    report = progress or (lambda fraction, message: None)
    if collision is not None and collision not in COLLISION:
        raise ValueError(f"collision must be for one of {', '.join(COLLISION)}, not {collision!r}")
    unknown = set(outputs) - set(output_formats(placement, collision))
    if unknown or not outputs:
        raise ValueError(f"outputs must be some of {FORMATS}, not {sorted(outputs)}")
    src = Path(src)
    if src.suffix.lower() == ".fbx":
        if flip_normal or maps or collision:
            raise ValueError("an FBX is only saved again as it is: its maps are not made anew, nor collision")
        return _renamed_fbx(src, outputs, name, files or {}, placement, report, started)
    result: dict[str, Any] = {}
    warnings: list[str] = []
    if "glb" in outputs:
        report(0.0, "Placing the 3D model…")
        added = _collision(_read(src), collision, name, placement, warnings.append) if collision == "godot" else []
        folder = Path(outputs["glb"])
        folder.mkdir(parents=True, exist_ok=True)
        try:
            data = src.read_bytes() if placement is None else glb.placed(src.read_bytes(), *placement)
            (folder / f"{name}.glb").write_bytes(glb.with_parts(data, added) if added else data)
        except (OSError, ValueError) as exc:
            raise BakeError(f"The 3D model {src.name} could not be read: {exc}.") from exc
        result["glb"] = {"files": [f"{name}.glb"]}
        if set(outputs) == {"glb"}:
            report(1.0, "Saved.")
            result["stats"] = {"seconds": round(time.perf_counter() - started, 2)}
            result["warnings"] = warnings
            return result
    report(0.0, "Reading the 3D model…")
    source = _read(src)
    warnings += source.warnings
    positions = source.vertices.astype(np.float64)
    normals = source.normals.astype(np.float64)
    if placement is not None:       # the tangents are worked out from these below, so they turn with them
        positions = (positions @ placement[0].T + placement[1]) * placement[2]
        normals = normals @ placement[0].T
    uv = source.uv.astype(np.float64)
    faces = source.faces.astype(np.int64)
    face_materials = source.face_materials()

    report(0.2, "Preparing the textures…")
    names = _unique_names(source.materials)
    with ThreadPoolExecutor(max_workers=4) as pool:
        materials = [_material(spec, material_name, pool, warnings.append, flip_normal, "orm" in maps)
                     for spec, material_name in zip(source.materials, names)]
    if normal_directx is not None:          # a bake has one material
        try:
            materials[0].pngs["normal"] = Path(normal_directx).read_bytes()
        except OSError as exc:
            raise BakeError(f"The bake's DirectX normal map could not be read ({exc}). Bake the prop again.") from exc
    directx = flip_normal or normal_directx is not None
    map_files = _map_files(name, materials, directx)

    if "fbx" in outputs:
        report(0.45, "Writing the FBX…")
        folder = Path(outputs["fbx"])
        folder.mkdir(parents=True, exist_ok=True)
        hulls = _collision(source, collision, name, placement, warnings.append) \
            if collision is not None and COLLISION[collision][0] == "fbx" else []
        if any(m.tangent_normals for m in materials):
            mesh = _tangents(positions, normals, uv, faces)
        else:
            mesh = (positions, normals, uv, None, faces)
        try:
            write_fbx_materials(folder / f"{name}.fbx", name=name, positions=mesh[0], normals=mesh[1],
                                tangents=mesh[3], uvs=mesh[2], indices=mesh[4],
                                materials=[_fbx_material(m) for m in materials], map_files=map_files,
                                face_materials=face_materials, parts=hulls if collision == "unreal" else ())
        except ValueError as exc:       # nothing left to write (every triangle degenerate), or over 4 GB
            raise BakeError(f"{src.name} cannot be saved as FBX: {exc}") from exc
        written = [f"{name}.fbx"]
        if hulls and collision == "unity":
            write_fbx_parts(folder / f"{name}_collision.fbx", hulls)
            written.append(f"{name}_collision.fbx")
        for material, files_of in zip(materials, map_files):
            for key, data in material.pngs.items():
                if ("normal_directx" if directx and key == "normal" else key) in maps:
                    (folder / files_of[key]).write_bytes(data)
                    written.append(files_of[key])
        result["fbx"] = {"files": written}

    if "obj" in outputs:
        report(0.7, "Writing the OBJ…")
        folder = Path(outputs["obj"])
        folder.mkdir(parents=True, exist_ok=True)
        _, position_id = np.unique(positions, axis=0, return_inverse=True)
        mtl_materials = []
        files = [f"{name}.obj", f"{name}.mtl"]
        for material, files_of in zip(materials, map_files):
            for key, data in material.pngs.items():
                (folder / files_of[key]).write_bytes(data)
                files.append(files_of[key])
            mtl_materials.append(MtlMaterial(
                material.name,
                MtlMaps(basecolor=files_of.get("basecolor"), normal=files_of.get("normal"),
                        roughness=files_of.get("roughness"), metallic=files_of.get("metallic"),
                        emissive=files_of.get("emissive"), opacity=files_of.get("opacity"),
                        emissive_strength=material.emissive_strength),
                color=material.base_color[:3], roughness=material.roughness, metallic=material.metallic,
                emissive=material.emissive,
                opacity=material.base_color[3] if material.alpha_mode != "OPAQUE" else None))
        write_obj_materials(folder / f"{name}.obj", positions=positions, position_id=position_id.reshape(-1),
                            uv=uv, normals=normals, faces=faces, materials=mtl_materials,
                            face_materials=face_materials, title=f"{name}, saved by Spellcast3D",
                            comment="Spellcast3D. Metal/rough PBR maps; the normal map is tangent space "
                                    "(MikkTSpace); the AO map, if any, is beside it.")
        result["obj"] = {"files": files}

    report(1.0, "Saved.")
    result["stats"] = {"vertices": int(len(positions)), "triangles": int(len(faces)),
                       "materials": len(materials), "seconds": round(time.perf_counter() - started, 2)}
    result["warnings"] = warnings
    return result
