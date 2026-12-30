# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench report`` and ``ftbench compare``."""

from __future__ import annotations

import json
import re
import webbrowser
from pathlib import Path

import typer

from ftbench.cli._console import console, print_json
from ftbench.core.errors import UsageError
from ftbench.core.models import ScoreTolerance
from ftbench.report import html, text
from ftbench.report.compare import compare
from ftbench.report.run import load_run, summarize
from ftbench.suites.registry import Registry

FORMATS = ("text", "html", "md", "json")


def _format(value: str) -> str:
    if value not in FORMATS:
        raise UsageError(f"--format must be one of {', '.join(FORMATS)}")
    return value


def _write(path: Path, content: str) -> Path:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"cannot write {path}: {exc.strerror or exc}") from None
    return path


def _emit(content: str, out: Path | None) -> None:
    if out is None:
        typer.echo(content, nl=False)
    else:
        console.print(f"[dim]wrote[/dim] {_write(out, content)}", soft_wrap=True, highlight=False)


def _show_html(path: Path, open_it: bool) -> None:
    console.print(f"[dim]report:[/dim] {path}", soft_wrap=True, highlight=False)
    if open_it:
        webbrowser.open(path.resolve().as_uri())


def write_run_html(run_dir: Path, out: Path | None = None) -> Path:
    """Write the HTML report of a scored run (default ``<run>/report.html``) and return its path."""
    summary = summarize(load_run(run_dir))
    return _write(out or summary.run.path / "report.html", html.run_html(summary))


def report_command(
    run: Path = typer.Argument(..., help="Run folder (or its ftbench-result.json)."),
    fmt: str = typer.Option("text", "--format", "-f", help="text (terminal + report.html), html, md or json."),
    out: Path | None = typer.Option(None, "--out", "-o", help="File to write (default: report.html in the run)."),
    open_it: bool = typer.Option(False, "--open", help="Open the HTML report in a browser."),
) -> None:
    """Report one run: score with intervals, per-axis and per-task results, provenance."""
    fmt = _format(fmt)
    summary = summarize(load_run(run))
    if fmt == "json":
        content = json.dumps(text.run_json(summary), indent=2) + "\n"
        if out is None:
            print_json(text.run_json(summary))
        else:
            _emit(content, out)
        return
    if fmt == "md":
        _emit(text.run_markdown(summary), out)
        return
    if fmt == "text":
        console.print(text.run_renderable(summary))
        console.print()
    _show_html(_write(out or summary.run.path / "report.html", html.run_html(summary)), open_it)


def _slug(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", path.name)[-60:]


def _tolerance(suite_id: str, tier: str) -> ScoreTolerance | None:
    """The score tolerance of a registered suite. It holds for full-length episodes only."""
    try:
        suite = Registry().get_id(suite_id).suite
    except UsageError:
        return None
    return suite.score_tolerance if tier in suite.tiers and suite.tiers[tier].leaderboard else None


def compare_command(
    run_a: Path = typer.Argument(..., help="Baseline run folder (A)."),
    run_b: Path = typer.Argument(..., help="Run folder to compare against it (B)."),
    fmt: str = typer.Option("text", "--format", "-f", help="text, html, md or json."),
    out: Path | None = typer.Option(None, "--out", "-o", help="File to write (html default: in B's run folder)."),
    open_it: bool = typer.Option(False, "--open", help="Open the HTML comparison in a browser."),
) -> None:
    """Compare two runs of the same suite tier episode by episode (B - A, paired)."""
    fmt = _format(fmt)
    a, b = load_run(run_a), load_run(run_b)
    comparison = compare(a, b, _tolerance(a.result.suite.id, a.result.suite.tier))
    if fmt == "json":
        if out is None:
            print_json(text.compare_json(comparison))
        else:
            _emit(json.dumps(text.compare_json(comparison), indent=2) + "\n", out)
    elif fmt == "md":
        _emit(text.compare_markdown(comparison), out)
    elif fmt == "text":
        console.print(text.compare_renderable(comparison))
        if out is not None:
            _show_html(_write(out, html.compare_html(comparison)), open_it)
    else:
        path = out or b.path / f"compare-vs-{_slug(a.path)}.html"
        _show_html(_write(path, html.compare_html(comparison)), open_it)
