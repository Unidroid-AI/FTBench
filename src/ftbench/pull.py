# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Fetch and verify everything a suite pins, so a run starts without downloads."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ftbench.catalog.base import BundleHandle, BundleSource
from ftbench.catalog.benchhub import BenchHubSource
from ftbench.catalog.local import LocalSource
from ftbench.catalog.udcli import BenchHub, Progress
from ftbench.core.models import Suite
from ftbench.runner.pins import Images, RepoCache


@dataclass(frozen=True)
class Pulled:
    bundle: BundleHandle
    evaluator: Path
    task: Path
    sandbox_image: str
    downloaded_image: bool


def bundle_source(bundle: Path | None = None) -> BundleSource:
    """A local folder or archive when given, else BenchHub."""
    return LocalSource(bundle) if bundle is not None else BenchHubSource(BenchHub())


def pull(
    suite: Suite,
    *,
    source: BundleSource,
    repos: RepoCache | None = None,
    images: Images | None = None,
    progress: Progress | None = None,
    on_step: Callable[[str], None] = lambda step: None,
) -> Pulled:
    """Bundle, then repositories, then the sandbox image (the largest and slowest). Raises ``SetupError``."""
    repos = repos or RepoCache()
    images = images or Images()
    on_step("bundle")
    bundle = source.resolve(suite.bundle, progress=progress)
    on_step("evaluator")
    evaluator = repos.fetch(suite.evaluator)
    on_step("task")
    task = repos.fetch(suite.task)
    on_step("sandbox")
    downloaded = images.pull(suite.sandbox.image)
    return Pulled(bundle, evaluator, task, suite.sandbox.image, downloaded)
