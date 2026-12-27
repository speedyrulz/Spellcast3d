"""The bake a prop keeps beside the one it shows, and "Go back to the bake before" (spellcast/otherbake.py). What must never
happen is tested first of all: neither bake, nor what is painted on it, goes without a new bake in its place and the
artist's yes, and none comes back as up to date when it is not. Instant Meshes is played by fake_tool.py, its folders'
clean-up by the launcher itself. These run on every system.
"""

from __future__ import annotations

import asyncio
import copy
import json
import shutil
import threading
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from spellcast import bakeroutes, lods, otherbake, paths, projects, propcopy
from spellcast.adapters import projection
from spellcast.jobs import JobError
from spellcast.projects import DEFAULT_STAGE_SETTINGS, ProjectError, ProjectStore
from spellcast.server import MAP_VERSION
from test_keep_painting import FIRST, OWN, SECOND, _block, _keep, _painted, _stroke, _yes, hub
from test_lods import METHOD, PAINTED, _baked, _bytes, _made, _own, _quick, _run, _until, _variant, store
from test_project_zip import _open, _pack
from test_projection_hub import _bake, _bake_status, launcher, tiny_png, wait_for
from test_prop_copy import _link

__all__ = ["_quick", "hub", "launcher", "store"]        # (fixtures)
THIRD, FOURTH = (f"projection/bake_{n:03d}/projection.glb" for n in (3, 4))


def _folders(store: ProjectStore, pid: str, root: str = "projection") -> list[str]:
    return sorted(p.name for p in (store.prop_dir("P", pid) / root).glob("bake_*"))


def _set(store: ProjectStore, pid: str, **settings: Any) -> None:
    store.patch_prop("P", pid, {"projection": {"settings": settings}})


def _swap(store: ProjectStore, pid: str) -> dict[str, Any]:
    block = _block(store, pid)
    return store.other_bake("P", pid, block["glb"], block["previous"]["glb"])["projection"]


def _two(store: ProjectStore, tmp_path: Path, *kinds: str, on: bool = False, params: dict[str, Any] | None = None) -> str:
    """A prop with a painted bake, baked again."""
    pid = _painted(store, *kinds, on=on)
    job, _ = _run(store, tmp_path, [pid], {"again": True, **(params or {})})
    assert job["status"] == "done", job
    assert _block(store, pid)["glb"] == SECOND and _block(store, pid)["previous"]["glb"] == FIRST
    return pid


def _refused(call: Callable[[], Any], words: str) -> None:
    with pytest.raises(ProjectError) as refused:
        call()
    assert refused.value.status_code == 409 and str(refused.value) == words


# ---- one list of what is a bake's ---------------------------------------------------------------------------

def test_every_key_of_the_projection_is_a_bakes_or_the_props(store: ProjectStore, tmp_path: Path) -> None:
    """A key added to the projection must be put where it belongs: a bake's own goes and comes with it."""
    pid = _two(store, tmp_path)
    _stroke(store, pid, SECOND)
    store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(22)], "picked": 22, "method": METHOD,
                                                 "source": "mesh/mesh.glb"})
    assert set(_block(store, pid)) == {*otherbake.BAKE_KEYS, "settings", "previous"}
    assert set(projects.STAGE_DEFAULTS["projection"]["outputs"]) <= set(otherbake.BAKE_KEYS)
    # ... and every setting is one the baker takes, or one of the two that say what the prop's next bake is to do.
    assert set(DEFAULT_STAGE_SETTINGS["projection"]) - set(projection.bake_settings({})) == {"lods", "keep_painting"}


# ---- there and back --------------------------------------------------------------------------------------------

def test_the_two_bakes_are_swapped_with_all_that_is_theirs(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, "basecolor", "orm", on=True)
    first, files = _block(store, pid), _bytes(store.prop_dir("P", pid) / "projection")
    assert "previous" not in first
    job, _ = _run(store, tmp_path, [pid], {"again": True})
    assert job["status"] == "done" and not job["warnings"]
    second = _block(store, pid)
    assert second["glb"] == SECOND and _folders(store, pid) == ["bake_001", "bake_002"]
    store.set_thumb("P", pid, "projection", tiny_png(4, 2))

    back = _swap(store, pid)
    assert {k: v for k, v in back.items() if k not in ("previous", otherbake.SHARED, otherbake.BAKED_AT)} \
        == {k: v for k, v in first.items() if k != otherbake.BAKED_AT}
    assert [entry["of"] for entry in back["lods"]] == [FIRST, FIRST] and lods.lods_missing(store.get_prop("P", pid)) == []
    assert "projection" not in store.get_prop("P", pid)["thumbs"], "it showed the other bake"
    assert "previous" not in back["previous"] and back["previous"]["glb"] == SECOND
    now = _bytes(store.prop_dir("P", pid) / "projection")
    assert all(now[name] == data for name, data in files.items()), "no file of either changes"
    assert _swap(store, pid) == second, "twice is as it was"


def test_a_bakes_settings_go_and_come_with_it(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, on=False)
    _set(store, pid, texture_size=1024, quality=1, height=True)
    _run(store, tmp_path, [pid])
    _set(store, pid, texture_size=2048, quality=3, height=False)
    _run(store, tmp_path, [pid], {"again": True})
    _set(store, pid, normal_y="directx", keep_painting=False, lods=True)       # (for the next bake: not baked yet)

    def now(*keys: str) -> list[Any]:
        settings = _block(store, pid)["settings"]
        return [settings[key] for key in keys]

    each = ("texture_size", "quality", "height", "normal_y")
    assert now(*each) == [2048, 3, False, "directx"]
    _swap(store, pid)
    assert now(*each) == [1024, 1, True, "opengl"], "as it was made"
    assert now("keep_painting", "lods") == [False, True], "what the next bake is to do stays the prop's"
    _swap(store, pid)
    assert now(*each) == [2048, 3, False, "directx"], "a setting changed for the next bake is there again too"
    # Without its bake.json nobody knows: the prop keeps the settings it has.
    (store.prop_dir("P", pid) / "projection/bake_002/bake.json").write_text("{", encoding="utf-8")
    _set(store, pid, keep_painting=True, lods=False)
    _run(store, tmp_path, [pid], {"again": True})
    assert "settings" not in _block(store, pid)["previous"]
    _swap(store, pid)
    assert now(*each) == [2048, 3, False, "directx"]


def test_each_painting_stays_with_its_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    maps = [store.prop_dir("P", pid) / f"projection/bake_{n:03d}/maps/basecolor.png" for n in (1, 2)]
    _swap(store, pid)
    _stroke(store, pid, FIRST, "normal", b"on the older one")
    _refused(lambda: store.paint_target("P", pid, SECOND, 4, 2), projects.OTHER_SHOWN)
    assert set(_block(store, pid)["painted_maps"]) == {"basecolor", "normal"}
    _swap(store, pid)
    assert set(_block(store, pid)["painted_maps"]) == {"basecolor"} and [m.read_bytes() for m in maps] == [PAINTED] * 2
    _refused(lambda: _stroke(store, pid, FIRST), projects.BAKED_AGAIN)


def test_a_second_click_does_not_swap_back(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    store.other_bake("P", pid, SECOND, FIRST)
    before = store.get_prop("P", pid)
    for leave, want in ((SECOND, FIRST), (FIRST, THIRD), (None, None), (FIRST, FIRST)):
        _refused(lambda: store.other_bake("P", pid, leave, want), otherbake.MOVED_ON)
    assert store.get_prop("P", pid) == before
    alone = _painted(store, name="Crate")
    _refused(lambda: store.other_bake("P", alone, FIRST, SECOND), otherbake.NONE_KEPT)


# ---- the next bake ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("back", [False, True])
def test_the_next_bake_keeps_the_one_on_screen_and_the_other_goes(store: ProjectStore, tmp_path: Path, back: bool) -> None:
    pid = _two(store, tmp_path, on=True)
    if back:
        _swap(store, pid)
    shown = _block(store, pid)["glb"]
    strange = store.prop_dir("P", pid) / "projection" / "bake_notes"
    strange.mkdir()
    job, bakes = _run(store, tmp_path, [pid], {"again": True})
    assert job["status"] == "done", job
    # A launcher from before this reads "keep" alone, and keeps the two newest besides: it would remove the first one.
    asked = next(bake for bake in bakes if bake["out_root"].endswith("projection"))
    assert asked["keep"] == "bake_001" and asked["keep_too"] == ["bake_002"]
    block, kept = _block(store, pid), Path(shown).parent.name
    assert block["glb"] == THIRD and block["previous"]["glb"] == shown
    assert _folders(store, pid) == sorted([kept, "bake_003", "bake_notes"])
    for size in ("4k", "2k"):
        left = _folders(store, pid, f"projection/lods/{size}")
        assert kept in left and "bake_003" in left, "its LODs stay with it, and no number is given twice"
    assert [entry["of"] for entry in block["previous"]["lods"]] == [shown, shown]
    assert all((store.prop_dir("P", pid) / file).is_file() for bake in otherbake.bakes(store.get_prop("P", pid))
               for entry in bake["lods"] for file in lods._files(entry))


@pytest.mark.parametrize("low, ends", [("FAKE_ERROR: No space left.", "error"), ("FAKE_HOLD", "cancelled"),
                                       ("FAKE_BAKE_DIE", "error")])
def test_a_bake_that_does_not_come_about_leaves_both(store: ProjectStore, tmp_path: Path, low: str, ends: str) -> None:
    pid = _two(store, tmp_path)
    _swap(store, pid)
    folder = store.prop_dir("P", pid)
    (folder / _variant(22)["obj"]).write_text(f"v 1 0 0\n{low}\n", encoding="utf-8")
    before, files = store.get_prop("P", pid), _bytes(folder / "projection")

    async def cancel(queue: Any, job: dict[str, Any]) -> None:
        await _until(lambda: "Fake baking" in queue.get(job["id"])["progress"]["message"], lambda: queue.get(job["id"]))
        queue.cancel(job["id"])

    job, _ = _run(store, tmp_path, [pid], {"again": True}, cancel if ends == "cancelled" else None)
    assert job["status"] == ends and store.get_prop("P", pid) == before and _bytes(folder / "projection") == files


def test_a_new_bake_that_cannot_be_recorded_leaves_both(store: ProjectStore, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _two(store, tmp_path)
    folder = store.prop_dir("P", pid) / "projection"
    before, write = store.get_prop("P", pid), store._write

    def full(*_args: Any) -> None:
        raise OSError(28, "No space left on device")

    (folder / "bake_003").mkdir()
    monkeypatch.setattr(store, "_write", full)
    with pytest.raises(OSError):
        store.apply_stage_patch("P", pid, "projection", {"glb": THIRD, "maps": [], "source_retopo": _variant(22)["obj"]})
    monkeypatch.setattr(store, "_write", write)
    assert store.get_prop("P", pid) == before and _folders(store, pid) == ["bake_001", "bake_002", "bake_003"]
    # ... and what lies there of it is out of the way before the next bake, which a launcher of before this would count.
    job, _ = _run(store, tmp_path, [pid], {"again": True})
    assert job["status"] == "done" and _folders(store, pid) == ["bake_002", "bake_003"]


def test_only_bakes_of_the_prop_are_removed_and_never_through_a_link(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    outside, root = tmp_path / "outside", store.prop_dir("P", pid) / "projection"
    (outside / "bake_007").mkdir(parents=True)
    (outside / "bake_007" / "keep.txt").write_text("x", encoding="utf-8")
    _link(root / "bake_009", outside / "bake_007")
    (root / "bake_008.tmp").mkdir()
    (root / "bake_004").write_text("a file", encoding="utf-8")
    (root / "bake_006").mkdir()
    (root / "lods").mkdir()
    _link(root / "lods" / "2k", outside)
    otherbake.tidy(store.prop_dir("P", pid), store.get_prop("P", pid))
    assert "bake_006" in _folders(store, pid), "the newest one: its number is not given to another bake"
    otherbake.tidy(store.prop_dir("P", pid), store.get_prop("P", pid), newest=True)
    assert _folders(store, pid) == ["bake_001", "bake_002", "bake_004", "bake_008.tmp", "bake_009"]
    assert (outside / "bake_007" / "keep.txt").is_file()


def test_the_bakes_an_older_launcher_would_remove_are_held(store: ProjectStore, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """A bake that was never recorded lies there and cannot be removed: the launcher's "newest two" would be it and the
    new one, and only one name can be told to one of before this."""
    from spellcast import space

    pid = _two(store, tmp_path)
    (store.prop_dir("P", pid) / "projection/bake_005").mkdir()
    monkeypatch.setattr(space, "_remove", lambda _path: False)
    job, bakes = _run(store, tmp_path, [pid], {"again": True})
    assert job["status"] == "error" and otherbake.HELD in job["errors"][pid] and not bakes
    assert _folders(store, pid) == ["bake_001", "bake_002", "bake_005"]


def test_the_launcher_leaves_all_the_bakes_it_is_told_to(launcher: Any) -> None:
    _, client, prop_dir, _ = launcher
    out = prop_dir / "projection"
    for number in (1, 2, 3, 4):
        (out / f"bake_{number:03d}").mkdir(parents=True)
    task = _bake(client, prop_dir, "ok", keep="bake_001", keep_too=["bake_003"]).json()["task_id"]
    assert _bake_status(client, task)["state"] == "done"
    assert sorted(p.name for p in out.iterdir()) == ["bake_001", "bake_003", "bake_004", "bake_005"]


# ---- the painting of the bake that goes ------------------------------------------------------------------------

def _asks(store: ProjectStore, tmp_path: Path, pid: str, params: dict[str, Any] | None = None) -> str:
    """The job is refused for the prop, and both bakes stay -> what is said."""
    before, files = store.get_prop("P", pid), _bytes(store.prop_dir("P", pid))
    job, bakes = _run(store, tmp_path, [pid], {"again": True, **(params or {})})
    assert job["status"] == "error" and not bakes, job
    assert store.get_prop("P", pid) == before and _bytes(store.prop_dir("P", pid)) == files
    return job["errors"][pid]


def test_a_painting_the_shown_bake_has_too_needs_no_yes(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path, "basecolor", "orm")
    for back in (False, True, False):
        if back:
            _swap(store, pid)
        prop = store.get_prop("P", pid)
        shown, other = otherbake.bakes(prop)
        assert not otherbake.own_painting(shown, other) and not otherbake.own_painting(other, shown)
        assert otherbake.lost_by_baking(prop, store.prop_dir("P", pid)) is None
        assert _run(store, tmp_path, [pid], {"again": True})[0]["status"] == "done"
    assert set(_block(store, pid)["painted_maps"]) == {"basecolor", "orm"}


def test_painting_of_its_own_goes_only_with_the_artists_yes(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    _stroke(store, pid, SECOND, "normal")               # on the newer one alone ...
    assert otherbake.lost_by_baking(store.get_prop("P", pid), store.prop_dir("P", pid)) is None, "it stays"
    _swap(store, pid)                                   # ... which goes, now that the older one is on screen
    assert _asks(store, tmp_path, pid).startswith(projection.OTHER_PAINTED)
    shown, other = _block(store, pid)["painted"], _block(store, pid)["previous"]["painted"]
    assert shown != other
    # A yes to the one is none for the other
    assert _asks(store, tmp_path, pid, {"replace_painting": {pid: other}}).startswith(projection.OTHER_PAINTED)
    assert _asks(store, tmp_path, pid, {"replace_other": {pid: shown}}).startswith(projection.OTHER_PAINTED_SINCE)
    assert _asks(store, tmp_path, pid, {"replace_other": {"p_other": other}}).startswith(projection.OTHER_PAINTED)
    job, _ = _run(store, tmp_path, [pid], {"again": True, "replace_other": {pid: other}})
    assert job["status"] == "done" and _folders(store, pid) == ["bake_001", "bake_003"]
    # The yes is used up: that painting is gone, and another one has another stamp
    assert _block(store, pid)["painted"] > other


def test_a_painting_that_was_replaced_is_there_until_the_artist_lets_it_go(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)
    _keep(store, pid, False)
    assert _run(store, tmp_path, [pid], _yes(store, pid))[0]["status"] == "done"
    block = _block(store, pid)
    assert "painted" not in block and otherbake.own_painting(block["previous"], block)
    assert _asks(store, tmp_path, pid).startswith(projection.OTHER_PAINTED)
    assert _swap(store, pid)["painted_maps"] == {"basecolor": "kept"}
    maps = store.prop_dir("P", pid) / "projection/bake_001/maps"
    assert (maps / "basecolor.png").read_bytes() == PAINTED and (maps / "basecolor.unpainted.png").read_bytes() == OWN
    _keep(store, pid, True)
    job, _ = _run(store, tmp_path, [pid], {"again": True})      # (the other one has none: it may go)
    assert job["status"] == "done" and _block(store, pid)["painted_maps"] == {"basecolor": "kept"}


@pytest.mark.parametrize("change", ["lost", "smaller"])
def test_a_painting_kept_in_part_is_still_the_older_bakes_own(store: ProjectStore, tmp_path: Path, change: str) -> None:
    pid = _painted(store, "basecolor", "orm")
    if change == "lost":
        (store.prop_dir("P", pid) / "projection/bake_001/maps/orm.unpainted.png").unlink()
    else:
        with store._editing("P") as data:
            data["props"][0]["projection"]["stats"]["resolution"] = 4096
        _set(store, pid, texture_size=1024)
    job, _ = _run(store, tmp_path, [pid], _yes(store, pid))
    assert job["status"] == "done" and "basecolor" in _block(store, pid)["painted_maps"]
    assert _asks(store, tmp_path, pid).startswith(projection.OTHER_PAINTED)


def test_a_painting_is_shared_with_that_one_bake_alone(store: ProjectStore, tmp_path: Path) -> None:
    """An older version baked the prop again: the bake the painting was on too is gone, and projection.previous is not."""
    pid = _two(store, tmp_path)
    prop = store.get_prop("P", pid)
    shown, other = otherbake.bakes(prop)
    assert shown[otherbake.SHARED]["of"] == FIRST and other[otherbake.SHARED]["of"] == SECOND
    assert not otherbake.own_painting(other, shown) and otherbake.own_painting(other, None)
    with store._editing("P") as data:
        data["props"][0]["projection"].update(glb=THIRD, painted=None)
    prop = store.get_prop("P", pid)
    assert otherbake.own_painting(prop["projection"]["previous"], prop["projection"])


def test_a_new_bake_with_the_number_of_a_deleted_one_has_nothing_of_the_older_ones_painting(store: ProjectStore,
                                                                                            tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    shutil.rmtree(store.prop_dir("P", pid) / "projection" / "bake_002")       # by hand
    yes = {"replace_painting": {pid: _block(store, pid)["painted"]}}
    job, _ = _run(store, tmp_path, [pid], {"again": True, **yes})
    shown = _block(store, pid)
    assert job["status"] == "done" and (shown["glb"], shown["previous"]["glb"]) == (SECOND, FIRST)
    assert otherbake.own_painting(shown["previous"], shown)
    assert _asks(store, tmp_path, pid).startswith(projection.OTHER_PAINTED)


def test_a_painting_whose_colours_under_it_changed_is_the_older_bakes_own(store: ProjectStore, tmp_path: Path,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """The adapter's word of it: all of it kept, but not as it looked."""
    pid = _painted(store)
    save, patches = store.apply_stage_patch, []

    def changed(project: str, prop_id: str, stage: str, patch: dict[str, Any], *args: Any, **more: Any) -> Any:
        patches.append(copy.deepcopy(patch))
        return save(project, prop_id, stage, patch, *args, **more)

    monkeypatch.setattr(store, "apply_stage_patch", changed)
    get, told = projection._tell, []

    def tell(ctx: Any, kept: dict[str, Any]) -> None:
        kept["changed"] = True
        told.append(kept)
        get(ctx, kept)

    monkeypatch.setattr(projection, "_tell", tell)
    assert _run(store, tmp_path, [pid], {"again": True})[0]["status"] == "done" and told
    assert patches[0]["painting"]["whole"] is False
    block = _block(store, pid)
    assert block["painted_maps"] and otherbake.own_painting(block["previous"], block)
    assert not otherbake.own_painting(block, block["previous"])
    assert _asks(store, tmp_path, pid).startswith(projection.OTHER_PAINTED)


def test_a_new_stamp_is_above_both_bakes_stamps(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    with store._editing("P") as data:
        data["props"][0]["projection"]["previous"]["painted"] = 9 * 10 ** 15        # (a clock that was put back since)
    assert _stroke(store, pid, SECOND)["projection"]["painted"] == 9 * 10 ** 15 + 1
    yes = {"replace_other": {pid: 9 * 10 ** 15}}
    assert _run(store, tmp_path, [pid], {"again": True, **yes})[0]["status"] == "done"
    assert _block(store, pid)["painted"] > 9 * 10 ** 15 + 1


def test_only_lods_ask_for_no_yes(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path, on=True)
    _stroke(store, pid, SECOND, "normal")
    _swap(store, pid)
    entry = _block(store, pid)["lods"][1]
    (store.prop_dir("P", pid) / entry["glb"]).unlink()
    parked = copy.deepcopy(_block(store, pid)["previous"])
    job, bakes = _run(store, tmp_path, [pid], {"only_lods": [pid]})
    assert job["status"] == "done" and len(bakes) == 1
    assert _block(store, pid)["glb"] == FIRST and _block(store, pid)["previous"] == parked
    folder = store.prop_dir("P", pid)
    assert all((folder / file).is_file() for made in parked["lods"] for file in lods._files(made))


@pytest.mark.parametrize("answers", [["p_1"], "p_1", True])
def test_the_yes_is_checked(store: ProjectStore, tmp_path: Path, answers: Any) -> None:
    with pytest.raises(JobError, match='"replace_other"'):
        _run(store, tmp_path, [_painted(store)], {"replace_other": answers})


def test_a_bake_whose_files_are_gone_is_not_kept(store: ProjectStore, tmp_path: Path) -> None:
    """The one kept until then stays, and what was painted on it is no longer on the other one."""
    pid = _two(store, tmp_path)
    (store.prop_dir("P", pid) / SECOND).unlink()
    prop = store.apply_stage_patch("P", pid, "projection", {"glb": THIRD, "maps": [], "source_retopo": _variant(22)["obj"]})
    other = prop["projection"]["previous"]
    assert other["glb"] == FIRST and otherbake.own_painting(other, prop["projection"])
    assert "bake_001" in _folders(store, pid)


# ---- out of date ----------------------------------------------------------------------------------------------------

def _retopo(store: ProjectStore, pid: str, *sizes: float, method: str = METHOD, **more: Any) -> None:
    store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(size) for size in sizes], "method": method,
                                                 "source": "mesh/mesh.glb", **more})


def _sculpted(store: ProjectStore, pid: str) -> None:
    with store._editing("P") as data:
        projects._shape_changed(data["props"][0], sculpted=True)


CHANGES: dict[str, Callable[[ProjectStore, str], Any]] = {
    "a new 3D model": lambda store, pid: store.apply_stage_patch("P", pid, "mesh", {"glb": "mesh/mesh.glb"}),
    "its clean mesh made again": lambda store, pid: _retopo(store, pid, 22, 4, 2, picked=22),
    "another size picked": lambda store, pid: _retopo(store, pid, 22, 4, 2, picked=4),
    "another method": lambda store, pid: _retopo(store, pid, 22, picked=22, method="imesh"),
    "sculpted": _sculpted,
    "a detail surface": lambda store, pid: store.apply_stage_patch("P", pid, "mesh", {
        "detail": {"file": "mesh/detail.glb", "triangles": 9}, "geometry": "pixal3d"}),
}


@pytest.mark.parametrize("change", CHANGES)
def test_what_puts_the_shown_bake_out_of_date_does_it_to_the_other_too(store: ProjectStore, tmp_path: Path,
                                                                       change: str) -> None:
    pid = _two(store, tmp_path)
    assert lods.bake_fresh(store.get_prop("P", pid)) and _swap(store, pid)["stale"] is False
    assert lods.bake_fresh(store.get_prop("P", pid)) and _swap(store, pid)["stale"] is False
    CHANGES[change](store, pid)
    if not lods.bake_fresh(store.get_prop("P", pid)):
        assert _block(store, pid)["previous"]["stale"] is True
        _swap(store, pid)
        assert not lods.bake_fresh(store.get_prop("P", pid))
    else:
        assert change == "a detail surface" and not projects.model_detail(store.get_prop("P", pid)["mesh"])
    if change == "its clean mesh made again":
        assert _block(store, pid)["low_remade"] == FIRST and _block(store, pid)["previous"]["low_remade"] == SECOND


def test_a_bake_replaced_as_another_clean_mesh_was_picked_comes_back_out_of_date(store: ProjectStore,
                                                                                 tmp_path: Path) -> None:
    pid = _painted(store)
    store.pick_retopo("P", pid, 4)
    job, _ = _run(store, tmp_path, [pid], _yes(store, pid))
    assert job["status"] == "done" and lods.bake_fresh(store.get_prop("P", pid))
    assert _swap(store, pid)["stale"] is True and lods.baked_size(store.get_prop("P", pid)) == 22
    assert _swap(store, pid)["stale"] is False


def test_painting_the_omnitexture_a_bake_was_made_from(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    with store._editing("P") as data:
        data["props"][0]["projection"]["previous"]["source_mesh"] = "omnitexture/ot_001/omni.glb"
    store.omnitexture_painted("P", pid, "omnitexture/ot_001/omni.glb")
    assert _block(store, pid)["stale"] is False and _block(store, pid)["previous"]["stale"] is True


@pytest.mark.parametrize("bad", [{"source_mesh": None}, {"source_retopo": None}])
def test_a_bake_that_does_not_say_what_it_was_made_from_comes_back_out_of_date(store: ProjectStore, tmp_path: Path,
                                                                               bad: dict[str, Any]) -> None:
    pid = _painted(store)
    with store._editing("P") as data:
        data["props"][0]["projection"].update(bad)
    _run(store, tmp_path, [pid], {"again": True})
    assert _swap(store, pid)["stale"] is True


def _set_method(store: ProjectStore, pid: str, method: str) -> None:
    store.patch_prop("P", pid, {"retopo": {"settings": {"method": method}}})


def test_the_method_switched_there_and_back(store: ProjectStore, tmp_path: Path) -> None:
    """A clean mesh set aside remembers of each bake whether it was up to date: a swap meanwhile mixes nothing up."""
    pid = _painted(store)
    other = next(method for method in projects.RETOPO_METHODS if method != METHOD)
    CHANGES["its clean mesh made again"](store, pid)                       # the first bake is out of date ...
    _run(store, tmp_path, [pid], _yes(store, pid) | {"again": True})       # ... and the second one is not
    assert [bake["stale"] for bake in otherbake.bakes(store.get_prop("P", pid))] == [False, True]
    _set_method(store, pid, other)
    assert store.get_prop("P", pid)["retopo"]["kept"][METHOD]["bake_stale"] == {SECOND: False, FIRST: True}
    # (LATO.2 or TriFlow has none yet: the clean mesh set aside is out of the prop, and its bakes stay as they are)
    _swap(store, pid)
    _set_method(store, pid, METHOD)
    assert _block(store, pid)["glb"] == FIRST and _block(store, pid)["stale"] is True
    assert _swap(store, pid)["stale"] is False


@pytest.mark.parametrize("noted, one, stale", [(False, True, False), (True, True, True), ({}, True, True),
                                               ({FIRST: False}, True, True), (False, False, True)])
def test_a_clean_mesh_set_aside_by_an_older_version_says_it_of_its_one_bake(store: ProjectStore, tmp_path: Path, noted: Any,
                                                                            one: bool, stale: bool) -> None:
    """(With two bakes nobody knows which of them it meant: out of date.)"""
    pid = _two(store, tmp_path)
    other = next(method for method in projects.RETOPO_METHODS if method != METHOD)
    _set_method(store, pid, other)
    with store._editing("P") as data:
        data["props"][0]["retopo"]["kept"][METHOD]["bake_stale"] = noted
        if one:
            del data["props"][0]["projection"]["previous"]
    _set_method(store, pid, METHOD)
    assert all(bake["stale"] is stale for bake in otherbake.bakes(store.get_prop("P", pid)))


# ---- a project an older Spellcast3D had open: it keeps projection.previous, and marks only the bake shown ------------------

def _older(store: ProjectStore, change: Callable[[dict[str, Any], dict[str, Any]], Any], at: str = "2031-01-01T00:00:00+00:00") -> None:
    """project.json as a version without a second bake writes it: `change`(the prop, the project), and the time."""
    file = store.project_dir("P") / projects.PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    assert data["props"][0]["projection"]["previous"][otherbake.SEEN]
    change(data["props"][0], data)
    data["updated"] = at
    file.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _mark(prop: dict[str, Any], _data: Any) -> None:
    prop["projection"]["stale"] = True


def _remade_aside(prop: dict[str, Any], _data: Any) -> None:
    """The clean mesh kept for another method made again, under its name, and the prop back on the method it had."""
    prop["retopo"]["kept"] = {"lato2": {"obj": "retopo/lato2.obj", "stats": {"seconds": 8}}}


@pytest.mark.parametrize("change, stale", [
    (_mark, True), (_remade_aside, True), (lambda p, _: p["projection"].update(glb=THIRD, previous=p["projection"]["previous"]), True),
    (lambda p, _: p["projection"]["previous"].pop(otherbake.SEEN), True),
    (lambda p, _: p.update(name="Tun", height_m=2.0), False), (lambda p, _: p["projection"].update(painted=77), False),
    (lambda p, d: d.update(ui={"stage": "retopo"}), False)])
def test_what_an_older_version_changed_puts_the_other_bake_out_of_date(store: ProjectStore, tmp_path: Path, change: Any,
                                                                       stale: bool) -> None:
    pid = _two(store, tmp_path)
    assert _block(store, pid)["previous"]["stale"] is False
    _older(store, change)
    assert _block(store, pid)["previous"]["stale"] is stale and otherbake.SEEN not in _block(store, pid)["previous"]
    _set(store, pid, quality=1)                         # ... and that is what is saved from now on
    assert _block(store, pid)["previous"]["stale"] is stale
    if (store.prop_dir("P", pid) / _block(store, pid)["glb"]).is_file():
        assert _swap(store, pid)["stale"] is stale


def test_beside_a_bake_that_was_out_of_date_no_older_version_leaves_a_mark(store: ProjectStore, tmp_path: Path) -> None:
    """The bake shown could not be marked any more, so any save of an older version counts; this version's own do not."""
    pid = _two(store, tmp_path)
    with store._editing("P") as data:
        data["props"][0]["projection"]["stale"] = True
    for _ in range(2):
        _set(store, pid, quality=1)
        store._cache.clear()
        assert _block(store, pid)["previous"]["stale"] is False
    _older(store, lambda _p, _d: None)
    assert _block(store, pid)["previous"]["stale"] is True


def test_a_clean_mesh_that_comes_back_does_not_undo_that(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    _set_method(store, pid, next(method for method in projects.RETOPO_METHODS if method != METHOD))
    assert store.get_prop("P", pid)["retopo"]["kept"][METHOD]["bake_stale"] == {SECOND: False, FIRST: False}
    _older(store, lambda p, _: p["retopo"]["kept"][METHOD].update(stats={"seconds": 9}))
    _set_method(store, pid, METHOD)
    assert _swap(store, pid)["stale"] is True


@pytest.mark.parametrize("shown_stale", [False, True])
def test_copied_renamed_unpacked_and_brought_back_the_other_bake_stays_up_to_date(store: ProjectStore, tmp_path: Path,
                                                                                  shown_stale: bool) -> None:
    pid = _two(store, tmp_path)
    if shown_stale:
        with store._editing("P") as data:
            data["props"][0]["projection"]["stale"] = True

    def fresh(where: ProjectStore, project: str) -> bool:
        where._cache.clear()
        return all(prop["projection"]["previous"]["stale"] is False for prop in where.get_project(project)["props"])

    propcopy.duplicate_prop(store, "P", pid)
    assert fresh(store, "P")
    shutil.copytree(store.project_dir("P"), store.root / "By hand", copy_function=shutil.copyfile)      # (other file times)
    assert fresh(store, "By hand")
    other = ProjectStore(tmp_path / "elsewhere", tmp_path / "exports2")
    assert fresh(other, _open(other, _pack(store, "P"))["project"])
    store.restore_prop("P", store.delete_prop("P", pid))
    assert fresh(store, "P")
    store.rename_project("P", "Tavern")
    assert fresh(store, "Tavern")


# ---- project.json, and what is on the disk ------------------------------------------------------------------------------

@pytest.mark.parametrize("gone", [SECOND, "projection/bake_002"])
def test_a_bake_whose_files_were_deleted_is_not_offered(store: ProjectStore, tmp_path: Path, gone: str) -> None:
    import shutil

    pid = _two(store, tmp_path)
    _swap(store, pid)
    before, path = _block(store, pid), store.prop_dir("P", pid) / gone
    path.unlink() if path.is_file() else shutil.rmtree(path)
    _refused(lambda: _swap(store, pid), otherbake.GONE)
    assert _block(store, pid) == before
    file = store.project_dir("P") / projects.PROJECT_FILE
    was = file.read_bytes()
    assert "previous" not in store.open_project("P", busy={"P"})["props"][0]["projection"]
    assert file.read_bytes() == was                 # (a backup may be reading it)
    assert "previous" not in store.open_project("P")["props"][0]["projection"]
    assert _block(store, pid) == {key: value for key, value in before.items() if key != "previous"}
    assert _run(store, tmp_path, [pid], {"again": True})[0]["status"] == "done"


@pytest.mark.parametrize("copies", [True, False])
def test_painted_maps_whose_model_is_gone_are_set_aside_and_never_removed(store: ProjectStore, tmp_path: Path,
                                                                          copies: bool) -> None:
    """copies False: painted in an older version, which kept no maps without the painting."""
    pid = _two(store, tmp_path)
    folder = store.prop_dir("P", pid) / "projection"
    (folder / "bake_001/projection.glb").unlink()
    if not copies:
        (folder / "bake_001/maps/basecolor.unpainted.png").unlink()
    painted = (folder / "bake_001/maps/basecolor.png").read_bytes()
    store.open_project("P", busy={"P"})                 # (a backup reads it: nothing is moved)
    assert _folders(store, pid) == ["bake_001", "bake_002"]
    assert "previous" not in store.open_project("P")["props"][0]["projection"]
    assert "previous" not in _block(store, pid)
    for _ in range(3):
        assert _run(store, tmp_path, [pid], {"again": True})[0]["status"] == "done"
    assert (folder / "painted_001/maps/basecolor.png").read_bytes() == painted
    assert _folders(store, pid) == ["bake_004", "bake_005"]


def test_painted_maps_that_cannot_be_set_aside_stay_the_props(store: ProjectStore, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _two(store, tmp_path)
    _stroke(store, pid, SECOND, "normal")
    _swap(store, pid)
    (store.prop_dir("P", pid) / SECOND).unlink()

    def held(*_args: Any) -> None:
        raise PermissionError("open in another program")

    monkeypatch.setattr(Path, "rename", held)
    assert store.open_project("P")["props"][0]["projection"]["previous"]["glb"] == SECOND
    monkeypatch.undo()
    assert _asks(store, tmp_path, pid) .startswith(projection.OTHER_PAINTED), "and nothing removes them unasked"


def test_a_painted_folder_nobody_agreed_to_lose_is_set_aside_by_the_clean_up(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    folder = store.prop_dir("P", pid)
    prop = store.get_prop("P", pid)
    del prop["projection"]["previous"]
    otherbake.tidy(folder, prop)
    assert (folder / "projection/painted_001/maps/basecolor.png").is_file() and _folders(store, pid) == ["bake_002"]
    (folder / "projection/painted_001").rename(folder / "projection/bake_001")
    otherbake.tidy(folder, prop, agreed=FIRST)
    assert not list((folder / "projection").glob("*_001*"))


# ---- "Looks fine" ----------------------------------------------------------------------------------------------------

def test_what_was_ticked_off_stays_with_its_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)

    def tick(of: str | None) -> None:
        store.patch_prop("P", pid, {"looks_fine": {"projection": {"miss": of} if of else None, "mesh": {"holes": "m"}}})

    def ticked() -> Any:
        fine = store.get_prop("P", pid).get("looks_fine") or {}
        assert fine["mesh"] == {"holes": "m"}, "the other stages' stay as they are"
        return fine.get("projection")

    tick("second")
    _swap(store, pid)
    assert ticked() is None
    tick("first")
    for of in ("second", "first", "second"):
        _swap(store, pid)
        assert ticked() == {"miss": of}
    assert _run(store, tmp_path, [pid], {"again": True})[0]["status"] == "done"
    assert ticked() is None, "nobody has looked at the new bake"
    assert _swap(store, pid)["glb"] == SECOND and ticked() == {"miss": "second"}
    tick(None)
    _swap(store, pid)
    _swap(store, pid)
    assert ticked() is None


def test_the_other_bakes_lods_that_lost_a_file_are_forgotten(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path, on=True)
    (store.prop_dir("P", pid) / _block(store, pid)["previous"]["lods"][0]["glb"]).unlink()
    assert [e["size"] for e in store.open_project("P")["props"][0]["projection"]["previous"]["lods"]] == [2]
    _swap(store, pid)
    assert lods.lods_missing(store.get_prop("P", pid)) == [4], "told by the button that bakes the LODs"


def test_a_folder_that_lies_there_is_never_guessed_to_be_the_bake_before(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)
    (store.prop_dir("P", pid) / "projection/bake_000").mkdir()
    (store.prop_dir("P", pid) / "projection/bake_000/projection.glb").write_bytes(b"glTF")
    assert "previous" not in store.open_project("P")["props"][0]["projection"]


GOOD = {"glb": FIRST, "maps": [], "stale": False, "source_mesh": "mesh/mesh.glb", "source_retopo": "retopo/2k/retopo.obj"}


@pytest.mark.parametrize("raw", [None, [], "x", {}, {"glb": None}, {"glb": 3}, {**GOOD, "glb": SECOND},
                                 {**GOOD, "glb": "projection/bake_001"}, {**GOOD, "glb": "mesh/bake_001/mesh.glb"},
                                 {**GOOD, "glb": "projection/../bake_001/x.glb"}, {**GOOD, "glb": "projection/mine/x.glb"}])
def test_one_that_names_no_bake_of_its_own_is_dropped(raw: Any) -> None:
    assert otherbake.normalized(raw, SECOND) is None


def test_a_damaged_one_is_repaired() -> None:
    raw = {**GOOD, "previous": GOOD, "fbx": 3, "maps": [None, {"id": "x"}, {"path": "a.png"}], "stats": [], "stale": "no",
           "lods": "x", "painted_maps": [], "unpainted": 3, "source_size": True, "baked_at": "x", "low_remade": 3,
           "settings": {"texture_size": 3}, "strange": 1}
    assert otherbake.normalized(raw, SECOND) == {
        **GOOD, "stale": True, "fbx": None, "obj": None, "maps": [{"path": "a.png"}], "stats": None, "lods": [],
        "source_detail": None, "source_size": None, "baked_at": None}
    settings = projection.bake_settings({"texture_size": 1024})
    assert otherbake.normalized({**GOOD, "settings": {**settings, "lods": True}}, None)["settings"] == settings


def test_a_copy_and_a_backup_have_both_bakes(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path, on=True)
    _stroke(store, pid, SECOND, "normal")
    twin = propcopy.duplicate_prop(store, "P", pid)["id"]
    assert _block(store, twin) == _block(store, pid)
    there = ProjectStore(tmp_path / "there" / "projects", tmp_path / "there" / "exports")
    _open(there, _pack(store, "P"))
    for where, prop_id in ((store, twin), (there, pid)):
        back = _swap(where, prop_id)
        assert back["glb"] == FIRST and all((where.prop_dir("P", prop_id) / file).is_file() for file in lods._files(back))
    assert _block(store, pid)["glb"] == SECOND, "nor does the copy's button change the first one"
    renamed = store.rename_project("P", "Another name")["id"]
    assert store.other_bake(renamed, pid, SECOND, FIRST)["projection"]["glb"] == FIRST


def test_a_deleted_prop_comes_back_with_both(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    block = _block(store, pid)
    store.restore_prop("P", store.delete_prop("P", pid))
    assert _block(store, pid) == block and _swap(store, pid)["glb"] == FIRST


def test_a_thumbnail_of_the_bake_that_was_left_is_not_taken(store: ProjectStore, tmp_path: Path) -> None:
    pid = _two(store, tmp_path)
    _swap(store, pid)
    assert "projection" not in store.set_thumb("P", pid, "projection", tiny_png(4, 2), of=SECOND)["thumbs"]
    assert "projection" in store.set_thumb("P", pid, "projection", tiny_png(4, 2), of=FIRST)["thumbs"]


# ---- the route ------------------------------------------------------------------------------------------------------------

def _url(pid: str) -> str:
    return f"/api/projects/P/props/{pid}/projection/other-bake"


def test_the_route_swaps_and_says_why_not(hub: Any, store: ProjectStore, tmp_path: Path) -> None:
    app, client = hub
    pid = _two(store, tmp_path)
    ask = {"leave": SECOND, "want": FIRST}
    for body in ({}, {"leave": SECOND}, {**ask, "more": 1}, {"leave": 1, "want": FIRST}):
        assert client.post(_url(pid), json=body).status_code == 422
    assert client.post(_url("p_none"), json=ask).status_code == 404
    done = client.post(_url(pid), json=ask)
    assert done.status_code == 200 and done.json()["projection"]["glb"] == FIRST
    again = client.post(_url(pid), json=ask)
    assert again.status_code == 409 and again.json()["detail"] == otherbake.MOVED_ON
    app.state.hub.backing_up = "P"
    assert client.post(_url(pid), json={"leave": FIRST, "want": SECOND}).status_code == 409
    assert _block(store, pid)["glb"] == FIRST


def test_not_while_a_bake_of_the_prop_waits_or_runs(hub: Any, store: ProjectStore, tmp_path: Path) -> None:
    _app, client = hub
    pid, held = _two(store, tmp_path), _painted(store, low="FAKE_HOLD", name="Crate")
    ask = {"leave": SECOND, "want": FIRST}

    def queued(*ids: str) -> str:
        sent = {"stage": "projection", "project": "P", "prop_ids": list(ids), "params": {"again": True}}
        return client.post("/api/jobs", json=sent).json()["id"]

    def state(job: str, prop_id: str) -> str:
        return client.get(f"/api/jobs/{job}").json()["props"][prop_id]["state"]

    first = queued(held)
    second = queued(pid)
    wait_for(lambda: state(first, held), lambda now: now == "working")
    refused = client.post(_url(pid), json=ask)
    assert refused.status_code == 409 and refused.json()["detail"] == bakeroutes.BEING_BAKED
    client.post(f"/api/jobs/{second}/cancel")
    client.post(f"/api/jobs/{first}/cancel")
    wait_for(lambda: client.get(f"/api/jobs/{first}").json()["status"], lambda now: now == "cancelled")
    assert client.post(_url(pid), json=ask).status_code == 200
    # A job that is through with this prop and goes on with another one does not hold it up.
    job = queued(pid, held)
    wait_for(lambda: state(job, held), lambda now: now == "working")
    block = _block(store, pid)
    assert state(job, pid) == "done" and block["glb"] == THIRD
    assert client.post(_url(pid), json={"leave": THIRD, "want": FIRST}).status_code == 200
    client.post(f"/api/jobs/{job}/cancel")


def test_a_swap_waits_for_a_stroke_and_a_bake_for_a_swap(hub: Any, store: ProjectStore, tmp_path: Path) -> None:
    app, client = hub
    pid = _two(store, tmp_path)
    maps = store.prop_dir("P", pid) / "projection/bake_002/maps/basecolor.png"
    maps.write_bytes(tiny_png(4, 2))
    answers: dict[str, Any] = {}
    # (the bake is painted already, so the save names the version of the map it was painted on, as a page does)
    paint = f"/api/projects/P/props/{pid}/projection/paint?glb={SECOND}"
    version = client.get(paint).headers[MAP_VERSION]
    stroke = threading.Thread(target=lambda: answers.update(paint=client.put(
        f"{paint}&width=4&height=2&version={version}", content=b"\1" * 32)))
    stroke.start()
    assert app.state.begun.wait(30)
    swap = threading.Thread(target=lambda: answers.update(swap=client.post(_url(pid), json={"leave": SECOND, "want": FIRST})))
    swap.start()
    swap.join(0.5)
    assert swap.is_alive() and _block(store, pid)["glb"] == SECOND, "the bake is being written"
    app.state.go.set()
    stroke.join(30)
    swap.join(30)
    assert answers["paint"].status_code == answers["swap"].status_code == 200
    block = _block(store, pid)
    assert block["glb"] == FIRST and block["previous"]["painted"] == answers["paint"].json()["projection"]["painted"]

    # A job sent while the two are swapped bakes what is on screen after it.
    going, go, real = threading.Event(), threading.Event(), store.other_bake

    def slowly(*args: Any) -> Any:
        going.set()
        assert go.wait(30)
        return real(*args)

    app.state.hub.store.other_bake = slowly
    swap = threading.Thread(target=lambda: answers.update(swap=client.post(_url(pid), json={"leave": FIRST, "want": SECOND})))
    swap.start()
    assert going.wait(30)
    job = client.post("/api/jobs", json={"stage": "projection", "project": "P", "prop_ids": [pid],
                                         "params": {"again": True}}).json()["id"]
    go.set()
    swap.join(30)
    ended = wait_for(lambda: client.get(f"/api/jobs/{job}").json(), lambda now: now["status"] in ("done", "error"))
    assert answers["swap"].status_code == 200 and ended["status"] == "done", ended
    assert _block(store, pid)["glb"] == THIRD and _block(store, pid)["previous"]["glb"] == SECOND
