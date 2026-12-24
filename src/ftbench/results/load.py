# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Read what isaac-eval wrote, and trust only what can be checked.

``evaluation_result.json`` carries the score and the aggregate; ``eval/results.json`` the per-episode rows. The
score must be a finite number in [0, 1]. Success counts come from the episode rows when they are present. The
per-axis block is rebuilt from its counts (Wilson intervals recomputed), and anything inconsistent drops the
block, never the result. These rules follow the Unidroid validator's (unidroid-subnet ``models.py``).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ftbench.core.errors import EvaluationError

MAX_RESULT_BYTES = 8 * 1024 * 1024
MAX_EPISODES_BYTES = 256 * 1024 * 1024
AXES_VERSION = 1
AXIS_KEYS = ("skill", "horizon", "clutter", "scene", "instruction", "layout")
AXIS_LEVEL = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_AXIS_LEVELS = 16
MIN_AXIS_LEVEL_EPISODES = 5
_SLACK = 1e-9
_Z95 = 1.959963984540054


def wilson(successes: int, episodes: int) -> tuple[float, float]:
    """Wilson 95% interval of a success rate. (0, 1) when there are no episodes."""
    if episodes <= 0:
        return 0.0, 1.0
    p = successes / episodes
    z2 = _Z95 * _Z95
    denominator = 1.0 + z2 / episodes
    centre = (p + z2 / (2.0 * episodes)) / denominator
    margin = _Z95 * math.sqrt(p * (1.0 - p) / episodes + z2 / (4.0 * episodes * episodes)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _number(value: object) -> float | None:
    """``value`` as a float when it is a finite int or float (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _whole(value: object) -> int | None:
    number = _number(value)
    if number is None or number < 0 or not number.is_integer():
        return None
    return int(number)


@dataclass(frozen=True)
class EvalOutput:
    score: float
    episodes: int
    successes: int
    axes: dict[str, Any] | None
    episode_rows: list[dict[str, Any]]
    metadata: dict[str, Any]


def _read_json(path: Path, limit: int, what: str) -> Any:
    try:
        if path.stat().st_size > limit:
            raise EvaluationError(f"{what} is larger than {limit // (1024 * 1024)} MB")
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EvaluationError(f"{what} is missing ({path})") from None
    except (OSError, ValueError) as exc:
        raise EvaluationError(f"{what} is unreadable: {type(exc).__name__}") from None


def score_of(data: dict[str, Any]) -> float:
    value = _number(data.get("score"))
    if value is None:
        raise EvaluationError("the evaluation result has no numeric score")
    if -_SLACK <= value < 0.0:
        return 0.0
    if 1.0 < value <= 1.0 + _SLACK:
        return 1.0
    if not 0.0 <= value <= 1.0:
        raise EvaluationError(f"the score {value} is outside [0, 1]")
    return value


def _axis_stats(raw: object, floor: int) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    episodes, successes = _whole(raw.get("episodes")), _whole(raw.get("successes"))
    if episodes is None or successes is None or episodes < max(floor, 1) or successes > episodes:
        return None
    low, high = wilson(successes, episodes)
    stats: dict[str, Any] = {
        "episodes": episodes,
        "successes": successes,
        "success_rate": successes / episodes,
        "ci_low": low,
        "ci_high": high,
    }
    for key in ("mean_score", "progress"):
        if raw.get(key) is None:
            continue
        value = _number(raw.get(key))
        if value is None or not 0.0 <= value <= 1.0 + _SLACK:
            return None
        stats[key] = min(1.0, value)
    return stats


def extract_axes(metadata: dict[str, Any], total_episodes: int) -> dict[str, Any] | None:
    """The validated ``metadata.axes`` block, or None when it is absent or anything about it is off."""
    raw = metadata.get("axes")
    if not isinstance(raw, dict) or raw.get("version") != AXES_VERSION:
        return None
    min_episodes = _whole(raw.get("min_episodes"))
    if min_episodes is None or min_episodes < 1:
        return None
    floor = max(min_episodes, MIN_AXIS_LEVEL_EPISODES)
    overall = _axis_stats(raw.get("overall"), 1)
    if overall is None or overall["episodes"] != total_episodes:
        return None
    raw_axes = raw.get("by_axis")
    if not isinstance(raw_axes, dict) or not raw_axes or set(raw_axes) - set(AXIS_KEYS):
        return None
    by_axis: dict[str, dict[str, Any]] = {}
    for axis in AXIS_KEYS:
        levels_raw = raw_axes.get(axis)
        if levels_raw is None:
            continue
        if not isinstance(levels_raw, dict) or not 2 <= len(levels_raw) <= MAX_AXIS_LEVELS:
            return None
        levels: dict[str, Any] = {}
        for level, level_raw in levels_raw.items():
            stats = _axis_stats(level_raw, floor)
            if not isinstance(level, str) or not AXIS_LEVEL.match(level) or stats is None:
                return None
            levels[level] = stats
        if sum(s["episodes"] for s in levels.values()) > overall["episodes"]:
            return None
        by_axis[axis] = levels
    return {"version": AXES_VERSION, "min_episodes": min_episodes, "overall": overall, "by_axis": by_axis}


def load_output(out_dir: Path) -> EvalOutput:
    """Read ``out_dir/evaluation_result.json`` and, when present, ``out_dir/eval/results.json``."""
    data = _read_json(out_dir / "evaluation_result.json", MAX_RESULT_BYTES, "evaluation_result.json")
    if not isinstance(data, dict):
        raise EvaluationError("evaluation_result.json is not an object")
    score = score_of(data)
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    assert isinstance(metadata, dict)
    rows: list[dict[str, Any]] = []
    results_path = out_dir / "eval" / "results.json"
    if results_path.is_file():
        details = _read_json(results_path, MAX_EPISODES_BYTES, "results.json")
        report = details.get("report") if isinstance(details, dict) else None
        episodes_raw = report.get("episodes") if isinstance(report, dict) else None
        if isinstance(episodes_raw, list):
            rows = [row for row in episodes_raw if isinstance(row, dict)]
    if rows:
        episodes = len(rows)
        successes = sum(1 for row in rows if row.get("success") is True)
    else:
        total, rate = _whole(metadata.get("total_episodes")), _number(metadata.get("success_rate"))
        if total is None or rate is None or not 0.0 <= rate <= 1.0:
            raise EvaluationError("the evaluation result has no episode count or success rate")
        episodes, successes = total, round(rate * total)
    declared = _whole(metadata.get("total_episodes"))
    if declared is not None and declared != episodes:
        raise EvaluationError(f"the result claims {declared} episodes but lists {episodes}")
    return EvalOutput(score, episodes, successes, extract_axes(metadata, episodes), rows, metadata)
