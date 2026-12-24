# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""DockerRunner decisions with a scripted ``docker``. tests/integration runs the same paths with real containers."""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import stat
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from ftbench.core import paths, proc
from ftbench.core.errors import PolicyError, SetupError
from ftbench.core.models import RepoPin, Suite
from ftbench.runner.base import RunEvent, RunSpec
from ftbench.runner.docker import DockerRunner, SandboxProgress, _check_errors

pytestmark = pytest.mark.unit
ZERO = Path(__file__).resolve().parents[2] / "examples" / "zero_policy"
BRAIN = "ftbench/brain-minimal:dev"


class FakeDocker:
    """Answers the docker CLI calls the runner makes. ``brain`` picks how the policy container behaves."""

    def __init__(self, *, brain: str = "serves", check: proc.Completed | None = None, labels: str = "1.0") -> None:
        self.brain = brain
        self.check = check or proc.Completed(0, '{"ok": true}')
        self.labels = labels
        self.sockets: Path | None = None
        self.alive = True
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str], **kwargs: Any) -> proc.Completed:
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "nvidia-smi":
            return proc.Completed(0, "NVIDIA RTX A6000, 595.99\n")
        if argv[:3] == ["docker", "image", "inspect"]:
            if "{{.Id}}" in argv:
                return proc.Completed(0, "sha256:" + "1" * 64)
            label = {"ai.unidroid.brain-comm.protocol": self.labels} if self.labels else {}
            sandbox = "sandbox" in argv[-1]
            return proc.Completed(0, json.dumps({"ai.unidroid.brain-comm.protocol": "1.0"} if sandbox else label))
        if argv[:2] == ["docker", "run"] and "check" in argv:
            return self.check
        if argv[:3] == ["docker", "run", "-d"]:
            self.sockets = Path(next(a for a in argv if a.endswith(":/run/brain")).rsplit(":", 1)[0])
            if self.brain in ("serves", "extra"):
                _make_socket(self.sockets / "brain-0.sock")
            if self.brain == "extra":
                (self.sockets / "notes.txt").write_text("x")
            self.alive = self.brain not in ("dies", "oom")
            return proc.Completed(0, "container-id")
        if argv[:2] == ["docker", "inspect"]:
            if self.brain == "oom":
                return proc.Completed(0, "exited 137 true")
            return proc.Completed(0, "running 0 false" if self.alive else "exited 1 false")
        if argv[:2] == ["docker", "logs"]:
            return proc.Completed(0, "Traceback: weights are corrupt\n")
        return proc.Completed(0)


def _make_socket(path: Path) -> None:
    # A socket node without bind(): tmp paths are often longer than AF_UNIX allows.
    os.mknod(path, stat.S_IFSOCK | 0o600)


class Sandbox:
    """Stands in for ``proc.stream_lines`` running the sandbox: writes outputs, then returns."""

    def __init__(self, mode: str, docker: FakeDocker) -> None:
        self.mode = mode
        self.docker = docker

    def __call__(self, argv: Sequence[str], on_line: Callable[[str], None], **kwargs: Any) -> proc.Streamed:
        out = Path(next(a for a in argv if a.endswith(":/out")).rsplit(":", 1)[0])
        on_line("[sandbox] benchmark franka-tabletop-v2, timeout 3600s")
        on_line("[INFO] scene task-a / all (16 envs)")
        if self.mode == "scored":
            rows = [{"success": i < 2} for i in range(4)]
            (out / "eval").mkdir()
            (out / "eval" / "results.json").write_text(json.dumps({"report": {"episodes": rows}}))
            result = {"score": 0.25, "metadata": {"total_episodes": 4, "success_rate": 0.5}}
            (out / "evaluation_result.json").write_text(json.dumps(result))
            (out / "sandbox_status.json").write_text(json.dumps({"stage": "eval", "code": 0, "exit_code": 0}))
            return proc.Streamed(0, False)
        if self.mode == "brain_died":
            self.docker.alive = False
        if self.mode == "timeout":
            return proc.Streamed(137, True)
        if self.mode == "eval_timeout":
            (out / "sandbox_status.json").write_text(json.dumps({"stage": "eval", "code": 0, "exit_code": 124}))
            return proc.Streamed(124, False)
        if self.mode == "docker_failed":
            return proc.Streamed(125, False)
        if self.mode == "brain_timeout":
            on_line("brain_comm.client.BrainTimeout: no answer")
        if self.mode == "brain_error":
            on_line("brain_comm.client.BrainError: actions shape (12, 1, 8) != [num_envs, 8, 8]")
        if self.mode == "bad_chunk":
            on_line("ValueError: action chunk has shape (15, 1, 8); expected (15, >=8, action_dim)")
        stage = {"gpu": "gpu", "config": "config"}.get(self.mode, "eval")
        (out / "sandbox_status.json").write_text(json.dumps({"stage": stage, "code": 3, "exit_code": 1}))
        return proc.Streamed(1, False)


class FakeSource:
    def __init__(self, folder: Path, verified: bool = True) -> None:
        self.folder = folder
        self.verified = verified

    def resolve(self, pin: Any, *, progress: Any = None) -> Any:
        from ftbench.catalog.base import BundleHandle
        from ftbench.catalog.manifest import read_bundle

        return BundleHandle(self.folder, read_bundle(self.folder), "benchhub", pin.sha256, self.verified)


class FakeRepos:
    def __init__(self, root: Path) -> None:
        self.root = root

    def fetch(self, pin: RepoPin) -> Path:
        return self.root / pin.name


class NoPull:
    def pull(self, ref: str) -> bool:
        return False


@pytest.fixture
def runner_for(
    tmp_path: Path, suite: Suite, make_bundle: Callable[..., Path]
) -> Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]]:
    clock = iter(range(0, 10_000, 1))

    def make(
        *, sandbox: str = "scored", verified: bool = True, image: str = BRAIN, **docker: Any
    ) -> tuple[DockerRunner, RunSpec, FakeDocker]:
        fake = FakeDocker(**docker)
        runner = DockerRunner(
            images=NoPull(),  # type: ignore[arg-type]
            repos=FakeRepos(tmp_path),  # type: ignore[arg-type]
            source_factory=lambda bundle: FakeSource(make_bundle(f"b{next(clock)}"), verified),  # type: ignore[arg-type,return-value]
            stream_lines=Sandbox(sandbox, fake),
            run=fake,
            sleep=lambda s: None,
            clock=lambda: float(next(clock)),
        )
        policy = Path(shutil.copytree(ZERO, tmp_path / f"policy{len(list(tmp_path.iterdir()))}"))
        _, tier_name, tier = "x", "full", suite.tiers["full"]
        spec = RunSpec(suite=suite, tier_name=tier_name, tier=tier, policy=policy, brain_image=image, out_root=tmp_path)
        return runner, spec, fake

    return make


def test_scored_run_records_provenance_and_eligibility(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
) -> None:
    runner, spec, _ = runner_for(image="ghcr.io/x/brain@sha256:" + "2" * 64)
    events: list[RunEvent] = []
    outcome = runner.run(runner.prepare(spec, on_event=events.append), on_event=events.append)
    assert outcome.status == "scored", outcome.reason
    result = outcome.result
    assert result is not None
    assert (result.score, result.metrics.successes, result.metrics.episodes) == (0.25, 2, 4)
    assert result.leaderboard_eligible, result.notes
    assert result.provenance.gpu == "NVIDIA RTX A6000"
    assert result.provenance.brain_comm_protocol == "1.0"
    assert any(e.kind == "progress" for e in events)
    eval_yaml = (outcome.run_dir / "config" / "eval.yaml").read_text()
    assert "num_episodes: 3" in eval_yaml
    assert result.suite.max_episode_steps == 600
    assert "benchmark_env_id: franka-tabletop-v2" in eval_yaml
    assert not (outcome.run_dir / "sockets").exists()


def test_every_caveat_is_a_note(runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]]) -> None:
    runner, spec, _ = runner_for(verified=False, labels="")
    spec = dataclasses.replace(spec, sandbox_env={"MALLOC_TRIM_THRESHOLD_": "1"})
    outcome = runner.run(runner.prepare(spec))
    assert outcome.result is not None
    notes = " ".join(outcome.result.notes)
    for expected in (
        "no ai.unidroid.brain-comm.protocol label", "not verified", "not pinned by digest",
        "--sandbox-env MALLOC_TRIM_THRESHOLD_",
    ):  # fmt: skip
        assert expected in notes
    assert "MALLOC_TRIM_THRESHOLD_: '1'" in (outcome.run_dir / "run.yaml").read_text()
    assert not outcome.result.leaderboard_eligible


@pytest.mark.parametrize(
    ("kwargs", "status", "reason"),
    [
        ({"brain": "dies"}, "policy_failed", "exited with code 1"),
        ({"brain": "oom"}, "policy_failed", "ran out of memory"),
        ({"brain": "silent"}, "policy_failed", "did not open its socket"),
        ({"brain": "extra"}, "policy_failed", "notes.txt"),
        ({"check": proc.Completed(1, '{"ok": false, "errors": ["missing agent.yaml"]}')}, "policy_failed", "missing"),
        ({"check": proc.Completed(124)}, "policy_failed", "did not finish"),
        ({"check": proc.Completed(125, "", "daemon down")}, "setup_failed", "docker could not run"),
        ({"sandbox": "gpu"}, "setup_failed", "sees no GPU"),
        ({"sandbox": "config"}, "setup_failed", "rejected the eval config"),
        ({"sandbox": "brain_died"}, "policy_failed", "exited with code 1"),
        ({"sandbox": "brain_timeout"}, "policy_failed", "longer than 120 s"),
        ({"sandbox": "brain_error"}, "policy_failed", "during the evaluation: actions shape (12, 1, 8)"),
        ({"sandbox": "bad_chunk"}, "policy_failed", "unusable action chunk: action chunk has shape (15, 1, 8)"),
        ({"sandbox": "timeout"}, "evaluation_failed", "did not finish within 29100 s"),
        ({"sandbox": "eval_timeout"}, "evaluation_failed", "did not finish within 28800 s"),
        ({"sandbox": "docker_failed"}, "setup_failed", "docker could not run the sandbox"),
        ({"sandbox": "no_result"}, "evaluation_failed", "ended without a result (exit 1)"),
    ],
)
def test_outcomes_are_classified(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
    kwargs: dict[str, Any],
    status: str,
    reason: str,
) -> None:
    runner, spec, fake = runner_for(**kwargs)
    outcome = runner.run(runner.prepare(spec))
    assert (outcome.status, outcome.result) == (status, None)
    assert reason in (outcome.reason or ""), outcome.reason
    assert json.loads((outcome.run_dir / "outcome.json").read_text())["status"] == status
    removed = [c[-1] for c in fake.calls if c[:3] == ["docker", "rm", "-f"]]
    assert any(name.startswith("ftbench-brain-") for name in removed)
    assert any(c[:2] == ["docker", "run"] and "chown" in c for c in fake.calls)


@pytest.mark.parametrize(
    ("kwargs", "kept"),
    [
        ({}, True),
        ({"sandbox": "brain_error"}, True),  # the policy's fault: the simulator ended on its own
        ({"sandbox": "no_result"}, False),
        ({"sandbox": "timeout"}, False),
        ({"sandbox": "eval_timeout"}, False),
        ({"sandbox": "gpu"}, False),  # Isaac Sim never ran, so there is nothing to call warm
    ],
)
def test_sim_cache_is_kept_unless_the_simulator_broke_off(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]], kwargs: dict[str, Any], kept: bool
) -> None:
    runner, spec, _ = runner_for(**kwargs)
    prepared = runner.prepare(spec)
    outcome = runner.run(prepared)
    cache = yaml.safe_load((outcome.run_dir / "run.yaml").read_text())["sim_cache"]
    assert cache["state"] == "cold"
    assert Path(cache["path"]).exists() == kept


def test_sim_cache_survives_a_run_that_never_reached_the_simulator(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]], tmp_path: Path
) -> None:
    states = []
    for i, kwargs in enumerate(({}, {"sandbox": "gpu"}, {"brain": "dies"}, {})):
        runner, spec, _ = runner_for(**kwargs)
        outcome = runner.run(runner.prepare(dataclasses.replace(spec, out_root=tmp_path / f"runs{i}")))
        states.append(yaml.safe_load((outcome.run_dir / "run.yaml").read_text())["sim_cache"]["state"])
    assert states == ["cold", "warm", "warm", "warm"]


def test_an_interrupted_run_drops_its_sim_cache(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
) -> None:
    runner, spec, _ = runner_for()

    def interrupt(*args: Any, **kwargs: Any) -> proc.Streamed:
        raise KeyboardInterrupt

    runner._stream_lines = interrupt
    prepared = runner.prepare(spec)
    with pytest.raises(KeyboardInterrupt):
        runner.run(prepared)
    assert not Path(yaml.safe_load((prepared.run_dir / "run.yaml").read_text())["sim_cache"]["path"]).exists()


def test_no_sim_cache_leaves_the_sandbox_as_it_was(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
) -> None:
    runner, spec, _ = runner_for()
    outcome = runner.run(runner.prepare(dataclasses.replace(spec, sim_cache=False)))
    assert yaml.safe_load((outcome.run_dir / "run.yaml").read_text())["sim_cache"] == {"state": "off", "path": None}
    assert not paths.sim_cache().exists()


def test_protocol_mismatch_is_refused_before_anything_runs(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
) -> None:
    runner, spec, _ = runner_for(labels="2.0")
    with pytest.raises(PolicyError, match=r"protocol 2\.0"):
        runner.prepare(spec)


def test_policy_horizon_shorter_than_the_suites_chunk_is_refused(
    runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]],
) -> None:
    runner, spec, _ = runner_for()
    agent = spec.policy / "agent.yaml"
    agent.write_text(agent.read_text().replace("horizon: 8", "horizon: 1"))
    with pytest.raises(PolicyError, match="open-loop chunks of 8") as exc:
        runner.prepare(spec)
    assert exc.value.hint is not None


def test_replicas_must_be_positive(runner_for: Callable[..., tuple[DockerRunner, RunSpec, FakeDocker]]) -> None:
    from dataclasses import replace

    runner, spec, _ = runner_for()
    with pytest.raises(SetupError, match="replicas"):
        runner.prepare(replace(spec, replicas=0))


def test_sandbox_progress_counts_scenes() -> None:
    progress = SandboxProgress(total_tasks=2)
    assert progress.feed("unrelated") is None
    stage = progress.feed("[sandbox] network: none")
    assert stage == RunEvent("stage", "network: none")
    events = [progress.feed("[INFO] scene a / all (8 envs)") for _ in range(3)]
    assert [e.done for e in events if e] == [1, 2, 2]  # never past the total
    plan = progress.feed(
        "[INFO] Isaac workers: 1 on GPU 0. Brain replicas: 1. 4 scene builds in 4 units for 60 episodes."
    )
    assert plan == RunEvent("stage", "Evaluating 60 episodes in 4 scene builds")
    assert progress.total == 4


def test_check_errors_prefers_brain_comm_json() -> None:
    done = proc.Completed(1, 'noise\n{"ok": false, "errors": ["a", "b"]}\n')
    assert _check_errors(done) == "a; b"
    assert _check_errors(proc.Completed(1, "", "boom\n")) == "boom"
    assert _check_errors(proc.Completed(2)) == "exit 2"
