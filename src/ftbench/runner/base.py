# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""What a runner takes and returns."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ftbench.catalog.base import BundleHandle
from ftbench.core.errors import ExitCode
from ftbench.core.models import Result, Suite, Tier
from ftbench.policy.submission import PolicyInfo
from ftbench.runner.commands import Isolation, Limits

Status = Literal["scored", "setup_failed", "policy_failed", "evaluation_failed"]

EXIT_CODES: dict[Status, ExitCode] = {
    "scored": ExitCode.OK,
    "setup_failed": ExitCode.SETUP,
    "policy_failed": ExitCode.POLICY,
    "evaluation_failed": ExitCode.EVALUATION,
}


@dataclass(frozen=True)
class RunSpec:
    suite: Suite
    tier_name: str
    tier: Tier
    policy: Path
    brain_image: str
    out_root: Path
    policy_name: str | None = None
    bundle: Path | None = None
    """A local bundle folder or archive instead of BenchHub."""
    gpus: str = "all"
    replicas: int = 1
    isolation: Isolation = "isolated"
    limits: Limits = field(default_factory=Limits)
    keep_containers: bool = False
    sim_cache: bool = True
    """Keep the simulator's caches between runs (:mod:`ftbench.runner.sim_cache`)."""
    sandbox_env: dict[str, str] = field(default_factory=dict)
    """Extra sandbox variables (e.g. glibc ``MALLOC_*`` tuning). A run that sets any is not leaderboard-eligible."""


@dataclass(frozen=True)
class RunEvent:
    kind: Literal["stage", "download", "line", "progress"]
    message: str = ""
    done: int | None = None
    total: int | None = None


EventSink = Callable[[RunEvent], None]


@dataclass(frozen=True)
class Prepared:
    spec: RunSpec
    run_id: str
    run_dir: Path
    policy: PolicyInfo
    bundle: BundleHandle
    evaluator: Path
    task: Path
    sandbox_image_id: str
    brain_image_id: str
    protocol: str
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunOutcome:
    status: Status
    run_dir: Path
    result: Result | None = None
    reason: str | None = None
    hint: str | None = None

    @property
    def exit_code(self) -> ExitCode:
        return EXIT_CODES[self.status]
