# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Where FTBench keeps things.

* ``~/.ftbench`` (``FTBENCH_HOME``): pinned repositories, policy presets, and the policies' and simulator's caches.
* ``./ftbench-runs`` (``FTBENCH_RUNS``): one folder per run.
* Bundles share udcli's cache (``~/.unidroid/bench-cache``, ``UNIDROID_CACHE_DIR``), so nothing downloads twice.
"""

from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("FTBENCH_HOME") or Path.home() / ".ftbench")


def repo_cache() -> Path:
    return home() / "cache" / "repos"


def sim_cache() -> Path:
    return home() / "cache" / "sim"


def runs_dir() -> Path:
    return Path(os.environ.get("FTBENCH_RUNS") or Path.cwd() / "ftbench-runs")
