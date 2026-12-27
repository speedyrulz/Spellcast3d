"""What the artist painted on a bake when the prop is baked again, the hub's side (adapters/projection.py, projects.py,
server.py, the launcher's folders): the painting goes with the new bake, or the old bake stays, unless the artist said it
may go. Instant Meshes is played by fake_tool.py, which tells what fits by the files' names; the pictures themselves are
in tests/bake/test_paint_carry.py. These run on every system.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from spellcast import paths, projects, propcopy, space
from spellcast.adapters import projection
from spellcast.projects import DEFAULT_STAGE_SETTINGS, PAINTED_MEANWHILE, ProjectError, ProjectStore
from spellcast.server import BEING_BAKED, create_app
from test_core import make_settings
from test_lods import METHOD, PAINTED, _baked, _bytes, _ended, _made, _own, _queue, _quick, _run, _until, _variant, store
from test_project_zip import _open, _pack
from test_projection_hub import FakeImesh, _bake, _bake_status, launcher, tiny_png, wait_for

__all__ = ["_quick", "launcher", "store"]        # (fixtures)
OWN = b"PNG the bake's own"
FIRST, SECOND = (f"projection/bake_{n:03d}/projection.glb" for n in (1, 2))


def _painted(store: ProjectStore, *kinds: str, low: str = "", on: bool = False, name: str = "Barrel") -> str:
    """A prop with a bake painted on `kinds`, as put_paint leaves it: each one's copy of the bake's own beside it."""
    pid = _made(store, name, on=on, low={22: low})
    _baked(store, pid, *((4, 2) if on else ()), paint=False)
    for kind in kinds or ("basecolor",):
        _stroke(store, pid, FIRST, kind)
    return pid


def _stroke(store: ProjectStore, pid: str, glb: str, kind: str = "basecolor", data: bytes = PAINTED) -> dict[str, Any]:
    maps = (store.prop_dir("P", pid) / glb).parent / "maps"
    copy = maps / f"{kind}.unpainted.png"
    if not copy.is_file():
        copy.write_bytes(OWN)
    (maps / f"{kind}.png").write_bytes(data)
    return store.set_painted("P", pid, glb, kind)


def _block(store: ProjectStore, pid: str) -> dict[str, Any]:
    return store.get_prop("P", pid)["projection"]


def _yes(store: ProjectStore, pid: str) -> dict[str, Any]:
    return {"replace_painting": {pid: _block(store, pid)["painted"]}}


def _keep(store: ProjectStore, pid: str, on: bool) -> None:
    store.patch_prop("P", pid, {"projection": {"settings": {"keep_painting": on}}})


def _failed(store: ProjectStore, tmp_path: Path, pid: str, params: dict[str, Any] | None = None) -> str:
    """The job fails for the prop, whose painted bake stays byte for byte, and so does its entry -> what is said."""
    own, folder = _own(store.get_prop("P", pid)), store.prop_dir("P", pid) / "projection" / "bake_001"
    files = _bytes(folder)
    job, _ = _run(store, tmp_path, [pid], params)
    assert job["status"] == "error" and _own(store.get_prop("P", pid)) == own and _bytes(folder) == files
    assert job["errors"][pid].endswith(projection.PAINTING_STAYS), job["errors"]
    return job["errors"][pid]


# ---- the setting -------------------------------------------------------------------------------------------

def test_paintings_are_kept_unless_the_artist_switches_it_off(store: ProjectStore) -> None:
    assert DEFAULT_STAGE_SETTINGS["projection"]["keep_painting"] is True
    pid = _made(store)
    _keep(store, pid, False)
    assert store.add_prop("P", "The next")["projection"]["settings"]["keep_painting"] is True
    # An older project's props have no such setting: they keep theirs too.
    file = store.project_dir("P") / projects.PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    del data["props"][0]["projection"]["settings"]["keep_painting"]
    file.write_text(json.dumps(data), encoding="utf-8")
    assert store.get_prop("P", pid)["projection"]["settings"]["keep_painting"] is True
    assert "keep_painting" not in projection.bake_settings({"keep_painting": True}), "none of the baker's settings"


# ---- the four answers ---------------------------------------------------------------------------------------

def test_a_painting_that_fits_goes_onto_the_new_bake(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, "basecolor", "normal")
    before = _block(store, pid)
    sums = {kind: hashlib.sha256(OWN).hexdigest() for kind in ("basecolor", "normal")}
    assert before["unpainted"] == {"of": FIRST, "sha256": sums}
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and not job["warnings"]
    folder = store.prop_dir("P", pid) / "projection"
    assert bakes[0]["keep"] == "bake_001"
    assert bakes[0]["painting"] == {"from": str((folder / "bake_001").resolve()), "maps": sums, "or_replace": False}
    after = _block(store, pid)
    assert job["painting_kept"] == [pid]
    assert after["glb"] == SECOND and after["painted"] > before["painted"]
    assert after["painted_maps"] == {"basecolor": "kept", "normal": "kept"}
    assert after["unpainted"]["of"] == SECOND and set(after["unpainted"]["sha256"]) == {"basecolor", "normal"}
    assert (folder / "bake_002/maps/basecolor.png").read_bytes() == PAINTED
    assert "painting" not in after and after["stats"]["hard_edge_angle"] == 60

    # Painted on once more, and baked a third time
    _stroke(store, pid, SECOND, "orm")
    job, _ = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and set(_block(store, pid)["painted_maps"]) == {"basecolor", "normal", "orm"}
    assert (folder / "bake_003/maps/basecolor.png").read_bytes() == PAINTED


@pytest.mark.parametrize("low, harm", [("FAKE_NO_FIT", ""), ("", "missing"), ("", "unknown")])
def test_one_that_does_not_fit_stops_the_bake_unless_it_may_go(store: ProjectStore, tmp_path: Path, low: str,
                                                                harm: str) -> None:
    pid = _painted(store, "basecolor", "orm", low=low)
    if harm:
        (store.prop_dir("P", pid) / "projection/bake_001/maps/basecolor.unpainted.png").unlink()
    if harm == "unknown":                   # painted by a version that kept no copies
        with store._editing("P") as data:
            data["props"][0]["projection"]["painted_maps"]["basecolor"] = projects.OWN_UNKNOWN
    assert "does not fit" in _failed(store, tmp_path, pid)
    job, bakes = _run(store, tmp_path, [pid], _yes(store, pid))
    assert job["status"] == "done" and job["warnings"][pid].startswith(
        "Not all of your painting was kept: " if harm else "Your painting was not kept: ")
    assert bakes[0]["painting"]["or_replace"] is True
    assert bakes[0]["painting"]["maps"]["basecolor"] is False if harm == "unknown" else True
    after = _block(store, pid)
    assert after["glb"] == SECOND and after.get("painted_maps", {}) == ({"orm": "kept"} if harm else {})
    assert ("painted" in after) is ("unpainted" in after) is bool(harm)


def test_switched_off_the_painting_goes_only_with_the_artists_yes(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)
    _keep(store, pid, False)
    assert _failed(store, tmp_path, pid).startswith(projection.NOT_AGREED)
    # A yes is one for the painting there was: strokes saved since are not covered.
    yes = _yes(store, pid)
    _stroke(store, pid, FIRST, data=b"more strokes")
    assert _failed(store, tmp_path, pid, yes).startswith(projection.PAINTED_SINCE)
    job, bakes = _run(store, tmp_path, [pid], _yes(store, pid))
    assert job["status"] == "done" and not job["warnings"] and "painting" not in bakes[0] and "painting_kept" not in job
    after = _block(store, pid)
    assert after["glb"] == SECOND and not {"painted", "painted_maps", "unpainted"} & set(after)


def test_a_yes_to_an_older_painting_still_keeps_what_fits(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, low="FAKE_NO_FIT")
    yes = _yes(store, pid)
    _stroke(store, pid, FIRST, data=b"more strokes")
    assert "does not fit" in _failed(store, tmp_path, pid, yes)


def test_a_prop_never_painted_is_baked_as_before(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, on=False)
    _baked(store, pid, paint=False)
    _keep(store, pid, False)
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and "painting" not in bakes[0] and bakes[0]["keep"] == "bake_001"
    first = _made(store, "Never baked", on=False)
    job, bakes = _run(store, tmp_path, [first])
    assert job["status"] == "done" and not {"painting", "keep"} & set(bakes[0])


def test_strokes_a_stopped_hub_never_recorded_go_along(store: ProjectStore, tmp_path: Path) -> None:
    pid = _made(store, on=False)
    _baked(store, pid, paint=False)
    maps = store.prop_dir("P", pid) / "projection/bake_001/maps"
    (maps / "basecolor.unpainted.png").write_bytes(OWN)
    (maps / "basecolor.png").write_bytes(PAINTED)
    job, _ = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and _block(store, pid)["painted_maps"] == {"basecolor": "kept"}


def test_strokes_never_recorded_stop_a_bake_they_do_not_fit(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, low="FAKE_NO_FIT")
    with store._editing("P") as data:
        for key in ("painted", "painted_maps", "unpainted"):
            data["props"][0]["projection"].pop(key)
    job, _ = _run(store, tmp_path, [pid])
    assert "does not fit" in job["errors"][pid] and _block(store, pid)["glb"].startswith("projection/bake_001/")


def test_new_colours_under_the_painting_are_said(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)
    (store.prop_dir("P", pid) / "mesh/mesh.glb").write_bytes(b"glTF FAKE_NEW_COLOURS")
    job, _ = _run(store, tmp_path, [pid])
    assert job["warnings"] == {pid: projection.OTHER_COLOURS} and _block(store, pid)["painted"]


def test_a_tool_that_knows_nothing_of_paintings_replaces_none(store: ProjectStore, tmp_path: Path) -> None:
    """It was started before Spellcast3D was updated: it bakes, and says nothing of the painting."""
    pid = _painted(store, low="FAKE_OLD_BAKER")
    for _ in range(3):
        assert _failed(store, tmp_path, pid).startswith(projection.CANNOT_KEEP)
        assert [p.name for p in (store.prop_dir("P", pid) / "projection").iterdir()] == ["bake_001"]


@pytest.mark.parametrize("answers", [["p_1"], "p_1", True])
def test_the_yes_is_checked(store: ProjectStore, tmp_path: Path, answers: Any) -> None:
    from spellcast.jobs import JobError
    with pytest.raises(JobError, match='"replace_painting"'):
        _run(store, tmp_path, [_painted(store)], {"replace_painting": answers})


def test_the_sums_of_another_bake_are_not_taken_for_this_ones(store: ProjectStore, tmp_path: Path) -> None:
    """An older version (1.7.0) leaves "unpainted" of the bake before in place when it bakes, and the setting too."""
    pid = _painted(store)
    with store._editing("P") as data:
        data["props"][0]["projection"]["unpainted"] = {"of": "projection/bake_000/projection.glb",
                                                       "sha256": {"basecolor": "0" * 64}}
    job, bakes = _run(store, tmp_path, [pid])
    assert job["status"] == "done" and bakes[0]["painting"]["maps"] == {"basecolor": None}


# ---- failing, stopping, trying again ------------------------------------------------------------------------

def test_a_bake_that_fails_keeps_the_painted_one(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, low="FAKE_ERROR: No space left on device.")
    assert _failed(store, tmp_path, pid, _yes(store, pid)).startswith("No space left on device.")


def test_a_stopped_bake_keeps_the_painted_one(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, low="FAKE_HOLD")
    own = _own(store.get_prop("P", pid))

    async def cancel(queue: Any, job: dict[str, Any]) -> None:
        await _until(lambda: "Fake baking" in queue.get(job["id"])["progress"]["message"], lambda: queue.get(job["id"]))
        queue.cancel(job["id"])

    job, _ = _run(store, tmp_path, [pid], None, cancel)
    assert job["status"] == "cancelled" and not job["errors"] and _own(store.get_prop("P", pid)) == own


def test_a_tool_that_dies_meanwhile_is_started_again_and_the_painting_goes_along(store: ProjectStore,
                                                                               tmp_path: Path) -> None:
    pid = _painted(store, low="FAKE_BAKE_DIE_ONCE")
    job, _ = _run(store, tmp_path, [pid])
    assert job["status"] == "done", job
    assert _block(store, pid)["glb"] == SECOND and _block(store, pid)["painted_maps"] == {"basecolor": "kept"}


# ---- LODs -------------------------------------------------------------------------------------------------

def test_the_bake_keeps_its_painting_and_its_lods_follow_it(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store, on=True)
    old = {entry["size"]: entry["glb"] for entry in _block(store, pid)["lods"]}
    job, bakes = _run(store, tmp_path, [pid], {"again": True})
    assert job["status"] == "done" and not job["warnings"] and job["painting_kept"] == [pid]
    after = _block(store, pid)
    assert after["glb"] == SECOND and after["painted_maps"] == {"basecolor": "kept"}
    assert [(entry["size"], entry["of"]) for entry in after["lods"]] == [(4, SECOND), (2, SECOND)]
    assert len(bakes) == 3 and all("painting" not in bake for bake in bakes[1:])
    # LODs alone: the bake and its painting are not touched, painted or switched off
    _keep(store, pid, False)
    (store.prop_dir("P", pid) / after["lods"][1]["glb"]).unlink()
    job, bakes = _run(store, tmp_path, [pid], {"only_lods": [pid]})
    assert job["status"] == "done" and len(bakes) == 1
    assert _own(store.get_prop("P", pid)) == {k: v for k, v in after.items() if k not in ("lods", "settings")}
    assert bakes[0].get("keep") in (None, Path(old[2]).parent.name, "bake_002")


# ---- what changes between the click, the prop's turn and the new bake ---------------------------------------

def _submitted(store: ProjectStore, tmp_path: Path, pid: str, change: Any) -> dict[str, Any]:
    """A bake of the prop with `change` made after it was queued and before its turn -> how it ended."""
    async def run() -> dict[str, Any]:
        async with _queue(store, tmp_path) as queue:
            async def before(_job: Any, prop_id: str) -> None:
                assert prop_id == pid
                change()

            queue.before_prop = before
            return await _ended(queue, await queue.submit("projection", "P", [pid]))

    return asyncio.run(run())


def test_strokes_saved_before_the_props_turn_go_along(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)
    job = _submitted(store, tmp_path, pid, lambda: _stroke(store, pid, FIRST, data=b"the last strokes"))
    assert job["status"] == "done"
    assert (store.prop_dir("P", pid) / "projection/bake_002/maps/basecolor.png").read_bytes() == b"the last strokes"


def test_a_clean_mesh_made_again_before_the_props_turn(store: ProjectStore, tmp_path: Path) -> None:
    pid = _painted(store)

    def remade() -> None:
        (store.prop_dir("P", pid) / _variant(22)["obj"]).write_text("v 1 1 1\nFAKE_NO_FIT\n", encoding="utf-8")
        store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(size) for size in (22, 4, 2)],
                                                     "method": METHOD, "source": "mesh/mesh.glb", "picked": 22})
    job = _submitted(store, tmp_path, pid, remade)
    assert "does not fit" in job["errors"][pid]
    block = _block(store, pid)
    assert block["glb"] == FIRST and block["painted_maps"] == {"basecolor": "kept"}
    assert block["low_remade"] == FIRST, "the file's name does not tell, so the page is told"


def test_only_the_bakes_own_clean_mesh_made_again_is_noted(store: ProjectStore) -> None:
    pid = _painted(store)
    for stale in (False, True):             # (a new bake of the new one ends it, unless something changed meanwhile)
        glb = _block(store, pid)["glb"]
        store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(size) for size in (22, 4, 2)], "picked": 22,
                                                     "method": METHOD, "source": "mesh/mesh.glb"})
        assert _block(store, pid)["low_remade"] == glb
        store.apply_stage_patch("P", pid, "projection", {"glb": SECOND, "source_retopo": _variant(22)["obj"],
                                                         "maps": [], "stale": stale})
        assert _block(store, pid).get("low_remade") == (SECOND if stale else None)
    store.apply_stage_patch("P", pid, "projection", {"glb": FIRST, "source_retopo": _variant(22)["obj"], "maps": []})
    store.apply_stage_patch("P", pid, "projection", {"glb": SECOND, "source_retopo": _variant(22)["obj"], "maps": []})
    store.apply_stage_patch("P", pid, "retopo", {"variants": [_variant(4)], "method": METHOD, "source": "mesh/mesh.glb"})
    assert "low_remade" not in _block(store, pid)


@pytest.mark.parametrize("kind", ["basecolor", "orm"])
def test_a_new_bake_that_lacks_a_stroke_is_not_used(store: ProjectStore, kind: str) -> None:
    """The last line of defence: whatever let the stroke in, the bake made without it does not replace it."""
    pid = _painted(store)
    was = _block(store, pid)["painted"]
    _stroke(store, pid, FIRST, kind)
    own = _own(store.get_prop("P", pid))
    for maps in ({}, {"basecolor": "0" * 64}):
        with pytest.raises(ProjectError) as refused:
            store.apply_stage_patch("P", pid, "projection", {
                "glb": SECOND, "painting": {"of": FIRST, "was": was, "maps": maps}})
        assert str(refused.value) == PAINTED_MEANWHILE and _own(store.get_prop("P", pid)) == own


@pytest.fixture
def hub(store: ProjectStore, tmp_path: Path) -> Any:
    """The whole hub with the stand-in tool, and a painting worker that waits for `go` when it is asked to."""
    app = create_app(adapters={paths.IMESH: FakeImesh(tmp_path, "--bake-seconds", "0.05")},
                     settings=make_settings(tmp_path), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        app.state.go, app.state.begun = threading.Event(), threading.Event()

        def repaint(bake: Path, rgba: Path, _w: int, _h: int, unpainted: Path | None = None,
                    kind: str = "basecolor") -> dict[str, Any]:
            data = Path(rgba).read_bytes()
            app.state.begun.set()
            assert app.state.go.wait(30)
            file = Path(bake) / "maps" / f"{kind}.png"
            if unpainted is not None and not unpainted.exists():
                unpainted.write_bytes(file.read_bytes())
            file.write_bytes(tiny_png(4, 2) + data)
            return {"files": []}

        app.state.hub.repaint = repaint
        yield app, client


def test_a_stroke_on_its_way_when_the_bake_is_queued_is_in_the_new_bake(hub: Any, store: ProjectStore) -> None:
    """In another tab, say: the page the bake is started from waits for its own. The first stroke ever on this bake, so
    nothing but the hub can know of it."""
    app, client = hub
    pid = _made(store, on=False)
    _baked(store, pid, paint=False)
    (store.prop_dir("P", pid) / "projection/bake_001/maps/basecolor.png").write_bytes(tiny_png(4, 2))
    url = f"/api/projects/P/props/{pid}/projection/paint?width=4&height=2&glb={FIRST}"
    strokes, answers = [bytes([n]) * 32 for n in (1, 2)], {}

    def paint(n: int) -> None:
        answers[n] = client.put(url, content=strokes[n])

    first = threading.Thread(target=paint, args=(0,))
    first.start()
    assert app.state.begun.wait(30)
    second = threading.Thread(target=paint, args=(1,))      # waits for the first one's turn: not let through yet
    second.start()
    job = client.post("/api/jobs", json={"stage": "projection", "project": "P", "prop_ids": [pid]}).json()
    assert client.put(url, content=strokes[1]).json()["detail"] == BEING_BAKED
    def now() -> dict[str, Any]:
        return client.get(f"/api/jobs/{job['id']}").json()

    wait_for(lambda: now()["status"], lambda status: status not in ("queued", "starting_tool"))
    time.sleep(1.0)                                     # (a bake takes a moment here)
    assert now()["status"] == "running" and _block(store, pid)["glb"] == FIRST, "it is the prop's turn, and the job waits"
    app.state.go.set()
    first.join(30)
    second.join(30)
    assert answers[0].status_code == 200 and answers[1].status_code == 409, "said, and not lost without a word"
    ended = wait_for(now, lambda job: job["status"] in ("done", "error", "cancelled"))
    assert ended["status"] == "done", ended
    assert _block(store, pid)["glb"] == SECOND and _block(store, pid)["painted_maps"] == {"basecolor": "kept"}
    new = store.prop_dir("P", pid) / "projection/bake_002/maps/basecolor.png"
    assert new.read_bytes().endswith(strokes[0])
    # The page still shows the old bake: a stroke on that is refused too, and the new one can be painted on.
    new.write_bytes(tiny_png(4, 2))
    assert client.put(url, content=strokes[1]).status_code == 409
    now = client.get(url.replace(FIRST, SECOND)).headers["X-Map-Version"]
    assert client.put(f"{url.replace(FIRST, SECOND)}&version={now}", content=strokes[1]).status_code == 200


# ---- the folders ------------------------------------------------------------------------------------------

def test_the_launcher_never_deletes_the_bake_the_project_shows(launcher: Any) -> None:
    """Bakes that were finished and never recorded (the hub stopped, the project could not be saved) are newer than it:
    by their number alone it went, before the bake that was to replace it was recorded."""
    _, client, prop_dir, _ = launcher
    out = prop_dir / "projection"
    (out / "bake_005").mkdir(parents=True)
    (out / "bake_005" / "projection.glb").write_bytes(b"painted")
    for number in range(6, 11):
        (out / f"bake_{number:03d}.tmp").mkdir()        # one that never finished either
        task = _bake(client, prop_dir, "ok", keep="bake_005").json()["task_id"]
        assert _bake_status(client, task)["state"] == "done"
        left = sorted(p.name for p in out.iterdir())
        assert "bake_005" in left and len(left) <= 3 and not [name for name in left if name.endswith(".tmp")], left
    # Failed ones leave nothing
    assert _bake_status(client, _bake(client, prop_dir, "crash", keep="bake_005").json()["task_id"])["state"] == "error"
    assert sorted(p.name for p in out.iterdir()) == left
    # ... and once a newer one is recorded, all but the two newest go
    task = _bake(client, prop_dir, "ok", keep=left[-1]).json()["task_id"]
    assert _bake_status(client, task)["state"] == "done" and len(list(out.iterdir())) == 2


def test_the_launcher_hands_the_painting_on_inside_the_projects_alone(launcher: Any) -> None:
    _, client, prop_dir, _ = launcher
    painting = {"from": str(prop_dir / "projection" / "bake_001"), "maps": {"orm": None}, "or_replace": False}
    task = _bake(client, prop_dir, "ok", painting=painting).json()["task_id"]
    folder = Path(_bake_status(client, task)["result"]["dir"])
    asked = json.loads((folder / "request.json").read_text(encoding="utf-8"))["painting"]
    assert asked == {**painting, "from": str(Path(painting["from"]).resolve())}
    outside = _bake(client, prop_dir, "ok", painting={**painting, "from": str(prop_dir.parents[3] / "elsewhere")})
    assert outside.status_code == 400


def test_a_copy_has_a_painting_of_its_own(store: ProjectStore, tmp_path: Path) -> None:
    """No two props share a bake's folder, nor does one in "deleted props": cleaning up after one takes nothing of
    another."""
    pid = _painted(store, "basecolor", "orm")
    twin = propcopy.duplicate_prop(store, "P", pid)["id"]
    assert _block(store, twin) == _block(store, pid)
    deleted = _painted(store, name="Crate")
    store.delete_prop("P", deleted)
    aside = {p.relative_to(store.project_dir("P")): p.read_bytes()
             for p in (store.project_dir("P") / "deleted").rglob("*") if p.is_file()}
    assert any(file.name == "basecolor.unpainted.png" for file in aside)
    files = _bytes(store.prop_dir("P", pid))
    for _ in range(3):
        job, _bakes = _run(store, tmp_path, [twin])
        assert job["status"] == "done"
    assert _block(store, twin)["painted_maps"] == {"basecolor": "kept", "orm": "kept"}
    assert _bytes(store.prop_dir("P", pid)) == files
    assert all((store.project_dir("P") / file).read_bytes() == data for file, data in aside.items())


def test_a_backup_holds_the_painting_and_its_copies(store: ProjectStore, tmp_path: Path) -> None:
    """Opened on another PC the prop is baked again with its painting (the sums do not go by the files' dates)."""
    pid = _painted(store, "basecolor", "orm")
    there = ProjectStore(tmp_path / "there" / "projects", tmp_path / "there" / "exports")
    name = _open(there, _pack(store, "P"))["name"]
    assert name == "P" and _block(there, pid) == _block(store, pid)
    job, _ = _run(there, tmp_path, [pid])
    assert job["status"] == "done" and set(_block(there, pid)["painted_maps"]) == {"basecolor", "orm"}


def test_the_clean_up_offers_no_bake(store: ProjectStore) -> None:
    pid = _painted(store)
    assert "bake_001" not in json.dumps(space.usage(store, "P"), default=str)
    space.clear_export_cache(store, "P")
    assert (store.prop_dir("P", pid) / "projection/bake_001/maps/basecolor.unpainted.png").is_file()
