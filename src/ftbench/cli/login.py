# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench login``: store a BenchHub API key where udcli keeps it, so both tools share one login."""

from __future__ import annotations

import typer

from ftbench.catalog import udcli
from ftbench.cli._console import console
from ftbench.core.errors import UsageError


def login(
    api_key: str | None = typer.Option(
        None, "--api-key", envvar="UNIDROID_API_KEY", show_envvar=True, help="Prompted for when not given."
    ),
) -> None:
    """Log in to Unidroid BenchHub with an API key from https://unidroid.ai/account?tab=keys."""
    key = (api_key or typer.prompt("API key", hide_input=True)).strip()
    if not key.startswith(udcli.KEY_PREFIX):
        raise UsageError(f"API keys start with {udcli.KEY_PREFIX!r}", hint=f"create one at {udcli.API_KEYS_URL}")
    me = udcli.BenchHub().whoami(key)
    path = udcli.save_api_key(key)
    who = me.get("email") or me.get("fullname") or "your account"
    console.print(f"[green]Logged in[/green] as {who}. Key saved to {path} (readable by you only).")
