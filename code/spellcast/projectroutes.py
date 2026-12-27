"""Routes of a project's own upkeep, apart from server.py (whose create_app registers them): the disk space it uses and
the removal of its deleted props for good (space.py), a prop duplicated (propcopy.py), every prop stood on the floor
at once (floor.py), a prop made for pictures that were refused taken back (propfiles.py), and the project's game folder
(gamefolder.py)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Body, FastAPI, Request

from . import dialogs, floor, gamefolder, propcopy, propfiles, space
from .projects import ProjectError

if TYPE_CHECKING:
    from .server import Hub

BEING_WORKED_ON = ("This prop is being worked on: a job of it waits or runs. Duplicate it once that is done, or cancel "
                   "the job first.")
ONLY_HERE = "The game folder can only be chosen on the computer Spellcast3D runs on."
PICKING = "The window to choose a folder is open already. If you do not see it, look behind the browser."
PICK_TITLE = "Choose a folder in your game project, then press Open"


def from_this_computer(request: Request) -> bool:
    """Whether the hub's own page on this computer asks, also while the hub listens for others (--host), when nothing
    else checks that (server.local_only). A request that says it was passed on by a proxy never counts: who asked is
    only the proxy's word then. A proxy on this computer that does not say so cannot be told from a page here."""
    from .server import LOCAL_CLIENTS, LOOPBACK_NAMES, OWN_SITE, _host_name

    origin, site = request.headers.get("origin"), request.headers.get("sec-fetch-site")
    return (request.client is not None and request.client.host in LOCAL_CLIENTS
            and "x-forwarded-for" not in request.headers and "forwarded" not in request.headers
            and _host_name(request.headers.get("host", "")) in LOOPBACK_NAMES
            and (origin is None or _host_name(origin) in LOOPBACK_NAMES) and (site is None or site in OWN_SITE))


def register(app: FastAPI, hub: Hub) -> None:
    folders = hub.game_folders = gamefolder.GameFolders(
        Path(hub.settings.user_file).with_name(gamefolder.FILE_NAME), hub.store)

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

    @app.get("/api/projects/{project}/floor")
    def floor_plan(project: str) -> dict[str, Any]:
        """What standing every prop on the floor of its saved files would do (floor.plan); nothing changes."""
        return floor.plan(hub.store, project)

    @app.get("/api/projects/{project}/floor/off")
    def off_floor(project: str) -> dict[str, Any]:
        """The props "Stand all props on the floor" placed that a new model of theirs took off it (floor.off_floor) ->
        {"props": [their ids]}; nothing changes."""
        return {"props": floor.off_floor(hub.store, project)}

    @app.post("/api/projects/{project}/floor")
    def stand_on_floor(project: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """{"props": [their ids]}: those stood on the floor in one write -> {"moved", "problems"} (floor.stand)."""
        ids = body.get("props")
        if set(body) != {"props"} or not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ProjectError("The request was not understood, so nothing was moved. Reload the page and try "
                               "again.", 422)
        return floor.stand(hub.store, project, set(ids))

    @app.post("/api/projects/{project}/floor/undo")
    def put_back(project: str) -> dict[str, Any]:
        """The props such presses moved back where they were first -> {"moved", "left"} (floor.put_back). 409: none."""
        return floor.put_back(hub.store, project)

    @app.post("/api/projects/{project}/props/{prop_id}/duplicate")
    async def duplicate_prop(project: str, prop_id: str) -> dict[str, Any]:
        """A copy of the prop with all it has, right after it in the list (propcopy.duplicate_prop) -> the new prop.
        It answers once the files are copied, which can take a minute. 409 for a draft, while a job of the prop waits
        or runs or its Omni-Texture is being changed, while something else changes the project's files, and when the
        prop changed meanwhile; 507 when the disk is full.

        Meanwhile nothing writes into the prop's files: imports, saves, painting and sculpting wait for the two locks,
        and the rest is refused (Hub.check_not_copying)."""
        def check_no_job() -> None:
            if hub.submitting[(project, prop_id)] or prop_id in hub.jobs.active_props(project):
                raise ProjectError(BEING_WORKED_ON, 409)

        def check_idle() -> None:
            check_no_job()
            hub.check_omnitexture_idle(project, prop_id)

        prop = await asyncio.to_thread(hub.store.get_prop, project, prop_id)
        if prop["draft"]:
            raise ProjectError(propcopy.NOTHING_YET, 409)
        check_idle()                                    # said at once, not after another prop's long save
        async with hub.import_lock, hub.export_lock:
            check_idle()
            if hub.importing[project]:                  # a removal, a folder's import or an Accept: they take no lock
                raise ProjectError(hub.busy_reason(project), 409)
            hub.copying.add((project, prop_id))
            try:
                with hub.importing_into(project):
                    return await asyncio.to_thread(propcopy.duplicate_prop, hub.store, project, prop_id, check_no_job)
            finally:
                hub.copying.discard((project, prop_id))

    @app.post("/api/projects/{project}/props/{prop_id}/discard")
    def discard_prop(project: str, prop_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """{"made": the prop as POST .../props gave it}: taken back when the pictures it was made for were refused
        (propfiles.discard_as_made) -> {"removed": whether it was, "prop": it as it is, or null once removed}. A prop
        that was changed since stays. 409 while a job of it waits or runs, or its files are being copied."""
        def check() -> None:
            hub.check_not_copying(project, [prop_id])
            if hub.submitting[(project, prop_id)] or prop_id in hub.jobs.active_props(project):
                raise ProjectError("This prop is being worked on, so it stays.", 409)

        return propfiles.discard_as_made(hub.store, project, prop_id, body.get("made"), check)

    # ---- the game folder (gamefolder.py): {"local": whether this page may choose it, "folder": its path or null,
    # "problem": why nothing can be put there now, or null}. No request names a folder: the window alone does.
    @app.get("/api/projects/{project}/game-folder")
    def game_folder(project: str, request: Request) -> dict[str, Any]:
        """The project's game folder. A page on another computer learns nothing of it."""
        if not from_this_computer(request):
            hub.store.get_project(project)              # 404 first
            return {"local": False, "folder": None, "problem": None}
        return {"local": True, **folders.state(project)}

    @app.post("/api/projects/{project}/game-folder")
    async def choose_game_folder(project: str, request: Request) -> dict[str, Any]:
        """Asks for it in the hub's folder window (on this computer only; a body is not looked at) -> as it is then,
        unchanged after Cancel."""
        if not from_this_computer(request):
            raise ProjectError(ONLY_HERE, 403)
        why_not = dialogs.unavailable()
        if why_not:
            raise ProjectError(why_not, 409)
        if folders.picking:
            raise ProjectError(PICKING, 409)
        folders.picking = True
        try:
            await asyncio.to_thread(hub.store.get_project, project)     # 404 before a window opens
            picked = await asyncio.to_thread(dialogs.pick_folder, PICK_TITLE)
        finally:
            folders.picking = False
        if picked:
            await asyncio.to_thread(folders.choose, project, picked)
        return {"local": True, **await asyncio.to_thread(folders.state, project)}

    @app.delete("/api/projects/{project}/game-folder")
    def forget_game_folder(project: str, request: Request) -> dict[str, Any]:
        """The project has none any more. What is in the folder stays."""
        if not from_this_computer(request):
            raise ProjectError(ONLY_HERE, 403)
        hub.store.get_project(project)                  # 404 first
        folders.forget(project)
        return {"local": True, **folders.state(project)}
