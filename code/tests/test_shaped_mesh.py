"""A clean mesh shaped by hand in the Instant Meshes viewer stays the prop's (projects.py)."""

from __future__ import annotations

from pathlib import Path

from spellcast.projects import ProjectStore


def test_a_mesh_shaped_by_hand_stays_whatever_the_size_set(tmp_path: Path) -> None:
    """Accepted in the viewer with another size than the prop's only one, which is made already: reading the project
    again must not go back to that one. Typing a size is the artist's own choice, and does."""
    store = ProjectStore(tmp_path / "projects")
    store.create_project("Demo")
    pid = store.add_prop("Demo", "Crate")["id"]
    store.apply_stage_patch("Demo", pid, "mesh", {"glb": "mesh/mesh.glb"})
    store.patch_prop("Demo", pid, {"retopo": {"settings": {"method": "imesh", "sizes": [2]}}})
    for size, obj, picked in ((2, "retopo/2k/retopo.obj", None), (3, "retopo/retopo.obj", 3)):
        store.apply_stage_patch("Demo", pid, "retopo", {
            "variants": [{"size": size, "obj": obj, "stats": {"vertices": size * 1000, "has_uv": True}}],
            "picked": picked, "method": "imesh", "source": "mesh/mesh.glb"})
    for block in (store.get_prop("Demo", pid)["retopo"], store.patch_prop("Demo", pid, {"name": "Box"})["retopo"]):
        assert (block["obj"], block["accepted"]) == ("retopo/retopo.obj", True)
    for method in ("lato2", "imesh"):       # another method and back
        block = store.patch_prop("Demo", pid, {"retopo": {"settings": {"method": method}}})["retopo"]
    assert (block["obj"], block["accepted"]) == ("retopo/retopo.obj", True)
    block = store.patch_prop("Demo", pid, {"retopo": {"settings": {"sizes": [2]}}})["retopo"]
    assert block["obj"] == "retopo/2k/retopo.obj"
