"""Props whose names give the same export folder (propcopy.name_of_its_own): a prop that gets a name another one's
folder already has gets the next free number, however it comes to the name, and no prop's folder moves to another. Props
that share a name from before keep it.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spellcast import exports, propfiles
from spellcast.projects import DELETED_RECORD, PROJECT_FILE, ProjectStore
from spellcast.server import create_app
from spellcast.settings import SettingsStore

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


def name_as_before(store: ProjectStore, project: str, names: dict[str, str]) -> None:
    """{prop id: name}: as a project saved before props got names of their own has them, shared ones too."""
    file = store.project_dir(project) / PROJECT_FILE
    data = json.loads(file.read_text(encoding="utf-8"))
    for prop in data["props"]:
        prop["name"] = names.get(prop["id"], prop["name"])
    file.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture()
def store(tmp_path: Path) -> ProjectStore:
    made = ProjectStore(tmp_path / "projects", exports=tmp_path / "exports")
    made.create_project("P")
    return made


def _folders(store: ProjectStore) -> dict[str, str]:
    return exports.file_stems(store.get_project("P")["props"])


def _names(store: ProjectStore) -> list[str]:
    return [p["name"] for p in store.get_project("P")["props"]]


def test_the_first_prop_renamed_or_deleted_leaves_the_second_its_folder(store: ProjectStore) -> None:
    first, second = (store.add_prop("P", "Crate")["id"] for _ in range(2))
    assert _names(store) == ["Crate", "Crate 2"] and _folders(store) == {first: "Crate", second: "Crate_2"}
    store.patch_prop("P", first, {"name": "Metal-free crate"})
    assert _folders(store) == {first: "Metal-free_crate", second: "Crate_2"}
    store.delete_prop("P", first)
    assert _folders(store) == {second: "Crate_2"}


@pytest.mark.parametrize("there, wanted, given", [
    (["Crate"], "crate", "crate 2"),                    # Windows takes them for one folder
    (["Crate"], "Crate?", "Crate? 2"), (["Iron box"], "Iron_box", "Iron_box 2"),
    (["Crate", "Crate 2"], "Crate", "Crate 3"), (["Crate", "Crate 3"], "Crate", "Crate 2"),
    (["Crate 2"], "Crate 2", "Crate 3"), (["Crate 2"], "Crate", "Crate"),
    (["???"], "???", "???"),                            # (no letter for a folder: each has its id's)
    (["B" * 70], "B" * 80, "B" * 58 + " 2"),            # a folder's name is cut
])
def test_a_new_name_and_a_rename_get_the_next_free_number(store: ProjectStore, there: list[str], wanted: str,
                                                          given: str) -> None:
    for name in there:
        assert store.add_prop("P", name)["name"] == name
    before = _folders(store)
    made = store.add_prop("P", wanted)
    assert made["name"] == given
    store.patch_prop("P", made["id"], {"name": "Something else"})
    assert store.patch_prop("P", made["id"], {"name": f" {wanted} "})["name"] == given
    now = _folders(store)
    assert {prop: now[prop] for prop in before} == before
    assert now[made["id"]] == (exports.file_stem(given) or made["id"])


def test_a_prop_keeps_its_own_name_and_may_change_its_case(store: ProjectStore) -> None:
    crate, _other = store.add_prop("P", "Crate")["id"], store.add_prop("P", "Lamp")
    for name in ("Crate", "CRATE", "crate_", "Crate"):
        assert store.patch_prop("P", crate, {"name": name})["name"] == name
    # What is changed beside the name, or without it, never touches it.
    assert store.patch_prop("P", crate, {"height_m": 2.0})["name"] == "Crate"


def test_a_name_from_the_prompt_or_the_file_gets_a_number(store: ProjectStore) -> None:
    for name in ("Wooden barrel", "Old lamp"):
        store.add_prop("P", name)
    draft = store.ensure_draft("P")["id"]
    store.patch_prop("P", draft, {"images": {"settings": {"prompt": "a wooden barrel with iron bands"}}})
    assert store.add_image("P", draft, PNG)["name"] == "Wooden barrel 2"
    assert store.add_image("P", store.ensure_draft("P")["id"], PNG, "old_lamp.png")["name"] == "Old lamp 2"
    # One the artist named: it has no export folder until it is a prop.
    named = store.ensure_draft("P")["id"]
    assert store.patch_prop("P", named, {"name": "Old lamp"})["name"] == "Old lamp"
    assert store.add_image("P", named, PNG)["name"] == "Old lamp 3"


def test_a_job_that_fills_the_draft_names_it_the_same_way(store: ProjectStore) -> None:
    store.add_prop("P", "Wooden barrel")
    draft = store.ensure_draft("P")["id"]
    store.patch_prop("P", draft, {"images": {"settings": {"prompt": "wooden barrel"}}})
    picture = store.prop_dir("P", draft) / "images" / "0001.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(PNG)
    store.apply_stage_patch("P", draft, "images", {"candidates": ["images/0001.png"], "chosen": "images/0001.png"})
    assert _names(store) == ["Wooden barrel", "Wooden barrel 2"]


def test_numbered_names_go_on_after_a_deleted_one(store: ProjectStore) -> None:
    first = store.add_prop("P")["id"]
    assert [store.add_prop("P")["name"] for _ in range(2)] == ["Prop 2", "Prop 3"]
    store.delete_prop("P", first)
    assert store.add_prop("P")["name"] == "Prop 4"


def test_a_restored_prop_whose_name_was_taken_gets_a_number(store: ProjectStore) -> None:
    first, lamp = store.add_prop("P", "Crate")["id"], store.add_prop("P", "Lamp")["id"]
    deleted = store.delete_prop("P", first)
    second = store.add_prop("P", "Crate")["id"]
    assert store.restore_prop("P", deleted)["name"] == "Crate 2"
    assert _folders(store) == {first: "Crate_2", lamp: "Lamp", second: "Crate"}
    # Nothing took its name: it comes back as it was.
    assert store.restore_prop("P", store.delete_prop("P", lamp))["name"] == "Lamp"


def test_a_folder_of_pictures_says_the_names_the_props_got(store: ProjectStore, tmp_path: Path) -> None:
    store.add_prop("P", "Barrel")
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "barrel.png").write_bytes(PNG)
    said: list[str] = []
    made = propfiles.import_prop_folder(store, "P", folder, said.append)
    assert [p["name"] for p in made["props"]] == ["Barrel 2"] and said == ["imported Barrel 2 (1 picture)"]


def test_names_given_at_once_never_share_a_folder(store: ProjectStore) -> None:
    ids = [store.add_prop("P")["id"] for _ in range(6)]
    start = threading.Barrier(12)

    def rename(prop_id: str) -> None:
        start.wait()
        store.patch_prop("P", prop_id, {"name": "Crate"})

    def add() -> None:
        start.wait()
        store.add_prop("P", "Crate")

    threads = [threading.Thread(target=rename, args=(prop_id,)) for prop_id in ids] \
        + [threading.Thread(target=add) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(_names(store)) == sorted(["Crate", *(f"Crate {n}" for n in range(2, 13))])
    assert all(exports.file_stem(p["name"]) == _folders(store)[p["id"]] for p in store.get_project("P")["props"])


# ---- projects from before -------------------------------------------------------------------------------

def test_props_that_share_a_name_already_keep_it(store: ProjectStore) -> None:
    ids = [store.add_prop("P")["id"] for _ in range(3)]
    name_as_before(store, "P", dict.fromkeys(ids, "Crate"))
    before = _folders(store)
    assert _names(store) == ["Crate"] * 3 and list(before.values()) == ["Crate", "Crate_2", "Crate_3"]
    assert store.patch_prop("P", ids[1], {"height_m": 1.0})["name"] == "Crate"
    assert store.patch_prop("P", ids[1], {"name": "crate"})["name"] == "crate"     # (only its case)
    # Named after the folder it has, it keeps that; after another prop's, it gets a free one.
    assert store.patch_prop("P", ids[1], {"name": "Crate 2"})["name"] == "Crate 2" and _folders(store) == before
    assert store.patch_prop("P", ids[0], {"name": "Crate 3"})["name"] == "Crate 4"


def test_undoing_a_deletion_gives_props_that_share_a_name_their_folders_back(store: ProjectStore) -> None:
    ids = [store.add_prop("P")["id"] for _ in range(3)]
    name_as_before(store, "P", dict.fromkeys(ids, "Crate"))
    before = _folders(store)
    for prop in ids:
        assert store.restore_prop("P", store.delete_prop("P", prop))["name"] == "Crate"
        assert _names(store) == ["Crate"] * 3 and _folders(store) == before
    # Two deleted, and brought back the newest first, as Ctrl+Z does.
    gone = [store.delete_prop("P", prop) for prop in ids[:2]]
    for name in reversed(gone):
        store.restore_prop("P", name)
    assert _names(store) == ["Crate"] * 3 and _folders(store) == before


def test_a_prop_back_among_others_by_now_takes_no_folder_from_them(store: ProjectStore) -> None:
    ids = [store.add_prop("P")["id"] for _ in range(2)]
    name_as_before(store, "P", dict.fromkeys(ids, "Crate"))
    gone = store.delete_prop("P", ids[1])
    store.patch_prop("P", ids[0], {"name": "Lamp"})
    new = store.add_prop("P", "Crate")["id"]
    assert _folders(store) == {ids[0]: "Lamp", new: "Crate"}
    assert store.restore_prop("P", gone)["name"] == "Crate 2"
    assert _folders(store) == {ids[0]: "Lamp", ids[1]: "Crate_2", new: "Crate"}
    # Deleted by a version that kept no folders with it: what the others have now stays theirs.
    name_as_before(store, "P", {ids[1]: "Crate"})
    gone = store.delete_prop("P", ids[1])
    record = store.project_dir("P") / "deleted" / gone / DELETED_RECORD
    kept = json.loads(record.read_text(encoding="utf-8"))
    del kept["folders"]
    record.write_text(json.dumps(kept), encoding="utf-8")
    assert store.restore_prop("P", gone)["name"] == "Crate 2" and _folders(store)[new] == "Crate"


def test_the_hub_answers_a_rename_with_the_name_given(store: ProjectStore, tmp_path: Path) -> None:
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    store.add_prop("P", "Crate")
    lamp = store.add_prop("P", "Lamp")["id"]
    with TestClient(app, base_url="http://127.0.0.1") as client:
        answer = client.patch(f"/api/projects/P/props/{lamp}", json={"name": "Crate"})
    assert (answer.status_code, answer.json()["name"]) == (200, "Crate 2")
