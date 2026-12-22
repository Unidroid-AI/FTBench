# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench doctor``."""

from __future__ import annotations

from dataclasses import asdict

import typer
from rich.table import Table

from ftbench.cli._console import console, print_json
from ftbench.core.errors import ExitCode
from ftbench.doctor import run_checks
from ftbench.suites.registry import DEFAULT_SUITE, Registry

MARKS = {"ok": "[green]✓[/green]", "warn": "[yellow]![/yellow]", "fail": "[red]✗[/red]"}


def doctor(
    suite: str = typer.Option(DEFAULT_SUITE, "--suite", "-s", help="Also check this suite's downloads."),
    as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Check the GPU, Docker, memory, disk, account and downloads. Exits 2 when something blocks a run."""
    entry = Registry().get(suite)
    findings = run_checks(entry.suite)
    failed = any(f.status == "fail" for f in findings)
    if as_json:
        print_json({"ok": not failed, "findings": [asdict(f) for f in findings]})
    else:
        table = Table(box=None, show_header=False, pad_edge=False)
        for f in findings:
            table.add_row(MARKS[f.status], f"[bold]{f.check}[/bold]", f.detail)
            if f.hint:
                table.add_row("", "", f"[dim]fix:[/dim] {f.hint}")
        console.print(table)
        warned = sum(f.status == "warn" for f in findings)
        if failed:
            console.print("\n[red]Not ready.[/red] Fix the ✗ items above, then run `ftbench doctor` again.")
        elif warned:
            console.print(f"\n[green]Ready[/green], with {warned} warning{'s' if warned > 1 else ''}.")
        else:
            console.print("\n[green]Ready.[/green]")
    if failed:
        raise typer.Exit(int(ExitCode.SETUP))
