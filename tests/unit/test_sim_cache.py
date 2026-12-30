# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from ftbench.catalog.base import BundleHandle
from ftbench.catalog.manifest import read_bundle
from ftbench.core.models import ISAAC_SIM_CACHES
from ftbench.runner import sim_cache

pytestmark = pytest.mark.unit


def _open(path: Path) -> bool:
    return True


def _fill(root: Path, key: str, *, keep: bool = True) -> sim_cache.SimCache:
    """A run that writes one file into its cache."""
    cache = sim_cache.acquire(root, key, _open, ISAAC_SIM_CACHES)
    assert cache.path is not None
    cache.start()
    (cache.path / "kit" / "shape").write_text(key)
    cache.release(_open, keep=keep)
    return cache


def test_second_run_finds_what_the_first_one_wrote(tmp_path: Path) -> None:
    assert _fill(tmp_path / "sim", "a").state == "cold"
    cache = sim_cache.acquire(tmp_path / "sim", "a", _open, ISAAC_SIM_CACHES)
    assert cache.state == "warm"
    assert cache.path is not None
    assert (cache.path / "kit" / "shape").read_text() == "a"
    assert {p.name for p in cache.path.iterdir() if p.is_dir()} == set(ISAAC_SIM_CACHES)
    assert all(stat.S_IMODE((cache.path / name).stat().st_mode) == 0o777 for name in ISAAC_SIM_CACHES)
    assert stat.S_IMODE((tmp_path / "sim").stat().st_mode) == 0o700  # no other user gets to the open folders


def test_a_run_that_broke_off_leaves_nothing_to_reuse(tmp_path: Path) -> None:
    _fill(tmp_path, "a", keep=False)
    assert not (tmp_path / "a").exists()

    # Killed outright: release() never ran, but the lock went away with the process.
    _fill(tmp_path, "a")
    killed = sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES)
    killed.start()
    os.close(killed._lock)
    after = sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES)
    assert after.state == "cold"
    assert after.path is not None
    assert not (after.path / "kit" / "shape").exists()


def test_a_run_whose_sandbox_never_started_changes_nothing(tmp_path: Path) -> None:
    _fill(tmp_path, "a")
    sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES).release(_open, keep=False)
    assert sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES).state == "warm"


def test_a_cache_the_user_could_not_delete_is_not_kept(tmp_path: Path) -> None:
    cache = sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES)
    cache.start()
    cache.release(lambda path: False, keep=True)
    assert sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES).state == "cold"


def test_a_cache_in_use_is_neither_shared_nor_pruned(tmp_path: Path) -> None:
    _fill(tmp_path, "held")
    held = sim_cache.acquire(tmp_path, "held", _open, ISAAC_SIM_CACHES)
    assert sim_cache.acquire(tmp_path, "held", _open, ISAAC_SIM_CACHES).state == "busy"
    for key in ("a", "b", "c", "d"):
        _fill(tmp_path, key)
    assert held.path is not None
    assert (held.path / "kit" / "shape").exists()


def test_only_the_most_recently_used_caches_stay(tmp_path: Path) -> None:
    for age, key in enumerate(("c", "b", "a")):  # a is the oldest
        _fill(tmp_path, key)
        os.utime(tmp_path / key / sim_cache.READY, (1000 - age, 1000 - age))
    _fill(tmp_path, "d")
    assert {p.name for p in tmp_path.iterdir() if p.is_dir()} == {"b", "c", "d"}


def test_an_unusable_folder_only_costs_the_cache(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    cache = sim_cache.acquire(tmp_path / "file", "a", _open, ISAAC_SIM_CACHES)
    assert (cache.state, cache.path) == ("unavailable", None)
    cache.start()
    cache.release(_open, keep=True)


def test_a_nearly_full_disk_gets_no_new_cache_but_keeps_using_a_filled_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fill(tmp_path, "a")
    monkeypatch.setattr(sim_cache, "MIN_FREE", 2**62)
    assert sim_cache.acquire(tmp_path, "a", _open, ISAAC_SIM_CACHES).state == "warm"
    assert sim_cache.acquire(tmp_path, "b", _open, ISAAC_SIM_CACHES).state == "unavailable"


def test_key_separates_images_and_bundles(make_bundle: Callable[..., Path]) -> None:
    def bundle(name: str, sha: str | None) -> BundleHandle:
        folder = make_bundle(name)
        return BundleHandle(folder, read_bundle(folder), "local", sha, False)

    pinned, other, local, local2 = bundle("a", "1" * 64), bundle("b", "2" * 64), bundle("c", None), bundle("d", None)
    keys = [sim_cache.cache_key("sha256:" + "f" * 64, b) for b in (pinned, other, local, local2)]
    keys.append(sim_cache.cache_key("sha256:" + "e" * 64, pinned))
    assert len(set(keys)) == 5
    assert keys[0] == "f" * 16 + "-" + "1" * 16
