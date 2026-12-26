"""Routes of a project's own upkeep, apart from server.py (whose create_app registers them): the disk space it uses and
the removal of its deleted props for good (space.py)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastapi import Body, FastAPI

from . import space
from .projects import ProjectError

if TYPE_CHECKING:
    from .server import Hub


def register(app: FastAPI, hub: Hub) -> None:
    async def remove(project: str, names: list[Any] | None, leftovers: bool = False) -> dict[str, Any]:
        """space.remove_deleted off the event loop, refused while the project is busy: a tool's late files are
        recognised by the prop's folder in deleted/ alone. The project is busy itself until it is done (no rename)."""
        hub.check_not_busy(project)
        with hub.importing_into(project):
            return await asyncio.to_thread(space.remove_deleted, hub.store, project, names, leftovers=leftovers,
                                           check=lambda: hub.check_not_busy(project, importing=False))

    @app.get("/api/projects/{project}/space")
    def project_space(project: str) -> dict[str, Any]:
        """What the project uses on the disk (space.usage), and "busy": why nothing can be removed now, or null."""
        used = space.usage(hub.store, project)
        return {**used, "busy": hub.busy_reason(project)}

    @app.delete("/api/projects/{project}/deleted/{name}")
    async def remove_deleted_prop(project: str, name: str) -> dict[str, Any]:
        """A deleted prop (`name`: its folder in deleted/) removed for good -> {"removed": [name], "left"}: left counts
        the folders with files that could not be deleted now. 409 while the project is busy or a file is open."""
        return await remove(project, [name])

    @app.post("/api/projects/{project}/space/clear")
    async def clear_space(project: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """{"deleted"?: true (every deleted prop) or [their names] (what the page showed), "export_cache"?: true} ->
        {"removed", "left"}. What tools left of deleted props goes with "deleted"."""
        deleted, cache = body.get("deleted", False), body.get("export_cache", False)
        if set(body) - {"deleted", "export_cache"} or not isinstance(cache, bool) \
                or not isinstance(deleted, (bool, list)):
            raise ProjectError("The request was not understood, so nothing was removed. Reload the page and try "
                               "again.", 422)
        if deleted is False and not cache:
            raise ProjectError("Choose what to remove: the deleted props or the export cache.")
        answer: dict[str, Any] = {"removed": [], "left": 0}
        if deleted is not False:
            answer = await remove(project, None if deleted is True else deleted, leftovers=True)
        if cache:
            hub.check_not_busy(project)                 # said at once, not after another project's long save
            async with hub.export_lock:
                hub.check_not_busy(project)
                with hub.importing_into(project):
                    cleared = await asyncio.to_thread(space.clear_export_cache, hub.store, project)
            answer["left"] += cleared["left"]
        return answer
