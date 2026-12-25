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
DriverVersion = Annotated[str, StringConstraints(pattern=r"^[0-9]{3}(\.[0-9]+){1,2}$")]
CacheName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]*$")]
CacheDir = Annotated[str, StringConstraints(pattern=r"^(/[A-Za-z0-9._-]+)+$")]
SocketDir = Annotated[str, StringConstraints(pattern=r"^/run/[a-z][a-z0-9_-]*$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BundlePin(_Model):
    """The benchmark bundle: where it comes from and the sha256 of its archive."""

    source: Literal["benchhub"] = "benchhub"
    benchmark_id: BenchmarkId
    sha256: Sha256
    size_bytes: int = Field(gt=0)


ISAAC_SIM_CACHES = {
    "kit": "/isaac-sim/kit/cache",  # cooked collision shapes and textures, RTX shaders
    "ov": "/root/.cache/ov",
    "nvidia": "/root/.cache/nvidia",  # GL and Vulkan pipelines
    "warp": "/root/.cache/warp",  # compiled Warp kernels
    "nv": "/root/.nv",  # CUDA kernels
}


class BlockedDrivers(_Model):
    """GPU drivers from ``first`` up to, not including, ``below``."""

    first: DriverVersion
    below: DriverVersion


class SandboxPin(_Model):
    """The simulator image, and what FTBench has to know about it. The defaults describe the Isaac Sim 6.1 image."""

    image: ImageRef
    image_gb: int = Field(default=60, gt=0)
    """Disk space [GB] to ask for before the image is pulled: its unpacked size and a little more."""
    caches: dict[CacheName, CacheDir] = Field(default_factory=lambda: dict(ISAAC_SIM_CACHES))
    """Name -> folder in the image where the simulator keeps a cache worth reusing in the next run."""
    min_driver: DriverVersion | None = None
    """Oldest GPU driver the renderer accepts."""
    blocked_drivers: tuple[BlockedDrivers, ...] = ()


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

    def render(self, *, benchmark_id: str, num_episodes: int, max_episode_steps: int | None = None) -> dict[str, Any]:
        """The ``eval.yaml`` mapping for one run.

        ``max_episode_steps`` shortens every episode (a quick tier). The time limit, which the scorer uses for its
        speed term, shrinks by the same factor so the two stay consistent.
        """
        data = self.model_dump(mode="json")
        data["benchmark_env_id"] = benchmark_id
        data["num_episodes"] = num_episodes
        if max_episode_steps is not None and max_episode_steps != self.max_episode_steps:
            data["max_episode_steps"] = max_episode_steps
            data["max_episode_time_s"] = round(self.max_episode_time_s * max_episode_steps / self.max_episode_steps, 3)
        return data


class Tier(_Model):
    """A named run size. Only tiers with ``leaderboard: true`` can be submitted."""

    description: str = ""
    num_episodes: int = Field(gt=0, le=100)
    """Repeats of every task (scene and variant); each repeat has its own seed."""
    timeout_s: int = Field(default=7200, ge=60, le=86400)
    """Wall-clock limit for the evaluation inside the sandbox (``UNIDROID_EVAL_TIMEOUT``)."""
    max_episode_steps: int | None = Field(default=None, gt=0)
    """Shorter episodes than the suite's, for a quick end-to-end check. Scores are not comparable with full-length
    episodes, so a leaderboard tier cannot set it."""
    leaderboard: bool = False

    @model_validator(mode="after")
    def _leaderboard_runs_full_episodes(self) -> Tier:
        if self.leaderboard and self.max_episode_steps is not None:
            raise ValueError("a leaderboard tier must run full-length episodes: remove max_episode_steps")
        return self


class ScoreTolerance(_Model):
    """How far scores of one policy lie apart when the runs differ only by machine or chance."""

    score: float = Field(gt=0, lt=1)
    provisional: bool = True
    """Not measured on enough GPU models yet."""

    def __str__(self) -> str:
        return f"±{self.score:g}" + (" (provisional)" if self.provisional else "")


class Suite(_Model):
    """A versioned, fully pinned benchmark. A change to any pin, the scorer or the config is a new version."""

    schema_: Literal["ftbench.suite/1"] = Field(alias="schema")
    id: SuiteId
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    robot: str = Field(min_length=1)
    bundle: BundlePin
    sandbox: SandboxPin
    evaluator: RepoPin
    task: RepoPin
    scorer: str = Field(min_length=1)
    eval_config: EvalConfig
    score_tolerance: ScoreTolerance | None = None
    """For a leaderboard tier. ``None`` when runs of the same policy repeat exactly, or nobody measured it."""
    default_tier: TierName
    tiers: dict[TierName, Tier] = Field(min_length=1)

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    @model_validator(mode="after")
    def _default_tier_exists(self) -> Suite:
        if self.default_tier not in self.tiers:
            raise ValueError(f"default_tier {self.default_tier!r} is not one of the tiers: {', '.join(self.tiers)}")
        full, chunk = self.eval_config.max_episode_steps, self.eval_config.brain.open_loop_horizon
        for name, tier in self.tiers.items():
            steps = tier.max_episode_steps
            if steps is not None and not chunk <= steps <= full:
                raise ValueError(f"tier {name}: max_episode_steps must be between {chunk} and {full}, got {steps}")
        return self

    @property
    def version(self) -> int:
        """The number after ``-v`` in the id."""
        return int(self.id.rsplit("-v", 1)[1])

    def sha256(self) -> str:
        """Digest of the suite's canonical JSON. Results record it, and ``compare`` refuses a mismatch.

        A field that did not exist when the first suites were published counts only where a suite sets it, so those
        suites keep their digest.
        """
        data = self.model_dump(mode="json", by_alias=True)
        if self.score_tolerance is None:
            del data["score_tolerance"]
        defaults = SandboxPin(image=self.sandbox.image).model_dump(mode="json")
        for name in ("image_gb", "caches", "min_driver", "blocked_drivers"):
            if data["sandbox"][name] == defaults[name]:
                del data["sandbox"][name]
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- results (ftbench.result/1)


class ResultSuite(_Model):
    id: str
    tier: str
    suite_sha256: Sha256
    bundle_id: str
    bundle_sha256: Sha256 | None
    bundle_verified: bool
    episodes_version: str
    """The bundle's ``benchmark.yaml`` version: with ``num_episodes`` it fixes every episode id and seed."""
    num_episodes: int
    max_episode_steps: int
    """Steps per episode in this run; a tier can shorten the suite's."""


class ResultPolicy(_Model):
    name: str
    digest: Sha256
    """sha256 over ``agent.yaml`` and the ``brain/`` sources. ``agent.yaml`` holds the weight hashes."""
    agent_yaml_sha256: Sha256
    image: str
    image_id: str
    """The local image id (``sha256:…``) the brain ran from."""


class Metrics(_Model):
    episodes: int = Field(ge=0)
    successes: int = Field(ge=0)
    success_rate: float = Field(ge=0, le=1)
    success_ci95: tuple[float, float]
    """Wilson 95% interval of the success rate."""


class Provenance(_Model):
    ftbench: str
    runner: str
    isolation: Literal["isolated", "trusted"]
    sandbox_image: str
    sandbox_image_id: str
    eval_commit: CommitSha
    task_commit: CommitSha
    brain_comm_protocol: str
    gpu: str
    driver: str
    started_at: str
    finished_at: str
    elapsed_s: float


class Result(_Model):
    """``ftbench-result.json``. Written only for a scored run."""

    schema_: Literal["ftbench.result/1"] = Field(default="ftbench.result/1", alias="schema")
    suite: ResultSuite
    policy: ResultPolicy
    score: float = Field(ge=0, le=1)
    metrics: Metrics
    axes: dict[str, Any] | None = None
    """Per-axis success (skill, horizon, …) rebuilt from counts; informational, not part of the score."""
    leaderboard_eligible: bool
    notes: list[str] = Field(default_factory=list)
    """Why a run is not leaderboard-eligible, and other caveats."""
    provenance: Provenance

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
