"""Jobs that build on each other: the 3D stage's "Night run" queues the 3D models, the clean meshes and the bakes of its
props at once (static/js/stages/onego.js), and names in each job the ones before it (POST /api/jobs, "after").

What became of those is only known when the job's turn comes. A prop one of them did not make - it failed there, the
artist stopped it, or it was left out there too - may still have an older 3D model or clean mesh, and must not be worked
on from that: the job lets go of it then (leave_out), before its tool starts. That is no failure: the job that did not
make the prop says why. A bake among them also leaves out a prop that uses no picked clean mesh (more sizes were typed
in meanwhile: which one to bake is the artist's choice), or one of an older 3D model.

A bake can bring that choice along: its parameter "pick" is the size to bake each prop with several sizes in, by prop
id. It is picked when the job's turn comes (pick_sizes) - unless the prop has a pick by then, which stays - and a prop
that has no clean mesh of that size is left out: it is never baked in another one. No job before it has told that, so
this one does, as an error of the prop (NO_SIZE)."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any, Mapping

from . import projects
from .adapters.base import PROP_DONE

if TYPE_CHECKING:
    from .jobs import Job

NOTHING_LEFT = "Nothing was made: none of its props was ready after the steps before this one."
NO_SIZE = ("Not baked: it was to be baked from its clean mesh of {size} vertices, but it has none, or no longer asks for "
           "that size. Pick a size in the Retopo stage, then bake it.")
NOT_PICK = ('"pick" is for projection jobs: {prop id: size}, for props of the job, each size one that Retopo can make (in '
            'thousands of vertices).')
NOT_AFTER = '"after" must be a list of ids of jobs of the same project that the hub still knows.'


def jobs_before(after: Any, jobs: Mapping[str, Job], project: Any) -> tuple[Job, ...]:
    """The jobs `after` names (None: none), kept as they are: the hub's list may forget one that ended long ago.
    ValueError when one is not known."""
    ids = [] if after is None else after
    if not isinstance(ids, list) or not all(isinstance(i, str) and i in jobs and jobs[i].project == project for i in ids):
        raise ValueError(NOT_AFTER)
    return tuple(jobs[i] for i in dict.fromkeys(ids))


def checked_pick(stage: str, pick: Any, prop_ids: list[str]) -> dict[str, float]:
    """A job's "pick" as the page sent it, checked -> with the sizes as the hub keeps them. ValueError in words."""
    if stage != "projection" or not isinstance(pick, dict) or not set(pick) <= set(prop_ids):
        raise ValueError(NOT_PICK)
    try:
        return {prop_id: projects.check_retopo_sizes([size])[0] for prop_id, size in pick.items()}
    except (projects.ProjectError, OverflowError) as e:
        raise ValueError(NOT_PICK) from e


def _not_made(job: Job) -> set[str]:
    """The props that a job before this one was to make and did not."""
    lost: set[str] = set()
    for before in job.after:
        lost.update(before.skipped)
        lost.update(prop_id for prop_id, entry in before.prop_states().items() if entry["state"] != PROP_DONE)
    return lost


def _picked(prop: Mapping[str, Any]) -> bool:
    """The prop uses a clean mesh of its 3D model that was picked: rules.js retopoReady."""
    return bool((prop.get("retopo") or {}).get("accepted")) and projects.retopo_fresh(dict(prop))


def pick_sizes(job: Job, store: projects.ProjectStore) -> None:
    """The job's turn has come: its "pick" is picked for the props that have no pick of their own. Each prop is read
    right before, so that a pick the artist made a moment ago stays. (Reads and writes the project: not on the event
    loop.)"""
    lost = _not_made(job)
    for prop_id, size in job.params.get("pick", {}).items():
        if prop_id in lost:
            continue
        with contextlib.suppress(projects.ProjectError):        # not made, or deleted: leave_out, and the job, see to it
            prop = store.get_prop(job.project, prop_id)
            if not _picked(prop) and size in projects.retopo_sizes(prop["retopo"].get("settings")):
                store.pick_retopo(job.project, prop_id, size)


def leave_out(job: Job, props: Mapping[str, Mapping[str, Any]]) -> None:
    """The job's turn has come: the props that the jobs before it did not make go from prop_ids to `skipped`. `props`:
    the project's, by id (one that is not there is the job's own to tell)."""
    lost = _not_made(job)
    if job.stage == "projection":       # (one that builds on no job: only the props that wait for their pick)
        pick = job.params.get("pick", {})
        unpicked = {prop_id for prop_id in (props if job.after else pick) if prop_id in props and not _picked(props[prop_id])}
        for prop_id in job.prop_ids:
            if prop_id in pick and prop_id in unpicked - lost:
                job.errors[prop_id] = NO_SIZE.format(size=projects.retopo_size_name(pick[prop_id]))
        lost |= unpicked
    job.skipped = [prop_id for prop_id in job.prop_ids if prop_id in lost]
    job.prop_ids = [prop_id for prop_id in job.prop_ids if prop_id not in lost]
