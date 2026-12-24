# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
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
    monkeypatch.setattr("ftbench.runner.sim_cache.MIN_FREE", 0)  # whatever the test machine has left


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


FIXTURES = Path(__file__).parent / "fixtures"
RunFactory = Callable[..., Path]


def episode_row(
    task: int, index: int, score: float, success: bool, *, skill: str = "pick", trajectory: str | None = None
) -> dict[str, Any]:
    """One isaac-eval ``results.json`` episode row."""
    return {
        "job_id": f"job-{task:03d}-{index}",
        "task_id": f"{task:08d}__pick_up_cube_{task}",
        "episode_index": index,
        "seed": 1000 * task + index,
        "instruction": f"Pick up cube {task}.",
        "success": success,
        "progress": 1.0 if success else score,
        "episode_score": score,
        "steps": 48,
        "trajectory_hash": trajectory or f"t-{task}-{index}-{score}",
        "tags": {"skill": skill, "scene": "hall"},
    }


@pytest.fixture
def make_run(tmp_path: Path) -> RunFactory:
    """Write a scored run folder (``ftbench-result.json`` + ``out/eval/results.json``) from episode rows."""
    from ftbench.report.stats import wilson
    from ftbench.results.episodes import episodes_from_rows, suite_score

    def make(
        name: str,
        rows: list[dict[str, Any]],
        *,
        policy: str = "policy",
        suite: dict[str, Any] | None = None,
        score: float | None = None,
        write_rows: bool = True,
    ) -> Path:
        data = json.loads((FIXTURES / "ftbench-result.json").read_text())
        episodes = episodes_from_rows(rows)
        successes = sum(e.success for e in episodes)
        data["policy"]["name"] = policy
        data["suite"].update(suite or {})
        data["score"] = suite_score(episodes) if score is None else score
        data["metrics"] = {
            "episodes": len(episodes),
            "successes": successes,
            "success_rate": successes / len(episodes),
            "success_ci95": list(wilson(successes, len(episodes))),
        }
        levels: dict[str, list[bool]] = {}
        for e in episodes:
            levels.setdefault(e.tags.get("skill", "other"), []).append(e.success)
        by_level = {}
        for level, flags in levels.items():
            low, high = wilson(sum(flags), len(flags))
            by_level[level] = {"episodes": len(flags), "successes": sum(flags),
                               "success_rate": sum(flags) / len(flags), "ci_low": low, "ci_high": high}  # fmt: skip
        data["axes"] = {"version": 1, "min_episodes": 5, "overall": {}, "by_axis": {"skill": by_level}}
        folder = tmp_path / name
        (folder / "out" / "eval").mkdir(parents=True)
        (folder / "ftbench-result.json").write_text(json.dumps(data))
        if write_rows:
            (folder / "out" / "eval" / "results.json").write_text(json.dumps({"report": {"episodes": rows}}))
        return folder

    return make
