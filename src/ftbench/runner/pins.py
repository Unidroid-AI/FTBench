# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Fetch what a suite pins: exact repository commits and container images by digest."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from ftbench.core import paths, proc
from ftbench.core.errors import SetupError
from ftbench.core.models import RepoPin

_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}  # never wait for a password prompt


def _last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


class RepoCache:
    """Shallow checkouts of exact commits in ``~/.ftbench/cache/repos/<name>-<commit>``."""

    def __init__(self, root: Path | None = None, run: proc.Exec = proc.run) -> None:
        self.root = root or paths.repo_cache()
        self._run = run

    def path(self, pin: RepoPin) -> Path:
        return self.root / f"{pin.name}-{pin.commit}"

    def _head(self, folder: Path) -> str | None:
        done = self._run(["git", "-C", str(folder), "rev-parse", "HEAD"], env=_GIT_ENV)
        return done.stdout.strip() if done.ok else None

    def is_ready(self, pin: RepoPin) -> bool:
        folder = self.path(pin)
        return (folder / ".git").is_dir() and self._head(folder) == pin.commit

    def fetch(self, pin: RepoPin) -> Path:
        """Check out ``pin.commit`` unless it already is. Raises :class:`SetupError`."""
        final = self.path(pin)
        if self.is_ready(pin):
            return final
        scratch = self.root / f".{final.name}.tmp"
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir(parents=True)
        git = ["git", "-C", str(scratch)]
        steps = [
            [*git, "init", "--quiet"],
            [*git, "remote", "add", "origin", pin.repo],
            [*git, "fetch", "--quiet", "--depth", "1", "origin", pin.commit],
            [*git, "checkout", "--quiet", "--detach", "FETCH_HEAD"],
        ]
        for argv in steps:
            done = self._run(argv, timeout=600, env=_GIT_ENV)
            if not done.ok:
                shutil.rmtree(scratch, ignore_errors=True)
                hint = "install git" if done.returncode == proc.NOT_FOUND else "check the network connection"
                raise SetupError(f"cannot fetch {pin.name} at {pin.commit[:12]}: {_last_line(done.stderr)}", hint=hint)
        if self._head(scratch) != pin.commit:
            shutil.rmtree(scratch, ignore_errors=True)
            raise SetupError(f"{pin.repo} at {pin.commit[:12]} checked out a different commit")
        shutil.rmtree(final, ignore_errors=True)
        scratch.rename(final)
        return final


class Images:
    """Container images pinned by digest, through the docker CLI."""

    def __init__(self, run: proc.Exec = proc.run, stream: proc.Stream = proc.stream) -> None:
        self._run = run
        self._stream = stream

    def present(self, ref: str) -> bool:
        """True when the image with exactly this digest is in the local Docker store."""
        done = self._run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", ref])
        if not done.ok:
            return False
        try:
            digests = json.loads(done.stdout.strip() or "[]")
        except ValueError:
            return False
        digest = ref.rsplit("@", 1)[-1]
        return any(str(d).endswith("@" + digest) for d in digests or [])

    def labels(self, ref: str) -> dict[str, str]:
        done = self._run(["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", ref])
        if not done.ok:
            raise SetupError(f"image {ref} is not pulled", hint="run `ftbench pull <suite>`")
        try:
            data = json.loads(done.stdout.strip() or "null") or {}
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in data.items()}

    def pull(self, ref: str) -> bool:
        """Pull ``ref`` unless it is present. Returns True when it was downloaded. Raises :class:`SetupError`."""
        if self.present(ref):
            return False
        code = self._stream(["docker", "pull", ref])
        if code == proc.NOT_FOUND:
            raise SetupError(
                "docker is not installed", hint="install Docker Engine: https://docs.docker.com/engine/install/"
            )
        if code != 0 or not self.present(ref):
            raise SetupError(f"cannot pull {ref}", hint="check the network and disk space, then run `ftbench doctor`")
        return True
