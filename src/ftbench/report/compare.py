# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Paired comparison of two runs of the same suite tier.

Both runs must have played the same episodes (same suite file, bundle, episodes version, episode count and episode
length), so every episode of A has a twin in B with the same ``job_id`` and seed. That pairing removes the
task-to-task variation from the difference, which makes the comparison far more sensitive than comparing two
independent intervals.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from ftbench.core.errors import UsageError
from ftbench.core.models import Result, ScoreTolerance
from ftbench.report.run import RunData, RunSummary, summarize
from ftbench.report.stats import Interval, bootstrap_mean, mcnemar_exact
from ftbench.results.episodes import task_scores

SIGNIFICANCE = 0.05

_SAME: tuple[tuple[str, Callable[[Result], object]], ...] = (
    ("suite id", lambda r: r.suite.id),
    ("tier", lambda r: r.suite.tier),
    ("suite file", lambda r: r.suite.suite_sha256),
    ("bundle", lambda r: r.suite.bundle_sha256 or r.suite.bundle_id),
    ("episodes version", lambda r: r.suite.episodes_version),
    ("episodes per task", lambda r: r.suite.num_episodes),
    ("episode length", lambda r: r.suite.max_episode_steps),
)


@dataclass(frozen=True)
class TaskDelta:
    task_id: str
    score_a: float
    score_b: float

    @property
    def delta(self) -> float:
        return self.score_b - self.score_a


@dataclass(frozen=True)
class Comparison:
    a: RunSummary
    b: RunSummary
    delta: Interval
    """Score of B minus score of A, with a paired-bootstrap 95% interval over tasks."""
    only_a: int
    """Episodes only A succeeded on."""
    only_b: int
    both: int
    neither: int
    p_value: float
    """Exact McNemar p-value for "the success rates differ"."""
    tasks: list[TaskDelta]
    """Per-task scores, largest gain for B first."""
    identical_episodes: int
    """Episodes that played out identically (same trajectory hash) in both runs."""
    tolerance: ScoreTolerance | None = None
    """What the suite says about scores of the same policy on different machines."""

    @property
    def episodes(self) -> int:
        return self.only_a + self.only_b + self.both + self.neither

    @property
    def success_delta(self) -> float:
        return (self.only_b - self.only_a) / self.episodes

    @property
    def verdict(self) -> str:
        """One plain sentence about the score difference."""
        clear = self.delta.low > 0 or self.delta.high < 0
        if clear and self.tolerance is not None and abs(self.delta.estimate) <= self.tolerance.score:
            return f"No clear score difference: another GPU alone can move this suite's score by {self.tolerance}."
        if self.delta.low > 0:
            return "B scores higher than A (the 95% interval of the difference is above zero)."
        if self.delta.high < 0:
            return "A scores higher than B (the 95% interval of the difference is below zero)."
        return "No clear score difference: the 95% interval of the difference includes zero."


def mismatches(a: RunData, b: RunData) -> list[str]:
    """Why two runs cannot be compared episode by episode; empty when they can."""
    problems = []
    for what, get in _SAME:
        va, vb = get(a.result), get(b.result)
        if va != vb:
            problems.append(f"{what} differs ({va} vs {vb})")
    return problems


def compare(a: RunData, b: RunData, tolerance: ScoreTolerance | None = None) -> Comparison:
    """Compare run B against run A. Raises :class:`UsageError` when they did not play the same episodes.

    ``tolerance`` is the suite's. A difference within it is never called clear.
    """
    problems = mismatches(a, b)
    if problems:
        raise UsageError(
            "these runs are not of the same suite tier: " + "; ".join(problems),
            hint="compare runs of the same suite tier, made with the same pins",
        )
    if a.episodes is None or b.episodes is None:
        missing = a if a.episodes is None else b
        reason = missing.warnings[0] if missing.warnings else "no per-episode rows"
        raise UsageError(f"{missing.path} has no usable per-episode rows: {reason}")
    by_id_a = {e.job_id: e for e in a.episodes}
    by_id_b = {e.job_id: e for e in b.episodes}
    if by_id_a.keys() != by_id_b.keys():
        only = len(by_id_a.keys() - by_id_b.keys()) + len(by_id_b.keys() - by_id_a.keys())
        raise UsageError(f"the runs list different episodes ({only} episode ids appear in only one run)")
    counts = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    identical = 0
    for job_id, ea in by_id_a.items():
        eb = by_id_b[job_id]
        counts[(ea.success, eb.success)] += 1
        identical += ea.trajectory_hash is not None and ea.trajectory_hash == eb.trajectory_hash
    scores_a, scores_b = task_scores(a.episodes), task_scores(b.episodes)
    tasks = [TaskDelta(t, scores_a[t], scores_b[t]) for t in scores_a]
    tasks.sort(key=lambda t: (-t.delta, t.task_id))
    deltas = bootstrap_mean([t.delta for t in tasks])
    point = b.result.score - a.result.score
    delta = Interval(point, min(deltas.low, point), max(deltas.high, point))
    return Comparison(
        a=summarize(a),
        b=summarize(b),
        delta=delta,
        only_a=counts[(True, False)],
        only_b=counts[(False, True)],
        both=counts[(True, True)],
        neither=counts[(False, False)],
        p_value=mcnemar_exact(counts[(True, False)], counts[(False, True)]),
        tasks=tasks,
        identical_episodes=identical,
        tolerance=tolerance,
    )


def significant(p_value: float) -> bool:
    return p_value < SIGNIFICANCE and not math.isclose(p_value, SIGNIFICANCE)
