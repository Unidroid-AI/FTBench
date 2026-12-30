# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""How far do scores of one policy lie apart when only the machine or chance differs?

Run the same suite tier several times, with one or more policies and on as many GPU models as you can, then pass every
run folder::

    ftbench run <policy> --suite <suite>:full        # at least twice per GPU model
    uv run python scripts/score_tolerance.py ~/.unidroid/ftbench/runs/*

The tolerance is the difference that two runs of one policy stay below 95% of the time. It belongs into the suite as
``score_tolerance``, and stays provisional until at least three GPU models are in it.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ftbench.report.compare import mismatches
from ftbench.report.run import RunData, load_run

GPU_MODELS = 3
"""Fewer models than this leave the tolerance provisional."""
_T975 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131)
"""Student's t for 95%, two-sided, with 1, 2, … degrees of freedom."""


def pooled(groups: Sequence[Sequence[float]]) -> tuple[float, int]:
    """Standard deviation around each group's own mean, and its degrees of freedom."""
    freedom = sum(len(group) - 1 for group in groups)
    if freedom < 1:
        raise ValueError("at least two runs of one policy are needed")
    squares = math.fsum((x - math.fsum(group) / len(group)) ** 2 for group in groups for x in group)
    return math.sqrt(squares / freedom), freedom


def difference95(groups: Sequence[Sequence[float]]) -> float:
    """What the difference of two runs of one policy stays below 95% of the time."""
    spread, freedom = pooled(groups)
    t = _T975[freedom - 1] if freedom <= len(_T975) else 1.96 + 2.4 / freedom
    return t * math.sqrt(2.0) * spread


def _by_skill(run: RunData) -> dict[str, float]:
    scores: dict[str, list[float]] = defaultdict(list)
    for episode in run.episodes or []:
        scores[episode.tags.get("skill", "all")].append(episode.score)
    return {skill: math.fsum(values) / len(values) for skill, values in scores.items()}


def report(runs: Sequence[RunData]) -> dict[str, Any]:
    """Tolerance of the score and of each skill over ``runs``, and what each GPU model scored."""
    for other in runs[1:]:
        if problems := mismatches(runs[0], other):
            raise ValueError(f"{other.path} is not of the same suite tier as {runs[0].path}: {'; '.join(problems)}")
    policies: dict[str, list[RunData]] = defaultdict(list)
    for run in runs:
        policies[run.result.policy.digest].append(run)
    repeated = [group for group in policies.values() if len(group) > 1]
    skills = sorted({skill for group in repeated for run in group for skill in _by_skill(run)})
    models = sorted({run.result.provenance.gpu for group in repeated for run in group})
    same = [
        sum(a.trajectory_hash is not None and a.trajectory_hash == b.trajectory_hash for a, b in zip(x, y, strict=True))
        / len(x)
        for group in repeated
        for x, y in itertools.combinations(
            [sorted(run.episodes or [], key=lambda e: e.job_id) for run in group if run.episodes], 2
        )
    ]
    return {
        "suite": f"{runs[0].result.suite.id}:{runs[0].result.suite.tier}",
        "tolerance": round(difference95([[run.result.score for run in group] for group in repeated]), 4),
        "provisional": len(models) < GPU_MODELS,
        "gpu_models": models,
        "identical_episodes": round(math.fsum(same) / len(same), 3) if same else None,
        "skills": {
            skill: round(difference95([[_by_skill(run).get(skill, 0.0) for run in group] for group in repeated]), 4)
            for skill in skills
        },
        "policies": {
            group[0].result.policy.name: {
                model: [round(run.result.score, 4) for run in group if run.result.provenance.gpu == model]
                for model in models
                if any(run.result.provenance.gpu == model for run in group)
            }
            for group in repeated
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path, help="Run folders of one suite tier")
    args = parser.parse_args()
    try:
        print(json.dumps(report([load_run(path) for path in args.runs]), indent=2))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
