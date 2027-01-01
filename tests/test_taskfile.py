"""The business tasks that analyse repositories run only on an up-to-date main branch."""

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def executable(name: str) -> str:
    path = shutil.which(name)
    assert path is not None, f"{name} is not installed"
    return path


def git(cwd: Path, *args: str) -> None:
    identity = (
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "-c",
        "commit.gpgsign=false",
    )
    command = [executable("git"), *identity, *args]
    subprocess.run(command, cwd=cwd, check=True, capture_output=True)  # noqa: S603 - fixed arguments


def commit_rules(repo: Path, content: str) -> None:
    (repo / "rules.txt").write_text(content)
    git(repo, "add", "--all")
    git(repo, "commit", "--message", content)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A clone one commit behind its origin."""
    origin = tmp_path / "origin"
    origin.mkdir()
    shutil.copy(ROOT / "Taskfile.yml", origin)
    shutil.copytree(ROOT / ".tasks", origin / ".tasks")
    git(origin, "init", "--initial-branch", "main")
    commit_rules(origin, "old")
    git(tmp_path, "clone", str(origin), "clone")
    commit_rules(origin, "new")
    return tmp_path / "clone"


def run_task(clone: Path, name: str) -> subprocess.CompletedProcess[str]:
    """Run a task with a fake `uv` that prints its arguments and the rules it sees."""
    bin_dir = clone.parent / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text('#!/bin/sh\necho "uv $* rules=$(cat rules.txt)"\n')
    fake_uv.chmod(0o755)
    env = os.environ | {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(  # noqa: S603 - this repository's own tasks
        [executable("task"), name, "--", "-v"],
        cwd=clone,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


@pytest.mark.parametrize("command", ["check", "fix"])
def test_pulls_main_before_running(clone: Path, command: str) -> None:
    result = run_task(clone, f"repos:{command}")

    assert result.returncode == 0, result.stderr
    assert f"uv run github-manager {command} -v rules=new" in result.stdout


@pytest.mark.parametrize("command", ["check", "fix"])
@pytest.mark.parametrize(
    ("checkout", "shown"), [(("-b", "feature/x"), "feature/x"), (("--detach",), "detached HEAD")]
)
def test_stops_when_not_on_main(
    clone: Path, command: str, checkout: tuple[str, ...], shown: str
) -> None:
    git(clone, "checkout", *checkout)

    result = run_task(clone, f"repos:{command}")

    assert result.returncode != 0
    assert (
        f"Cannot analyse the repositories: the local branch is '{shown}', not 'main'."
        in result.stderr
    )
    assert "rules=" not in result.stdout


def diverge(clone: Path) -> None:
    commit_rules(clone, "local")


def remove_origin(clone: Path) -> None:
    shutil.rmtree(clone.parent / "origin")


@pytest.mark.parametrize("command", ["check", "fix"])
@pytest.mark.parametrize("break_pull", [diverge, remove_origin])
def test_stops_when_the_pull_fails(
    clone: Path, command: str, break_pull: Callable[[Path], None]
) -> None:
    break_pull(clone)

    result = run_task(clone, f"repos:{command}")

    assert result.returncode != 0
    assert "Cannot analyse the repositories: 'git pull' failed" in result.stderr
    assert "rules=" not in result.stdout
