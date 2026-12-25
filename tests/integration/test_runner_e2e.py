# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""DockerRunner end to end with real containers: the policy runs in brain-minimal, the simulator is a fake sandbox.

Needs Docker, no GPU and no Isaac Sim. The images are built once per session (about 20 s the first time).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ftbench.core import paths
from ftbench.core.models import RepoPin, SandboxPin, Suite, Tier
from ftbench.runner.base import RunOutcome, RunSpec
from ftbench.runner.commands import Limits
from ftbench.runner.docker import DockerRunner

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
BRAIN_IMAGE = "ftbench/brain-minimal:dev"
SANDBOX_IMAGE = "ftbench-test/fake-sandbox:dev"


def _docker_ok() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(scope="session", autouse=True)
def images() -> None:
    if not _docker_ok():
        pytest.skip("Docker is not available")
    for tag, context in (
        (BRAIN_IMAGE, ROOT / "images" / "brain-minimal"),
        (SANDBOX_IMAGE, Path(__file__).parent / "fake_sandbox"),
    ):
        subprocess.run(["docker", "build", "-q", "-t", tag, str(context)], check=True, capture_output=True)


class LocalImages:
    """Test images are built locally, so they have no registry digest to check."""

    def pull(self, ref: str) -> bool:
        return False


class FakeRepos:
    def __init__(self, root: Path) -> None:
        self.root = root

    def fetch(self, pin: RepoPin) -> Path:
        path = self.root / pin.name
        path.mkdir(parents=True, exist_ok=True)
        return path


@pytest.fixture
def policy(tmp_path: Path) -> Callable[..., Path]:
    """A copy of examples/zero_policy, optionally with brain/zero.py replaced."""

    def make(body: str | None = None, agent: dict[str, Any] | None = None) -> Path:
        folder = tmp_path / "policy"
        shutil.copytree(ROOT / "examples" / "zero_policy", folder)
        if body is not None:
            (folder / "brain" / "zero.py").write_text(body)
        if agent is not None:
            import yaml

            data = yaml.safe_load((folder / "agent.yaml").read_text())
            data.update(agent)
            (folder / "agent.yaml").write_text(yaml.safe_dump(data))
        return folder

    return make


def _run(
    tmp_path: Path,
    suite: Suite,
    policy_dir: Path,
    make_bundle: Callable[..., Path],
    *,
    mode: str,
    successes: int = 0,
    timeout_s: int = 600,
    connect_wait_s: float = 60,
    grace_s: float = 30,
) -> RunOutcome:
    bundle = make_bundle("bundle", bundle_id="franka-tabletop-v2")
    (bundle / "fake.json").write_text(json.dumps({"mode": mode, "successes": successes}))
    brain = suite.eval_config.brain.model_copy(update={"connect_wait_s": connect_wait_s})
    test_suite = suite.model_copy(
        update={
            "sandbox": SandboxPin.model_construct(image=SANDBOX_IMAGE),
            "eval_config": suite.eval_config.model_copy(update={"brain": brain}),
        }
    )
    tier = Tier.model_construct(description="", num_episodes=2, timeout_s=timeout_s, leaderboard=True)
    spec = RunSpec(
        suite=test_suite,
        tier_name="full",
        tier=tier,
        policy=policy_dir,
        brain_image=BRAIN_IMAGE,
        out_root=tmp_path / "runs",
        bundle=bundle,
        gpus="none",
        limits=Limits(brain_memory="1g", sandbox_memory="1g", sandbox_shm="64m"),
    )
    runner = DockerRunner(images=LocalImages(), repos=FakeRepos(tmp_path / "repos"), grace_s=grace_s)  # type: ignore[arg-type]
    prepared = runner.prepare(spec)
    outcome = runner.run(prepared)
    leftovers = subprocess.run(
        ["docker", "ps", "-a", "--filter", f"name=ftbench-.*-{prepared.run_id}", "--format", "{{.Names}}"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    assert leftovers == "", f"containers left behind: {leftovers}"
    return outcome


def test_scored_run_writes_a_valid_result(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    outcome = _run(tmp_path, suite, policy(), make_bundle, mode="scored", successes=3)
    assert outcome.status == "scored", outcome.reason
    result = outcome.result
    assert result is not None
    assert (result.metrics.episodes, result.metrics.successes) == (12, 3)
    assert result.score == pytest.approx(0.2)
    assert result.axes is not None
    assert set(result.axes["by_axis"]["skill"]) == {"pick", "place"}
    assert not result.leaderboard_eligible  # local bundle and an unpinned brain image
    saved = json.loads((outcome.run_dir / "ftbench-result.json").read_text())
    assert saved["schema"] == "ftbench.result/1"
    out_file = outcome.run_dir / "out" / "evaluation_result.json"
    assert out_file.stat().st_uid == os.getuid(), "files the containers wrote are given back to the user"
    assert (outcome.run_dir / "logs" / "sandbox.log").read_text().count("[sandbox]") >= 2
    assert json.loads((outcome.run_dir / "outcome.json").read_text())["status"] == "scored"


def test_sim_cache_survives_the_container_and_goes_when_the_run_breaks_off(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    folder = policy()

    def run(mode: str) -> str:
        shutil.rmtree(tmp_path / "bundle", ignore_errors=True)
        outcome = _run(tmp_path / "x", suite, folder, make_bundle, mode=mode)
        log = (outcome.run_dir / "logs" / "sandbox.log").read_text()
        assert not list(outcome.run_dir.rglob("shape"))
        return log.partition("[sandbox] cache: ")[2][:4]

    assert [run("scored"), run("scored")] == ["cold", "warm"]  # the second container could write to the first one's
    (cache,) = (p for p in paths.sim_cache().iterdir() if p.is_dir())
    assert (cache / "kit" / "sub" / "shader").read_text() == "xx"  # and the user can read them
    assert run("no_result") == "warm"
    assert not cache.exists()
    assert run("scored") == "cold"


def test_policy_that_crashes_on_load_is_the_policys_failure(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    crash = (
        "from brain_comm.brain import Brain\n"
        "class ZeroBrain(Brain):\n"
        "    def setup(self, device, weights_dir, config):\n"
        "        raise RuntimeError('weights are corrupt')\n"
        "    def begin_episode(self, *a): pass\n"
        "    def act(self, obs, step): pass\n"
    )
    outcome = _run(tmp_path, suite, policy(crash), make_bundle, mode="scored")
    assert outcome.status == "policy_failed"
    assert "exited with code" in (outcome.reason or "")
    assert "weights are corrupt" in (outcome.run_dir / "logs" / "brain.log").read_text()


def test_policy_that_never_opens_its_socket_times_out(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    slow = (
        "import time\nfrom brain_comm.brain import Brain\n"
        "class ZeroBrain(Brain):\n"
        "    def setup(self, device, weights_dir, config):\n"
        "        time.sleep(120)\n"
        "    def begin_episode(self, *a): pass\n"
        "    def act(self, obs, step): pass\n"
    )
    outcome = _run(tmp_path, suite, policy(slow), make_bundle, mode="scored", connect_wait_s=3)
    assert outcome.status == "policy_failed"
    assert "did not open its socket within 3 s" in (outcome.reason or "")


def test_failed_brain_comm_check_names_the_problem(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    folder = policy(agent={"weights": {"model.bin": "0" * 64}})
    outcome = _run(tmp_path, suite, folder, make_bundle, mode="scored")
    assert outcome.status == "policy_failed"
    assert "weights file listed in agent.yaml is missing: model.bin" in (outcome.reason or "")


def test_policy_chunk_shorter_than_the_suite_needs_fails_in_the_sandbox(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    # agent.yaml claims horizon 8 (so prepare() accepts it), but act() returns chunks of 1.
    body = (ROOT / "examples" / "zero_policy" / "brain" / "zero.py").read_text()
    short = body.replace('self.horizon = int(config["horizon"])', "self.horizon = 1")
    assert short != body
    outcome = _run(tmp_path, suite, policy(short), make_bundle, mode="scored")
    assert outcome.status == "policy_failed"
    assert "actions shape (12, 1, 8) != [num_envs, 8, 8]" in (outcome.reason or "")  # brain-comm's own check


@pytest.mark.parametrize(
    ("mode", "status", "reason"),
    [
        ("install", "setup_failed", "could not install"),
        ("no_result", "evaluation_failed", "ended without a result"),
        ("brain_timeout", "policy_failed", "longer than 120 s"),
    ],
)
def test_sandbox_outcomes_are_classified(
    tmp_path: Path,
    suite: Suite,
    policy: Callable[..., Path],
    make_bundle: Callable[..., Path],
    mode: str,
    status: str,
    reason: str,
) -> None:
    outcome = _run(tmp_path, suite, policy(), make_bundle, mode=mode)
    assert outcome.status == status
    assert reason in (outcome.reason or "")


def test_sandbox_that_hangs_is_stopped_at_the_timeout(
    tmp_path: Path, suite: Suite, policy: Callable[..., Path], make_bundle: Callable[..., Path]
) -> None:
    outcome = _run(tmp_path, suite, policy(), make_bundle, mode="hang", timeout_s=1, grace_s=4)
    assert outcome.status == "evaluation_failed"
    assert "did not finish within 5 s" in (outcome.reason or "")


@pytest.mark.parametrize("example", ["zero_policy", "hold_policy"])
def test_example_policies_pass_brain_comm_check(tmp_path: Path, example: str) -> None:
    done = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--read-only",
         "-v", f"{ROOT / 'examples' / example}:/submission:ro", "-v", f"{tmp_path}:/cache",
         BRAIN_IMAGE, "brain-comm", "check", "--submission", "/submission"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"ok": True}
