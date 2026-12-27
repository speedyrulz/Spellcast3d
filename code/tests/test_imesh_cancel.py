"""A cancel while Instant Meshes solves a mesh: its words say that the mesh is finished first (adapters/imesh.py)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from spellcast.adapters import imesh
from spellcast.adapters.base import StageContext


def test_the_cancel_is_answered_until_the_mesh_is_done(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        cancel = {"now": False}
        words: list[str] = []
        said = asyncio.Event()
        solved = asyncio.Event()

        async def post(*args: Any, **kwargs: Any) -> dict[str, Any]:
            cancel["now"] = True        # Stop is pressed while the mesh is being solved
            await solved.wait()
            return {}

        def report(fraction: float, message: str) -> None:
            words.append(message)
            if message.startswith("Stopping"):
                said.set()

        monkeypatch.setattr(imesh, "_post", post)
        ctx = StageContext(project="Demo", prop_id="p_1", prop_dir=tmp_path, base_url="http://x",
                           client=None, settings={}, report=report,  # type: ignore[arg-type]
                           cancelled=lambda: cancel["now"])
        task = asyncio.create_task(imesh.ImeshAdapter._retopo(ctx, {}))
        await asyncio.wait_for(said.wait(), 60)
        solved.set()
        assert await task == {}
        assert words[0] == "Retopologizing and unwrapping UVs..."
        assert words[-1] == ("Stopping after this mesh: Instant Meshes can’t stop in the middle of one, so it "
                             "finishes and is saved")

    asyncio.run(main())
