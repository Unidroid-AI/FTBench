# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench doctor``: check the machine before a long run, and say how to fix each problem.

A ``fail`` blocks a run; a ``warn`` may slow it down or limit it. Every check that is not ``ok`` has a hint.
All system access goes through the :class:`Probe`, so each check is unit-tested with a fake one.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ftbench.catalog import udcli
from ftbench.core import proc
from ftbench.core.models import Suite
from ftbench.runner.pins import Images, RepoCache

Status = Literal["ok", "warn", "fail"]
GB = 1024**3

# The simulators render cameras with RTX ray tracing. These data-centre GPUs have no RT cores.
NO_RT_CORES = ("A100", "A800", "A30", "H100", "H200", "H800", "B100", "B200", "GB200", "V100", "P100")
MIN_VRAM_GB = 24
MIN_RAM_GB = 32
DISK_MARGIN_GB = 10

DOCKER_INSTALL = "install Docker Engine: https://docs.docker.com/engine/install/"
TOOLKIT_INSTALL = (
    "install the NVIDIA Container Toolkit: "
    "https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html"
)


@dataclass(frozen=True)
class Finding:
    check: str
    status: Status
    detail: str
    hint: str | None = None


@dataclass
class Probe:
    """Everything doctor reads from the system. Tests replace the fields."""

    run: proc.Exec = proc.run
    which: Callable[[str], str | None] = shutil.which
    disk_free: Callable[[Path], int] = field(default=lambda p: shutil.disk_usage(p).free)
    meminfo: Path = Path("/proc/meminfo")
    api_key: Callable[[], str | None] = udcli.api_key


@dataclass(frozen=True)
class Gpu:
    name: str
    driver: str
    vram_gb: float

    @property
    def has_rt_cores(self) -> bool:
        upper = self.name.upper()
        return not any(re.search(rf"\b{model}\b", upper) for model in NO_RT_CORES)


def _gpus(probe: Probe) -> list[Gpu] | str:
    done = probe.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"])
    if done.returncode == proc.NOT_FOUND:
        return "nvidia-smi not found: no NVIDIA driver"
    if not done.ok:
        return f"nvidia-smi failed: {done.stderr.strip() or done.stdout.strip()}"
    gpus = []
    for line in done.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 3:
            try:
                gpus.append(Gpu(parts[0], parts[1], float(parts[2]) / 1024))
            except ValueError:
                continue
    return gpus or "nvidia-smi lists no GPU"


def check_gpu(probe: Probe) -> list[Finding]:
    gpus = _gpus(probe)
    if isinstance(gpus, str):
        return [Finding("gpu", "fail", gpus, "install the NVIDIA driver for your GPU")]
    names = ", ".join(f"{g.name} ({g.vram_gb:.0f} GB)" for g in gpus)
    usable = [g for g in gpus if g.has_rt_cores]
    findings: list[Finding] = []
    if not usable:
        findings.append(
            Finding("gpu", "fail", f"{names}: no RT cores", "the cameras need an RTX-class GPU (e.g. L40S, A6000)")
        )
        return findings
    if len(usable) < len(gpus):
        findings.append(Finding("gpu", "warn", f"{names}: only the RTX GPUs can run the sandbox", "pass --gpus"))
    else:
        findings.append(Finding("gpu", "ok", f"{names}; driver {gpus[0].driver}"))
    small = [g for g in usable if g.vram_gb < MIN_VRAM_GB]
    if small:
        findings.append(
            Finding(
                "vram",
                "warn",
                f"{', '.join(g.name for g in small)} has under {MIN_VRAM_GB} GB",
                "the sandbox and a VLA policy share the GPU; use a larger GPU or a smaller policy",
            )
        )
    return findings


def _version(text: str) -> tuple[int, ...]:
    parts = [int(part) for part in text.split(".") if part.isdigit()]
    return tuple([*parts, 0, 0, 0][:3])


def check_driver(probe: Probe, suite: Suite) -> list[Finding]:
    """Whether the suite's renderer accepts the GPU driver. The sandbox refuses to run with another one."""
    sandbox, gpus = suite.sandbox, _gpus(probe)
    if isinstance(gpus, str) or (sandbox.min_driver is None and not sandbox.blocked_drivers):
        return []
    driver = gpus[0].driver
    have = _version(driver)
    if sandbox.min_driver is not None and have < _version(sandbox.min_driver):
        problem = f"{driver} is too old: {suite.id} needs {sandbox.min_driver} or newer"
        return [Finding("driver", "fail", problem, "update the NVIDIA driver")]
    for blocked in sandbox.blocked_drivers:
        if _version(blocked.first) <= have < _version(blocked.below):
            problem = f"{driver} does not work with the renderer of {suite.id}"
            return [Finding("driver", "fail", problem, f"update the NVIDIA driver to {blocked.below} or newer")]
    return [Finding("driver", "ok", f"{driver} works with {suite.id}")]


def _docker_root(probe: Probe) -> Path | None:
    done = probe.run(["docker", "info", "--format", "{{.DockerRootDir}}"])
    root = done.stdout.strip()
    return Path(root) if done.ok and root else None


def check_docker(probe: Probe) -> list[Finding]:
    done = probe.run(["docker", "version", "--format", "{{.Server.Version}}"])
    if done.returncode == proc.NOT_FOUND:
        return [Finding("docker", "fail", "docker not found", DOCKER_INSTALL)]
    if not done.ok:
        detail = done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "the daemon is not reachable"
        hint = (
            "add your user to the docker group: sudo usermod -aG docker $USER, then log in again"
            if "permission denied" in detail.lower()
            else "start the Docker daemon: sudo systemctl start docker"
        )
        return [Finding("docker", "fail", detail, hint)]
    findings = [Finding("docker", "ok", f"Docker Engine {done.stdout.strip()}")]
    if probe.which("nvidia-container-cli") or probe.which("nvidia-ctk"):
        findings.append(Finding("nvidia-toolkit", "ok", "NVIDIA Container Toolkit installed"))
    else:
        findings.append(Finding("nvidia-toolkit", "fail", "containers cannot use the GPU", TOOLKIT_INSTALL))
    return findings


def check_memory(probe: Probe) -> list[Finding]:
    try:
        text = probe.meminfo.read_text(encoding="utf-8")
    except OSError:
        return [Finding("memory", "warn", "cannot read /proc/meminfo", "FTBench supports Linux only")]
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if rest.strip().endswith("kB"):
            values[key] = int(rest.split()[0]) * 1024
    total = values.get("MemTotal", 0) / GB
    available = values.get("MemAvailable", 0) / GB
    detail = f"{total:.0f} GB total, {available:.0f} GB available"
    if total < MIN_RAM_GB:
        return [
            Finding("memory", "warn", detail, f"the simulator needs about {MIN_RAM_GB} GB of RAM; close other work")
        ]
    return [Finding("memory", "ok", detail)]


def check_disk(probe: Probe, suite: Suite | None, hub_cache: Path) -> list[Finding]:
    root = _docker_root(probe)
    image_needed = 0
    if suite is not None and root is not None and not Images(probe.run).present(suite.sandbox.image):
        image_needed = suite.sandbox.image_gb
    bundle_needed = 0.0
    if suite is not None:
        cached = udcli.BenchHub(cache_dir=hub_cache).cached(suite.bundle.benchmark_id)
        if cached is None or cached.sha256 != suite.bundle.sha256:
            bundle_needed = 2 * suite.bundle.size_bytes / GB  # archive and unpacked copy, briefly together
    findings = []
    for label, path, need in (("disk (images)", root, image_needed), ("disk (bundles)", hub_cache, bundle_needed)):
        if path is None:
            continue
        probe_path = path if path.exists() else _existing_parent(path)
        free = probe.disk_free(probe_path) / GB
        required = need + DISK_MARGIN_GB
        detail = f"{free:.0f} GB free at {path}"
        if free < required:
            findings.append(Finding(label, "fail", f"{detail}; needs {required:.0f} GB", f"free up space on {path}"))
        else:
            findings.append(Finding(label, "ok", detail))
    return findings


def _existing_parent(path: Path) -> Path:
    for parent in path.parents:
        if parent.exists():
            return parent
    return Path(os.sep)


def check_account(probe: Probe) -> list[Finding]:
    if probe.api_key():
        return [Finding("benchhub", "ok", "API key found")]
    return [
        Finding(
            "benchhub",
            "warn",
            "no API key: BenchHub downloads are off (local bundles still work)",
            udcli.LOGIN_HINT,
        )
    ]


def check_suite(probe: Probe, suite: Suite, hub_cache: Path, repo_root: Path | None) -> list[Finding]:
    missing = []
    cached = udcli.BenchHub(cache_dir=hub_cache).cached(suite.bundle.benchmark_id)
    if cached is None or cached.sha256 != suite.bundle.sha256:
        missing.append(f"bundle {suite.bundle.benchmark_id}")
    repos = RepoCache(repo_root, probe.run)
    missing += [pin.name for pin in (suite.evaluator, suite.task) if not repos.is_ready(pin)]
    if not Images(probe.run).present(suite.sandbox.image):
        missing.append("sandbox image")
    if missing:
        return [Finding(suite.id, "warn", f"not pulled yet: {', '.join(missing)}", f"run `ftbench pull {suite.id}`")]
    return [Finding(suite.id, "ok", "bundle, repositories and sandbox image are ready")]


def run_checks(
    suite: Suite | None = None,
    *,
    probe: Probe | None = None,
    hub_cache: Path | None = None,
    repo_root: Path | None = None,
) -> list[Finding]:
    probe = probe or Probe()
    cache = hub_cache or udcli.BenchHub().cache_dir
    drivers = check_driver(probe, suite) if suite is not None else []
    findings = [*check_gpu(probe), *drivers, *check_docker(probe), *check_memory(probe)]
    docker_ok = all(f.status == "ok" for f in findings if f.check == "docker")
    findings += check_disk(probe, suite, cache)
    findings += check_account(probe)
    if suite is not None and docker_ok:
        findings += check_suite(probe, suite, cache, repo_root)
    return findings
