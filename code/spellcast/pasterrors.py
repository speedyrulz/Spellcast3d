"""Which of an ended job's errors a newer result makes untrue, for a page that reads a project anew (GET
/api/jobs?outdated=1, static/js/pasterrors.js). The prop's files say it: one the stage made, or one it was made
from, that is newer than its failure (a 3D model imported, a clean mesh accepted in Instant Meshes' viewer, a new
bake). When it cannot be told, the error counts as untrue."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .jobs import ACTIVE
from .projects import ProjectError, ProjectStore

# stage -> the prop's blocks whose files are its result or what it is made from
_READS = {"images": ("images",), "mesh": ("mesh", "images"), "omnitexture": ("omnitexture", "mesh"),
          "retopo": ("retopo", "mesh"), "projection": ("projection", "retopo", "omnitexture", "mesh")}


def _files(stage: str, block: dict[str, Any]) -> list[str]:
    """The files of a prop's block that tell when it was made."""
    if stage == "images":
        found = block.get("candidates") or []
    elif stage == "retopo":
        made = [block, *(block.get("kept") or {}).values()]
        found = [block.get("obj"), *(v.get("obj") for m in made for v in m.get("variants") or [])]
    else:
        found = [block.get("glb"), *(lod.get("glb") for lod in block.get("lods") or [])]
    return [f for f in found if isinstance(f, str) and f]


def _newer(job: dict[str, Any], prop: dict[str, Any], folder: Path, failed: float) -> bool:
    retopo = prop.get("retopo") or {}
    # The prop is set to another method now: what the tool of this job said is not about what it shows.
    if job["stage"] == "retopo" and (retopo.get("settings") or {}).get("method") != job["tool"]:
        return True
    for stage in _READS.get(job["stage"], ()):
        for name in _files(stage, prop.get(stage) or {}):
            try:
                if (folder / name).stat().st_mtime > failed:
                    return True
            except FileNotFoundError:
                pass
    return False


def mark(jobs: list[dict[str, Any]], store: ProjectStore, project: str,
         failed_at: dict[str, dict[str, float]]) -> None:
    """Gives each ended job with errors "outdated": the ids of its props whose error is not to be shown any more
    (deleted props too). failed_at: job id -> prop id -> when it failed. A job whose props cannot be looked at gets none, and the page
    shows nothing of it."""
    failed = [job for job in jobs if job["status"] not in ACTIVE and job["id"] in failed_at
              and (job["errors"] or job["status"] == "error")]
    if not failed:
        return
    try:
        props = {prop["id"]: prop for prop in store.get_project(project)["props"]}
    except (ProjectError, OSError):
        return
    for job in failed:
        try:
            told = (*job["prop_ids"], *(i for i in job.get("skipped", ()) if i in job["errors"]))      # (chain.py)
            job["outdated"] = [prop_id for prop_id in told if prop_id not in props
                               or _newer(job, props[prop_id], store.prop_dir(project, prop_id),
                                         failed_at[job["id"]][prop_id])]
        except (ProjectError, OSError):
            pass
