"""The route of "Go back to the bake before" (otherbake.py), apart from server.py, whose create_app registers it."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastapi import Body, FastAPI

from .adapters.base import PROP_CANCELLED, PROP_DONE, PROP_FAILED
from .jobs import ACTIVE
from .projects import ProjectError

if TYPE_CHECKING:
    from .server import Hub

ENDED = (PROP_DONE, PROP_FAILED, PROP_CANCELLED)
BEING_BAKED = ("A bake of this prop waits or runs, so its two bakes stay as they are. Press the button again once that is "
               "done, or cancel the bake first.")


def register(app: FastAPI, hub: Hub) -> None:
    def check_no_bake(project: str, prop_id: str) -> None:
        """409 while a projection job still has work to do on the prop (LODs too: they are baked beside the bake shown), or
        a job of it is on its way into the queue. One that is through with it, and goes on with other props, holds
        nothing up: store.js jobFor says the same to the page."""
        at_work = any(job["stage"] == "projection" and job["status"] in ACTIVE and prop_id in job["props"]
                      and job["props"][prop_id]["state"] not in ENDED for job in hub.jobs.list(project))
        if at_work or hub.submitting[(project, prop_id)]:
            raise ProjectError(BEING_BAKED, 409)

    @app.post("/api/projects/{project}/props/{prop_id}/projection/other-bake")
    async def show_other_bake(project: str, prop_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """{"leave": the GLB of the bake the page shows, "want": that of the other one}: the two swapped, each with its
        painting, LODs and settings (ProjectStore.other_bake) -> the prop. 409, and nothing changed: a bake of the prop
        waits or runs, the prop has no other bake or its files are gone, or its bakes are others by now (a second click,
        another tab)."""
        leave, want = body.get("leave"), body.get("want")
        if set(body) != {"leave", "want"} or not isinstance(leave, str) or not isinstance(want, str):
            raise ProjectError("The request was not understood, so nothing was changed. Reload the page and try again.", 422)
        check_no_bake(project, prop_id)             # said at once, not after another prop's long save
        async with hub.export_lock:                 # a painting is saved whole, an export copies one bake alone
            check_no_bake(project, prop_id)
            hub.bake_painting[(project, prop_id)] += 1      # (at once with the check: a bake sent now waits for the swap)
            try:
                with hub.importing_into(project):           # nor is the project renamed meanwhile
                    return await asyncio.to_thread(hub.store.other_bake, project, prop_id, leave, want)
            finally:
                hub.bake_painting[(project, prop_id)] -= 1
