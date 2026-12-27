"""The Projection stage: bake the high-poly mesh's surface onto the low poly's UVs. The high poly is the prop's 3D
model, or its Omni-Texture while the prop is chosen for one and has a fresh one (projects.high_poly); where the model
has a detail surface (projects.model_detail), the bake takes the shape and normals from it and the paint from the high
poly.

The bake runs in the Instant Meshes tool: its launcher's task API (/spellcast/bake) starts
launchers/bake_worker.py in the imesh venv, a child process per bake. This module is the hub
side and pure Python: it checks the prop's inputs and settings, starts the bake, follows its
progress (and cancels it when the job is cancelled) and turns the result into the prop's
"projection" block. ImeshAdapter.run_stage calls run() for ctx.stage == "projection".

A prop that asks for LODs (lods.py) has its smaller clean meshes baked after its own bake, one by one, each saved as
soon as it is made (ctx.save). While its own bake is fresh a job bakes the LODs it lacks and nothing else, with the
settings that bake was made with: that bake can be painted, and nothing a job does to the LODs replaces it. Two
parameters of the job say more: "again" bakes the prop itself again, then its LODs; "only_lods" lists the props whose
own bake must stay whatever happened since the artist clicked.

What the artist painted on the bake before goes onto the new one (launchers/paint_carry.py, in the bake's own process
before its folder counts as finished), unless the prop's "keep_painting" is off. No painting is ever replaced without
the artist's yes: "replace_painting" of the job says for which props they gave it, and for which painting ({prop id: its
projection.painted}; strokes saved since are not covered). A painting that does not fit the new bake then makes way for
it, told as a warning; without that yes the prop fails and keeps the bake it has.

The bake the prop had is kept beside the new one, to go back to (otherbake.py), and the one kept until then goes for
good. When that one has painting of its own the prop fails as well, before anything is baked, unless "replace_other" of
the job has the artist's yes for it, in the same form ({prop id: projection.previous.painted}).
"""

from __future__ import annotations

import asyncio
import json
import math
import shutil
import time
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from .. import lods, otherbake
from ..projects import (DEFAULT_STAGE_SETTINGS, PAINTED_MAPS, high_poly, model_detail, omnitexture_used,
                        retopo_size_name, unpainted_known, unpainted_name)
from . import variants
from .base import StageContext, StageError, ToolNeedsRestart

# Keep in sync with launchers/spellbake/settings.py (the worker checks them again).
TEXTURE_SIZES = (512, 1024, 2048, 4096)
QUALITIES = (1, 2, 3)                   # samples per texel side: Fast, Good, Best
RAY_DISTANCE_PERCENT = (0.05, 20.0)     # of the high poly's bounding-box diagonal; None = automatic
MAX_HARD_EDGE_ANGLE = 180.0             # degrees; -1 = every edge smooth
TANGENT_BASES = ("mikk", "per_vertex")
NORMAL_Y = ("opengl", "directx")
SWITCHES = {"ao": "Ambient occlusion", "height": "Height map", "repack_uvs": "Repack UVs",
            "export_obj": "Also write OBJ", "export_fbx": "Also write FBX"}

POLL_SECONDS = 0.5
WORK_SECONDS = 60 * 60.0                # a 4096 px bake of a dense mesh takes minutes, never an hour
REQUEST_TIMEOUT = httpx.Timeout(30.0, connect=10.0)

NOT_RESPONDING = ("Instant Meshes stopped answering during the bake. Restart it in Settings > Debugging "
                  "and bake again.")
BAKE_KEPT = "The bake itself is kept. Not baked yet: {sizes}."
OUT_OF_DATE = ("The bake of this prop is out of date by now, and LODs are baked beside an up-to-date bake alone. "
               "Nothing was replaced: bake the prop again when you want it new.")
UP_TO_DATE = "The bake of this prop and its LODs are up to date, so nothing was baked."
NO_LODS_ASKED = "This prop lacks no LODs any more, so nothing was baked."
STOPPED = "The prop changed while its LODs were baked, which makes its bake out of date, so the rest was not baked."
LOW_CHANGED = "Its clean mesh was replaced while it was baked. Bake the LODs again."
OWN_SETTINGS = ("The settings this prop was baked with could not be read, so its LODs were baked with those it has "
                "now.")
PAINTING_STAYS = "Nothing was replaced: the prop keeps its painted bake."
NOT_AGREED = ("This prop is painted and Keep my painting is off, so baking would lose the painting. Bake it in its own "
              "panel, which asks first, or switch Keep my painting on.")
PAINTED_SINCE = "This prop was painted on after you agreed to lose its painting. Bake it again."
OTHER_PAINTED = ("The other bake of this prop holds painting that is not on this one, or not as sharp, and it is deleted when "
                 "the prop is baked again. Bake the prop in its own panel, which asks first.")
OTHER_PAINTED_SINCE = ("The other bake of this prop was painted on after you agreed to lose its painting. Bake the prop "
                       "again.")
CANNOT_KEEP = ("Instant Meshes baked without your painting. Restart it in Settings > Debugging, then bake again.")
PARTLY_KEPT = "Not all of your painting was kept: {lost}."
NONE_KEPT = "Your painting was not kept: {lost}."
OTHER_COLOURS = ("Your painting was kept, but the colours under it changed a lot: soft edges and light strokes may show "
                 "the old ones.")
LESS_GLOW = "Some painted glow is less bright now, because this bake glows less."


class Lost(StageError):
    """The tool stopped answering or restarted: whatever is left cannot be baked on it either."""


def _lost(error: httpx.HTTPError) -> StageError:
    """What a request that got no answer means. A connection that dropped or is refused: the tool died, though Windows may
    take a moment to end the process (jobs.py waits for that, starts it again and sends the prop once more)."""
    if isinstance(error, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return ToolNeedsRestart(NOT_RESPONDING, crash=True)
    return Lost(NOT_RESPONDING)


def bake_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """The prop's projection settings, checked, as the bake worker takes them. Raises StageError."""
    s = {**DEFAULT_STAGE_SETTINGS["projection"], **settings}
    size = _number(s["texture_size"], "Texture size")
    if size not in TEXTURE_SIZES:
        raise StageError("Texture size must be 512, 1024, 2048 or 4096 pixels.")
    quality = _number(s["quality"], "Quality")
    if quality not in QUALITIES:
        raise StageError("Quality must be Fast, Good or Best.")
    ray = s["ray_distance"]
    if ray is not None:
        ray = _number(ray, "Ray distance")
        low, high = RAY_DISTANCE_PERCENT
        if not low <= ray <= high:
            raise StageError(f"Ray distance must be Auto, or between {low:g} % and {high:g} % of the model's "
                             f"size (it is {ray:g} %).")
    hard = _number(s["hard_edge_angle"], "Hard edge angle")
    if hard != -1 and not 0 <= hard <= MAX_HARD_EDGE_ANGLE:
        raise StageError("Hard edge angle must be between 0° and 180°, or -1 to keep every edge smooth.")
    if s["tangent_basis"] not in TANGENT_BASES:
        raise StageError("Tangent basis must be MikkTSpace (Blender, Unreal, Unity, Godot 4.4 or newer) or per "
                         "vertex (three.js, xNormal).")
    if s["normal_y"] not in NORMAL_Y:
        raise StageError("The normal map must be made for OpenGL (Blender, Unity, Godot, glTF) or DirectX "
                         "(Unreal, 3ds Max).")
    for key, label in SWITCHES.items():
        if not isinstance(s[key], bool):
            raise StageError(f'"{label}" must be on or off.')
    return {"texture_size": int(size), "quality": int(quality), "ray_distance": ray, "hard_edge_angle": hard,
            "tangent_basis": s["tangent_basis"], "normal_y": s["normal_y"], **{key: s[key] for key in SWITCHES}}


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise StageError(f"{label} must be a number.")
    try:
        number = float(value)
    except ValueError:
        raise StageError(f"{label} must be a number (it is {value!r}).") from None
    if not math.isfinite(number):
        raise StageError(f"{label} must be a number (it is {value!r}).")
    return number


def check_params(params: Mapping[str, Any]) -> None:
    """The job's own parameters, "again", "only_lods", "replace_painting" and "replace_other" (the module doc). Raises
    StageError."""
    if not isinstance(params.get("again", False), bool):
        raise StageError('"again" must be true or false.')
    only = params.get("only_lods", [])
    if not isinstance(only, list) or not all(isinstance(prop_id, str) for prop_id in only):
        raise StageError('"only_lods" must be a list of prop ids.')
    if not isinstance(params.get("replace_painting", {}), dict):
        raise StageError('"replace_painting" must map prop ids to their projection.painted.')
    if not isinstance(params.get("replace_other", {}), dict):
        raise StageError('"replace_other" must map prop ids to their projection.previous.painted.')


async def run(ctx: StageContext, prop: Mapping[str, Any], params: Mapping[str, Any]) -> dict[str, Any]:
    """Bake one prop -> the patch for prop["projection"] (paths relative to the prop folder); {} when all of it is
    saved already (ctx.save)."""
    settings = bake_settings(params)
    check_params(params)
    fresh = lods.bake_fresh(prop, ctx.prop_dir)
    only_lods = ctx.prop_id in params.get("only_lods", [])
    if only_lods or ctx.saved:          # (saved: a fault of the tool cut this job short after the bake)
        if not fresh:
            raise StageError(OUT_OF_DATE if only_lods else STOPPED)
    elif not fresh or params.get("again") or not (prop["projection"].get("settings") or {}).get("lods"):
        try:
            return await _bake_all(ctx, prop, settings, params)
        except StageError as e:
            if not prop["projection"].get("painted") or ctx.cancelled() or isinstance(e, (Lost, ToolNeedsRestart)):
                raise
            raise StageError(f"{e} {PAINTING_STAYS}") from e
    sizes = lods.lods_missing(prop, ctx.prop_dir)
    if sizes and ctx.save is not None:
        settings = await asyncio.to_thread(_settings_of, ctx, prop["projection"]["glb"], settings)
        await _bake_lods(ctx, prop, settings, sizes, 0, _sources(ctx, prop))
    elif ctx.warn is not None and not ctx.saved:
        ctx.warn(NO_LODS_ASKED if only_lods else UP_TO_DATE)
    return {}


async def _bake_all(ctx: StageContext, prop: Mapping[str, Any], settings: dict[str, Any],
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """The prop's own bake -> its patch, as run gives it. With LODs to bake, or some of an older bake to clear away,
    it is saved at once and the LODs come after it."""
    high_rel, low_rel = _inputs(ctx, prop)
    detail_rel = model_detail(prop.get("mesh") or {})
    going, answers = otherbake.lost_by_baking(prop, ctx.prop_dir), params.get("replace_other") or {}
    if going is not None and answers.get(ctx.prop_id) != going:
        raise StageError(OTHER_PAINTED_SINCE if ctx.prop_id in answers else OTHER_PAINTED)
    before = {"was": prop["projection"], "painting": await asyncio.to_thread(_painting, ctx, prop, params),
              "keep": await asyncio.to_thread(_protected, ctx, prop, otherbake.FOLDER)}
    wanted = [variant["size"] for variant in lods.wanted(prop)]
    if ctx.save is None or not (wanted or (ctx.prop_dir / lods.FOLDER).is_dir()):
        return await _bake(ctx, settings, high_rel, low_rel, detail_rel, **before)
    sources = _sources(ctx, prop)
    own = next((v["size"] for v in prop["retopo"].get("variants") or [] if v["obj"] == low_rel), None)
    sizes = [own, *wanted] if wanted else []
    patch = await _bake(variants.part(ctx, sizes, 0, 1.0) if sizes else ctx, settings, high_rel, low_rel, detail_rel,
                        **before)
    saved = await ctx.save(patch)
    await asyncio.to_thread(lods.tidy, ctx.prop_dir, saved)
    if wanted:
        await _bake_lods(ctx, saved, settings, sizes, 1, sources)
    return {}


def _painting(ctx: StageContext, prop: Mapping[str, Any], params: Mapping[str, Any]) -> dict[str, Any] | None:
    """The painting on the bake the prop has, as the launcher takes it, or None: there is none, or it may be lost. Raises
    StageError when the bake would lose one the artist did not agree to lose."""
    bake = prop["projection"]
    if not bake.get("glb"):
        return None
    folder = (ctx.prop_dir / bake["glb"]).parent
    known = unpainted_known(bake, folder / "maps")
    if not known:
        # Strokes whose saving was cut short before project.json had them: nobody was asked about those, so they stop
        # a bake they do not fit too.
        cut_short = any((folder / "maps" / unpainted_name(kind)).is_file() for kind in PAINTED_MAPS)
        agreed = False
    else:
        cut_short = False
        answers = params.get("replace_painting") or {}
        agreed = ctx.prop_id in answers and answers[ctx.prop_id] == bake.get("painted")
        if params.get("keep_painting") is False and not agreed:
            raise StageError(PAINTED_SINCE if ctx.prop_id in answers else NOT_AGREED)
    if params.get("keep_painting") is False or not (known or cut_short):
        return None
    return {"from": str(folder.resolve()), "maps": known, "or_replace": agreed}


async def _bake_lods(ctx: StageContext, prop: Mapping[str, Any], settings: dict[str, Any], sizes: list[float],
                     first: int, sources: tuple[Any, ...]) -> None:
    """The LODs of sizes[first:], each saved as soon as it is made. One that fails is told and the others are baked all
    the same; when none is made and the prop's own bake was not either (`first` 0), the first failure is raised.
    `prop` is the prop as it was last saved, `sources` the high poly's files as its bake took them (_sources)."""
    failed: variants.Failed = []
    made = first
    for index in range(first, len(sizes)):
        size = sizes[index]
        ctx.lacks = _lacking(prop, ctx.prop_dir)
        if ctx.cancelled():
            return
        if not lods.bake_fresh(prop, ctx.prop_dir) or _sources(ctx, prop) != sources:
            failed.append((size, StageError(STOPPED)))
            break
        variant = next((v for v in lods.wanted(prop) if v["size"] == size), None)
        if variant is None:
            continue                    # its box was cleared, or LODs were switched off, while another was baked
        try:
            entry = await _bake_lod(variants.part(ctx, sizes, index, 1.0), prop, settings, variant, sources)
        except (Lost, ToolNeedsRestart):
            raise
        except StageError as e:
            if ctx.cancelled():
                raise
            failed.append((size, e))
            continue
        prop = await ctx.save({"lods": [entry]})
        made += 1
    ctx.lacks = "" if made or not failed else ctx.lacks
    if failed and not made:
        raise failed[0][1]
    if failed and ctx.warn is not None:
        ctx.warn(" ".join(f"LOD of {retopo_size_name(size)} vertices: {e}" for size, e in failed))


async def _bake_lod(ctx: StageContext, prop: Mapping[str, Any], settings: dict[str, Any], variant: dict[str, Any],
                    sources: tuple[Any, ...]) -> dict[str, Any]:
    """One LOD, in its own folder -> its entry of projection.lods."""
    main, size, folder = prop["projection"], variant["size"], lods.folder(variant["size"])
    if not (ctx.prop_dir / variant["obj"]).is_file():
        raise StageError("Its clean mesh is missing. Make it again in the Retopo stage.")
    keep = await asyncio.to_thread(_protected, ctx, prop, folder)
    patch = await _bake(ctx, settings, main.get("source_mesh") or high_poly(dict(prop)), variant["obj"],
                        main.get("source_detail") if main.get("source_mesh") else model_detail(prop.get("mesh") or {}),
                        folder, keep=keep)
    if patch["stale"]:
        raise StageError(LOW_CHANGED if _sources(ctx, prop) == sources else STOPPED)
    return {"size": size, "of": main["glb"], **{key: patch[key] for key in
                                                ("source_retopo", "glb", "fbx", "obj", "maps", "stats")}}


def _sources(ctx: StageContext, prop: Mapping[str, Any]) -> tuple[Any, ...]:
    """The files the prop's bakes take the surface from, as they are now: a LOD baked from another model than the
    prop's own bake would not match it."""
    files = [file for file in (high_poly(dict(prop)), model_detail(prop.get("mesh") or {})) if file]
    return (*files, *_signature(*(ctx.prop_dir / file for file in files)))


def _lacking(prop: Mapping[str, Any], prop_dir: Path) -> str:
    """What the artist is told when the LODs are cut short."""
    sizes = [f"the LOD of {retopo_size_name(size)} vertices" for size in lods.lods_missing(prop, prop_dir)]
    return BAKE_KEPT.format(sizes=", ".join(sizes)) if sizes else ""


def _settings_of(ctx: StageContext, glb: str, now: dict[str, Any]) -> dict[str, Any]:
    """The settings a bake was made with, from the bake.json beside its GLB, so its LODs look like it; `now`, those the
    prop has now, when it cannot be read."""
    try:
        made = json.loads((ctx.prop_dir / glb).with_name("bake.json").read_text(encoding="utf-8"))["settings"]
        return bake_settings({key: made[key] for key in now})
    except (OSError, ValueError, KeyError, TypeError, StageError):
        if ctx.warn is not None:
            ctx.warn(OWN_SETTINGS)
        return now


async def _bake(ctx: StageContext, settings: dict[str, Any], high_rel: str, low_rel: str, detail_rel: str | None,
                folder: str = otherbake.FOLDER, was: Mapping[str, Any] | None = None,
                painting: dict[str, Any] | None = None, keep: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """One bake into a new bake_NNN/ of `folder` -> its patch (paths relative to the prop folder). `was`: the one the
    project shows until then (projection; None for a LOD); `painting`: what is painted on it, to go onto the new one
    (_painting). `keep`: the bakes the launcher's clean-up leaves alone (_protected)."""
    high, low = ctx.prop_dir / high_rel, ctx.prop_dir / low_rel
    detail = ctx.prop_dir / detail_rel if detail_rel else None
    inputs = [high, low, *([detail] if detail is not None else [])]
    inputs_before = _signature(*inputs)
    out_root = ctx.prop_dir / folder
    out_root.mkdir(parents=True, exist_ok=True)
    body = {"high": str(high.resolve()), "low": str(low.resolve()),
            "detail": str(detail.resolve()) if detail is not None else None, "out_root": str(out_root.resolve()),
            "settings": settings, "threads": int((ctx.settings.get("imesh") or {}).get("threads", -1))}
    shown = was.get("glb") if was else None
    body.update(keep or {})
    if painting is not None:
        body["painting"] = painting

    ctx.report(0.0, "Starting the bake…")
    started = await _post(ctx.client, f"{ctx.base_url}/spellcast/bake", body)
    task_url = f"{ctx.base_url}/spellcast/bake/{quote(str(started['task_id']), safe='')}"
    try:
        status = await _follow(ctx, task_url)
    except BaseException:
        # Cancelled, timed out, or the job itself stopped: the bake must not go on without us.
        await _cancel(ctx.client, task_url)
        raise
    if status.get("state") == "cancelled":
        raise StageError("The bake was cancelled in Instant Meshes.")
    if status.get("state") != "done":
        raise StageError(str(status.get("detail") or "The bake failed. The Instant Meshes log (in its status "
                                                      "panel) has the details."))
    result = status.get("result") or {}
    kept: Any = {}
    if painting is not None:
        kept = result.get("painting")
        if not isinstance(kept, dict) or not isinstance(kept.get("maps"), dict):
            # (a tool started before Spellcast3D was updated knows nothing of paintings)
            await asyncio.to_thread(_drop, out_root, result.get("dir"), [body.get("keep"), *body.get("keep_too", ())])
            raise StageError(CANNOT_KEEP)
        _tell(ctx, kept)
    ctx.report(1.0, "Baked.")
    try:
        return {
            **({"painting": {"of": shown, "was": was.get("painted"), "maps": kept.get("maps", {}),
                             # (all that is painted on it is on the new one as it was: otherbake.parked)
                             "whole": bool(kept) and not any(kept.get(key) for key in ("lost", "dimmed", "changed"))}}
               if shown else {}),
            "glb": _rel(ctx, result["glb"]),
            "fbx": _rel(ctx, result.get("fbx")),
            "obj": _rel(ctx, result.get("obj")),
            "maps": [{"id": m["id"], "label": m["label"], "path": _rel(ctx, m["path"]),
                      "colorspace": m["colorspace"]} for m in result.get("maps") or []],
            "source_mesh": high_rel,
            "source_detail": detail_rel,
            "source_retopo": low_rel,
            # (with the settings that decide whether a painting fits the next bake: rules.js paintingLost)
            "stats": {**(result.get("stats") or {}),
                      **{key: settings[key] for key in ("hard_edge_angle", "tangent_basis", "ao", "repack_uvs")}},
            # The mesh, its detail surface or the low poly may have been replaced while the bake ran.
            "stale": _signature(*inputs) != inputs_before,
        }
    except (KeyError, TypeError) as e:
        raise StageError("Instant Meshes returned an incomplete bake result. Bake again; if it keeps "
                         "happening, its log has the details.") from e


def _tell(ctx: StageContext, kept: Mapping[str, Any]) -> None:
    """What the artist should know of the painting put onto the new bake (paint_carry.carry's answer)."""
    if ctx.warn is None:
        return
    lost = [str(words) for words in kept.get("lost") or []]
    if lost:
        ctx.warn((PARTLY_KEPT if kept.get("maps") else NONE_KEPT).format(lost="; ".join(lost)))
    if kept.get("changed"):
        ctx.warn(OTHER_COLOURS)
    if kept.get("dimmed"):
        ctx.warn(LESS_GLOW)


def _protected(ctx: StageContext, prop: Mapping[str, Any], folder: str) -> dict[str, Any]:
    """otherbake.protected, its refusal as a StageError."""
    try:
        return otherbake.protected(ctx.prop_dir, prop, folder)
    except otherbake.Held as e:
        raise StageError(str(e)) from e


def _drop(out_root: Path, folder: Any, keep: list[str | None]) -> None:
    """A finished bake that is not used goes: bake_NNN of `out_root` alone, and never one the prop has (`keep`)."""
    path = Path(str(folder))
    if folder and path.resolve().parent == out_root.resolve() and path.name.startswith("bake_") and path.name not in keep:
        shutil.rmtree(path, ignore_errors=True)


def _inputs(ctx: StageContext, prop: Mapping[str, Any]) -> tuple[str, str]:
    """(high-poly GLB, low-poly OBJ) of the prop, relative to its folder, both present and usable. The high poly is
    its Omni-Texture while that is used (the colours baked are the new ones; the shape is the same)."""
    mesh, retopo = prop.get("mesh") or {}, prop.get("retopo") or {}
    high_rel, low_rel = high_poly(dict(prop)), retopo.get("obj")
    if not mesh.get("glb") or not high_rel:
        raise StageError("This prop has no 3D model yet. Make one in the 3D stage, or import your "
                         "own 3D model there.")
    if omnitexture_used(dict(prop)) and not (ctx.prop_dir / high_rel).is_file():
        raise StageError(f"The Omni-Texture of this prop ({high_rel}) is missing. Make it again in the "
                         f"Omni-Texture stage, or click the prop there to bake its 3D model's own colours.")
    if not (ctx.prop_dir / high_rel).is_file():
        raise StageError(f"The 3D model of this prop ({high_rel}) is missing. Make it again in the "
                         f"3D stage.")
    if not low_rel or not (ctx.prop_dir / low_rel).is_file():
        raise StageError("This prop has no low-poly model yet. Make its clean meshes in the Retopo stage first.")
    if (retopo.get("stats") or {}).get("has_uv") is False:
        raise StageError("The low-poly model has no UVs, so there is nothing to bake onto. Run Retopo again "
                         "(it unwraps the UVs), then bake.")
    return high_rel, low_rel


def _signature(*files: Path) -> tuple[tuple[int, int], ...]:
    out = []
    for file in files:
        try:
            stat = file.stat()
            out.append((stat.st_mtime_ns, stat.st_size))
        except OSError:
            out.append((0, -1))
    return tuple(out)


async def _follow(ctx: StageContext, task_url: str) -> dict[str, Any]:
    """Poll the bake task, reporting its progress, until it ends -> its last status (done, error or
    cancelled). Raises StageError when the job is cancelled, the bake takes too long or is lost."""
    deadline = time.monotonic() + WORK_SECONDS
    while True:
        if ctx.cancelled():
            raise StageError("The bake was cancelled.")
        if time.monotonic() > deadline:
            raise StageError(f"The bake did not finish within {WORK_SECONDS / 60:.0f} minutes. Try a smaller "
                             f"texture size or the Fast quality.")
        try:
            response = await ctx.client.get(task_url, timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError as e:
            raise _lost(e) from e
        if response.status_code == 404:
            raise Lost("Instant Meshes restarted during the bake, so the bake was lost. Bake again.")
        status = _json(response)
        if status.get("state") != "running":
            return status
        ctx.report(float(status.get("fraction") or 0.0), str(status.get("message") or "Baking…"))
        await asyncio.sleep(POLL_SECONDS)


async def _post(client: httpx.AsyncClient, url: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        response = await client.post(url, json=body, timeout=REQUEST_TIMEOUT)
    except httpx.HTTPError as e:
        raise _lost(e) from e
    return _json(response)


def _json(response: httpx.Response) -> dict[str, Any]:
    """The tool's JSON answer; an error answer becomes a StageError with the tool's own words."""
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code >= 400 or not isinstance(data, dict):
        detail = data.get("detail") if isinstance(data, dict) else None
        raise StageError(detail if isinstance(detail, str) and detail else
                         f"Instant Meshes could not bake (HTTP {response.status_code}). Its log (in the tool's "
                         f"status panel) has the details.")
    return data


async def _cancel(client: httpx.AsyncClient, task_url: str) -> None:
    try:
        await asyncio.shield(client.post(f"{task_url}/cancel", json={}, timeout=REQUEST_TIMEOUT))
    except (httpx.HTTPError, asyncio.CancelledError):
        pass    # the tool is gone (then so is its bake) or the hub is closing (the tool dies with it)


def _rel(ctx: StageContext, raw: Any) -> str | None:
    """A file the worker wrote, as a path relative to the prop folder (None stays None)."""
    if raw is None:
        return None
    path = Path(str(raw))
    if not path.resolve().is_relative_to(ctx.prop_dir.resolve()) or not path.is_file():
        raise StageError(f"The bake did not write {path.name} into this prop's folder. Bake again; if it "
                         f"keeps happening, the Instant Meshes log has the details.")
    return ctx.rel(path)
