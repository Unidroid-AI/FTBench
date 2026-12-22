# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Terminal (rich), Markdown and JSON forms of a run summary and of a comparison."""

from __future__ import annotations

import re
from typing import Any

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from ftbench.report.compare import Comparison, significant
from ftbench.report.run import RunSummary
from ftbench.report.stats import RESAMPLES, Interval

REPORT_SCHEMA = "ftbench.report/1"
COMPARE_SCHEMA = "ftbench.compare/1"
TOP_TASKS = 5


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def ci_text(interval: Interval, *, percent: bool = False, signed: bool = False) -> str:
    if percent:
        return f"{pct(interval.low)} to {pct(interval.high)}"
    fmt = "+.3f" if signed else ".3f"
    return f"{interval.low:{fmt}} to {interval.high:{fmt}}"


def task_label(task_id: str) -> str:
    """``00000002__take_out_soup_can`` → ``take out soup can``."""
    return re.sub(r"^\d+__", "", task_id).replace("_", " ")


def p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


# --------------------------------------------------------------------- terminal


def run_renderable(s: RunSummary) -> RenderableType:
    r = s.result
    parts: list[RenderableType] = []
    head = Text.assemble((f"Score {r.score:.3f}", "bold"), "  ", (f"{r.suite.id}:{r.suite.tier}", "dim"))
    if s.score is not None:
        head.append(f"  (95% CI {ci_text(s.score)})", style="dim")
    parts.append(head)
    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(style="dim")
    table.add_column()
    table.add_row(
        "success",
        f"{r.metrics.successes}/{r.metrics.episodes} ({pct(s.success.estimate)}, 95% CI "
        f"{ci_text(s.success, percent=True)})",
    )
    if s.mean_progress is not None:
        table.add_row("progress", f"{pct(s.mean_progress)} mean over episodes")
    table.add_row("policy", f"{r.policy.name}  {r.policy.digest[:12]}")
    table.add_row("time", f"{r.provenance.elapsed_s / 60:.1f} min on {r.provenance.gpu}")
    parts.append(table)
    if r.axes:
        axes = Table("axis", "level", "episodes", "success", "95% CI", box=None)
        for axis, levels in r.axes["by_axis"].items():
            for level, stats in levels.items():
                axes.add_row(
                    axis,
                    level,
                    str(stats["episodes"]),
                    pct(stats["success_rate"], 0),
                    f"{pct(stats['ci_low'], 0)} to {pct(stats['ci_high'], 0)}",
                )
                axis = ""
        parts += [Text(""), axes]
    if s.tasks:
        tasks = Table("task", "episodes", "success", "score", box=None, title=None)
        shown = s.tasks if len(s.tasks) <= 2 * TOP_TASKS else [*s.tasks[:TOP_TASKS], None, *s.tasks[-TOP_TASKS:]]
        for t in shown:
            if t is None:
                tasks.add_row("…", "", "", "")
                continue
            tasks.add_row(task_label(t.task_id), str(t.episodes), f"{t.successes}/{t.episodes}", f"{t.score:.3f}")
        parts += [Text(""), tasks]
    if r.notes:
        parts += [Text(""), Text.assemble(("Not leaderboard-eligible: ", "yellow"), "; ".join(r.notes))]
    for warning in s.run.warnings:
        parts.append(Text.assemble(("warning: ", "yellow"), warning))
    return Group(*parts)


def compare_renderable(c: Comparison) -> RenderableType:
    a, b = c.a.result, c.b.result
    parts: list[RenderableType] = [
        Text.assemble(
            ("A ", "bold"), f"{a.policy.name}  {a.score:.3f}   ", ("B ", "bold"), f"{b.policy.name}  {b.score:.3f}"
        ),
        Text.assemble(
            ("Δ score (B - A) ", "bold"),
            f"{c.delta.estimate:+.3f}",
            (f"  (95% CI {ci_text(c.delta, signed=True)})", "dim"),
        ),
        Text(c.verdict),
        Text(""),
    ]
    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(style="dim")
    table.add_column()
    table.add_row(
        "success",
        f"A {a.metrics.successes}/{c.episodes}, B {b.metrics.successes}/{c.episodes} "
        f"(Δ {c.success_delta * 100:+.1f} points)",
    )
    table.add_row("episodes", f"both {c.both}, only A {c.only_a}, only B {c.only_b}, neither {c.neither}")
    flag = " (significant)" if significant(c.p_value) else ""
    table.add_row("McNemar", f"{p_text(c.p_value)}{flag}")
    table.add_row("identical", f"{c.identical_episodes}/{c.episodes} episodes played out the same in both runs")
    parts.append(table)
    moved = [t for t in c.tasks if abs(t.delta) > 1e-12]
    if moved:
        tasks = Table("task", "A", "B", "Δ", box=None)
        shown = moved if len(moved) <= 2 * TOP_TASKS else [*moved[:TOP_TASKS], None, *moved[-TOP_TASKS:]]
        for t in shown:
            if t is None:
                tasks.add_row("…", "", "", "")
                continue
            tasks.add_row(task_label(t.task_id), f"{t.score_a:.3f}", f"{t.score_b:.3f}", f"{t.delta:+.3f}")
        parts += [Text(""), tasks]
    return Group(*parts)


# --------------------------------------------------------------------- markdown


def _md_row(*cells: object) -> str:
    return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"


def run_markdown(s: RunSummary) -> str:
    r = s.result
    lines = [f"# {r.policy.name} on {r.suite.id}:{r.suite.tier}", ""]
    score = f"**Score {r.score:.3f}**"
    if s.score is not None:
        score += f" (95% CI {ci_text(s.score)}, bootstrap over {len(s.tasks)} tasks)"
    lines += [score, ""]
    lines += [_md_row("", ""), _md_row("---", "---")]
    lines.append(
        _md_row(
            "Success",
            f"{r.metrics.successes}/{r.metrics.episodes} ({pct(s.success.estimate)}, "
            f"95% CI {ci_text(s.success, percent=True)})",
        )
    )
    if s.mean_progress is not None:
        lines.append(_md_row("Mean progress", pct(s.mean_progress)))
    lines.append(_md_row("Policy", f"`{r.policy.name}` `{r.policy.digest[:12]}`"))
    lines.append(_md_row("Time", f"{r.provenance.elapsed_s / 60:.1f} min on {r.provenance.gpu}"))
    lines.append(_md_row("Leaderboard", "eligible" if r.leaderboard_eligible else "not eligible"))
    if r.axes:
        lines += ["", "## Per axis", "", _md_row("Axis", "Level", "Episodes", "Success", "95% CI")]
        lines.append(_md_row("---", "---", "---:", "---:", "---"))
        for axis, levels in r.axes["by_axis"].items():
            for level, st in levels.items():
                lines.append(
                    _md_row(
                        axis,
                        level,
                        st["episodes"],
                        pct(st["success_rate"], 0),
                        f"{pct(st['ci_low'], 0)} to {pct(st['ci_high'], 0)}",
                    )
                )
    if s.tasks:
        lines += ["", "## Per task", "", _md_row("Task", "Episodes", "Successes", "Score")]
        lines.append(_md_row("---", "---:", "---:", "---:"))
        for t in s.tasks:
            lines.append(_md_row(task_label(t.task_id), t.episodes, t.successes, f"{t.score:.3f}"))
    if r.notes:
        lines += ["", "## Not leaderboard-eligible", "", *(f"- {n}" for n in r.notes)]
    if s.run.warnings:
        lines += ["", "## Warnings", "", *(f"- {w}" for w in s.run.warnings)]
    lines += ["", "## Provenance", "", *_provenance_md(s)]
    return "\n".join(lines) + "\n"


def _provenance_md(s: RunSummary) -> list[str]:
    return [f"- {key}: `{value}`" for key, value in provenance_rows(s)]


def provenance_rows(s: RunSummary) -> list[tuple[str, str]]:
    r, p = s.result, s.result.provenance
    return [
        ("FTBench", p.ftbench),
        ("suite file", f"sha256:{r.suite.suite_sha256}"),
        ("bundle", f"{r.suite.bundle_id} sha256:{r.suite.bundle_sha256 or 'unverified'}"),
        ("episodes", f"{r.suite.episodes_version}, {r.suite.num_episodes} per task, {r.suite.max_episode_steps} steps"),
        ("sandbox image", p.sandbox_image),
        ("evaluator commit", p.eval_commit),
        ("task commit", p.task_commit),
        ("policy digest", r.policy.digest),
        ("brain image", r.policy.image),
        ("brain-comm protocol", p.brain_comm_protocol),
        ("isolation", p.isolation),
        ("GPU and driver", f"{p.gpu}, driver {p.driver}"),
        ("started", p.started_at),
        ("finished", p.finished_at),
    ]


def compare_markdown(c: Comparison) -> str:
    a, b = c.a.result, c.b.result
    lines = [
        f"# {b.policy.name} vs {a.policy.name} on {a.suite.id}:{a.suite.tier}",
        "",
        f"**Δ score (B - A) {c.delta.estimate:+.3f}** (95% CI {ci_text(c.delta, signed=True)}, paired bootstrap "
        f"over {len(c.tasks)} tasks). {c.verdict}",
        "",
        _md_row("", "A", "B"),
        _md_row("---", "---", "---"),
        _md_row("Policy", f"`{a.policy.name}`", f"`{b.policy.name}`"),
        _md_row("Score", f"{a.score:.3f}", f"{b.score:.3f}"),
        _md_row("Success", f"{a.metrics.successes}/{c.episodes}", f"{b.metrics.successes}/{c.episodes}"),
        "",
        f"Episodes: both succeeded {c.both}, only A {c.only_a}, only B {c.only_b}, neither {c.neither}. "
        f"Exact McNemar test: {p_text(c.p_value)}. {c.identical_episodes}/{c.episodes} episodes played out "
        "identically in both runs.",
    ]
    moved = [t for t in c.tasks if abs(t.delta) > 1e-12]
    if moved:
        lines += [
            "",
            "## Tasks that changed",
            "",
            _md_row("Task", "A", "B", "Δ"),
            _md_row("---", "---:", "---:", "---:"),
        ]
        lines += [
            _md_row(task_label(t.task_id), f"{t.score_a:.3f}", f"{t.score_b:.3f}", f"{t.delta:+.3f}") for t in moved
        ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- json


def _interval(i: Interval | None) -> dict[str, float] | None:
    return None if i is None else {"estimate": i.estimate, "low": i.low, "high": i.high}


def run_json(s: RunSummary) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "run_dir": str(s.run.path),
        "result": s.result.model_dump(mode="json", by_alias=True),
        "score": _interval(s.score),
        "success": _interval(s.success),
        "mean_progress": s.mean_progress,
        "bootstrap": {"unit": "task", "resamples": RESAMPLES},
        "tasks": [
            {
                "task_id": t.task_id,
                "episodes": t.episodes,
                "successes": t.successes,
                "score": t.score,
                "progress": t.progress,
            }
            for t in s.tasks
        ],
        "warnings": list(s.run.warnings),
    }


def compare_json(c: Comparison) -> dict[str, Any]:
    def side(s: RunSummary) -> dict[str, Any]:
        r = s.result
        return {
            "run_dir": str(s.run.path),
            "policy": r.policy.name,
            "digest": r.policy.digest,
            "score": r.score,
            "successes": r.metrics.successes,
        }

    return {
        "schema": COMPARE_SCHEMA,
        "suite": {"id": c.a.result.suite.id, "tier": c.a.result.suite.tier},
        "a": side(c.a),
        "b": side(c.b),
        "delta": _interval(c.delta),
        "episodes": {
            "total": c.episodes,
            "both": c.both,
            "only_a": c.only_a,
            "only_b": c.only_b,
            "neither": c.neither,
            "identical": c.identical_episodes,
        },
        "mcnemar_p": c.p_value,
        "bootstrap": {"unit": "task", "resamples": RESAMPLES, "paired": True},
        "tasks": [{"task_id": t.task_id, "a": t.score_a, "b": t.score_b, "delta": t.delta} for t in c.tasks],
    }
