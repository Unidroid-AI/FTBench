# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The ``ftbench`` command."""

from __future__ import annotations

import json

import typer
from rich.console import Console

from ftbench import RESULT_SCHEMA, SUITE_SCHEMA, __version__
from ftbench.core.errors import FTBenchError

app = typer.Typer(
    name="ftbench",
    help="Benchmark any robot policy in isolated, reproducible Isaac Lab simulation.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)
console = Console()
err_console = Console(stderr=True)


@app.callback()
def _root() -> None:
    """Benchmark any robot policy in isolated, reproducible Isaac Lab simulation."""
    # A callback keeps `ftbench <command>` a command group while there is only one command.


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
        err_console.print(f"[bold red]error:[/bold red] {exc.message}")
        if exc.hint:
            err_console.print(f"[dim]fix:[/dim] {exc.hint}")
        raise SystemExit(int(exc.exit_code)) from None


if __name__ == "__main__":
    main()
