"""A prop's LODs: its smaller clean meshes, baked like its own low poly and saved beside it for a game engine to show
from further away. Off until the artist asks for them (projection.settings.lods).

The clean mesh the artist picked is LOD0 and stays all it was: the prop's bake (projection.glb), shown, painted and
saved as L_<prop>. The LODs are the sizes smaller than that one, largest first, saved as L_<prop>_LOD1, _LOD2; the
number is the size's place among them, so one that is missing leaves the others their names. Each has UVs and textures
of its own, in a folder of its own (projection/lods/<size>k/bake_NNN/): the bake program keeps the two newest bakes of
a folder and deletes the rest, whatever project.json says.

projection.lods = [{"size", "of", "source_retopo", "glb", "fbx", "obj", "maps", "stats"}], largest first. `of` is the
bake it was made beside. An entry counts while that is the prop's bake and its low poly is still one of the prop's
clean meshes (counts), so a new bake retires them all, and a clean mesh made again retires its own (without). None of
this is ever a reason to touch the bake itself, which can hold hours of painting.

What a job does is in adapters/projection.py, the store's part in ProjectStore.apply_stage_patch, the saving in
exports.py. The page's rules.js lodsMissing gives the same as lods_missing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from . import projects          # (projects.py imports this module too: nothing of it is used while this one loads)

FOLDER = "projection/lods"      # in the prop's folder: one folder per size (folder)
_SIZE_FOLDER = re.compile(r"[0-9]+(?:\.[0-9]+)?k")

NOT_BAKED = "It is not baked yet: bake the LODs in the Projection stage."
NO_MESH = "It has no clean mesh yet: make it in the Retopo stage."
NO_UVS = "Its clean mesh has no UVs: make it again in the Retopo stage."
FILES_GONE = "Its baked files are missing: bake the LODs again in the Projection stage."


def folder(size: float) -> str:
    """Where the LOD of `size` is baked, relative to the prop's folder (projection/lods/2k)."""
    return f"{FOLDER}/{projects.retopo_size_name(size)}"


def _block(prop: Mapping[str, Any], stage: str) -> Mapping[str, Any]:
    return prop.get(stage) or {}


def _entries(bake: Mapping[str, Any]) -> list[dict[str, Any]]:
    return bake.get("lods") or []


def _on(prop: Mapping[str, Any]) -> bool:
    return (_block(prop, "projection").get("settings") or {}).get("lods") is True


# ---- what a prop has and lacks -------------------------------------------------------------------------

def bake_fresh(prop: Mapping[str, Any], prop_dir: Path | None = None) -> bool:
    """The prop's bake was made from the high poly and the clean mesh it has now (rules.js bakeFresh gives the same) -
    and, with `prop_dir`, its file is there."""
    bake = _block(prop, "projection")
    return bool(bake.get("glb")) and not bake.get("stale") \
        and (not bake.get("source_mesh") or bake["source_mesh"] == projects.high_poly(dict(prop))) \
        and (prop_dir is None or (prop_dir / bake["glb"]).is_file())


def wanted(prop: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The clean meshes (retopo.variants) that are to be baked as LODs, largest first: with the setting on and the
    clean meshes up to date, those smaller than the picked one, of a size the prop still asks for, with UVs."""
    retopo = _block(prop, "retopo")
    if not _on(prop) or not projects.retopo_fresh(dict(prop)):
        return []
    variants = retopo.get("variants") or []
    picked = next((variant["size"] for variant in variants if variant["obj"] == retopo["obj"]), None)
    asked = projects.retopo_sizes(retopo.get("settings"))
    return sorted((variant for variant in variants if picked is not None and variant["size"] < picked
                   and variant["size"] in asked and (variant.get("stats") or {}).get("has_uv") is not False),
                  key=lambda variant: -variant["size"])


def _clean_meshes(prop: Mapping[str, Any]) -> dict[str, float]:
    """{file: its size} of all the prop's clean meshes, those kept for its other methods too (retopo.kept)."""
    retopo = _block(prop, "retopo")
    made = [retopo, *(retopo.get("kept") or {}).values()]
    return {variant["obj"]: variant["size"] for result in made for variant in result.get("variants") or []}


def counts(prop: Mapping[str, Any], entry: Mapping[str, Any]) -> bool:
    """The LOD belongs to the bake the prop has now, and its low poly is still a clean mesh of the prop's."""
    bake = _block(prop, "projection").get("glb")
    return bool(bake) and entry["of"] == bake and _clean_meshes(prop).get(entry["source_retopo"]) == entry["size"]


def baked_size(prop: Mapping[str, Any]) -> float | None:
    """The size the prop's bake was made from: projection.source_size, else that of its clean mesh, else the picked
    one's. rules.js bakedSize gives the same."""
    bake, meshes = _block(prop, "projection"), _clean_meshes(prop)
    if bake.get("source_size") is not None:
        return bake["source_size"]
    return meshes.get(bake.get("source_retopo") or "", meshes.get(_block(prop, "retopo").get("obj") or ""))


def note_size(prop: Mapping[str, Any]) -> None:
    """Keep the size the prop's bake was made from with the bake (projection.source_size), in place, while its clean
    mesh is still there to tell: the viewer's Accept writes one of any size over the one before it."""
    bake = _block(prop, "projection")
    size, low = bake.get("source_size"), bake.get("source_retopo")
    if not isinstance(size, (int, float)) or isinstance(size, bool):
        bake["source_size"] = _clean_meshes(prop).get(low) if isinstance(low, str) else None    # type: ignore[index]


def lods_missing(prop: Mapping[str, Any], prop_dir: Path | None = None) -> list[float]:
    """The sizes that are to be baked as LODs (wanted) and are not, largest first. With `prop_dir` a LOD that lost one
    of its files counts as missing too, which the page is told as it reads the project (forget_lost). rules.js
    lodsMissing gives the same."""
    have = {(entry["size"], entry["source_retopo"]) for entry in _entries(_block(prop, "projection"))
            if counts(prop, entry) and (prop_dir is None or _whole(entry, prop_dir))}
    return [variant["size"] for variant in wanted(prop) if (variant["size"], variant["obj"]) not in have]


def _files(entry: Mapping[str, Any]) -> list[str]:
    return [file for file in (entry["glb"], entry["fbx"], entry["obj"], *(m["path"] for m in entry["maps"])) if file]


def _whole(entry: Mapping[str, Any], prop_dir: Path) -> bool:
    return all((prop_dir / file).is_file() for file in _files(entry))


@dataclass(frozen=True)
class Lod:
    """A LOD as the files are saved: L_<prop>_LOD<number>."""
    number: int
    size: float
    entry: dict[str, Any] | None        # None: there is none to save
    why: str = ""                       # ... and why, for the artist


def to_save(prop: Mapping[str, Any]) -> list[Lod]:
    """The LODs to save beside the prop's bake, largest first; [] while the setting is off. They are the sizes the prop
    asks for that are smaller than the one its bake was made from - another one than the picked, while the bake is out
    of date and saved all the same."""
    if not _on(prop):
        return []
    retopo, bake, main = _block(prop, "retopo"), _block(prop, "projection"), baked_size(prop)
    asked = projects.retopo_sizes(retopo.get("settings"))
    baked = {entry["size"]: entry for entry in _entries(bake) if counts(prop, entry)}
    current = {variant["size"]: variant for variant in retopo.get("variants") or []}
    out = []
    for number, size in enumerate(sorted((s for s in asked if main is not None and s < main), reverse=True), 1):
        why = "" if size in baked else NO_MESH if size not in current \
            else NO_UVS if (current[size].get("stats") or {}).get("has_uv") is False else NOT_BAKED
        out.append(Lod(number, size, baked.get(size), why))
    return out


# ---- projection.lods, kept right ------------------------------------------------------------------------

def normalized(raw: Any) -> list[dict[str, Any]]:
    """An older or hand-edited project's projection.lods: whole entries alone, one per size, largest first."""
    out: dict[float, dict[str, Any]] = {}
    for entry in raw if isinstance(raw, list) else []:
        size = projects._retopo_size(entry.get("size")) if isinstance(entry, dict) else None
        if size is None or size in out \
                or not all(isinstance(entry.get(key), str) and entry[key] for key in ("of", "source_retopo", "glb")):
            continue
        maps = entry["maps"] if isinstance(entry.get("maps"), list) else []
        if all(isinstance(m, dict) and isinstance(m.get("path"), str) and m["path"] for m in maps):
            formats = {fmt: entry[fmt] if isinstance(entry.get(fmt), str) else None for fmt in ("fbx", "obj")}
            out[size] = {**entry, "size": size, **formats, "maps": maps}
    return _sorted(out.values())


def merged(bake: Mapping[str, Any], new: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """projection.lods with a job's `new` LODs in it, each in place of the one of its size. One that belongs to another
    bake than the prop's is left out."""
    made = {entry["size"]: entry for entry in [*_entries(bake), *new] if entry["of"] == bake.get("glb")}
    return _sorted(made.values())


def without(bake: Mapping[str, Any], low_polys: Iterable[str]) -> list[dict[str, Any]]:
    """projection.lods without those baked from the clean meshes `low_polys`, which were just made again: a clean mesh
    made again has the file name of the one before it, so the names alone would not tell."""
    remade = set(low_polys)
    return [entry for entry in _entries(bake) if entry["source_retopo"] not in remade]


def forget_lost(prop: Mapping[str, Any], prop_dir: Path) -> bool:
    """Take the LODs that lost one of their files (deleted by hand, say) out of projection.lods, in place -> whether
    there were any. The page looks at no files: with these gone it offers to bake them, and them alone."""
    bake = _block(prop, "projection")
    there = [entry for entry in _entries(bake) if _whole(entry, prop_dir)]
    if len(there) == len(_entries(bake)):
        return False
    bake["lods"] = there        # type: ignore[index]
    return True


def _sorted(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda entry: -entry["size"])


def tidy(prop_dir: Path, prop: Mapping[str, Any]) -> None:
    """Remove the folders of sizes that are no LODs any more. `prop` is the prop as it was just saved: what it names
    stays, and so does what is about to be baked. Only size folders (_SIZE_FOLDER) of a real projection/lods/ in the
    prop go, never through a link. Best effort: a file another program holds open stays, and the next bake tries again."""
    from .space import _entries as inside, _own_folder, _remove      # (space.py imports projects.py through exports.py)

    keep = {projects.retopo_size_name(variant["size"]) for variant in wanted(prop)}
    bake = _block(prop, "projection")       # (and the one kept beside it: otherbake.py)
    keep |= {part for entry in [*_entries(bake), *_entries(bake.get("previous") or {})]
             for part in PurePosixPath(entry["glb"]).parts}
    root = prop_dir / FOLDER
    if not all(map(_own_folder, (prop_dir, root.parent, root))):
        return
    for sub in inside(root):
        if _SIZE_FOLDER.fullmatch(sub.name) and sub.name not in keep and _own_folder(sub):
            _remove(sub)
    if not inside(root):
        try:
            root.rmdir()
        except OSError:
            pass
