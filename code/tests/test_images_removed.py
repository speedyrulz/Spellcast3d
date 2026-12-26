"""A generation job's pictures join those the prop has when it ends: one the artist removed while it ran stays
removed."""

from __future__ import annotations

from pathlib import Path

from spellcast.adapters.images_common import results_patch
from spellcast.projects import ProjectStore
from test_core import PNG


def test_a_picture_removed_while_generate_ran_stays_removed(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "projects")
    store.create_project("P")
    pid = store.add_prop("P", "Chair")["id"]
    first, second = store.add_images("P", pid, [(PNG, "a.png"), (PNG, "b.png")])["images"]["candidates"]
    started = store.get_prop("P", pid)["images"]        # the prop as the job found it
    store.remove_image("P", pid, first)
    imported = store.add_images("P", pid, [(PNG, "c.png")])["images"]["candidates"][-1]

    after = store.apply_stage_patch("P", pid, "images", results_patch(started, [], []))["images"]
    assert after["candidates"] == [second, imported], "a job that made none"
    after = store.apply_stage_patch("P", pid, "images", results_patch(started, ["images/0001.png"], [5]))["images"]
    assert after["candidates"] == [second, imported, "images/0001.png"] and after["chosen"] == "images/0001.png"
