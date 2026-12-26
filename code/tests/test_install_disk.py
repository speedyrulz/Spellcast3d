"""The installer and a full or low disk, and an update's git steps: a blocked repair of an installed tool keeps it
installed, the disk check books the AI models on the drive their folder is on, a download that finds the disk full
says so at once, and update.sh / update.bat keep the commit they move away from."""

from __future__ import annotations

import argparse
import errno
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from spellcast import paths
from spellcast.install import components, models, preflight, state
from spellcast.install import main as install_main
from spellcast.install.main import Pending
from spellcast.install.runner import Ctx, Output

GIT = shutil.which("git") or (str(paths.PORTABLE_GIT) if paths.PORTABLE_GIT.exists() else None)
TOOLS = Path(__file__).resolve().parents[2] / "tools"


class _Usage(NamedTuple):
    free: float


class _Tool(components.Component):
    """An installed tool with PyTorch and AI models, of which `present` GB are on disk."""
    id, title, about, size_gb = paths.PIXAL3D, "Pixal3D", "A tool.", 40.0
    needs_torch = True
    models_gb = 27.0

    def __init__(self, folder: Path, present: float = 27.0, missing: tuple[str, ...] = ()) -> None:
        self.folder, self.present, self.missing = folder, present, list(missing)
        self.repaired = 0

    def inputs(self) -> dict[str, str]:
        return {}

    def install(self, ctx: Ctx) -> None:
        self.repaired += 1

    def missing_files(self) -> list[str]:
        return self.missing

    def models_present_gb(self) -> float:
        return self.present

    def models_folder(self) -> Path:
        return self.folder


# ---- a repair that preflight blocks ------------------------------------------------------------------------------

@pytest.fixture
def repair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """run(tool, free_gb, down) -> (exit code, its entry in install-state.json, the servers asked): a whole run of the
    installer whose only work is the repair of an installed tool."""
    monkeypatch.setattr(paths, "VENVS", tmp_path / "venvs")
    monkeypatch.setattr(paths, "INSTALL_STATE", tmp_path / "install-state.json")
    monkeypatch.setattr(paths, "INSTALL_TMP", tmp_path / "tmp")
    monkeypatch.setattr(paths, "log_file", lambda name: tmp_path / f"{name}.log")
    monkeypatch.setattr(install_main, "_gpu_info", lambda: None)
    monkeypatch.setattr(install_main, "_tidy", lambda out: None)
    monkeypatch.setattr(preflight, "_check_system", lambda r, todo: None)
    monkeypatch.setattr(preflight, "_check_vc_runtime", lambda r: None)
    monkeypatch.setattr(preflight, "_check_folder", lambda r, todo: None)
    monkeypatch.setattr(preflight, "_volume", lambda p: 1)     # one disk (tmp_path may be on another than ROOT)

    def run(tool: _Tool, free_gb: float = 500, down: str = "") -> tuple[int, dict[str, Any], list[str]]:
        state.record(tool.id, state.INSTALLED, "", tool.fingerprint())
        monkeypatch.setattr(preflight.shutil, "disk_usage", lambda p: _Usage(free_gb * 1e9))
        asked: list[str] = []
        monkeypatch.setattr(preflight, "_reachable",
                            lambda url: asked.append(url) or ("offline" if down and down in url else None))
        args = argparse.Namespace(if_needed=False, progress_file=None, reinstall=(), force_pixal3d=False, only=(),
                                  skip=("qwen", "forge"))
        code = install_main._run(Ctx(Output(), False, Path(sys.executable)), [tool],
                                 {tool.id: Pending("it is calibrated", repair=True)}, args)
        return code, state.load()[tool.id], asked

    return run


def test_a_small_repair_needs_neither_room_for_an_update_nor_pytorchs_server(repair: Any, tmp_path: Path) -> None:
    tool = _Tool(tmp_path)
    code, entry, asked = repair(tool, free_gb=3, down="download.pytorch.org")
    assert code == 0 and tool.repaired == 1 and entry["status"] == state.INSTALLED
    assert asked == ["https://pypi.org/simple/pip/"]


def test_a_blocked_repair_of_a_whole_tool_keeps_it_installed(repair: Any, tmp_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    """E.g. an old driver: the calibration waits, the tool stays installed, and the run says why."""
    monkeypatch.setattr(preflight, "_check_gpu", lambda r, todo, info: r.block(todo, "The driver is too old."))
    tool = _Tool(tmp_path)
    code, entry, _asked = repair(tool)
    assert code == 0 and tool.repaired == 0 and entry["status"] == state.INSTALLED and entry["reason"] == ""
    out = capsys.readouterr().out
    assert "Skipped: The driver is too old." in out and "Pixal3D          installed: The driver is too old." in out


def test_a_blocked_repair_of_missing_files_is_recorded_as_failed(repair: Any, tmp_path: Path) -> None:
    tool = _Tool(tmp_path, present=20.0, missing=("DINOv3",))     # 7 GB to download, 3 GB free
    code, entry, _asked = repair(tool, free_gb=3)
    assert code == install_main.EXIT_FAILED and tool.repaired == 0 and entry["status"] == state.FAILED
    assert "needs about 8 GB, but only 3 GB is free" in entry["reason"]


# ---- the AI models on another drive ------------------------------------------------------------------------------

def _link(target: Path, link: Path) -> None:
    """A folder link as an artist makes one: a junction on Windows (a symlink needs rights there), else a symlink."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.fixture
def two_drives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """run(install_free, models_free, todo...) -> the report, where `models` is a link to another drive."""
    monkeypatch.setattr(paths, "VENVS", tmp_path / "venvs")
    monkeypatch.setattr(paths, "INSTALL_STATE", tmp_path / "install-state.json")
    big = (tmp_path / "bigdrive").resolve()
    big.mkdir()
    _link(big, tmp_path / "models")
    monkeypatch.setattr(preflight, "_volume", lambda p: 2 if Path(p).is_relative_to(big) else 1)

    def run(install_free: float, models_free: float, *todo: _Tool,
            repairs: tuple[str, ...] = ()) -> preflight.Report:
        monkeypatch.setattr(preflight.shutil, "disk_usage", lambda p: _Usage(
            (models_free if Path(os.path.realpath(p)).is_relative_to(big) else install_free) * 1e9))
        r = preflight.Report()
        preflight._check_disk(r, list(todo), repairs=repairs)
        return r

    return run


def test_the_disk_check_books_the_ai_models_on_their_folders_drive(two_drives: Any, tmp_path: Path) -> None:
    tool = _Tool(tmp_path / "models" / "pixal3d", present=0.0)    # 13 GB here, 27 GB of models there
    r = two_drives(20, 900, tool)
    assert r.blocked == {}
    assert "needs about 13 GB" in r.info[0] and "900 GB" in r.info[1] and "27 GB" in r.info[1]
    r = two_drives(900, 20, tool)                                 # the other way round: the models drive is full
    assert "needs about 28 GB for its AI models, but only 20 GB is free" in r.blocked[tool.id]
    r = two_drives(10, 900, tool)
    assert "needs about 14 GB, but only 10 GB is free" in r.blocked[tool.id]


def test_the_models_drive_is_a_running_total_and_a_repair_only_asks_it(two_drives: Any, tmp_path: Path) -> None:
    first = _Tool(tmp_path / "models" / "a", present=0.0)
    second = _Tool(tmp_path / "models" / "b", present=0.0)
    second.id = paths.LATO2
    r = two_drives(900, 40, first, second)
    assert set(r.blocked) == {second.id}
    r = two_drives(0.1, 40, first, repairs=(first.id,))           # nothing goes to the install drive
    assert r.blocked == {}


def test_each_tool_says_where_its_models_are(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    by_id = {c.id: c for c in components.COMPONENTS}
    assert by_id[paths.HUB].models_folder() is None
    assert by_id[paths.LATO2].models_folder() == paths.MODELS_LATO2
    monkeypatch.setattr(components, "PIXAL3D_MODELS", tmp_path / "MODELS")
    assert by_id[paths.PIXAL3D].models_folder() == paths.MODELS_PIXAL3D
    (tmp_path / "MODELS").mkdir()                                  # an older install's folder, not moved yet
    assert by_id[paths.PIXAL3D].models_folder() == tmp_path / "MODELS"


# ---- a download that finds the disk full -------------------------------------------------------------------------

def test_a_full_disk_stops_a_download_at_once_and_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[Any] = []
    waits: list[float] = []

    class Response:
        status = 200

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def read(self, n: int) -> bytes:
            return b"x" * 10

    class Full(Response):
        def write(self, chunk: bytes) -> None:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(models.certs, "urlopen", lambda req, timeout: asked.append(req) or Response())
    monkeypatch.setattr(models, "open", lambda *a, **k: Full(), raising=False)
    monkeypatch.setattr(models.time, "sleep", waits.append)
    with pytest.raises(OSError) as failed:
        models.download_file("http://127.0.0.1:9/w.bin", tmp_path / "w.bin", 10, "0" * 64, lambda line: None)
    assert failed.value.errno == errno.ENOSPC and len(asked) == 1 and waits == []
    reason = components._download_error(failed.value, "an AI model file of TriFlow",
                                        "Check your internet connection.").reason
    assert "internet" not in reason and "full" in reason
    assert components.disk_of(Path(os.path.realpath(tmp_path))) in reason


# ---- an update keeps the commit it moves away from ---------------------------------------------------------------

@pytest.mark.skipif(GIT is None, reason="git is not installed")
def test_an_update_keeps_the_commit_it_moves_away_from(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """tools/update.sh / update.bat as they are, on a local origin, with a stand-in for install.py: a change the
    user committed leaves the branch, and refs/spellcast/before-update/<commit> holds it, also after later
    updates, with something new or not."""
    config = tmp_path / "gitconfig"
    config.write_text('[user]\n\tname = t\n\temail = t@example.invalid\n[init]\n\tdefaultBranch = main\n'
                      '[core]\n\tautocrlf = false\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("SPELLCAST_BASE_PYTHON", sys.executable)
    monkeypatch.setenv("SPELLCAST_NO_PAUSE", "1")

    def git(folder: Path, *args: str) -> str:
        done = subprocess.run([GIT, "-C", str(folder), *args], capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def commit(folder: Path, name: str, text: str) -> None:
        (folder / name).write_text(text, encoding="utf-8")
        git(folder, "add", "-A")
        git(folder, "commit", "-qm", text)

    ending = "bat" if os.name == "nt" else "sh"
    origin = tmp_path / "origin"
    (origin / "tools").mkdir(parents=True)
    (origin / "code").mkdir()
    git(origin, "init", "-q")
    for script in (f"update.{ending}", f"environment.{ending}"):
        shutil.copy(TOOLS / script, origin / "tools" / script)
    commit(origin, "code/install.py", "raise SystemExit(0)\n")
    copy = tmp_path / "copy"
    git(tmp_path, "clone", "-q", origin.as_uri(), str(copy))
    commit(copy, "code/mine.txt", "my own fix")
    mine = git(copy, "rev-parse", "HEAD")
    commit(origin, "code/new.txt", "1.1")

    script = str(copy / "tools" / f"update.{ending}")

    def update() -> str:
        argv = ["cmd", "/c", script] if os.name == "nt" else ["bash", script]
        done = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=50)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    said = update()
    assert git(copy, "rev-parse", "HEAD") == git(origin, "rev-parse", "HEAD")
    kept = f"refs/spellcast/before-update/{git(copy, 'rev-parse', '--short', mine)}"
    assert git(copy, "rev-parse", kept) == mine
    assert kept in said
    assert "refs/spellcast/before-update" not in update()          # nothing new
    commit(origin, "code/newer.txt", "1.2")
    update()
    assert git(copy, "rev-parse", kept) == mine
