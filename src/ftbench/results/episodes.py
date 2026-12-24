# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Per-episode rows of a run (isaac-eval's ``eval/results.json``), checked and typed.

``job_id`` identifies an episode across runs: it is derived from the bundle version, the task, the scene and the
episode index, so two runs of the same suite tier list the same ids and can be compared episode by episode.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ftbench.core.errors import EvaluationError


@dataclass(frozen=True)
class Episode:
    job_id: str
    task_id: str
    success: bool
    score: float
    """``episode_score`` in [0, 1]."""
    progress: float | None = None
    steps: int | None = None
    seed: int | None = None
    instruction: str = ""
    tags: Mapping[str, str] = field(default_factory=dict)
    trajectory_hash: str | None = None
    """Hash of the recorded motion: equal hashes in two runs mean the episode played out identically."""


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _unit(value: object, what: str, job_id: str) -> float:
    number = _finite(value)
    if number is None or not -1e-9 <= number <= 1.0 + 1e-9:
        raise EvaluationError(f"episode {job_id[:12]} has no valid {what} (expected a number in [0, 1])")
    return min(1.0, max(0.0, number))


def episodes_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[Episode]:
    """Typed episodes, in the order given. Raises :class:`EvaluationError` on a malformed or repeated row."""
    episodes: list[Episode] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        job_id, task_id = row.get("job_id"), row.get("task_id")
        if not isinstance(job_id, str) or not job_id:
            raise EvaluationError(f"episode row {index} has no job_id")
        if job_id in seen:
            raise EvaluationError(f"episode {job_id[:12]} is listed twice")
        seen.add(job_id)
        if not isinstance(task_id, str) or not task_id:
            raise EvaluationError(f"episode {job_id[:12]} has no task_id")
        success = row.get("success")
        if not isinstance(success, bool):
            raise EvaluationError(f"episode {job_id[:12]} has no success flag")
        progress = row.get("progress")
        steps, seed = row.get("steps"), row.get("seed")
        tags = row.get("tags")
        trajectory = row.get("trajectory_hash")
        episodes.append(
            Episode(
                job_id=job_id,
                task_id=task_id,
                success=success,
                score=_unit(row.get("episode_score"), "episode_score", job_id),
                progress=None if progress is None else _unit(progress, "progress", job_id),
                steps=steps if isinstance(steps, int) and not isinstance(steps, bool) else None,
                seed=seed if isinstance(seed, int) and not isinstance(seed, bool) else None,
                instruction=str(row.get("instruction") or ""),
                tags={str(k): str(v) for k, v in tags.items()} if isinstance(tags, dict) else {},
                trajectory_hash=trajectory if isinstance(trajectory, str) and trajectory else None,
            )
        )
    return episodes


def by_task(episodes: Sequence[Episode]) -> dict[str, list[Episode]]:
    """Episodes grouped by task, tasks in first-seen order."""
    groups: dict[str, list[Episode]] = {}
    for episode in episodes:
        groups.setdefault(episode.task_id, []).append(episode)
    return groups


def task_scores(episodes: Sequence[Episode]) -> dict[str, float]:
    """Mean episode score per task: the quantity isaac-eval's ``manipulation.multitask/v1`` averages."""
    return {task: math.fsum(e.score for e in group) / len(group) for task, group in by_task(episodes).items()}


def suite_score(episodes: Sequence[Episode]) -> float:
    """The suite score recomputed from episodes: the mean of the per-task scores."""
    scores = task_scores(episodes)
    if not scores:
        raise ValueError("no episodes")
    return math.fsum(scores.values()) / len(scores)
