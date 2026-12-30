# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Leaderboard entries (``ftbench.entry/1``): build one from a run, and check one before it is published.

An entry is one file, ``leaderboard/<suite>/<slug>.json``, added by pull request. It carries the run's result and a
score per task, so everything the board shows (score, intervals, axes) is recomputed from counts here instead of being
taken from the submitter. A check cannot prove that a run happened: that is what a maintainer's re-run
(``verified``) is for.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, StringConstraints, ValidationError

from ftbench.core.errors import UsageError
from ftbench.core.models import Result, Sha256, Suite, _Model
from ftbench.report.run import RunData, summarize
from ftbench.report.stats import Interval, bootstrap_mean, wilson
from ftbench.suites.registry import Registry
from ftbench.suites.tasklist import TaskList, load_tasks

ENTRY_SCHEMA = "ftbench.entry/1"
VERIFY_TOLERANCE = 0.02
"""A maintainer's re-run confirms an entry when its score is at most this far from the submitted one, unless the suite
names a larger tolerance."""
SCORE_TOLERANCE = 1e-6
MAX_ENTRY_BYTES = 1024 * 1024

Text = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f<>]+$")]
Link = Annotated[str, StringConstraints(max_length=300, pattern=r"^https://[A-Za-z0-9.-]+(/[^\s\"'<>]*)?$")]
Date = Annotated[str, StringConstraints(pattern=r"^20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")]
_IMAGE_DIGEST = re.compile(r"^[^@\s]+@sha256:[0-9a-f]{64}$")


class EntryTask(_Model):
    id: str
    episodes: int = Field(gt=0)
    successes: int = Field(ge=0)
    score: float = Field(ge=0, le=1)


class Links(_Model):
    paper: Link | None = None
    code: Link | None = None


class Verification(_Model):
    """A maintainer's own run of the same policy and image."""

    by: Text
    date: Date
    score: float = Field(ge=0, le=1)
    run_sha256: Sha256
    """sha256 of the re-run's ``ftbench-result.json``."""


class Entry(_Model):
    schema_: Literal["ftbench.entry/1"] = Field(default="ftbench.entry/1", alias="schema")
    name: Text
    organization: Text
    submitted: Date
    links: Links = Field(default_factory=Links)
    result: Result
    tasks: list[EntryTask] = Field(min_length=1)
    verified: Verification | None = None

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def build_entry(run: RunData, *, name: str, organization: str, submitted: str, links: Links | None = None) -> Entry:
    """The entry for a scored run. Raises :class:`UsageError` when the run or a field cannot be submitted."""
    if run.episodes is None:
        raise UsageError("this run has no usable per-episode results", hint="; ".join(run.warnings) or None)
    tasks = [
        EntryTask(id=row.task_id, episodes=row.episodes, successes=row.successes, score=row.score)
        for row in sorted(summarize(run).tasks, key=lambda row: row.task_id)
    ]
    try:
        return Entry(
            name=name,
            organization=organization,
            submitted=submitted,
            links=links or Links(),
            result=run.result,
            tasks=tasks,
        )
    except ValidationError as exc:
        raise UsageError(f"cannot build the entry:\n{_errors(exc)}") from None


def entry_json(entry: Entry) -> str:
    return json.dumps(entry.model_dump(mode="json", by_alias=True), indent=2, ensure_ascii=False) + "\n"


def _errors(exc: ValidationError) -> str:
    return "\n".join(f"  {'.'.join(map(str, e['loc'])) or '(top level)'}: {e['msg']}" for e in exc.errors())


def load_entry(path: Path) -> Entry:
    try:
        if path.stat().st_size > MAX_ENTRY_BYTES:
            raise UsageError(f"{path} is larger than {MAX_ENTRY_BYTES // 1024} KB")
        return Entry.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise UsageError(f"{path} is not a valid leaderboard entry:\n{_errors(exc)}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"cannot read {path}: {exc}") from None


# ---------------------------------------------------------------- checks


def _pin_problems(result: Result, suite: Suite) -> list[str]:
    tier = suite.tiers.get(result.suite.tier)
    if tier is None:
        return [f"suite {suite.id} has no tier {result.suite.tier!r}"]
    problems = []
    if not tier.leaderboard:
        problems.append(f"tier {result.suite.tier} is not a leaderboard tier")
    s, p = result.suite, result.provenance
    steps = tier.max_episode_steps or suite.eval_config.max_episode_steps
    for what, got, want in (
        ("suite sha256", s.suite_sha256, suite.sha256()),
        ("bundle", s.bundle_id, suite.bundle.benchmark_id),
        ("bundle sha256", s.bundle_sha256, suite.bundle.sha256),
        ("bundle_verified", s.bundle_verified, True),
        ("episodes per task", s.num_episodes, tier.num_episodes),
        ("steps per episode", s.max_episode_steps, steps),
        ("sandbox image", p.sandbox_image, suite.sandbox.image),
        ("evaluator commit", p.eval_commit, suite.evaluator.commit),
        ("task commit", p.task_commit, suite.task.commit),
        ("isolation", p.isolation, "isolated"),
    ):
        if got != want:
            problems.append(f"{what} is {got}, the suite needs {want}")
    if not result.leaderboard_eligible:
        problems.append("the run is marked as not leaderboard-eligible: " + ("; ".join(result.notes) or "no reason"))
    if not _IMAGE_DIGEST.match(result.policy.image):
        problems.append(
            f"the policy image {result.policy.image!r} is not pinned by digest, so nobody else can run it: "
            "push it to a registry and run with --brain-image <name>@sha256:<digest>"
        )
    return problems


def _count_problems(entry: Entry, tasks: TaskList) -> list[str]:
    result, metrics = entry.result, entry.result.metrics
    if result.suite.episodes_version != tasks.episodes_version:
        return [f"episodes version is {result.suite.episodes_version}, the suite needs {tasks.episodes_version}"]
    ids = [t.id for t in entry.tasks]
    expected = {t.id for t in tasks.tasks}
    problems = []
    if len(set(ids)) != len(ids):
        problems.append("a task is listed twice")
    if missing := sorted(expected - set(ids)):
        problems.append(f"{len(missing)} task(s) missing, e.g. {missing[0]}")
    if unknown := sorted(set(ids) - expected):
        problems.append(f"{len(unknown)} unknown task(s), e.g. {unknown[0]}")
    for task in entry.tasks:
        if task.episodes != result.suite.num_episodes:
            problems.append(f"task {task.id} has {task.episodes} episodes, not {result.suite.num_episodes}")
        if task.successes > task.episodes:
            problems.append(f"task {task.id} has more successes than episodes")
    if sum(t.episodes for t in entry.tasks) != metrics.episodes:
        problems.append("the per-task episodes do not add up to the result's")
    if sum(t.successes for t in entry.tasks) != metrics.successes:
        problems.append("the per-task successes do not add up to the result's")
    score = math.fsum(t.score for t in entry.tasks) / len(entry.tasks)
    if abs(score - result.score) > SCORE_TOLERANCE:
        problems.append(f"the per-task scores give {score:.4f}, the result says {result.score:.4f}")
    return problems


def verify_tolerance(suite: Suite) -> float:
    """How far a maintainer's re-run may lie from the submitted score."""
    return max(VERIFY_TOLERANCE, suite.score_tolerance.score if suite.score_tolerance else 0.0)


def problems_of(entry: Entry, registry: Registry) -> list[str]:
    """Why ``entry`` cannot be published; empty when it can."""
    try:
        suite = registry.get_id(entry.result.suite.id).suite
    except UsageError as exc:
        return [exc.message]
    tasks = load_tasks(suite.id)
    if tasks is None:
        return [f"suite {suite.id} has no leaderboard"]
    problems = _pin_problems(entry.result, suite) + _count_problems(entry, tasks)
    tolerance = verify_tolerance(suite)
    if entry.verified is not None and abs(entry.verified.score - entry.result.score) > tolerance + 1e-9:
        problems.append(
            f"the verification run scored {entry.verified.score:.3f}, more than {tolerance:g} away from "
            f"{entry.result.score:.3f}"
        )
    return problems


# ---------------------------------------------------------------- the board


@dataclass(frozen=True)
class Row:
    slug: str
    rank: int
    entry: Entry
    score: Interval
    success: Interval
    axes: dict[str, dict[str, dict[str, Any]]]


def load_board(root: Path, registry: Registry) -> dict[str, list[Row]]:
    """Every entry under ``root``, checked and ranked per suite. Raises :class:`UsageError` listing every problem."""
    problems: list[str] = []
    entries: dict[str, list[tuple[str, Entry]]] = {}
    policies: dict[tuple[str, str, str], Path] = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file() and p.name != "README.md"):
        relative = path.relative_to(root)
        if len(relative.parts) != 2 or path.suffix != ".json" or slugify(path.stem) != path.stem:
            problems.append(f"{relative}: expected <suite>/<slug>.json with a lowercase slug (a-z, 0-9, -)")
            continue
        try:
            entry = load_entry(path)
        except UsageError as exc:
            problems.append(exc.message)
            continue
        result = entry.result
        if relative.parts[0] != result.suite.id:
            problems.append(f"{relative}: the result is for suite {result.suite.id}")
        problems += [f"{relative}: {problem}" for problem in problems_of(entry, registry)]
        key = (result.suite.id, result.policy.digest, result.policy.image)
        if key in policies:
            problems.append(f"{relative}: the same policy is already listed in {policies[key]}")
        policies.setdefault(key, relative)
        entries.setdefault(result.suite.id, []).append((path.stem, entry))
    if problems:
        raise UsageError("the leaderboard has problems:\n" + "\n".join(f"  {p}" for p in problems))
    return {suite: _rank(items) for suite, items in entries.items()}


def _rank(items: Iterable[tuple[str, Entry]]) -> list[Row]:
    rows: list[Row] = []
    ordered = sorted(items, key=lambda item: (-item[1].result.score, item[1].submitted, item[0]))
    for index, (slug, entry) in enumerate(ordered):
        m = entry.result.metrics
        tied = bool(rows) and rows[-1].entry.result.score == entry.result.score
        rows.append(
            Row(
                slug=slug,
                rank=rows[-1].rank if tied else index + 1,
                entry=entry,
                score=bootstrap_mean([t.score for t in entry.tasks]),
                success=Interval(m.successes / m.episodes, *wilson(m.successes, m.episodes)),
                axes=axes_of(entry),
            )
        )
    return rows


def axes_of(entry: Entry) -> dict[str, dict[str, dict[str, Any]]]:
    """Success per axis level, recomputed from the entry's per-task counts and the suite's own task tags."""
    tasks = load_tasks(entry.result.suite.id)
    counts: dict[str, dict[str, list[int]]] = {}
    tags = {t.id: t.tags for t in tasks.tasks} if tasks else {}
    for task in entry.tasks:
        for axis, level in tags.get(task.id, {}).items():
            cell = counts.setdefault(axis, {}).setdefault(level, [0, 0])
            cell[0] += task.successes
            cell[1] += task.episodes
    axes: dict[str, dict[str, dict[str, Any]]] = {}
    for axis, levels in counts.items():
        axes[axis] = {}
        for level, (successes, episodes) in sorted(levels.items(), key=lambda kv: (kv[0] == "other", kv[0])):
            low, high = wilson(successes, episodes)
            axes[axis][level] = {
                "episodes": episodes,
                "successes": successes,
                "rate": successes / episodes,
                "low": low,
                "high": high,
            }
    return axes
