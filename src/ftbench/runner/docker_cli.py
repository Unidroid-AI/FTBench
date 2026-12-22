# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The few ``docker`` CLI calls the runner makes besides ``docker run``. Every call goes through an injectable
:data:`~ftbench.core.proc.Exec`, so tests script the answers."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ftbench.core import proc


@dataclass(frozen=True)
class ContainerState:
    status: str
    exit_code: int
    oom_killed: bool

    @property
    def alive(self) -> bool:
        return self.status in ("created", "running", "restarting")


class Docker:
    def __init__(self, run: proc.Exec = proc.run) -> None:
        self._run = run

    def run(self, argv: list[str], *, timeout: float | None = 120) -> proc.Completed:
        """Run a full ``docker …`` argv (as built by :mod:`ftbench.runner.commands`)."""
        return self._run(argv, timeout=timeout)

    def state(self, name: str) -> ContainerState | None:
        done = self._run(
            ["docker", "inspect", "--format", "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}", name]
        )
        parts = done.stdout.split()
        if not done.ok or len(parts) != 3:
            return None
        code = int(parts[1]) if parts[1].lstrip("-").isdigit() else -1
        return ContainerState(parts[0], code, parts[2] == "true")

    def logs(self, name: str, tail: int | None = None) -> str:
        argv = ["docker", "logs", *(["--tail", str(tail)] if tail else []), name]
        done = self._run(argv, timeout=120)
        return done.stdout + done.stderr if done.ok else ""

    def remove(self, name: str) -> None:
        self._run(["docker", "rm", "-f", name], timeout=120)

    def image_id(self, ref: str) -> str | None:
        """The local image id (``sha256:…``), or None when the image is not present."""
        done = self._run(["docker", "image", "inspect", "--format", "{{.Id}}", ref])
        image_id = done.stdout.strip()
        return image_id if done.ok and image_id.startswith("sha256:") else None

    def labels(self, ref: str) -> dict[str, str]:
        done = self._run(["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", ref])
        if not done.ok:
            return {}
        try:
            data = json.loads(done.stdout.strip() or "null")
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
