# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from typing import Any

import pytest

from conftest import RunFactory, episode_row
from ftbench.report.run import load_run

pytestmark = pytest.mark.unit

_FILE = Path(__file__).resolve().parents[2] / "scripts" / "score_tolerance.py"
_SPEC = importlib.util.spec_from_file_location("score_tolerance", _FILE)
assert _SPEC
assert _SPEC.loader
tool: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tool)


def _rows(scores: list[float]) -> list[dict[str, Any]]:
    return [episode_row(task, 0, score, score >= 0.9) for task, score in enumerate(scores)]


def test_only_the_spread_around_each_policys_own_mean_counts() -> None:
    spread, freedom = tool.pooled([[0.20, 0.22], [0.70, 0.72]])
    assert freedom == 2
    assert spread == pytest.approx(math.sqrt((0.01**2 * 4) / 2))
    assert tool.difference95([[0.20, 0.22], [0.70, 0.72]]) == pytest.approx(4.303 * math.sqrt(2) * spread)
    with pytest.raises(ValueError, match="at least two runs"):
        tool.pooled([[0.2], [0.7]])


def test_the_report_names_the_gpus_and_stays_provisional(make_run: RunFactory) -> None:
    runs = [load_run(make_run(f"r{i}", _rows([0.2, 0.4 + 0.1 * i]))) for i in range(3)]
    report = tool.report(runs)
    assert report["provisional"]
    assert len(report["gpu_models"]) == 1
    assert report["tolerance"] == pytest.approx(4.303 * math.sqrt(2) * 0.05, abs=1e-3)
    assert report["identical_episodes"] == 0.5, "the first task played out the same in all three runs"


def test_runs_of_another_suite_are_refused(make_run: RunFactory) -> None:
    runs = [load_run(make_run("a", _rows([0.2]))), load_run(make_run("b", _rows([0.2]), suite={"tier": "full"}))]
    with pytest.raises(ValueError, match="tier differs"):
        tool.report(runs)
