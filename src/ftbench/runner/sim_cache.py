# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The simulator's own caches (collision shapes, shaders, Warp kernels), kept on the host between runs.

The sandbox container is deleted after every run, so without this the first scene of each run builds everything
again, which takes minutes. Only the sandbox gets these folders; the policy container never does.

One folder per sandbox image and bundle, ``~/.ftbench/cache/sim/<image>-<bundle>``:

* a run holds an exclusive lock on its folder. A second run at the same time goes without the cache;
* the ``.ready`` file exists only while the folder is known to be good. It is removed before the sandbox starts and
  written again after a clean end, so a folder left by a killed run is deleted, never reused;
* the :data:`KEEP` most recently used folders stay.

A cache only saves time: when something goes wrong here, the run continues without one.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Literal

from ftbench.catalog.base import BundleHandle

State = Literal["cold", "warm", "off", "busy", "unavailable"]
"""``cold``: empty, this run fills it. ``warm``: filled by an earlier run. The others: the run has no cache."""

OpenTree = Callable[[Path], bool]
"""Makes everything under a folder writable for everyone. The sandbox writes as root, which the user cannot undo."""

READY = ".ready"
KEEP = 3
MIN_FREE = 10 * 1024**3
"""Free bytes a new cache needs, so that filling it cannot fill the disk and break the run."""


def cache_key(image_id: str, bundle: BundleHandle) -> str:
    """The folder name. A local bundle folder has no sha256, so its path and version stand in for one."""
    image = image_id.removeprefix("sha256:")[:16]
    if bundle.sha256 is not None:
        return f"{image}-{bundle.sha256[:16]}"
    local = f"{bundle.path.resolve()}\n{bundle.info.id}\n{bundle.info.version}"
    return f"{image}-local-{hashlib.sha256(local.encode()).hexdigest()[:16]}"


class SimCache:
    """One run's hold on a cache folder, from :func:`acquire`. ``path`` is None when the run has no cache."""

    def __init__(self, state: State, path: Path | None = None, lock: int = -1) -> None:
        self.state = state
        self.path = path
        self._lock = lock
        self._started = False

    def start(self) -> None:
        """Call right before the sandbox starts: from here on the folder counts as bad until a clean end."""
        if self.path is not None:
            (self.path / READY).unlink(missing_ok=True)
            self._started = True

    def release(self, open_tree: OpenTree, *, keep: bool) -> None:
        """Keep the folder for the next run, or delete it. Call once, after the sandbox container is gone."""
        if self.path is None:
            return
        try:
            if self._started:
                if keep and open_tree(self.path):
                    (self.path / READY).touch()
                    _prune(self.path, open_tree)
                else:
                    _delete(self.path, open_tree)
        except OSError:
            pass  # the folder has no .ready file, so the next run deletes it
        finally:
            os.close(self._lock)


def acquire(root: Path, key: str, open_tree: OpenTree, names: Iterable[str]) -> SimCache:
    """Lock the folder ``key`` under ``root`` for this run and say whether an earlier run filled it.

    ``names`` are the folders inside it, one per cache of the suite's sandbox.
    """
    path = root / key
    lock = None
    try:
        root.mkdir(parents=True, exist_ok=True)
        root.chmod(0o700)  # the folders inside are writable for everyone, so other users must not reach them
        lock = _try_lock(path)
        if lock is None:
            return SimCache("busy")
        warm = (path / READY).is_file()
        if not warm and path.exists():
            _delete(path, open_tree)
        if not warm and shutil.disk_usage(root).free < MIN_FREE:
            raise OSError("too little disk space for a new cache")
        for name in names:
            folder = path / name
            folder.mkdir(parents=True, exist_ok=warm)
            folder.chmod(0o777)  # the sandbox writes here as root with every capability dropped
    except OSError:
        if lock is not None:
            os.close(lock)
        return SimCache("unavailable")
    return SimCache("warm" if warm else "cold", path, lock)


def _try_lock(path: Path) -> int | None:
    """An exclusive lock on ``<path>.lock``, or None while another run holds it. Closing it (or dying) unlocks."""
    fd = os.open(path.with_name(path.name + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except OSError:
        os.close(fd)
        raise
    return fd


def _delete(path: Path, open_tree: OpenTree) -> None:
    (path / READY).unlink(missing_ok=True)
    open_tree(path)
    shutil.rmtree(path)


def _prune(current: Path, open_tree: OpenTree) -> None:
    """Delete the least recently used folders beyond :data:`KEEP`, except any that another run is using."""

    def last_used(path: Path) -> float:
        ready = path / READY
        return ready.stat().st_mtime if ready.is_file() else 0.0

    others = sorted((p for p in current.parent.iterdir() if p.is_dir() and p != current), key=last_used, reverse=True)
    for path in others[KEEP - 1 :]:
        lock = _try_lock(path)
        if lock is None:
            continue
        try:
            _delete(path, open_tree)
        finally:
            os.close(lock)
