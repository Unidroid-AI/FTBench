# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench pull``."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn
from rich.table import Table

from ftbench.cli._console import console, err_console
from ftbench.pull import bundle_source, pull
from ftbench.suites.registry import Registry

STEPS = {
    "bundle": "Bundle",
    "evaluator": "Evaluator repository",
    "task": "Task repository",
    "sandbox": "Sandbox image (about 54 GB the first time)",
}


def pull_command(
    suite: str = typer.Argument(..., help="Suite id (a :tier suffix is accepted and ignored)."),
    bundle: Path | None = typer.Option(
        None, "--bundle", help="Use this bundle folder or archive instead of downloading from BenchHub."
    ),
) -> None:
    """Download and verify a suite's bundle, repositories and sandbox image."""
    entry, _, _ = Registry().resolve(suite)
    s = entry.suite
    with Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=err_console,
        transient=True,
    ) as bar:
        task_id = bar.add_task(s.bundle.benchmark_id, total=None, visible=False)

        def progress(done: int, total: int) -> None:
            bar.update(task_id, completed=done, total=total, visible=True)

        def on_step(step: str) -> None:
            bar.update(task_id, visible=False)
            if step == "sandbox":
                bar.stop()  # docker prints its own progress
            err_console.print(f"[dim]→[/dim] {STEPS[step]}")

        result = pull(s, source=bundle_source(bundle), progress=progress, on_step=on_step)

    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(style="dim")
    table.add_column(overflow="fold")
    b = result.bundle
    check = (
        "[green]matches the pin[/green]"
        if b.verified
        else "[yellow]not the pinned bundle: runs are unverified[/yellow]"
    )
    table.add_row("bundle", f"{b.info.id} ({b.info.task_count} tasks, {b.source}) {check}")
    table.add_row("", str(b.path))
    table.add_row("evaluator", str(result.evaluator))
    table.add_row("task", str(result.task))
    table.add_row("sandbox", result.sandbox_image + (" (pulled)" if result.downloaded_image else " (already present)"))
    console.print(table)
    console.print(f"\n[green]{s.id} is ready.[/green]")
