# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``docker run`` argument lists for the brain check, the brain and the sandbox. Pure functions, golden-tested.

They follow the Unidroid validator's container split (unidroid-subnet ``engine/runtime.py``), so a policy that
runs here runs the same way in a Unidroid challenge:

* the **brain** (your policy) runs with no network, a read-only root, all capabilities dropped and memory and
  process caps. It sees only the policy folder (read-only), a cache and the socket directory;
* the **sandbox** (Isaac Sim + isaac-eval) gets the pinned bundle, evaluator and task read-only, the eval config,
  an output folder and the socket directory. It may also get a folder that keeps Isaac Sim's caches between runs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Isolation = Literal["isolated", "trusted"]


@dataclass(frozen=True)
class Limits:
    """Container resource caps. Containers run outside any systemd scope, so these are the real memory limits."""

    brain_memory: str = "16g"
    brain_pids: int = 4096
    sandbox_memory: str = "32g"
    sandbox_shm: str = "8g"
    sandbox_pids: int = 4096


@dataclass(frozen=True)
class Mounts:
    """Host paths mounted into the containers."""

    policy: str
    brain_cache: str
    sockets: str
    config: str
    out: str
    bundle: str
    evaluator: str
    task: str
    sim_cache: str | None = None
    """Holds one folder per entry of :data:`SIM_CACHE_DIRS`. Only the sandbox gets it."""


SIM_CACHE_DIRS = {
    "kit": "/isaac-sim/kit/cache",  # cooked collision shapes and textures, RTX shaders
    "ov": "/root/.cache/ov",
    "nvidia": "/root/.cache/nvidia",  # GL and Vulkan pipelines
    "warp": "/root/.cache/warp",  # compiled Warp kernels
    "nv": "/root/.nv",  # CUDA kernels
}
"""Folder in ``Mounts.sim_cache`` -> where Isaac Sim keeps that cache in the sandbox image."""


def _gpu_flags(gpus: str) -> list[str]:
    gpus = gpus.strip()
    return [] if not gpus or gpus.lower() == "none" else ["--gpus", gpus]


def _brain_hardening(limits: Limits, isolation: Isolation) -> list[str]:
    network = ["--network", "none", "--read-only"] if isolation == "isolated" else ["--network", "host"]
    return [
        *network,
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--memory", limits.brain_memory,
        "--memory-swap", limits.brain_memory,
        "--pids-limit", str(limits.brain_pids),
        "--tmpfs", "/tmp:rw,nosuid,size=1g",
        "--tmpfs", "/root:rw,nosuid,size=256m",
    ]  # fmt: skip


def check_cmd(image: str, mounts: Mounts, limits: Limits) -> list[str]:
    """``brain-comm check``: agent.yaml schema, weight hashes, layout and the image's own check hook."""
    return [
        "docker", "run", "--rm",
        *_brain_hardening(limits, "isolated"),
        "-v", f"{mounts.policy}:/submission:ro",
        "-v", f"{mounts.brain_cache}:/cache",
        image, "brain-comm", "check", "--submission", "/submission",
    ]  # fmt: skip


def brain_cmd(
    name: str,
    image: str,
    mounts: Mounts,
    *,
    socket_dir: str,
    gpus: str,
    replicas: int,
    limits: Limits,
    isolation: Isolation,
) -> list[str]:
    """Start the brain detached. It serves ``brain-<i>.sock`` for i in ``range(replicas)`` in ``socket_dir``."""
    return [
        "docker", "run", "-d", "--name", name,
        *_gpu_flags(gpus),
        *_brain_hardening(limits, isolation),
        "--log-opt", "max-size=20m", "--log-opt", "max-file=1",
        "-v", f"{mounts.policy}:/submission:ro",
        "-v", f"{mounts.sockets}:{socket_dir}",
        "-v", f"{mounts.brain_cache}:/cache",
        image, "brain-comm", "serve", "--replicas", str(replicas),
        "--socket-dir", socket_dir, "--submission", "/submission",
    ]  # fmt: skip


def sandbox_cmd(
    name: str,
    image: str,
    mounts: Mounts,
    *,
    benchmark_id: str,
    socket_dir: str,
    gpus: str,
    eval_timeout_s: int,
    limits: Limits,
    network: str = "bridge",
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Run the sandbox attached (its output is the run's live log). Its entrypoint runs isaac-eval.

    The sandbox has a network (``bridge``) because Isaac Sim fetches a few assets by URL. The policy never does.
    ``env`` adds variables (``ftbench run --sandbox-env``) after FTBench's own.
    """
    extra = [part for key, value in (env or {}).items() for part in ("-e", f"{key}={value}")]
    caches = SIM_CACHE_DIRS.items() if mounts.sim_cache else ()
    cache_mounts = [part for name, target in caches for part in ("-v", f"{mounts.sim_cache}/{name}:{target}")]
    return [
        "docker", "run", "--rm", "--name", name, "--network", network,
        *_gpu_flags(gpus),
        "--cap-drop", "ALL", "--cap-add", "DAC_READ_SEARCH", "--security-opt", "no-new-privileges",
        "--memory", limits.sandbox_memory, "--memory-swap", limits.sandbox_memory,
        "--shm-size", limits.sandbox_shm, "--pids-limit", str(limits.sandbox_pids),
        "--log-opt", "max-size=20m", "--log-opt", "max-file=1",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=4g", "--tmpfs", "/var/tmp:rw,noexec,nosuid,size=1g",
        "-e", "ACCEPT_EULA=Y", "-e", "PRIVACY_CONSENT=Y", "-e", "NVIDIA_DRIVER_CAPABILITIES=all",
        "-e", "CUDA_MODULE_LOADING=LAZY",
        "-e", f"UNIDROID_BENCHMARK_ID={benchmark_id}", "-e", f"UNIDROID_EVAL_TIMEOUT={eval_timeout_s}",
        "-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory", "-e", "GIT_CONFIG_VALUE_0=*",
        *extra,
        "-v", f"{mounts.sockets}:{socket_dir}",
        "-v", f"{mounts.task}:/src/task:ro", "-v", f"{mounts.evaluator}:/src/eval:ro",
        "-v", f"{mounts.bundle}:/benchmark/{benchmark_id}:ro",
        "-v", f"{mounts.config}:/config:ro", "-v", f"{mounts.out}:/out",
        *cache_mounts,
        image,
    ]  # fmt: skip


SANDBOX_OWN_ENV = frozenset({
    "ACCEPT_EULA", "PRIVACY_CONSENT", "NVIDIA_DRIVER_CAPABILITIES", "CUDA_MODULE_LOADING", "UNIDROID_BENCHMARK_ID",
    "UNIDROID_EVAL_TIMEOUT", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0",
})  # fmt: skip
"""Variables :func:`sandbox_cmd` sets itself; ``--sandbox-env`` may not change them."""


def chown_cmd(image: str, paths: list[str], uid: int, gid: int) -> list[str]:
    """Give files the containers wrote as root back to the user, so the run folder can be moved or deleted."""
    mounts = [part for i, path in enumerate(paths) for part in ("-v", f"{path}:/fix/{i}")]
    return [
        "docker", "run", "--rm", "--network", "none", "--entrypoint", "chown",
        *mounts, image, "-R", f"{uid}:{gid}", *(f"/fix/{i}" for i in range(len(paths))),
    ]  # fmt: skip


def open_cmd(image: str, path: str) -> list[str]:
    """Make files the sandbox wrote as root writable for everyone, for a folder later runs and the user share.

    Not :func:`chown_cmd`: the next sandbox is root without capabilities, so it could not write to the user's files.
    """
    return [
        "docker", "run", "--rm", "--network", "none", "--entrypoint", "chmod",
        "-v", f"{path}:/fix", image, "-R", "a+rwX", "/fix",
    ]  # fmt: skip


def probe_cmd(image: str, sockets: str, socket_dir: str, script: str, plan_json: str) -> list[str]:
    """Run ``policy/data/probe_client.py`` in the brain image (for its brain-comm and numpy), next to a live brain.

    No network, read-only, no capabilities: it only talks to the socket.
    """
    launcher = 'exec "$(command -v python3 || command -v python)" /ftbench/probe_client.py "$1"'
    return [
        "docker", "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "-v", f"{sockets}:{socket_dir}", "-v", f"{script}:/ftbench/probe_client.py:ro",
        "--entrypoint", "sh", image, "-c", launcher, "probe", plan_json,
    ]  # fmt: skip
