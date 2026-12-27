"""A prop the page made for pictures that were refused then is taken back (propfiles.discard_as_made, POST
.../props/{id}/discard): for good and not into "deleted", so the corrected picture gets the plain name - but only while
the prop is exactly as it was made. The page's side: web/emptyprop.test.mjs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from spellcast.projects import ProjectStore
from spellcast.server import create_app
from spellcast.settings import SettingsStore

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
GIF = b"GIF89a" + b"\0" * 40
PROPS = "/api/projects/Demo/props"


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    store = ProjectStore(tmp_path / "projects", exports=tmp_path / "exports")
    store.create_project("Demo")
    app = create_app(adapters={}, settings=SettingsStore(user_file=tmp_path / "settings.json"), store=store,
                     logs_dir=tmp_path / "logs", prompt_library=tmp_path / "library.json")
    with TestClient(app, base_url="http://127.0.0.1") as c:
        c.hub = app.state.hub
        yield c


def _made(c: TestClient, name: str = "Barrel") -> dict[str, Any]:
    answer = c.post(PROPS, json={"name": name})
    assert answer.status_code == 200
    return answer.json()


def _upload(c: TestClient, prop: dict[str, Any], data: bytes):
    return c.post(f"{PROPS}/{prop['id']}/images/upload", files=[("files", ("barrel.png", data, "image/png"))])


def _discard(c: TestClient, prop: dict[str, Any], made: Any = None):
    return c.post(f"{PROPS}/{prop['id']}/discard", json={"made": prop if made is None else made})


def _names(c: TestClient) -> list[str]:
    return [p["name"] for p in c.get("/api/projects/Demo").json()["props"] if not p["draft"]]


def test_an_empty_prop_is_gone_for_good_and_the_corrected_picture_gets_the_plain_name(client: TestClient) -> None:
    c = client
    assert _upload(c, _made(c, "Crate"), PNG).status_code == 200
    barrel = _made(c)
    assert _upload(c, barrel, GIF).status_code == 415
    assert _discard(c, barrel).json() == {"removed": True, "prop": None}
    project = c.hub.store.project_dir("Demo")
    assert _names(c) == ["Crate"]
    assert not (project / "props" / barrel["id"]).exists()
    assert not list((project / "deleted").glob("*"))
    again = _made(c)
    assert again["name"] == "Barrel"
    assert _upload(c, again, PNG).status_code == 200


def test_a_prop_with_pictures_stays_and_the_answer_has_them(client: TestClient) -> None:
    barrel = _made(client)
    assert _upload(client, barrel, PNG).status_code == 200         # (its answer never reached the page)
    answer = _discard(client, barrel).json()
    assert answer["removed"] is False and len(answer["prop"]["images"]["candidates"]) == 1
    assert _names(client) == ["Barrel"]


@pytest.mark.parametrize("change", [{"name": "Keg"}, {"images": {"settings": {"prompt": "an old barrel"}}},
                                    {"height_m": 1.5}, {"mesh": {"settings": {"seed": 12345}}}])
def test_a_prop_changed_since_stays(client: TestClient, change: dict[str, Any]) -> None:
    barrel = _made(client)
    assert client.patch(f"{PROPS}/{barrel['id']}", json=change).status_code == 200
    assert _discard(client, barrel).json()["removed"] is False
    assert len(_names(client)) == 1


def test_a_file_in_its_folder_a_job_or_a_request_without_the_prop_keeps_it(client: TestClient) -> None:
    c = client
    barrel = _made(c)
    for made in ({}, [], "Barrel", {"id": barrel["id"]}):
        assert _discard(c, barrel, made).json()["removed"] is False
    folder = c.hub.store.prop_dir("Demo", barrel["id"])
    (folder / "images").mkdir()
    (folder / "images" / "upload_001.png").write_bytes(PNG)
    assert _discard(c, barrel).json()["removed"] is False
    (folder / "images" / "upload_001.png").unlink()
    with c.hub.submitting_job("Demo", [barrel["id"]]):
        assert _discard(c, barrel).status_code == 409
    c.hub.copying.add(("Demo", barrel["id"]))
    assert _discard(c, barrel).status_code == 409
    c.hub.copying.clear()
    assert _names(c) == ["Barrel"]
    assert _discard(c, barrel).json()["removed"] is True            # (an empty folder is no picture)


def test_the_draft_and_an_unknown_prop(client: TestClient) -> None:
    draft = client.post("/api/projects/Demo/draft").json()
    assert draft["draft"] and _discard(client, draft).json()["removed"] is False
    assert _discard(client, {"id": "p_ffffff"}).status_code == 404
