"""The PC stays awake while a job is at work (spellcast/awake.py), with a stand-in for Windows' call."""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from spellcast import awake
from spellcast.jobs import Job, JobQueue
from spellcast.settings import SettingsError, SettingsStore

ON = awake.ES_CONTINUOUS | awake.ES_SYSTEM_REQUIRED
OFF = awake.ES_CONTINUOUS


class Windows:
    """kernel32.SetThreadExecutionState: notes what it was asked, and on which thread."""

    def __init__(self, result: int = ON):
        self.asked: list[int] = []
        self.threads: set[int] = set()
        self.result = result
        self.called = asyncio.Event()

        def call(flags: int) -> int:
            self.asked.append(flags)
            self.threads.add(threading.get_ident())
            self.called.set()
            return self.result

        self.SetThreadExecutionState = call

    async def next(self) -> int:
        await asyncio.wait_for(self.called.wait(), 60)
        self.called.clear()
        return self.asked[-1]


def pretend(monkeypatch: pytest.MonkeyPatch, windows: Windows) -> None:
    monkeypatch.setattr(awake, "WINDOWS", True)
    monkeypatch.setattr(awake, "_failed", False)
    monkeypatch.setattr(awake, "LOOK_EVERY", 0.01)
    monkeypatch.setattr(awake.ctypes, "WinDLL", lambda *a, **k: windows, raising=False)


def settings_of(tmp_path: Path) -> SettingsStore:
    return SettingsStore(user_file=tmp_path / "settings.json")


def test_it_is_held_around_a_job_and_cleared_on_every_way_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        windows = Windows()
        pretend(monkeypatch, windows)
        settings = settings_of(tmp_path)
        assert settings.get()["keep_awake"] is True
        async with awake.held(settings):
            assert windows.asked == [ON]
        assert windows.asked == [ON, OFF]
        with pytest.raises(RuntimeError):
            async with awake.held(settings):
                raise RuntimeError("crashed")
        assert windows.asked[2:] == [ON, OFF]

        async def forever() -> None:
            async with awake.held(settings):
                await asyncio.Event().wait()

        windows.called.clear()
        task = asyncio.create_task(forever())
        assert await windows.next() == ON
        task.cancel()               # as when Spellcast3D closes
        await asyncio.gather(task, return_exceptions=True)
        assert windows.asked[4:] == [ON, OFF]
        assert windows.threads == {threading.get_ident()}

    asyncio.run(main())


def test_the_setting_takes_effect_while_a_job_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        windows = Windows()
        pretend(monkeypatch, windows)
        settings = settings_of(tmp_path)
        settings.patch({"keep_awake": False})
        async with awake.held(settings):
            assert windows.asked == []
            settings.patch({"keep_awake": True})
            assert await windows.next() == ON
            settings.patch({"keep_awake": False})
            assert await windows.next() == OFF
        with pytest.raises(SettingsError):
            settings.patch({"keep_awake": "yes"})

    asyncio.run(main())


def test_a_failing_call_is_logged_once_and_harms_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         caplog: pytest.LogCaptureFixture) -> None:
    async def main() -> None:
        pretend(monkeypatch, Windows(result=0))
        for _ in range(2):
            async with awake.held(settings_of(tmp_path)):
                pass

    with caplog.at_level(logging.WARNING, "spellcast.awake"):
        asyncio.run(main())
    assert len(caplog.records) == 1


def test_elsewhere_nothing_is_called(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        windows = Windows()
        pretend(monkeypatch, windows)
        monkeypatch.setattr(awake, "WINDOWS", False)
        async with awake.held(settings_of(tmp_path)):
            pass
        assert windows.asked == []

    asyncio.run(main())


def test_the_job_worker_holds_it_while_a_job_runs_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        windows = Windows()
        pretend(monkeypatch, windows)
        procman: Any = SimpleNamespace(install_wait=lambda tool: None)
        queue = JobQueue(procman, None, settings_of(tmp_path), {}, None)        # type: ignore[arg-type]
        during: list[list[int]] = []
        ran = asyncio.Event()

        async def run(job: Job) -> None:
            during.append(list(windows.asked))
            queue._finish(job, "done", "Done.")
            ran.set()

        monkeypatch.setattr(queue, "_run", run)
        queue.start()
        assert windows.asked == []          # an empty queue holds nothing
        queue._jobs["j_1"] = Job(id="j_1", stage="mesh", tool="pixal3d", project="Demo", prop_ids=["p_1"], params={})
        queue._wake.set()
        await asyncio.wait_for(ran.wait(), 60)
        assert during == [[ON]] and windows.asked == [ON, OFF]
        await queue.close()

    asyncio.run(main())
