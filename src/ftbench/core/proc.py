# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Run external programs (docker, git, nvidia-smi) behind one small, replaceable interface.

Code that shells out takes an :data:`Exec` (and a :data:`Stream` when output should reach the terminal), so
unit tests pass fakes and never start a process.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

NOT_FOUND = 127


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


Exec = Callable[..., Completed]
"""``(argv, *, timeout=None, cwd=None, env=None) -> Completed``."""

Stream = Callable[..., int]
"""``(argv, *, cwd=None, env=None) -> returncode``, with output going straight to the terminal."""


def _env(extra: Mapping[str, str] | None) -> dict[str, str] | None:
    return None if extra is None else {**os.environ, **extra}


def run(
    argv: Sequence[str],
    *,
    timeout: float | None = 60,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Completed:
    """Run ``argv`` and capture its output. A missing program gives return code 127, a timeout 124."""
    try:
        done = subprocess.run(
            list(argv), capture_output=True, text=True, timeout=timeout, cwd=cwd, env=_env(env), check=False
        )
    except FileNotFoundError:
        return Completed(NOT_FOUND, "", f"{argv[0]}: command not found")
    except subprocess.TimeoutExpired:
        return Completed(124, "", f"{argv[0]} did not finish within {timeout} s")
    return Completed(done.returncode, done.stdout, done.stderr)


def stream(argv: Sequence[str], *, cwd: Path | None = None, env: Mapping[str, str] | None = None) -> int:
    """Run ``argv`` with its output on the terminal (for progress bars such as ``docker pull``)."""
    try:
        return subprocess.run(list(argv), cwd=cwd, env=_env(env), check=False).returncode
    except FileNotFoundError:
        return NOT_FOUND


@dataclass(frozen=True)
class Streamed:
    returncode: int
    timed_out: bool


LineStream = Callable[..., Streamed]
"""``(argv, on_line, *, timeout, on_timeout) -> Streamed``."""


def stream_lines(
    argv: Sequence[str],
    on_line: Callable[[str], None],
    *,
    timeout: float,
    on_timeout: Callable[[], None] = lambda: None,
) -> Streamed:
    """Run ``argv``, passing each output line (stdout and stderr merged) to ``on_line`` as it arrives.

    After ``timeout`` seconds ``on_timeout`` is called (e.g. to remove a container, which ends ``docker run``),
    then the process is killed if it is still running.
    """
    try:
        child = subprocess.Popen(
            list(argv), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1
        )
    except FileNotFoundError:
        return Streamed(NOT_FOUND, False)
    timed_out = threading.Event()

    def expire() -> None:
        timed_out.set()
        on_timeout()
        try:
            child.wait(timeout=30)
        except subprocess.TimeoutExpired:
            child.kill()

    timer = threading.Timer(timeout, expire)
    timer.daemon = True
    timer.start()
    try:
        assert child.stdout is not None
        for line in child.stdout:
            on_line(line.rstrip("\n"))
        code = child.wait()
    finally:
        timer.cancel()
    return Streamed(code, timed_out.is_set())
