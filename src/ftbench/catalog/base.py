# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The bundle-source interface."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ftbench.catalog.manifest import BundleInfo
from ftbench.catalog.udcli import Progress
from ftbench.core.models import BundlePin


@dataclass(frozen=True)
class BundleHandle:
    """A bundle folder ready to mount read-only into the sandbox."""

    path: Path
    info: BundleInfo
    source: str
    sha256: str | None
    """sha256 of the archive the folder came from, when known."""
    verified: bool
    """True when ``sha256`` equals the suite's pin. Only verified bundles can produce leaderboard results."""


class BundleSource(Protocol):
    name: str

    def resolve(self, pin: BundlePin, *, progress: Progress | None = None) -> BundleHandle:
        """Return the bundle for ``pin``, downloading or unpacking it if needed. Raises ``SetupError``."""
        ...
