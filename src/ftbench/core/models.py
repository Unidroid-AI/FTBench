# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Validated data models. Every model forbids unknown keys, so a typo in a suite file is an error, not a no-op.

A :class:`Suite` pins everything an evaluation depends on (bundle, sandbox image, evaluator and task commits,
scorer and the evaluator config), so two runs of the same suite and tier see the same episodes and seeds.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
"""A lowercase hex sha256 digest, without a ``sha256:`` prefix."""

CommitSha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
"""A full 40-character commit. A branch, tag or short sha is not a pin."""

ImageRef = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._/-]*(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$")]
"""A container image pinned by digest, e.g. ``ghcr.io/org/name@sha256:<64 hex>``."""

BenchmarkId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{0,127}$")]
SuiteId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*-v[0-9]+$")]
TierName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]*$")]
GitUrl = Annotated[str, StringConstraints(pattern=r"^https://[A-Za-z0-9.-]+/[A-Za-z0-9._/-]+?(\.git)?$")]
SocketDir = Annotated[str, StringConstraints(pattern=r"^/run/[a-z][a-z0-9_-]*$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BundlePin(_Model):
    """The benchmark bundle: where it comes from and the sha256 of its archive."""

    source: Literal["benchhub"] = "benchhub"
    benchmark_id: BenchmarkId
    sha256: Sha256
    size_bytes: int = Field(gt=0)


class ImagePin(_Model):
    image: ImageRef


class RepoPin(_Model):
    repo: GitUrl
    commit: CommitSha

    @property
    def name(self) -> str:
        """The repository name, e.g. ``isaac-eval``."""
        return self.repo.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]


class BrainSettings(_Model):
    """The ``brain`` section isaac-eval reads in brain runtime mode."""

    socket_dir: SocketDir = "/run/brain"
    step_timeout_s: float = Field(default=120.0, gt=0)
    open_loop_horizon: int = Field(default=8, gt=0)
    connect_wait_s: float = Field(default=900.0, gt=0, le=3600)
    placement: Literal["paired", "split"] = "paired"


class EvalConfig(_Model):
    """What FTBench passes to isaac-eval, after validation.

    ``benchmark_env_id`` and ``num_episodes`` are filled from the suite's bundle and tier. ``seeds`` and
    ``num_envs`` are not accepted: isaac-eval ignores them in brain mode, and seeds come from the bundle.
    """

    task_name: str = Field(min_length=1)
    task_module: str = Field(min_length=1)
    task_type: str = Field(min_length=1)
    scoring_version: str = Field(min_length=1)
    category: Literal["manipulation", "navigation"]
    runtime: Literal["brain"] = "brain"
    enable_cameras: bool = False
    env_config: dict[str, Any] = Field(default_factory=dict)
    max_episode_steps: int = Field(gt=0)
    max_episode_time_s: float = Field(gt=0)
    brain: BrainSettings = Field(default_factory=BrainSettings)

    def render(self, *, benchmark_id: str, num_episodes: int) -> dict[str, Any]:
        """The ``eval.yaml`` mapping for one run."""
        data = self.model_dump(mode="json")
        data["benchmark_env_id"] = benchmark_id
        data["num_episodes"] = num_episodes
        return data


class Tier(_Model):
    """A named run size. Only tiers with ``leaderboard: true`` can be submitted."""

    description: str = ""
    num_episodes: int = Field(gt=0, le=100)
    """Repeats of every task (scene and variant); each repeat has its own seed."""
    leaderboard: bool = False


class Suite(_Model):
    """A versioned, fully pinned benchmark. A change to any pin, the scorer or the config is a new version."""

    schema_: Literal["ftbench.suite/1"] = Field(alias="schema")
    id: SuiteId
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    robot: str = Field(min_length=1)
    bundle: BundlePin
    sandbox: ImagePin
    evaluator: RepoPin
    task: RepoPin
    scorer: str = Field(min_length=1)
    eval_config: EvalConfig
    default_tier: TierName
    tiers: dict[TierName, Tier] = Field(min_length=1)

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    @model_validator(mode="after")
    def _default_tier_exists(self) -> Suite:
        if self.default_tier not in self.tiers:
            raise ValueError(f"default_tier {self.default_tier!r} is not one of the tiers: {', '.join(self.tiers)}")
        return self

    @property
    def version(self) -> int:
        """The number after ``-v`` in the id."""
        return int(self.id.rsplit("-v", 1)[1])

    def sha256(self) -> str:
        """Digest of the suite's canonical JSON. Results record it, and ``compare`` refuses a mismatch."""
        canonical = json.dumps(self.model_dump(mode="json", by_alias=True), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
