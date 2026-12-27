"""The paths in a project.json: which of its values name files, and which of those may be followed. A project can come
from another PC, as a backup (projectzip.py) or as a folder copied into projects/, so whoever made it chose what its
props say their files are. The tools and the saves join those paths to the prop's folder and read them; a value such as
"../../../secrets.txt" or "\\\\server\\share\\x" would lead them out of it.

One rule (is_safe) for every system, whatever that system itself would make of a name, and one place it is applied:
projects._normalize, which every reader of a project goes through, takes out what breaks it (drop_unsafe). A backup is
refused for it instead.

A value is known to be a path by its key, wherever in the prop that key stands. A NEW RESULT KEY THAT HOLDS A PATH
BELONGS INTO PATH_KEYS (tests/test_project_zip.py fails without it).
"""

from __future__ import annotations

import re
from typing import Any

# The keys whose text (or whose list of texts) is a path in the prop's folder.
PATH_KEYS = frozenset({
    "glb", "obj", "fbx", "path", "file", "folder", "src", "picture", "layer", "under", "shown", "mask",
    "source", "source_mesh", "source_detail", "source_retopo", "session_source",
    "chosen", "candidates", "reference", "references", "sketch", "from_viewport", "viewport_mask_of",
    "unsculpted", "unrefined", "kept", "of", "low_remade",
    "views", "projected", "layers", "steps",
})
# {anything: a path}: the pictures given to Omni-Texture, by the side they show.
PATH_MAPS = frozenset({"examples"})
# Never looked into: names of the artist's own files as they were (imported) and what a tool said of its work (stats).
# Nothing opens a file by them.
NO_PATHS = frozenset({"imported", "stats"})

VIEWS = "views:"            # mesh.source of a multi-view model: projects.views_signature, not one path
MAX_PART = 255              # characters of one folder or file name, on every file system
# A path as a whole. No file of an artist's comes near these. A made-up one with thousands of folders in each other
# could not even be deleted again: shutil.rmtree calls itself for each.
MAX_LENGTH = 1024
MAX_PARTS = 64
# (the last ones: a name on Linux that is no UTF-8, or half a letter; no zip and no JSON file can hold it)
_UNSAFE = re.compile(r'[<>:"|?*\x00-\x1f\ud800-\udfff]')
# Names Windows gives to devices, with anything after a dot as well ("con.png").
_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                      *(f"{port}{n}" for port in ("COM", "LPT") for n in "123456789\u00b9\u00b2\u00b3")})


def is_safe(path: str) -> bool:
    """Whether `path` can only lead to a file or folder below the one it is joined to, on Windows and on Linux: no
    drive, no root, no "..", nothing Windows reads as another name than it says, and no longer or deeper than any file
    system takes well."""
    if len(path) > MAX_LENGTH:
        return False
    parts = path.replace("\\", "/").split("/")
    return len(parts) <= MAX_PARTS and all(
        part not in ("", ".", "..") and len(part) <= MAX_PART and part == part.rstrip(" .")
        and not _UNSAFE.search(part) and part.split(".")[0].strip().upper() not in _DEVICES for part in parts)


def _named(value: str) -> list[str]:
    """The paths in one value: itself, none for "" (Omni-Texture's step "taken off"), the pictures of a signature."""
    if not value:
        return []
    if value.startswith(VIEWS):
        # "views:<side>:<picture>:<rect>|...": what is no such view is given back whole, for is_safe to refuse.
        views = [view.split(":") for view in value[len(VIEWS):].split("|")]
        return [view[1] if len(view) == 3 else value for view in views]
    return [value]


def paths_in(prop: Any) -> list[str]:
    """Every path the prop's entry names."""
    named: list[str] = []
    _walk(None, prop, named, [])
    return named


def drop_unsafe(prop: Any) -> list[str]:
    """Takes every path that is not safe out of the prop's entry (changed in place): the value of a key becomes None,
    and a list loses the entry that has one -> what was taken out."""
    dropped: list[str] = []
    _walk(None, prop, [], dropped)
    return dropped


def _walk(key: Any, value: Any, named: list[str], dropped: list[str]) -> Any:
    """`value`, found under `key`, without its unsafe paths. A dict or a list is changed only where there is one."""
    if isinstance(value, str):
        if key in PATH_KEYS:
            paths = _named(value)
            if not all(map(is_safe, paths)):
                dropped.append(value)
                return None
            named += paths
    elif isinstance(value, dict):
        for name, held in value.items():
            if name not in NO_PATHS:
                # (in a PATH_MAPS dict every text is a path, whatever its key)
                kept = _walk("path" if key in PATH_MAPS and isinstance(held, str) else name, held, named, dropped)
                if kept is not held:
                    value[name] = kept
    elif isinstance(value, list):
        good = []
        for held in value:
            before = len(dropped)
            kept = _walk(key, held, named, dropped)
            if len(dropped) == before:
                good.append(kept)
        if len(good) != len(value):
            value[:] = good
    return value
