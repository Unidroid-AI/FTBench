# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""A suite's task list: ids, instructions, axis tags and top-down outlines.

``scripts/export_tasks.py`` writes one file per suite from its pinned bundle, so the leaderboard check and the website
work without downloading the bundle.
"""

from __future__ import annotations

from importlib import resources
from typing import Literal

from pydantic import Field

from ftbench.core.models import Sha256, SuiteId, _Model


class Shape(_Model):
    """One placement seen from above, in the robot base frame [m]: x forward, y to the robot's left."""

    name: str
    z: float
    role: Literal["object", "goal", "other"]
    """``object``: to be moved; ``goal``: the container, support or reference; ``other``: clutter."""
    circle: tuple[float, float, float] | None = None
    polygon: list[tuple[float, float]] | None = None


class Task(_Model):
    id: str
    instruction: str = Field(min_length=1)
    family: str
    tags: dict[str, str]
    layout: list[Shape]


class Table(_Model):
    center: tuple[float, float]
    size: tuple[float, float]


class TaskList(_Model):
    suite: SuiteId
    bundle_sha256: Sha256
    episodes_version: str
    table: Table
    tasks: list[Task] = Field(min_length=1)


def load_tasks(suite_id: str) -> TaskList | None:
    """The task list of a built-in suite, or None when FTBench ships none for it."""
    item = resources.files("ftbench.suites").joinpath("tasks", f"{suite_id}.json")
    if not item.is_file():
        return None
    return TaskList.model_validate_json(item.read_text(encoding="utf-8"))
