# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Golden argv tests. A change here changes how policies are isolated: review it like a security change."""

from __future__ import annotations

import dataclasses

import pytest

from ftbench.core.models import ISAAC_SIM_CACHES
from ftbench.runner import commands

pytestmark = pytest.mark.unit

M = commands.Mounts(
    policy="/p", brain_cache="/c", sockets="/s", config="/cfg", out="/o", bundle="/b", evaluator="/e", task="/t"
)
L = commands.Limits()
HARDENED = [
    "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--memory", "16g", "--memory-swap", "16g", "--pids-limit", "4096",
    "--tmpfs", "/tmp:rw,nosuid,size=1g", "--tmpfs", "/root:rw,nosuid,size=256m",
]  # fmt: skip


def test_check_runs_isolated_and_read_only() -> None:
    assert commands.check_cmd("img", M, L) == [
        "docker", "run", "--rm", *HARDENED,
        "-v", "/p:/submission:ro", "-v", "/c:/cache",
        "img", "brain-comm", "check", "--submission", "/submission",
    ]  # fmt: skip


def test_brain_is_isolated_by_default() -> None:
    argv = commands.brain_cmd(
        "b1", "img", M, socket_dir="/run/brain", gpus="all", replicas=2, limits=L, isolation="isolated"
    )
    assert argv == [
        "docker", "run", "-d", "--name", "b1", "--gpus", "all", *HARDENED,
        "--log-opt", "max-size=20m", "--log-opt", "max-file=1",
        "-v", "/p:/submission:ro", "-v", "/s:/run/brain", "-v", "/c:/cache",
        "img", "brain-comm", "serve", "--replicas", "2", "--socket-dir", "/run/brain", "--submission", "/submission",
    ]  # fmt: skip


def test_trusted_brain_gets_the_host_network_and_a_writable_root() -> None:
    argv = commands.brain_cmd(
        "b1", "img", M, socket_dir="/run/brain", gpus="none", replicas=1, limits=L, isolation="trusted"
    )
    assert "--gpus" not in argv
    assert argv[argv.index("--network") + 1] == "host"
    assert "--read-only" not in argv
    assert "--cap-drop" in argv


def test_sandbox_mounts_pins_read_only() -> None:
    argv = commands.sandbox_cmd(
        "s1", "sbx", M, benchmark_id="bench-v2", socket_dir="/run/brain", gpus='"device=1"', eval_timeout_s=3600,
        limits=L,
    )  # fmt: skip
    assert argv == [
        "docker", "run", "--rm", "--name", "s1", "--network", "bridge", "--gpus", '"device=1"',
        "--cap-drop", "ALL", "--cap-add", "DAC_READ_SEARCH", "--security-opt", "no-new-privileges",
        "--memory", "32g", "--memory-swap", "32g", "--shm-size", "8g", "--pids-limit", "4096",
        "--log-opt", "max-size=20m", "--log-opt", "max-file=1",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=4g", "--tmpfs", "/var/tmp:rw,noexec,nosuid,size=1g",
        "-e", "ACCEPT_EULA=Y", "-e", "PRIVACY_CONSENT=Y", "-e", "NVIDIA_DRIVER_CAPABILITIES=all",
        "-e", "CUDA_MODULE_LOADING=LAZY",
        "-e", "UNIDROID_BENCHMARK_ID=bench-v2", "-e", "UNIDROID_EVAL_TIMEOUT=3600",
        "-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory", "-e", "GIT_CONFIG_VALUE_0=*",
        "-v", "/s:/run/brain", "-v", "/t:/src/task:ro", "-v", "/e:/src/eval:ro",
        "-v", "/b:/benchmark/bench-v2:ro", "-v", "/cfg:/config:ro", "-v", "/o:/out",
        "sbx",
    ]  # fmt: skip


def test_sandbox_extra_env_follows_ftbench_own() -> None:
    argv = commands.sandbox_cmd(
        "s1", "sbx", M, benchmark_id="b", socket_dir="/run/brain", gpus="all", eval_timeout_s=1, limits=L,
        env={"MALLOC_TRIM_THRESHOLD_": "1", "MALLOC_MMAP_THRESHOLD_": "2"},
    )  # fmt: skip
    start = argv.index("GIT_CONFIG_VALUE_0=*") + 1
    assert argv[start : start + 4] == ["-e", "MALLOC_TRIM_THRESHOLD_=1", "-e", "MALLOC_MMAP_THRESHOLD_=2"]
    assert argv[start + 4] == "-v"


def test_sim_cache_reaches_the_sandbox_and_never_the_policy() -> None:
    mounts = dataclasses.replace(M, sim_cache="/sim")
    argv = commands.sandbox_cmd(
        "s1", "sbx", mounts, benchmark_id="b", socket_dir="/run/brain", gpus="all", eval_timeout_s=1, limits=L,
        caches=ISAAC_SIM_CACHES,
    )  # fmt: skip
    assert argv[argv.index("/o:/out") + 1 :] == [
        "-v", "/sim/kit:/isaac-sim/kit/cache", "-v", "/sim/ov:/root/.cache/ov",
        "-v", "/sim/nvidia:/root/.cache/nvidia", "-v", "/sim/warp:/root/.cache/warp", "-v", "/sim/nv:/root/.nv",
        "sbx",
    ]  # fmt: skip
    brain = commands.brain_cmd(
        "b1", "img", mounts, socket_dir="/run/brain", gpus="all", replicas=1, limits=L, isolation="trusted"
    )
    assert not any("/sim" in part for part in [*brain, *commands.check_cmd("img", mounts, L)])


def test_open_cmd_changes_modes_not_owners() -> None:
    assert commands.open_cmd("sbx", "/sim") == [
        "docker", "run", "--rm", "--network", "none", "--entrypoint", "chmod",
        "-v", "/sim:/fix", "sbx", "-R", "a+rwX", "/fix",
    ]  # fmt: skip


def test_chown_gives_every_path_back() -> None:
    assert commands.chown_cmd("sbx", ["/o", "/c"], 1000, 1001) == [
        "docker", "run", "--rm", "--network", "none", "--entrypoint", "chown",
        "-v", "/o:/fix/0", "-v", "/c:/fix/1", "sbx", "-R", "1000:1001", "/fix/0", "/fix/1",
    ]  # fmt: skip
