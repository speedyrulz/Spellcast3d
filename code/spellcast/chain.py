"""Jobs that build on each other: the 3D stage's "Night run" queues the 3D models, the clean meshes and the bakes of its
props at once (static/js/stages/onego.js), and names in each job the ones before it (POST /api/jobs, "after").

What became of those is only known when the job's turn comes. A prop one of them did not make - it failed there, the
artist stopped it, or it was left out there too - may still have an older 3D model or clean mesh, and must not be worked
on from that: the job lets go of it then (leave_out), before its tool starts. That is no failure: the job that did not
make the prop says why. A bake among them also leaves out a prop that uses no picked clean mesh (more sizes were typed
in meanwhile: which one to bake is the artist's choice), or one of an older 3D model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from . import projects
from .adapters.base import PROP_DONE

if TYPE_CHECKING:
    from .jobs import Job

NOTHING_LEFT = "Nothing was made: none of its props was ready after the steps before this one."
NOT_AFTER = '"after" must be a list of ids of jobs of the same project that the hub still knows.'


def jobs_before(after: Any, jobs: Mapping[str, Job], project: Any) -> tuple[Job, ...]:
    """The jobs `after` names (None: none), kept as they are: the hub's list may forget one that ended long ago.
    ValueError when one is not known."""
    ids = [] if after is None else after
    if not isinstance(ids, list) or not all(isinstance(i, str) and i in jobs and jobs[i].project == project for i in ids):
        raise ValueError(NOT_AFTER)
    return tuple(jobs[i] for i in dict.fromkeys(ids))


def leave_out(job: Job, props: Mapping[str, Mapping[str, Any]]) -> None:
    """The job's turn has come: the props that the jobs before it did not make go from prop_ids to `skipped`. `props`:
    the project's, by id (one that is not there is the job's own to tell)."""
    lost: set[str] = set()
    for before in job.after:
        lost.update(before.skipped)
        lost.update(prop_id for prop_id, entry in before.prop_states().items() if entry["state"] != PROP_DONE)
    if job.stage == "projection" and job.after:
        lost.update(prop_id for prop_id, prop in props.items()
                    if not (prop.get("retopo") or {}).get("accepted") or not projects.retopo_fresh(dict(prop)))
    job.skipped = [prop_id for prop_id in job.prop_ids if prop_id in lost]
    job.prop_ids = [prop_id for prop_id in job.prop_ids if prop_id not in lost]
