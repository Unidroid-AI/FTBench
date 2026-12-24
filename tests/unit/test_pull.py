# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ftbench.catalog.base import BundleHandle
from ftbench.catalog.benchhub import BenchHubSource
from ftbench.catalog.local import LocalSource
from ftbench.catalog.manifest import read_bundle
from ftbench.core.models import BundlePin, RepoPin, Suite
from ftbench.pull import bundle_source, pull

pytestmark = pytest.mark.unit


class Recorder:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.events: list[str] = []

    # BundleSource
    name = "fake"

    def resolve(self, pin: BundlePin, *, progress: Any = None) -> BundleHandle:
        self.events.append(f"resolve:{pin.benchmark_id}")
        return BundleHandle(self.folder, read_bundle(self.folder), "fake", pin.sha256, True)

    # RepoCache
    def fetch(self, pin: RepoPin) -> Path:
        self.events.append(f"fetch:{pin.name}")
        return self.folder / pin.name

    # Images
    def pull(self, ref: str) -> bool:
        self.events.append("pull:image")
        return True


def test_pull_fetches_in_order_and_reports_steps(suite: Suite, make_bundle: Callable[..., Path]) -> None:
    fake = Recorder(make_bundle())
    steps: list[str] = []
    result = pull(suite, source=fake, repos=fake, images=fake, on_step=steps.append)  # type: ignore[arg-type]
    assert steps == ["bundle", "evaluator", "task", "sandbox"]
    assert fake.events == [
        "resolve:franka-tabletop-v2",
        "fetch:isaac-eval",
        "fetch:task-franka-tabletop",
        "pull:image",
    ]
    assert result.downloaded_image
    assert result.bundle.verified


def test_bundle_source_defaults_to_benchhub(tmp_path: Path) -> None:
    assert isinstance(bundle_source(), BenchHubSource)
    assert isinstance(bundle_source(tmp_path), LocalSource)
