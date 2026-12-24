# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench policy``: presets, scaffolds, weight hashes and pre-flight checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn
from rich.status import Status
from rich.table import Table

from ftbench.cli._console import console, err_console, print_json
from ftbench.core.errors import UsageError
from ftbench.policy import presets as preset_mod
from ftbench.policy import scaffold
from ftbench.policy.check import CheckReport, PolicyChecker
from ftbench.runner.base import RunEvent
from ftbench.runner.commands import Limits
from ftbench.suites.registry import Registry

app = typer.Typer(help="Create, check and fetch policies.", no_args_is_help=True)

_MARK = {"ok": "[green]✓[/green]", "warn": "[yellow]![/yellow]", "fail": "[red]✗[/red]"}


@app.command("presets")
def presets_command(as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """List the built-in policy presets."""
    rows = []
    for ref in preset_mod.builtin_presets():
        p = preset_mod.load_preset(ref)
        rows.append({**p.model_dump(mode="json", by_alias=True), "pulled": preset_mod.is_ready(p)})
    if as_json:
        print_json(rows)
        return
    table = Table(box=None, pad_edge=False)
    for col in ("preset", "title", "pulled"):
        table.add_column(col, style="bold" if col == "preset" else None)
    for row in rows:
        table.add_row(row["id"], row["title"], "yes" if row["pulled"] else "no")
    console.print(table)
    console.print("[dim]Run one with `ftbench run <suite> --policy-preset <id>`; it is pulled on first use.[/dim]")


@app.command("pull")
def pull_command(preset: str = typer.Argument(..., help="Preset id, or a preset file.")) -> None:
    """Download a preset's code and weights and check every sha256."""
    path = pull_preset_with_progress(preset_mod.load_preset(preset))
    console.print(f"[green]✓[/green] {path}")


def pull_preset_with_progress(preset: preset_mod.Preset) -> Path:
    if preset_mod.is_ready(preset):
        return preset_mod.preset_dir(preset)
    err_console.print(
        f"[dim]→[/dim] {preset.title}: code {preset.code.commit[:12]}, weights from {preset.weights.base_url}"
    )
    err_console.print(f"[dim]  licence:[/dim] {preset.licence}", soft_wrap=True)
    with Progress(
        TextColumn("weights"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=err_console,
        transient=True,
    ) as bar:
        task = bar.add_task("weights", total=None)
        return preset_mod.pull_preset(
            preset, progress=lambda done, total: bar.update(task, completed=done, total=total)
        )


@app.command("init")
def init_command(
    folder: Path = typer.Argument(..., help="New (or empty) folder for the policy."),
    template: str = typer.Option("blank", "--template", "-t", help=f"One of: {', '.join(scaffold.TEMPLATES)}."),
) -> None:
    """Create a policy folder from a template."""
    t = scaffold.init_policy(folder, template)
    console.print(f"[green]✓[/green] {folder} ({t.name}: {t.summary})")
    trusted = " --isolation trusted" if t.isolation == "trusted" else ""
    console.print(
        "\nNext:\n"
        f"  1. edit {folder / 'brain' / 'policy.py'} and {folder / 'agent.yaml'}\n"
        f"  2. build the image once:  docker build --target {t.image.rsplit(':', 1)[1]} -t {t.image} "
        "https://github.com/Unidroid-AI/FTBench.git#main:images/brain-python\n"
        f"  3. ftbench policy hash {folder}      (after adding files to weights/)\n"
        f"  4. ftbench policy check {folder} --brain-image {t.image}{trusted}\n"
        f"  5. ftbench run tabletop-v1:smoke --policy {folder} --brain-image {t.image}{trusted}",
        soft_wrap=True,
    )
    if t.isolation == "trusted":
        console.print("[yellow]![/yellow] this template needs the network: trusted runs are not leaderboard-eligible.")


@app.command("hash")
def hash_command(folder: Path = typer.Argument(..., help="Policy folder.")) -> None:
    """Hash every file under weights/ and rewrite agent.yaml's weights: block."""
    weights = scaffold.hash_policy(folder)
    console.print(f"[green]✓[/green] {len(weights)} weight file{'s' if len(weights) != 1 else ''} pinned in agent.yaml")


@app.command("check")
def check_command(
    folder: Path | None = typer.Argument(None, help="Policy folder (or use --policy-preset)."),
    brain_image: str | None = typer.Option(None, "--brain-image", help="Image that serves the policy."),
    policy_preset: str | None = typer.Option(None, "--policy-preset", help="Check a preset instead of a folder."),
    suite: str = typer.Option("tabletop-v1", "--suite", help="Suite whose task and settings to check against."),
    gpus: str = typer.Option("all", "--gpus", help="Passed to docker --gpus."),
    isolation: str = typer.Option("isolated", "--isolation", help="isolated (no network) or trusted."),
    brain_memory: str = typer.Option(Limits.brain_memory, "--brain-memory", help="Memory cap of the policy."),
    probe: bool = typer.Option(True, "--probe/--no-probe", help="Send task-shaped observations to the policy."),
    as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Check a policy without the simulator: files, image, brain-comm check, load time and a probe call.

    Exit codes: 0 no failures, 3 a check failed.
    """
    if isolation not in ("isolated", "trusted"):
        raise UsageError("--isolation must be isolated or trusted")
    folder, brain_image = resolve_policy(folder, brain_image, policy_preset)
    entry, _, _ = Registry().resolve(suite)
    with Status("Checking", console=err_console) as status:

        def on_event(event: RunEvent) -> None:
            status.update(event.message)

        report = PolicyChecker().check(
            folder,
            brain_image,
            suite=entry.suite,
            gpus=gpus,
            limits=Limits(brain_memory=brain_memory),
            isolation="trusted" if isolation == "trusted" else "isolated",
            probe=probe,
            on_event=on_event,
        )
    if as_json:
        print_json(report_json(report))
    else:
        print_report(report)
    raise typer.Exit(0 if report.ok else 3)


def resolve_policy(folder: Path | None, brain_image: str | None, preset_ref: str | None) -> tuple[Path, str]:
    """The policy folder and image from either ``--policy-preset`` or a folder plus ``--brain-image``."""
    if preset_ref is not None:
        if folder is not None:
            raise UsageError("pass a policy folder or --policy-preset, not both")
        preset = preset_mod.load_preset(preset_ref)
        if brain_image is not None and brain_image != preset.brain_image:
            raise UsageError(f"preset {preset.id} pins its own brain image", hint="leave out --brain-image")
        return pull_preset_with_progress(preset), preset.brain_image
    if folder is None or brain_image is None:
        raise UsageError("pass a policy folder and --brain-image, or --policy-preset")
    return folder, brain_image


def report_json(report: CheckReport) -> dict[str, Any]:
    return {
        "ok": report.ok,
        "policy": None if report.policy is None else {"name": report.policy.name, "digest": report.policy.digest},
        "load_s": report.load_s,
        "findings": [{"level": f.level, "what": f.what, "detail": f.detail} for f in report.findings],
    }


def print_report(report: CheckReport) -> None:
    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(width=1)
    table.add_column(style="bold")
    table.add_column(overflow="fold")
    for f in report.findings:
        table.add_row(_MARK.get(f.level, "?"), f.what, f.detail)
    console.print(table)
    fails = sum(f.level == "fail" for f in report.findings)
    if fails and report.brain_log.strip():
        tail = "\n".join(report.brain_log.strip().splitlines()[-15:])
        console.print("\n[dim]last lines of the policy's log:[/dim]")
        console.print(tail, markup=False, highlight=False)
    plural = "s" if fails > 1 else ""
    console.print("\n[green]Ready to run.[/green]" if not fails else f"\n[red]{fails} check{plural} failed.[/red]")
