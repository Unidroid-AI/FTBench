# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Load a run folder written by ``ftbench run`` and summarize it for a report."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ftbench.core.errors import EvaluationError, UsageError
from ftbench.core.models import Result
from ftbench.report.stats import Interval, bootstrap_mean, wilson
from ftbench.results.episodes import Episode, by_task, episodes_from_rows, suite_score, task_scores
from ftbench.results.load import MAX_EPISODES_BYTES

RESULT_NAME = "ftbench-result.json"
EPISODES_PATH = Path("out") / "eval" / "results.json"
SCORE_TOLERANCE = 1e-6
"""How far the score recomputed from episodes may be from the reported one (isaac-eval rounds nothing)."""


@dataclass(frozen=True)
class RunData:
    path: Path
    """The run folder."""
    result: Result
    episodes: list[Episode] | None
    """None when the per-episode file is missing or does not reproduce the score (see ``warnings``)."""
    warnings: list[str] = field(default_factory=list)


def _resolve(path: Path) -> Path:
    if path.is_file() and path.name == RESULT_NAME:
        return path.parent
    if path.is_dir():
        if (path / RESULT_NAME).is_file():
            return path
        raise UsageError(
            f"{path} has no {RESULT_NAME}",
            hint="pass a run folder from a scored `ftbench run`; failed runs have outcome.json only",
        )
    raise UsageError(f"{path} is not a run folder")


def load_run(path: Path) -> RunData:
    """Read ``ftbench-result.json`` and, when present and consistent, the per-episode rows of a run folder."""
    run_dir = _resolve(path)
    try:
        result = Result.model_validate_json((run_dir / RESULT_NAME).read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise UsageError(f"{run_dir / RESULT_NAME} is not a valid FTBench result: {type(exc).__name__}") from None
    warnings: list[str] = []
    episodes: list[Episode] | None = None
    rows_path = run_dir / EPISODES_PATH
    if not rows_path.is_file():
        warnings.append(f"no per-episode file ({EPISODES_PATH}); intervals and comparisons need it")
    elif rows_path.stat().st_size > MAX_EPISODES_BYTES:
        warnings.append(f"{EPISODES_PATH} is too large to read")
    else:
        try:
            data: Any = json.loads(rows_path.read_text(encoding="utf-8"))
            rows = data["report"]["episodes"]
            if not isinstance(rows, list):
                raise TypeError("episodes is not a list")
            episodes = episodes_from_rows(row for row in rows if isinstance(row, dict))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            warnings.append(f"{EPISODES_PATH} is unreadable ({type(exc).__name__})")
        except EvaluationError as exc:
            warnings.append(f"{EPISODES_PATH}: {exc.message}")
        if episodes is not None and not _consistent(result, episodes, warnings):
            episodes = None
    return RunData(run_dir, result, episodes, warnings)


def _consistent(result: Result, episodes: list[Episode], warnings: list[str]) -> bool:
    if not episodes:
        warnings.append(f"{EPISODES_PATH} lists no episodes")
        return False
    if len(episodes) != result.metrics.episodes:
        warnings.append(f"{EPISODES_PATH} lists {len(episodes)} episodes, the result {result.metrics.episodes}")
        return False
    if sum(e.success for e in episodes) != result.metrics.successes:
        warnings.append(f"{EPISODES_PATH} disagrees with the result's success count")
        return False
    recomputed = suite_score(episodes)
    if not math.isclose(recomputed, result.score, abs_tol=SCORE_TOLERANCE):
        warnings.append(
            f"the episodes give a score of {recomputed:.4f}, the result {result.score:.4f}; "
            "per-episode statistics are left out"
        )
        return False
    return True


@dataclass(frozen=True)
class TaskRow:
    task_id: str
    episodes: int
    successes: int
    score: float
    progress: float | None
    instruction: str
    tags: dict[str, str]


@dataclass(frozen=True)
class RunSummary:
    """Everything a report shows about one run, computed once."""

    run: RunData
    score: Interval | None
    """The score with a bootstrap interval over tasks; None without per-episode rows."""
    success: Interval
    tasks: list[TaskRow]
    """Per-task rows, best score first. Empty without per-episode rows."""
    mean_progress: float | None

    @property
    def result(self) -> Result:
        return self.run.result


def _mean(values: list[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def summarize(run: RunData) -> RunSummary:
    m = run.result.metrics
    low, high = wilson(m.successes, m.episodes)
    success = Interval(m.success_rate, low, high)
    if not run.episodes:
        return RunSummary(run, None, success, [], None)
    scores = task_scores(run.episodes)
    tasks = []
    for task_id, group in by_task(run.episodes).items():
        progress = [e.progress for e in group if e.progress is not None]
        tasks.append(
            TaskRow(
                task_id=task_id,
                episodes=len(group),
                successes=sum(e.success for e in group),
                score=scores[task_id],
                progress=_mean(progress),
                instruction=group[0].instruction,
                tags=dict(group[0].tags),
            )
        )
    tasks.sort(key=lambda t: (-t.score, t.task_id))
    interval = bootstrap_mean(list(scores.values()))
    # Report the result's own score as the estimate (identical within SCORE_TOLERANCE).
    score = Interval(run.result.score, min(interval.low, run.result.score), max(interval.high, run.result.score))
    progress = [e.progress for e in run.episodes if e.progress is not None]
    return RunSummary(run, score, success, tasks, _mean(progress))
