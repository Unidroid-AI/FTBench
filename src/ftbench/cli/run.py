# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench run``."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import typer
from rich.console import Group
from rich.live import Live
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.text import Text

from ftbench.cli._console import console, err_console, print_json
from ftbench.cli.policy import resolve_policy
from ftbench.cli.report import write_run_html
from ftbench.core import paths
from ftbench.core.errors import UsageError
from ftbench.policy.presets import load_preset
from ftbench.report import text
from ftbench.report.run import load_run, summarize
from ftbench.runner.base import RunEvent, RunOutcome, RunSpec
from ftbench.runner.commands import SANDBOX_OWN_ENV, Limits
from ftbench.runner.docker import DockerRunner
from ftbench.suites.registry import Registry

ISOLATIONS = ("isolated", "trusted")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def parse_sandbox_env(items: list[str]) -> dict[str, str]:
    """``KEY=VALUE`` pairs for ``--sandbox-env``; refuses bad names and the variables FTBench sets itself."""
    env: dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not _ENV_NAME.fullmatch(key):
            raise UsageError(f"--sandbox-env needs KEY=VALUE, got {item!r}")
        if key in SANDBOX_OWN_ENV:
            raise UsageError(f"--sandbox-env cannot change {key}: FTBench sets it")
        env[key] = value
    return env


class LiveView:
    """One status line, an episode bar once the evaluation starts, and (with --verbose) the sandbox output."""

    def __init__(self, verbose: bool) -> None:
        self.verbose = verbose
        self.started = time.monotonic()
        self.stage = "Starting"
        self.bar = Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=err_console,
        )
        self.task = self.bar.add_task("scene builds", total=None, visible=False)
        self.live = Live(self._render(), console=err_console, refresh_per_second=4, transient=True)

    def _render(self) -> Group:
        elapsed = int(time.monotonic() - self.started)
        line = Text.assemble(
            ("● ", "bold #E25B2A"), (self.stage, "bold"), (f"  {elapsed // 60}m{elapsed % 60:02d}s", "dim")
        )
        return Group(line, self.bar)

    def __call__(self, event: RunEvent) -> None:
        if event.kind == "stage":
            self.stage = event.message
            if not self.verbose:
                self.live.console.print(f"[dim]→[/dim] {event.message}", highlight=False)
        elif event.kind == "download" and event.total:
            self.stage = f"Downloading the bundle: {(event.done or 0) / 1e9:.1f} of {event.total / 1e9:.1f} GB"
        elif event.kind == "progress":
            self.bar.update(self.task, completed=event.done, total=event.total, visible=True)
        elif event.kind == "line" and self.verbose:
            self.live.console.print(event.message, markup=False, highlight=False, soft_wrap=True)
        self.live.update(self._render())


def _summary(outcome: RunOutcome, *, write_report: bool) -> None:
    if outcome.result is None:
        console.print(
            f"\n[red]✗ {outcome.status.replace('_', ' ')}:[/red] {outcome.reason}", highlight=False, soft_wrap=True
        )
        if outcome.hint:
            console.print(f"[dim]fix:[/dim] {outcome.hint}", highlight=False, soft_wrap=True)
        console.print(f"[dim]run folder:[/dim] {outcome.run_dir}", soft_wrap=True)
        return
    summary = summarize(load_run(outcome.run_dir))
    console.print()
    console.print(text.run_renderable(summary))
    if write_report:
        console.print(f"\n[dim]report:[/dim] {write_run_html(outcome.run_dir)}", soft_wrap=True, highlight=False)
    console.print(f"\n[dim]run folder:[/dim] {outcome.run_dir}", soft_wrap=True)


def run_command(
    suite: str = typer.Argument(..., help="Suite and tier, e.g. tabletop-v1 or tabletop-v1:full."),
    policy: Path | None = typer.Option(
        None, "--policy", "-p", help="Policy folder (agent.yaml, brain/, weights/, train/)."
    ),
    brain_image: str | None = typer.Option(None, "--brain-image", help="Image that serves the policy with brain-comm."),
    policy_preset: str | None = typer.Option(
        None, "--policy-preset", help="A ready policy (see `ftbench policy presets`) instead of --policy/--brain-image."
    ),
    name: str | None = typer.Option(None, "--name", help="Policy name in results (default: the folder name)."),
    bundle: Path | None = typer.Option(None, "--bundle", help="Local bundle folder or archive instead of BenchHub."),
    gpus: str = typer.Option(
        "all", "--gpus", help="GPUs for the policy and the simulator (docker --gpus), e.g. all or '\"device=1\"'."
    ),
    replicas: int = typer.Option(1, "--replicas", min=1, help="Policy replicas (one per GPU)."),
    isolation: str = typer.Option("isolated", "--isolation", help="isolated (no network) or trusted."),
    out: Path | None = typer.Option(None, "--out", help="Folder for run folders (default: ./ftbench-runs)."),
    brain_memory: str = typer.Option(Limits.brain_memory, "--brain-memory", help="Memory cap of the policy."),
    sandbox_memory: str = typer.Option(Limits.sandbox_memory, "--sandbox-memory", help="Memory cap of the simulator."),
    keep_containers: bool = typer.Option(False, "--keep-containers", help="Leave the containers for debugging."),
    sim_cache: bool = typer.Option(
        True, "--sim-cache/--no-sim-cache", help="Keep the simulator's caches between runs, so later runs start faster."
    ),
    sandbox_env: list[str] = typer.Option(
        [],
        "--sandbox-env",
        metavar="KEY=VALUE",
        help="Extra variable for the sandbox, e.g. glibc MALLOC_* tuning (repeatable; not leaderboard-eligible).",
    ),
    report: bool = typer.Option(False, "--report", help="Also write report.html into the run folder."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show the simulator's output."),
    as_json: bool = typer.Option(False, "--json", help="Print the result (or failure) as JSON."),
) -> None:
    """Evaluate a policy on a suite. Exit codes: 0 scored, 2 setup, 3 policy, 4 evaluation."""
    if isolation not in ISOLATIONS:
        raise UsageError(f"--isolation must be one of {', '.join(ISOLATIONS)}")
    extra_env = parse_sandbox_env(sandbox_env)
    if gpus.strip().lower() in ("", "none"):
        raise UsageError("the simulator needs a GPU, so --gpus cannot be none", hint="leave --gpus out to use all")
    if policy_preset is not None and policy is not None:
        raise UsageError("pass --policy or --policy-preset, not both")
    policy_dir, image = resolve_policy(policy, brain_image, policy_preset)
    if policy_preset is not None and name is None:
        name = load_preset(policy_preset).id
    entry, tier_name, tier = Registry().resolve(suite)
    spec = RunSpec(
        suite=entry.suite,
        tier_name=tier_name,
        tier=tier,
        policy=policy_dir,
        brain_image=image,
        out_root=(out or paths.runs_dir()).resolve(),
        policy_name=name,
        bundle=bundle,
        gpus=gpus,
        replicas=replicas,
        isolation="trusted" if isolation == "trusted" else "isolated",
        limits=Limits(brain_memory=brain_memory, sandbox_memory=sandbox_memory),
        keep_containers=keep_containers,
        sim_cache=sim_cache,
        sandbox_env=extra_env,
    )
    runner = DockerRunner()
    view = LiveView(verbose)
    with view.live:
        prepared = runner.prepare(spec, on_event=view)
        outcome = runner.run(prepared, on_event=view)
    if as_json:
        data: dict[str, Any] = {"status": outcome.status, "run_dir": str(outcome.run_dir)}
        if outcome.result is not None:
            data["result"] = outcome.result.model_dump(mode="json", by_alias=True)
        else:
            data.update(reason=outcome.reason, hint=outcome.hint)
        print_json(data)
    else:
        _summary(outcome, write_report=report)
    raise typer.Exit(int(outcome.exit_code))
