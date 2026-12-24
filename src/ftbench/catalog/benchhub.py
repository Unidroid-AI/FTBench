# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Bundles from Unidroid BenchHub, checked against the suite's pinned sha256.

udcli checks a download against the sha256 the server sends. FTBench also requires that value to equal the
suite's pin, so a bundle replaced on the server is refused rather than silently scored as the same suite.
"""

from __future__ import annotations

from pathlib import Path

from ftbench.catalog.base import BundleHandle
from ftbench.catalog.manifest import read_bundle
from ftbench.catalog.udcli import LOGIN_HINT, Hub, Progress, api_key
from ftbench.core.errors import SetupError
from ftbench.core.models import BundlePin


class BenchHubSource:
    name = "benchhub"

    def __init__(self, hub: Hub, *, has_key: bool | None = None) -> None:
        self.hub = hub
        self._has_key = has_key

    def _logged_in(self) -> bool:
        return self._has_key if self._has_key is not None else api_key() is not None

    def resolve(self, pin: BundlePin, *, progress: Progress | None = None) -> BundleHandle:
        cached = self.hub.cached(pin.benchmark_id)
        if cached is not None and cached.sha256 == pin.sha256:
            return self._handle(cached.path, pin)  # offline: nothing to fetch

        remote = self.hub.info(pin.benchmark_id)
        if remote.sha256 != pin.sha256:
            raise SetupError(
                f"BenchHub serves a different {pin.benchmark_id} (sha256 {remote.sha256[:12]}…) than this suite "
                f"pins ({pin.sha256[:12]}…)",
                hint="update FTBench, or pass the pinned archive with --bundle",
            )
        if not self._logged_in():
            raise SetupError(f"downloading {pin.benchmark_id} needs a Unidroid account", hint=LOGIN_HINT)
        if not remote.can_download:
            raise SetupError(f"BenchHub does not let this account download {pin.benchmark_id}: {remote.reason}")

        path = self.hub.download(pin.benchmark_id, progress)
        after = self.hub.cached(pin.benchmark_id)
        if after is None or after.sha256 != pin.sha256:
            raise SetupError(
                f"the downloaded {pin.benchmark_id} does not match the pinned sha256",
                hint=f"delete {path.parent} and run the command again",
            )
        return self._handle(path, pin)

    def _handle(self, folder: Path, pin: BundlePin) -> BundleHandle:
        info = read_bundle(folder)
        if info.id != pin.benchmark_id:
            raise SetupError(f"{folder} holds bundle {info.id!r}, not {pin.benchmark_id!r}")
        return BundleHandle(path=folder, info=info, source=self.name, sha256=pin.sha256, verified=True)
