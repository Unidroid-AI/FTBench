# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from ftbench.core import proc
from ftbench.core.errors import SetupError
from ftbench.core.models import RepoPin
from ftbench.runner.pins import Images, RepoCache

pytestmark = pytest.mark.unit

IMAGE = "ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:" + "f" * 64


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def origin(tmp_path: Path) -> tuple[Path, str]:
    """A local repository with two commits; returns its path and the tip commit."""
    repo = tmp_path / "origin"
    repo.mkdir()
    _git("init", "--quiet", "-b", "main", cwd=repo)
    for i in range(2):
        (repo / "file.txt").write_text(str(i))
        _git("add", ".", cwd=repo)
        _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", f"c{i}", cwd=repo)
    return repo, _git("rev-parse", "HEAD", cwd=repo)


def _pin(repo: Path, commit: str) -> RepoPin:
    # file:// URLs are not valid suite pins; construct without validation to test the git steps offline.
    return RepoPin.model_construct(repo=f"file://{repo}", commit=commit)


def test_fetches_the_exact_commit_once(tmp_path: Path, origin: tuple[Path, str]) -> None:
    repo, commit = origin
    calls: list[Sequence[str]] = []

    def counting(argv: Sequence[str], **kwargs: Any) -> proc.Completed:
        calls.append(argv)
        return proc.run(argv, **kwargs)

    cache = RepoCache(tmp_path / "cache", run=counting)
    path = cache.fetch(_pin(repo, commit))
    assert path.name == f"origin-{commit}"
    assert (path / "file.txt").read_text() == "1"
    fetches = sum("fetch" in argv for argv in calls)
    cache.fetch(_pin(repo, commit))
    assert sum("fetch" in argv for argv in calls) == fetches  # already checked out: no second fetch
    assert cache.is_ready(_pin(repo, commit))


def test_unknown_commit_fails_cleanly(tmp_path: Path, origin: tuple[Path, str]) -> None:
    repo, _ = origin
    cache = RepoCache(tmp_path / "cache")
    with pytest.raises(SetupError, match="cannot fetch origin"):
        cache.fetch(_pin(repo, "0" * 40))
    assert list((tmp_path / "cache").iterdir()) == []  # no half-made checkout left behind


def test_missing_git_says_to_install_it(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path / "cache", run=lambda argv, **kw: proc.Completed(proc.NOT_FOUND, "", "git: not found"))
    with pytest.raises(SetupError) as exc:
        cache.fetch(RepoPin(repo="https://github.com/Unidroid-AI/isaac-eval", commit="a" * 40))
    assert exc.value.hint == "install git"


class FakeDocker:
    def __init__(self, *, present: bool = False, pull_code: int = 0, labels: dict[str, str] | None = None) -> None:
        self.present = present
        self.pull_code = pull_code
        self.labels = labels or {}
        self.pulled: list[str] = []

    def run(self, argv: Sequence[str], **kwargs: Any) -> proc.Completed:
        fmt = argv[argv.index("--format") + 1]
        if not self.present:
            return proc.Completed(1, "", "No such image")
        if "RepoDigests" in fmt:
            return proc.Completed(0, json.dumps([IMAGE]))
        return proc.Completed(0, json.dumps(self.labels))

    def stream(self, argv: Sequence[str], **kwargs: Any) -> int:
        self.pulled.append(argv[-1])
        if self.pull_code == 0:
            self.present = True
        return self.pull_code


def test_present_image_is_not_pulled_again() -> None:
    docker = FakeDocker(present=True)
    assert Images(docker.run, docker.stream).pull(IMAGE) is False
    assert docker.pulled == []


def test_missing_image_is_pulled_by_digest() -> None:
    docker = FakeDocker()
    assert Images(docker.run, docker.stream).pull(IMAGE) is True
    assert docker.pulled == [IMAGE]


@pytest.mark.parametrize(("code", "message"), [(1, "cannot pull"), (proc.NOT_FOUND, "docker is not installed")])
def test_failed_pull_is_a_setup_error(code: int, message: str) -> None:
    docker = FakeDocker(pull_code=code)
    with pytest.raises(SetupError, match=message):
        Images(docker.run, docker.stream).pull(IMAGE)


def test_present_requires_the_exact_digest() -> None:
    docker = FakeDocker(present=True)
    other = IMAGE.replace("f" * 64, "e" * 64)
    assert not Images(docker.run, docker.stream).present(other)


def test_labels_are_read_from_the_image() -> None:
    docker = FakeDocker(present=True, labels={"ai.unidroid.brain-comm.protocol": "1.0"})
    assert Images(docker.run, docker.stream).labels(IMAGE) == {"ai.unidroid.brain-comm.protocol": "1.0"}
    with pytest.raises(SetupError, match="not pulled"):
        Images(FakeDocker().run).labels(IMAGE)
