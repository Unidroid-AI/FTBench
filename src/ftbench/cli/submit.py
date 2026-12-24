# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench submit``: write a leaderboard entry from a run. It uploads nothing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import typer

from ftbench.cli._console import console
from ftbench.core.errors import UsageError
from ftbench.leaderboard import Links, build_entry, entry_json, problems_of, slugify
from ftbench.report.run import load_run
from ftbench.suites.registry import Registry


def submit_command(
    run: Path = typer.Argument(..., help="Run folder of a scored leaderboard-tier run."),
    name: str = typer.Option(..., "--name", help="Policy name shown on the leaderboard."),
    organization: str = typer.Option(..., "--organization", "--org", help="Your lab, company or name."),
    paper: str | None = typer.Option(None, "--paper", help="https link to a paper."),
    code: str | None = typer.Option(None, "--code", help="https link to the policy folder or its weights."),
    out: Path = typer.Option(Path("leaderboard"), "--out", "-o", help="The leaderboard folder of an FTBench clone."),
    force: bool = typer.Option(False, "--force", help="Replace an existing file."),
) -> None:
    """Check a run and write its leaderboard entry, ready for a pull request. Nothing is uploaded."""
    links = {"paper": paper, "code": code}
    for option, value in links.items():
        if value is not None and not value.startswith("https://"):
            raise UsageError(f"--{option} must be an https:// link")
    data = load_run(run)
    entry = build_entry(
        data,
        name=name,
        organization=organization,
        submitted=datetime.now(UTC).date().isoformat(),
        links=Links.model_validate(links),
    )
    if problems := problems_of(entry, Registry()):
        raise UsageError(
            "this run cannot be submitted:\n" + "\n".join(f"  - {p}" for p in problems),
            hint="run the leaderboard tier in isolated mode with a digest-pinned image, e.g. "
            f"ftbench run {entry.result.suite.id}:full --policy <folder> --brain-image <name>@sha256:<digest>",
        )
    slug = slugify(name)
    if not slug:
        raise UsageError("--name needs at least one letter or digit")
    path = out / entry.result.suite.id / f"{slug}.json"
    if path.exists() and not force:
        raise UsageError(f"{path} exists", hint="pick another --name, or pass --force to replace it")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(entry_json(entry), encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"cannot write {path}: {exc.strerror or exc}") from None
    console.print(f"[green]✓[/green] wrote {path}", soft_wrap=True, highlight=False)
    console.print(
        "[dim]next:[/dim] open a pull request that adds this one file to "
        "https://github.com/Unidroid-AI/FTBench. It is listed as self-reported until a maintainer re-runs it.",
        soft_wrap=True,
        highlight=False,
    )
