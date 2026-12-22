# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench suites list`` and ``ftbench suites show``."""

from __future__ import annotations

from typing import Any

import typer
from rich.table import Table

from ftbench.catalog import udcli
from ftbench.cli._console import console, print_json
from ftbench.suites.registry import Registry, SuiteEntry

app = typer.Typer(help="List and inspect benchmark suites.", no_args_is_help=True)


def _summary(entry: SuiteEntry) -> dict[str, Any]:
    suite = entry.suite
    return {
        "id": suite.id,
        "title": suite.title,
        "robot": suite.robot,
        "bundle": suite.bundle.benchmark_id,
        "tiers": {name: tier.num_episodes for name, tier in suite.tiers.items()},
        "default_tier": suite.default_tier,
        "origin": entry.origin,
    }


@app.command("list")
def list_suites(as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """List the suites you can run."""
    entries = Registry().entries()
    if as_json:
        print_json([_summary(e) for e in entries])
        return
    table = Table("suite", "title", "robot", "bundle", "tiers (episodes per task)", "from", box=None)
    for entry in entries:
        s = _summary(entry)
        tiers = ", ".join(
            f"[bold]{name}[/bold] {n}" if name == s["default_tier"] else f"{name} {n}" for name, n in s["tiers"].items()
        )
        table.add_row(s["id"], s["title"], s["robot"], s["bundle"], tiers, s["origin"])
    console.print(table)


@app.command("show")
def show(
    suite: str = typer.Argument(..., help="Suite id, or the path of a suite YAML file."),
    as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Show a suite's pins, tiers and whether its bundle is already downloaded."""
    entry = Registry().get(suite)
    s = entry.suite
    cached = udcli.BenchHub().cached(s.bundle.benchmark_id)
    bundle_ready = cached is not None and cached.sha256 == s.bundle.sha256
    if as_json:
        print_json(
            {
                **s.model_dump(mode="json", by_alias=True),
                "suite_sha256": s.sha256(),
                "origin": entry.origin,
                "bundle_cached": bundle_ready,
            }
        )
        return
    console.print(f"[bold]{s.title}[/bold]  [dim]{s.id} · {entry.origin}[/dim]")
    console.print(s.description, highlight=False)
    console.print()
    pins = Table(box=None, show_header=False, pad_edge=False)
    pins.add_column(style="dim")
    pins.add_column(overflow="fold")
    size_gb = s.bundle.size_bytes / 1e9
    state = "[green]downloaded[/green]" if bundle_ready else "[yellow]not downloaded[/yellow]"
    pins.add_row("bundle", f"{s.bundle.benchmark_id} ({s.bundle.source}, {size_gb:.1f} GB) {state}")
    pins.add_row("  sha256", s.bundle.sha256)
    pins.add_row("sandbox", s.sandbox.image)
    pins.add_row("evaluator", f"{s.evaluator.repo} @ {s.evaluator.commit}")
    pins.add_row("task", f"{s.task.repo} @ {s.task.commit}")
    pins.add_row("scorer", s.scorer)
    pins.add_row("suite sha256", s.sha256())
    console.print(pins)
    console.print()
    tiers = Table("tier", "episodes per task", "steps", "time limit", "leaderboard", "description", box=None)
    for name, tier in s.tiers.items():
        label = f"{name} (default)" if name == s.default_tier else name
        steps = str(tier.max_episode_steps or s.eval_config.max_episode_steps)
        tiers.add_row(
            label, str(tier.num_episodes), steps, f"{tier.timeout_s // 60} min",
            "yes" if tier.leaderboard else "no", tier.description,
        )  # fmt: skip
    console.print(tiers)
    if not bundle_ready:
        console.print(f"\n[dim]Fetch everything with[/dim] ftbench pull {s.id}")
