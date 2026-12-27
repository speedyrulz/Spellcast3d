"""Windows does not put the PC to sleep while a job is at work (JobQueue._work), or while jobs wait for a tool that is
being installed (JobQueue._job_to_run), unless Settings' "Keep this PC awake while jobs run" (keep_awake) is off. The
screen may still switch off. It does not stop a sleep chosen by hand, a closed lid, or a restart by Windows Update.
Nothing on other systems.

SetThreadExecutionState belongs to the thread that called it, so it is set and cleared on the event loop's thread
alone."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import logging
import os
from typing import AsyncIterator

from .settings import SettingsStore

log = logging.getLogger(__name__)

WINDOWS = os.name == "nt"
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
LOOK_EVERY = 1.0        # seconds between looks at the setting while it is held
_failed = False         # a failure is logged once


def _say_once() -> None:
    global _failed
    if not _failed:
        _failed = True
        log.warning("Windows could not be asked to stay awake; the PC may go to sleep while jobs run.",
                    exc_info=True)


def _set(on: bool) -> None:
    try:
        call = ctypes.WinDLL("kernel32", use_last_error=True).SetThreadExecutionState
        call.argtypes = [ctypes.c_uint32]
        call.restype = ctypes.c_uint32
        if not call(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)):     # 0: it failed
            raise OSError("SetThreadExecutionState failed")
    except Exception:
        _say_once()


async def _follow(settings: SettingsStore, on: bool) -> None:
    """Takes a change of the setting at once, while the job (or the wait) goes on."""
    while True:
        await asyncio.sleep(LOOK_EVERY)
        wanted = _wanted(settings)
        if wanted != on:
            on = wanted
            _set(on)


def _wanted(settings: SettingsStore) -> bool:
    try:
        return settings.get().get("keep_awake", True) is not False
    except Exception:
        _say_once()
        return False


@contextlib.asynccontextmanager
async def held(settings: SettingsStore) -> AsyncIterator[None]:
    """Around a job's run, or the wait for one: the PC stays awake as long as this is entered."""
    if not WINDOWS:
        yield
        return
    on = _wanted(settings)
    if on:
        _set(True)
    follower = asyncio.create_task(_follow(settings, on), name="keep-awake")
    try:
        yield
    finally:
        follower.cancel()
        _set(False)         # (also when it is not set: clearing again does nothing)
