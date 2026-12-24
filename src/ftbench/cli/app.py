# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The ``ftbench`` command."""

from __future__ import annotations

import json

import typer

from ftbench import RESULT_SCHEMA, SUITE_SCHEMA, __version__
from ftbench.cli import policy, suites
from ftbench.cli._console import console, err_console
from ftbench.cli.doctor import doctor
from ftbench.cli.login import login
from ftbench.cli.pull import pull_command
from ftbench.cli.report import compare_command, report_command
from ftbench.cli.run import run_command
from ftbench.cli.submit import submit_command
from ftbench.core.errors import FTBenchError

app = typer.Typer(
    name="ftbench",
    help="Benchmark any robot policy in isolated, reproducible Isaac Lab simulation.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)
app.command()(doctor)
app.command()(login)
app.add_typer(suites.app, name="suites")
app.add_typer(policy.app, name="policy")
app.command("pull")(pull_command)
app.command("run")(run_command)
app.command("report")(report_command)
app.command("compare")(compare_command)
app.command("submit")(submit_command)


@app.command()
def version(as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON.")) -> None:
    """Print the FTBench version and the file-format versions it reads and writes."""
    info = {"ftbench": __version__, "result_schema": RESULT_SCHEMA, "suite_schema": SUITE_SCHEMA}
    if as_json:
        console.print_json(json.dumps(info))
        return
    for key, value in info.items():
        console.print(f"[bold]{key}[/bold] {value}")


def main() -> None:
    """Entry point: run the app and turn FTBench errors into a message and an exit code."""
    try:
        app()
    except FTBenchError as exc:
        err_console.print(f"[bold red]error:[/bold red] {exc.message}", soft_wrap=True)
        if exc.hint:
            err_console.print(f"[dim]fix:[/dim] {exc.hint}", soft_wrap=True)
        raise SystemExit(int(exc.exit_code)) from None


if __name__ == "__main__":
    main()
