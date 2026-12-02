"""The hub's event loop never waits for the project store's lock: every page's polls, uploads and job updates go
through that one loop, and the store's lock is held by worker threads while they write pictures or retry a rename
(up to a second). So no `async def` of the hub calls a ProjectStore method that takes the lock, other than through
asyncio.to_thread. Read from the code itself: it runs on every system, and names each call that breaks the rule.
"""

from __future__ import annotations

import ast
from pathlib import Path

from spellcast import paths

STORE = paths.PACKAGE / "projects.py"
HUB_CODE = [paths.PACKAGE / "server.py", paths.PACKAGE / "jobs.py", *sorted((paths.PACKAGE / "adapters").glob("*.py"))]
THREADED = ("to_thread", "run_in_threadpool", "run_in_executor")


def _locking_methods() -> set[str]:
    """ProjectStore's methods that take its lock, themselves or through another of its methods."""
    tree = ast.parse(STORE.read_text(encoding="utf-8"))
    store = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ProjectStore")
    methods = {m.name: m for m in store.body if isinstance(m, ast.FunctionDef)}

    def calls(method: ast.FunctionDef) -> set[str]:
        return {n.func.attr for n in ast.walk(method) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "self"}

    locking = {name for name, m in methods.items()
               if any(isinstance(n, ast.With) and "self._lock" in ast.unparse(n) for n in ast.walk(m))}
    while True:
        more = {name for name, m in methods.items() if name not in locking and calls(m) & locking}
        if not more:
            return locking
        locking |= more


def _calls_on_the_loop(path: Path, locking: set[str]) -> list[str]:
    found: list[str] = []

    def walk(node: ast.AST, where: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue                    # (runs elsewhere, or is looked at as its own async def)
            if isinstance(child, ast.Call):
                name = ast.unparse(child.func)
                if name.endswith(THREADED):
                    for arg in child.args[1:]:      # the function runs in the thread; its arguments are made here
                        walk(arg, where)
                    continue
                if (isinstance(child.func, ast.Attribute) and child.func.attr in locking
                        and "store" in ast.unparse(child.func.value)):
                    found.append(f"{path.name}:{child.lineno} ({where}): {name}")
            walk(child, where)

    for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(fn, ast.AsyncFunctionDef):
            walk(fn, fn.name)
    return found


def test_the_store_lock_is_never_waited_for_on_the_event_loop() -> None:
    locking = _locking_methods()
    assert {"get_project", "get_prop", "patch_prop", "add_images"} <= locking      # (the rule finds them)
    assert "prop_dir" not in locking and "resolve_file" not in locking            # path checks alone: fine
    found = [call for path in HUB_CODE for call in _calls_on_the_loop(path, locking)]
    assert found == [], "call these through asyncio.to_thread:\n" + "\n".join(found)
