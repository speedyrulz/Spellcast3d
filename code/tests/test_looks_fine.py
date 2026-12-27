""""Looks fine" (prop.looks_fine): the doubts of a result the artist ticked off, saved with the prop through its PATCH,
dropped as a new result of that stage arrives, and carried by a duplicate. The page's side: static/js/stages/looksfine.js
(tests/web/looksfine.test.mjs)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from spellcast import propcopy
from spellcast.projects import PROJECT_FILE, ProjectError, ProjectStore

ALL = {"mesh": {"stretched": "1a2b3c4d"}, "retopo": {"holes": "5e6f7a8b"}, "projection": {"miss@1": "00000001"}}


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    store = ProjectStore(tmp_path / "projects", tmp_path / "exports")
    store.create_project("P")
    return store


def _prop(store: ProjectStore) -> str:
    prop_id = store.add_prop("P", "Barrel")["id"]
    folder = store.prop_dir("P", prop_id)
    for name in ("mesh/mesh.glb", "retopo/2k.obj", "projection/bake_001/projection.glb"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"x")
    store.apply_stage_patch("P", prop_id, "images", {"candidates": ["images/a.png"], "chosen": "images/a.png"})
    store.patch_prop("P", prop_id, {"retopo": {"settings": {"method": "imesh", "sizes": [2, 4]}}})
    store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb", "stats": {"warning": "w"}})
    store.apply_stage_patch("P", prop_id, "retopo", _clean("retopo/2k.obj", 2))
    store.apply_stage_patch("P", prop_id, "projection", {"glb": "projection/bake_001/projection.glb"})
    return prop_id


def _clean(obj: str, size: int) -> dict[str, Any]:
    return {"variants": [{"size": size, "obj": obj, "stats": {}}], "source": "mesh/mesh.glb", "method": "imesh"}


def _saved(store: ProjectStore, prop_id: str) -> Any:
    return next(p for p in store.get_project("P")["props"] if p["id"] == prop_id).get("looks_fine")


def test_ticked_and_taken_back_through_the_prop_patch_and_kept_over_a_restart(store: ProjectStore) -> None:
    prop_id = _prop(store)
    assert store.patch_prop("P", prop_id, {"looks_fine": {"mesh": ALL["mesh"]}})["looks_fine"] == {"mesh": ALL["mesh"]}
    store.patch_prop("P", prop_id, {"looks_fine": {"retopo": ALL["retopo"], "projection": ALL["projection"]}})
    again = ProjectStore(store.root, store.exports)
    assert _saved(again, prop_id) == ALL
    again.patch_prop("P", prop_id, {"looks_fine": {"mesh": None}})
    assert set(_saved(again, prop_id)) == {"retopo", "projection"}
    again.patch_prop("P", prop_id, {"looks_fine": {"retopo": None, "projection": {}}})
    assert _saved(again, prop_id) is None


@pytest.mark.parametrize("value", [
    "yes", ["mesh"], {"images": {"a": "1"}}, {"mesh": "yes"}, {"mesh": ["stretched"]}, {"mesh": {"stretched": True}},
    {"mesh": {"stretched": ""}}, {"mesh": {"x" * 41: "1"}}, {"mesh": {"stretched": "1" * 65}},
])
def test_unknown_stages_and_values_are_refused(store: ProjectStore, value: Any) -> None:
    prop_id = _prop(store)
    with pytest.raises(ProjectError):
        store.patch_prop("P", prop_id, {"looks_fine": value})
    assert _saved(store, prop_id) is None


def test_a_new_result_of_a_stage_drops_that_stages_ticks_alone(store: ProjectStore) -> None:
    prop_id = _prop(store)
    store.patch_prop("P", prop_id, {"looks_fine": ALL})
    # A LOD baked beside the bake, another size made, the picked one picked: the results ticked off are still there.
    store.apply_stage_patch("P", prop_id, "projection", {"lods": []})
    (store.prop_dir("P", prop_id) / "retopo/4k.obj").write_bytes(b"x")
    store.apply_stage_patch("P", prop_id, "retopo", {"variants": [{"size": 4, "obj": "retopo/4k.obj", "stats": {}}],
                                                     "source": "mesh/mesh.glb", "method": "imesh"})
    store.pick_retopo("P", prop_id, 2)
    assert _saved(store, prop_id) == ALL
    store.pick_retopo("P", prop_id, 4)                      # another clean mesh picked
    assert set(_saved(store, prop_id)) == {"mesh", "projection"}
    store.apply_stage_patch("P", prop_id, "projection", {"glb": "projection/bake_001/projection.glb"})
    assert set(_saved(store, prop_id)) == {"mesh"}
    store.patch_prop("P", prop_id, {"looks_fine": ALL})
    store.apply_stage_patch("P", prop_id, "mesh", {"glb": "mesh/mesh.glb"})     # made again, under the same name
    assert set(_saved(store, prop_id)) == {"retopo", "projection"}


def test_the_picked_clean_mesh_made_again_drops_its_tick(store: ProjectStore) -> None:
    prop_id = _prop(store)
    store.patch_prop("P", prop_id, {"looks_fine": ALL})
    store.apply_stage_patch("P", prop_id, "retopo", _clean("retopo/2k.obj", 2))
    assert set(_saved(store, prop_id)) == {"mesh", "projection"}


def test_a_hand_edited_field_is_put_in_order_and_an_older_project_has_none(store: ProjectStore) -> None:
    prop_id = _prop(store)
    file = store.project_dir("P") / PROJECT_FILE
    assert "looks_fine" not in file.read_text("utf-8")
    for edited, kept in ((["mesh"], None), ({"mesh": "yes", "nope": {"a": "1"}}, None),
                         ({"mesh": ALL["mesh"], "retopo": {"holes": 3}}, {"mesh": ALL["mesh"]})):
        data = json.loads(file.read_text("utf-8"))
        data["props"][0]["looks_fine"] = edited
        file.write_text(json.dumps(data), "utf-8")
        assert _saved(ProjectStore(store.root, store.exports), prop_id) == kept


def test_a_duplicate_carries_the_ticks(store: ProjectStore) -> None:
    prop_id = _prop(store)
    store.patch_prop("P", prop_id, {"looks_fine": ALL})
    assert propcopy.duplicate_prop(store, "P", prop_id)["looks_fine"] == ALL
