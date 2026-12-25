# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from ftbench import doctor
from ftbench.catalog import udcli
from ftbench.core import proc
from ftbench.core.models import BlockedDrivers, Suite
from ftbench.doctor import Finding, Gpu, Probe, run_checks

pytestmark = pytest.mark.unit
GB = 1024**3

A6000 = "NVIDIA RTX A6000, 595.99.02, 49140"


class FakeSystem:
    def __init__(
        self,
        tmp_path: Path,
        *,
        gpus: str | None = A6000,
        docker: proc.Completed | None = None,
        toolkit: bool = True,
        mem_gb: int = 64,
        free_gb: int = 500,
        key: str | None = "unidroid_x",
        image_present: bool = True,
    ) -> None:
        self.gpus = gpus
        self.docker = docker or proc.Completed(0, "29.1.3")
        self.toolkit = toolkit
        self.free_gb = free_gb
        self.key = key
        self.image_present = image_present
        self.meminfo = tmp_path / "meminfo"
        self.meminfo.write_text(f"MemTotal: {mem_gb * 1024 * 1024} kB\nMemAvailable: {mem_gb * 1024 * 512} kB\n")
        self.docker_root = tmp_path / "docker"
        self.docker_root.mkdir()

    def run(self, argv: Sequence[str], **kwargs: Any) -> proc.Completed:
        if argv[0] == "nvidia-smi":
            return proc.Completed(proc.NOT_FOUND) if self.gpus is None else proc.Completed(0, self.gpus)
        if argv[:2] == ["docker", "version"]:
            return self.docker
        if argv[:2] == ["docker", "info"]:
            return proc.Completed(0, str(self.docker_root)) if self.docker.ok else self.docker
        if argv[:3] == ["docker", "image", "inspect"]:
            if not self.image_present:
                return proc.Completed(1)
            return proc.Completed(0, json.dumps([argv[-1]]))
        if argv[0] == "git":
            return proc.Completed(128, "", "not a git repository")
        raise AssertionError(f"unexpected command {argv}")

    def probe(self) -> Probe:
        return Probe(
            run=self.run,
            which=lambda name: f"/usr/bin/{name}" if self.toolkit else None,
            disk_free=lambda path: self.free_gb * GB,
            meminfo=self.meminfo,
            api_key=lambda: self.key,
        )


def _by_check(findings: list[Finding]) -> dict[str, Finding]:
    return {f.check: f for f in findings}


def test_healthy_machine_without_a_suite_is_all_ok(tmp_path: Path) -> None:
    findings = run_checks(probe=FakeSystem(tmp_path).probe(), hub_cache=tmp_path / "cache")
    assert all(f.status == "ok" for f in findings), findings
    assert {"gpu", "docker", "nvidia-toolkit", "memory", "disk (images)", "disk (bundles)", "benchhub"} == {
        f.check for f in findings
    }


def test_suite_not_pulled_is_a_warning_with_the_pull_command(tmp_path: Path, suite: Suite) -> None:
    findings = _by_check(
        run_checks(suite, probe=FakeSystem(tmp_path).probe(), hub_cache=tmp_path / "cache", repo_root=tmp_path)
    )
    assert findings[suite.id].status == "warn"
    assert "bundle franka-tabletop-v2" in findings[suite.id].detail
    assert findings[suite.id].hint == f"run `ftbench pull {suite.id}`"


@pytest.mark.parametrize(
    ("gpus", "status", "check"),
    [
        (None, "fail", "gpu"),
        ("NVIDIA A100-SXM4-80GB, 550.1, 81920", "fail", "gpu"),
        ("NVIDIA H100 PCIe, 550.1, 81920\n" + A6000, "warn", "gpu"),
        ("NVIDIA GeForce RTX 4070, 550.1, 12288", "warn", "vram"),
    ],
)
def test_gpu_checks(tmp_path: Path, gpus: str | None, status: str, check: str) -> None:
    findings = _by_check(doctor.check_gpu(FakeSystem(tmp_path, gpus=gpus).probe()))
    assert findings[check].status == status
    assert findings[check].hint


@pytest.mark.parametrize(
    ("name", "rt"),
    [("NVIDIA RTX A3000 Laptop GPU", True), ("NVIDIA A30", False), ("NVIDIA L40S", True), ("NVIDIA GH200", True)],
)
def test_rt_core_detection_matches_whole_model_names(name: str, rt: bool) -> None:
    assert Gpu(name, "1", 24).has_rt_cores is rt


@pytest.mark.parametrize(
    ("driver", "status"),
    [("570.211.01", "fail"), ("580.95.05", "ok"), ("595.45.04", "fail"), ("595.58.03", "ok"), ("600.10", "ok")],
)
def test_a_suite_names_the_drivers_its_renderer_accepts(tmp_path: Path, suite: Suite, driver: str, status: str) -> None:
    probe = FakeSystem(tmp_path, gpus=f"NVIDIA L40S, {driver}, 49140").probe()
    assert doctor.check_driver(probe, suite) == []  # tabletop-v1 names none
    blocked = BlockedDrivers(first="595.0", below="595.58.03")
    sandbox = suite.sandbox.model_copy(update={"min_driver": "580.95.05", "blocked_drivers": (blocked,)})
    (finding,) = doctor.check_driver(probe, suite.model_copy(update={"sandbox": sandbox}))
    assert (finding.check, finding.status) == ("driver", status)
    assert (finding.hint is None) is (status == "ok")


@pytest.mark.parametrize(
    ("docker", "hint"),
    [
        (proc.Completed(proc.NOT_FOUND), "install Docker"),
        (proc.Completed(1, "", "permission denied while trying to connect"), "docker group"),
        (proc.Completed(1, "", "Cannot connect to the Docker daemon"), "systemctl start docker"),
    ],
)
def test_docker_problems_have_specific_fixes(tmp_path: Path, docker: proc.Completed, hint: str) -> None:
    findings = _by_check(doctor.check_docker(FakeSystem(tmp_path, docker=docker).probe()))
    assert findings["docker"].status == "fail"
    assert findings["docker"].hint is not None
    assert hint in findings["docker"].hint


def test_missing_container_toolkit_fails(tmp_path: Path) -> None:
    findings = _by_check(doctor.check_docker(FakeSystem(tmp_path, toolkit=False).probe()))
    assert findings["nvidia-toolkit"].status == "fail"


def test_low_memory_warns_and_unreadable_meminfo_warns(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path, mem_gb=16)
    assert doctor.check_memory(system.probe())[0].status == "warn"
    system.meminfo.unlink()
    assert doctor.check_memory(system.probe())[0].hint == "FTBench supports Linux only"


def test_disk_needs_room_for_the_image_and_bundle(tmp_path: Path, suite: Suite) -> None:
    system = FakeSystem(tmp_path, free_gb=40, image_present=False)
    findings = _by_check(doctor.check_disk(system.probe(), suite, tmp_path / "missing" / "cache"))
    assert findings["disk (images)"].status == "fail"  # 60 GB image + margin
    assert findings["disk (bundles)"].status == "ok"  # 2.4 GB bundle + margin


def test_missing_api_key_is_only_a_warning(tmp_path: Path) -> None:
    finding = doctor.check_account(FakeSystem(tmp_path, key=None).probe())[0]
    assert (finding.status, finding.hint) == ("warn", udcli.LOGIN_HINT)


def test_suite_checks_are_skipped_when_docker_is_down(tmp_path: Path, suite: Suite) -> None:
    system = FakeSystem(tmp_path, docker=proc.Completed(1, "", "Cannot connect"))
    checks = {f.check for f in run_checks(suite, probe=system.probe(), hub_cache=tmp_path)}
    assert suite.id not in checks
    assert "disk (images)" not in checks
