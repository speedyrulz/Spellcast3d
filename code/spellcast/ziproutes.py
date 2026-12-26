"""Routes of a project's backup, apart from server.py (whose create_app registers them): made (POST .../backup), opened
(POST /api/open-backup) and followed (GET /api/transfer). The work is in projectzip.py, in a thread; one runs at a time.

While a project is packed nothing may change its files. A model's import, a save, painting and sculpting wait for the
two locks the backup holds, as they do for a prop duplicated. Every other request that changes the project is refused:
holds_still, which every route of the app goes through, lets only those pass that are known to do no harm (HARMLESS),
so a route added later is refused as well until it is named there. Jobs and Instant Meshes' viewer name their project
in the body: Hub.check_not_copying refuses them.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Callable

from fastapi import FastAPI, Request

from . import dialogs, projectzip
from .projects import ProjectError
from .projectzip import Cancelled, Transfer

if TYPE_CHECKING:
    from .server import Hub

log = logging.getLogger(__name__)

# (The page knows this refusal by its first words, and sends a setting again later: actions.js backingUp.)
BEING_BACKED_UP = ("This project is being backed up, and nothing in it can change meanwhile. Wait until the backup is "
                   "done, or cancel it, then try again.")
ONE_AT_A_TIME = "Another backup is being made or opened. Wait until it is done, or cancel it, then try again."
PICKING = "The window to choose a backup is open already. If you do not see it, look behind the browser."
FAILED = {"backup": "The backup failed, so no zip file was made. The details are in code/logs/hub.log.",
          "open": "The backup could not be opened. The details are in code/logs/hub.log."}
# The requests that may change a project while it is backed up: what the page does by itself (its small pictures, the
# stage it shows, the empty draft), and the paintings and shapes that wait for the backup, so that no work is lost.
_PROP = "/api/projects/{project}/props/{prop_id}"
HARMLESS = frozenset({
    ("PATCH", "/api/projects/{project}"),
    ("POST", "/api/projects/{project}/draft"),
    ("POST", "/api/projects/{project}/backup"),             # (says itself that one runs)
    ("POST", "/api/projects/{project}/game-folder"),        # (kept apart from the project, on this PC)
    ("DELETE", "/api/projects/{project}/game-folder"),
    ("PUT", f"{_PROP}/thumbs/{{stage}}"),
    ("PUT", f"{_PROP}/projection/paint"),
    ("PUT", f"{_PROP}/omnitexture/paint"),
    ("PUT", f"{_PROP}/mesh/shape"),
    ("DELETE", f"{_PROP}/mesh/shape"),
})
SETTLED_WITHIN = 3.0        # seconds a backup waits for the changes on their way when it is asked for


def holds_still(hub: Hub) -> Callable[[Request], AsyncIterator[None]]:
    """The dependency of every route: 409 for a change of the project that is being backed up, and the changes under
    way counted (Hub.changing)."""
    async def dependency(request: Request) -> AsyncIterator[None]:
        project = request.path_params.get("project")
        if project is None or request.method in ("GET", "HEAD") \
                or (request.method, getattr(request.scope.get("route"), "path", "")) in HARMLESS:
            yield
            return
        hub.check_not_backing_up(project)
        key = project.casefold()
        hub.changing[key] += 1
        try:
            yield
        finally:
            hub.changing[key] -= 1
            if not hub.changing[key]:
                del hub.changing[key]

    return dependency


class Transfers:
    """The backup being made or opened, or the one that ended last."""

    def __init__(self, hub: Hub):
        self.hub = hub
        self.last: Transfer | None = None
        self.task: asyncio.Task[None] | None = None
        self.taken = False          # one is asked for, or runs
        self.picking = False        # the window to choose a zip is open
        self.begun = False          # its task runs (cancelled before that, it would never let go)
        self.at_work = False        # its thread runs: it stops by itself (Transfer.check)
        self.closed = False

    def snapshot(self) -> dict[str, Any] | None:
        return self.last.to_dict() if self.last is not None else None

    async def back_up(self, project: str) -> dict[str, Any]:
        """A backup of the project begins -> the transfer."""
        hub = self.hub
        self._take()
        try:
            hub.backing_up = project        # first: from now on no change of it begins
            for _ in range(int(SETTLED_WITHIN / 0.05)):         # (a setting of a moment ago, on its way)
                if not hub.changing[project.casefold()]:
                    break
                await asyncio.sleep(0.05)
            self._check_idle(project)
            await asyncio.to_thread(projectzip.check_room, hub.store, project)
            self._check_idle(project)
        except BaseException:
            self._let_go()
            raise
        return self._start(Transfer("backup", project), self._pack)

    def _check_idle(self, project: str) -> None:
        hub, key = self.hub, project.casefold()
        hub.check_not_busy(project)
        if hub.changing[key] or any(n and str(p).casefold() == key for counter in (hub.submitting, hub.painting)
                                    for (p, _prop_id), n in list(counter.items())):
            from .server import PROJECT_BUSY

            raise ProjectError(PROJECT_BUSY, 409)

    async def _pack(self, transfer: Transfer) -> dict[str, Any]:
        hub = self.hub
        with hub.importing_into(transfer.project):              # (no rename, and no tidying away)
            async with hub.import_lock, hub.export_lock:        # another project's import or save comes first
                return await self._in_thread(projectzip.pack, transfer.project, transfer)

    async def open(self, pick: Callable[[], str | None]) -> dict[str, Any] | None:
        """The backup the artist picks is opened -> the transfer, or None when none was picked."""
        if self.picking:
            raise ProjectError(PICKING, 409)
        self._check_free()
        self.picking = True
        try:
            chosen = await asyncio.to_thread(pick)
        finally:
            self.picking = False
        if not chosen:
            return None
        self._take()        # (another one may run since)

        async def unpack(transfer: Transfer) -> dict[str, Any]:
            return await self._in_thread(projectzip.unpack, Path(chosen), transfer)

        return self._start(Transfer("open"), unpack)

    def cancel(self) -> dict[str, Any] | None:
        if self.last is not None and self.last.state == "running":
            self.last.stopped.set()
            if self.begun and not self.at_work and self.task is not None:
                self.task.cancel()          # it waits for a lock
        return self.snapshot()

    async def close(self) -> None:
        """The hub closes: what runs is cancelled, and tidies up after itself."""
        self.closed = True
        self.cancel()
        if self.task is not None:
            await asyncio.wait([self.task])

    def _check_free(self) -> None:
        if self.taken or self.closed:
            raise ProjectError(ONE_AT_A_TIME, 409)

    def _take(self) -> None:
        self._check_free()
        self.taken = True

    def _let_go(self) -> None:
        self.taken = self.begun = self.at_work = False
        self.hub.backing_up = None

    def _start(self, transfer: Transfer, work: Callable[[Transfer], Any]) -> dict[str, Any]:
        self.last = transfer
        self.task = asyncio.create_task(self._run(transfer, work), name=f"{transfer.kind}-{transfer.id}")
        return transfer.to_dict()

    async def _in_thread(self, work: Callable[..., dict[str, Any]], *args: Any) -> dict[str, Any]:
        self.at_work = True
        return await asyncio.to_thread(work, self.hub.store, *args)

    async def _run(self, transfer: Transfer, work: Callable[[Transfer], Any]) -> None:
        state, error = "failed", FAILED[transfer.kind]
        self.begun = True
        try:
            transfer.check()
            transfer.result = await work(transfer)
            state, error = "done", None
        except (Cancelled, asyncio.CancelledError):
            state, error = "cancelled", None
        except ProjectError as e:
            error = str(e)
        except Exception:
            log.exception("%s of %s failed", transfer.kind, transfer.project or "a backup")
        finally:
            self._let_go()          # before the page learns that it is over, and saves something
            transfer.error, transfer.state = error, state


def register(app: FastAPI, hub: Hub) -> None:
    transfers = hub.transfers = Transfers(hub)

    @app.post("/api/projects/{project}/backup")
    async def back_up(project: str) -> dict[str, Any]:
        """The project is packed into a zip in the exports folder (projectzip.pack) -> the transfer (GET
        /api/transfer), at once. 409 while a job, an import, a save, a fade or a copy of the project is under way or
        another backup is made or opened; 507 when the disk has no room for it."""
        return await transfers.back_up(project)

    @app.post("/api/open-backup")
    async def open_backup(request: Request) -> dict[str, Any]:
        """Opens the file window of this computer for a .zip, and the project in it becomes one of the projects
        (projectzip.unpack: under its own name, or "<name> (2)" when that is taken) -> the transfer, once a file is
        picked, or {"cancelled": true}. 409 when no window can be shown here or another backup is made or opened."""
        from .server import LOCAL_CLIENTS

        by_hand = f"unpack its zip into the projects folder ({hub.store.root}) yourself, then reload the page."
        if request.client is None or request.client.host not in LOCAL_CLIENTS:
            raise ProjectError(f"A backup can only be chosen on the computer Spellcast3D runs on. To open one from "
                               f"here, {by_hand}", 409)
        if dialogs.unavailable():
            raise ProjectError(f"Spellcast3D cannot show a file window here. To open a backup, {by_hand}", 409)
        try:
            return await transfers.open(dialogs.pick_zip) or {"cancelled": True}
        except dialogs.DialogError as e:
            log.warning("The file window failed: %s", e)
            raise ProjectError(f"The file window did not open. Try again, or {by_hand}", 409) from e

    @app.get("/api/transfer")
    async def transfer() -> dict[str, Any] | None:
        """The backup being made or opened, or the one that ended last (null: none since the hub started): {"id",
        "kind": "backup" | "open", "project": the one backed up, "state": "running" | "done" | "failed" | "cancelled",
        "phase": "checking" | "packing" | "unpacking", "done", "total": bytes (0: not known yet), "error": why it
        failed, "result": {"file", "path", "bytes"} of a backup, {"project", "name", "wanted", "renamed"} of an opened
        one}."""
        return transfers.snapshot()

    @app.post("/api/transfer/cancel")
    async def cancel_transfer() -> dict[str, Any] | None:
        """Stops the one that runs -> the transfer, still running until its files are tidied away. Nothing happens
        when none runs."""
        return transfers.cancel()

    @app.post("/api/transfer/show")
    async def show_backup(request: Request) -> dict[str, Any]:
        """The backup made last, shown in the file manager -> {"ok": true}. 409 when there is none or no window can be
        opened here, 404 when its file is gone."""
        last = transfers.last
        if last is None or last.kind != "backup" or last.state != "done" or last.result is None:
            raise ProjectError("There is no finished backup to show.", 409)
        path = Path(last.result["path"])
        if not await asyncio.to_thread(path.is_file):
            raise ProjectError(f"The backup is not there any more: {path}", 404)
        if not await asyncio.to_thread(hub.explorer, request, path, True):
            raise ProjectError(f"The folder could not be opened here. The backup is {path}", 409)
        return {"ok": True}
