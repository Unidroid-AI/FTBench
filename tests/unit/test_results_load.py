# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ftbench.core.errors import EvaluationError
from ftbench.results.load import extract_axes, load_output, score_of, wilson

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("successes", "episodes", "low", "high"),
    [(0, 10, 0.0, 0.2775), (5, 10, 0.2366, 0.7634), (10, 10, 0.7225, 1.0), (61, 180, 0.2738, 0.4108)],
)
def test_wilson_matches_reference_values(successes: int, episodes: int, low: float, high: float) -> None:
    got = wilson(successes, episodes)
    assert got == pytest.approx((low, high), abs=1e-4)


def test_wilson_without_episodes_is_uninformative() -> None:
    assert wilson(0, 0) == (0.0, 1.0)


@pytest.mark.parametrize(("raw", "score"), [(0.5, 0.5), (-1e-12, 0.0), (1 + 1e-12, 1.0), (1, 1.0)])
def test_score_is_a_number_in_the_unit_interval(raw: float, score: float) -> None:
    assert score_of({"score": raw}) == score


@pytest.mark.parametrize("raw", [None, "0.5", True, float("nan"), 1.5, -0.1])
def test_bad_scores_are_refused(raw: Any) -> None:
    with pytest.raises(EvaluationError):
        score_of({"score": raw})


def _level(episodes: int, successes: int, **extra: Any) -> dict[str, Any]:
    return {"episodes": episodes, "successes": successes, "ci_low": 0.9, "ci_high": 0.9, **extra}


def _axes(**by_axis: Any) -> dict[str, Any]:
    return {"axes": {"version": 1, "min_episodes": 5, "overall": _level(12, 4), "by_axis": by_axis}}


def test_axes_are_rebuilt_from_counts() -> None:
    block = extract_axes(_axes(skill={"pick": _level(6, 3, progress=0.5), "place": _level(6, 1)}), 12)
    assert block is not None
    pick = block["by_axis"]["skill"]["pick"]
    assert pick["success_rate"] == 0.5
    assert (pick["ci_low"], pick["ci_high"]) == pytest.approx(wilson(3, 6))  # the claimed 0.9 is ignored
    assert pick["progress"] == 0.5


@pytest.mark.parametrize(
    "by_axis",
    [
        {"skill": {"pick": _level(6, 3), "place": _level(4, 1)}},  # a level under 5 episodes
        {"color": {"red": _level(6, 3), "blue": _level(6, 1)}},  # not a known axis
        {"skill": {"pick": _level(12, 3)}},  # one level is not a breakdown
        {"skill": {"Pick!": _level(6, 3), "place": _level(6, 1)}},  # level is not a slug
        {"skill": {"pick": _level(6, 7), "place": _level(6, 1)}},  # more successes than episodes
        {"skill": {"pick": _level(9, 3), "place": _level(9, 1)}},  # covers more episodes than the run
    ],
)
def test_inconsistent_axes_are_dropped(by_axis: dict[str, Any]) -> None:
    assert extract_axes(_axes(**by_axis), 12) is None


def test_axes_must_cover_the_run() -> None:
    assert extract_axes(_axes(skill={"pick": _level(6, 3), "place": _level(6, 1)}), 13) is None


def _write(out: Path, result: dict[str, Any], rows: list[dict[str, Any]] | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation_result.json").write_text(json.dumps(result))
    if rows is not None:
        (out / "eval").mkdir()
        (out / "eval" / "results.json").write_text(json.dumps({"report": {"episodes": rows}}))
    return out


def test_successes_come_from_the_episode_rows(tmp_path: Path) -> None:
    rows: list[dict[str, Any]] = [{"success": True}, {"success": False}, {"success": 1}]  # only True counts
    out = _write(tmp_path, {"score": 0.3, "metadata": {"total_episodes": 3, "success_rate": 0.9}}, rows)
    got = load_output(out)
    assert (got.episodes, got.successes, got.score) == (3, 1, 0.3)


def test_without_rows_the_aggregate_is_used(tmp_path: Path) -> None:
    got = load_output(_write(tmp_path, {"score": 0.3, "metadata": {"total_episodes": 180, "success_rate": 0.25}}))
    assert (got.episodes, got.successes) == (180, 45)


@pytest.mark.parametrize(
    ("result", "rows", "message"),
    [
        ({"score": 0.3}, None, "no episode count"),
        ({"score": 0.3, "metadata": {"total_episodes": 5}}, [{"success": True}], "claims 5 episodes but lists 1"),
        ([1, 2], None, "not an object"),
    ],
)
def test_inconsistent_results_are_refused(
    tmp_path: Path, result: Any, rows: list[dict[str, Any]] | None, message: str
) -> None:
    with pytest.raises(EvaluationError, match=message):
        load_output(_write(tmp_path, result, rows))


def test_missing_or_corrupt_result_file(tmp_path: Path) -> None:
    with pytest.raises(EvaluationError, match="missing"):
        load_output(tmp_path)
    (tmp_path / "evaluation_result.json").write_text("{not json")
    with pytest.raises(EvaluationError, match="unreadable"):
        load_output(tmp_path)
