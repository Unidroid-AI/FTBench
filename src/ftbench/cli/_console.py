# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Shared consoles: results to stdout, progress and errors to stderr (so ``--json`` output stays clean)."""

from __future__ import annotations

import json
from typing import Any

from rich.console import Console

console = Console()
err_console = Console(stderr=True)


def print_json(data: Any) -> None:
    """Plain JSON on stdout, no colour, so it pipes into jq."""
    print(json.dumps(data, indent=2, sort_keys=False))
