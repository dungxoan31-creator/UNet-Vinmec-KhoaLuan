import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.name != "nt" or not shutil.which("git") or not shutil.which("powershell.exe"),
    reason="The launcher uses Windows CMD, Windows PowerShell and Git",
)
ROOT = Path(__file__).resolve().parents[1]


def _run(cwd, *command, expected=0):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=40)
    assert result.returncode == expected, (command, result.returncode, result.stdout, result.stderr)
    return result.stdout.strip()


def _git(cwd, *args):
    return _run(cwd, "git", *args)


@pytest.fixture
def upstream(tmp_path):
    source = tmp_path / "source"
    (source / "scripts").mkdir(parents=True)
    shutil.copyfile(ROOT / "start.bat", source / "start.bat")
    shutil.copyfile(ROOT / "scripts/update_launcher.ps1", source / "scripts/update_launcher.ps1")
    _git(source, "init", "-b", "qa-local")
    _git(source, "config", "user.email", "qa@example.test")
    _git(source, "config", "user.name", "Isolated launcher test")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "Launcher baseline")
    baseline = _git(source, "rev-parse", "HEAD")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", str(source), str(clone))
    (source / "start.bat").write_bytes(b"@echo off\r\necho MODE=%~1 ARG=%~2\r\nexit /b 37\r\n")
    _git(source, "add", "start.bat")
    _git(source, "commit", "-m", "Updated launcher")
    return source, clone, baseline


def test_launcher_restarts_with_updated_code_and_forwards_exit(upstream):
    source, clone, _ = upstream
    # Explicit path: with NoDefaultCurrentDirectoryInExePath set, CMD does not search the cwd.
    output = _run(clone, "cmd.exe", "/d", "/c", r".\start.bat verify", expected=37)
    assert "MODE=verify ARG=--updated" in output
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")


@pytest.mark.parametrize("state", ["dirty", "diverged", "offline", "no-upstream"])
def test_updater_keeps_current_commit_when_fast_forward_is_unavailable(upstream, state):
    _, clone, baseline = upstream
    if state == "dirty":
        (clone / "local.txt").write_text("uncommitted", encoding="utf-8")
        message = "working tree"
    elif state == "diverged":
        _git(clone, "config", "user.email", "qa@example.test")
        _git(clone, "config", "user.name", "QA")
        _git(clone, "commit", "--allow-empty", "-m", "Local-only commit")
        baseline = _git(clone, "rev-parse", "HEAD")
        message = "phan ky"
    elif state == "offline":
        _git(clone, "remote", "set-url", "origin", str(clone.parent / "missing"))
        message = "Khong lien lac duoc upstream"
    else:
        _git(clone, "branch", "--unset-upstream")
        message = "chua co upstream"
    output = _run(clone, "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                  "-File", "scripts/update_launcher.ps1",
                  "-Repository", str(clone))
    assert message in output
    assert _git(clone, "rev-parse", "HEAD") == baseline
    if state == "dirty":
        assert (clone / "local.txt").read_text(encoding="utf-8") == "uncommitted"
