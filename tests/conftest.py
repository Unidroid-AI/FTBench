# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from ftbench.core.models import Suite
from ftbench.suites.registry import DEFAULT_SUITE, Registry


@pytest.fixture(autouse=True)
def _isolated_homes(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read or write the real ~/.ftbench, ~/.unidroid or API key."""
    root = tmp_path_factory.mktemp("homes")
    monkeypatch.setenv("FTBENCH_HOME", str(root / "ftbench"))
    monkeypatch.setenv("FTBENCH_RUNS", str(root / "runs"))
    monkeypatch.setenv("UNIDROID_HOME", str(root / "unidroid"))
    monkeypatch.setenv("UNIDROID_CACHE_DIR", str(root / "bench-cache"))
    monkeypatch.setenv("UNIDROID_API_URL", "http://127.0.0.1:9")  # unroutable: a stray request fails fast
    monkeypatch.delenv("UNIDROID_API_KEY", raising=False)


@pytest.fixture
def suite() -> Suite:
    return Registry(entry_points=[]).get(DEFAULT_SUITE).suite


@pytest.fixture
def suite_data(suite: Suite) -> dict[str, Any]:
    return suite.model_dump(mode="json", by_alias=True)


BundleFactory = Callable[..., Path]


@pytest.fixture
def make_bundle(tmp_path: Path) -> BundleFactory:
    """Write a minimal isaac-eval bundle folder and return it."""

    def make(
        name: str = "bundle",
        *,
        bundle_id: str = "franka-tabletop-v2",
        tasks: int = 3,
        manifest: dict[str, Any] | None = None,
        benchmark: dict[str, Any] | None = None,
    ) -> Path:
        folder = tmp_path / name
        folder.mkdir(parents=True)
        man = {
            "id": bundle_id,
            "name": "Test bundle",
            "category": "manipulation",
            "format": "isaac-eval",
            "schema": "tabletop/2",
            "version": "1.0.0",
        }
        bench = {
            "version": "test-v1",
            "seed_salt": "salt",
            "shard_size": 16,
            "tasks": [
                {"task_id": f"{i:08d}__pick_up_cube", "layout": "s0", "background": "hall"} for i in range(tasks)
            ],
        }
        man.update(manifest or {})
        bench.update(benchmark or {})
        (folder / "manifest.yaml").write_text(yaml.safe_dump({k: v for k, v in man.items() if v is not None}))
        (folder / "benchmark.yaml").write_text(yaml.safe_dump({k: v for k, v in bench.items() if v is not None}))
        return folder

    return make
