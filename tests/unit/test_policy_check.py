# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench policy check`` decisions with a scripted ``docker``. The real thing runs in docs/smoke runs."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from ftbench.core import proc
from ftbench.core.models import Suite
from ftbench.policy.check import CheckReport, PolicyChecker
from ftbench.policy.probe import PROBE_MARK
from ftbench.policy.scaffold import init_policy
from ftbench.runner.docker import DockerRunner

pytestmark = pytest.mark.unit
IMAGE = "ftbench/brain-python:slim"


def _probe_line(**over: Any) -> str:
    call = {"seconds": 0.05, "shape": [2, 8, 8], "dtype": "float32", "finite": True, "min": -1.0, "max": 1.0}
    data = {"ok": True, "hello": {}, "calls": [call, call], "deterministic": True, "max_difference": 0.0, **over}
    return PROBE_MARK + json.dumps(data) + "\n"


class FakeDocker:
    """Answers the docker calls of the checker. Each attribute picks one behaviour."""

    def __init__(self) -> None:
        self.present = True
        self.brain_label = "1.0"
        self.check = proc.Completed(0, '{"ok": true}')
        self.brain = "serves"
        self.probe = proc.Completed(0, _probe_line())
        self.calls: list[list[str]] = []
        self.plan: dict[str, Any] | None = None
        self.script_seen = False

    def __call__(self, argv: Sequence[str], **kwargs: Any) -> proc.Completed:
        argv = list(argv)
        self.calls.append(argv)
        if argv[:3] == ["docker", "image", "inspect"]:
            if "{{.Id}}" in argv:
                return proc.Completed(0, "sha256:" + "1" * 64) if self.present else proc.Completed(1, "", "no such")
            sandbox = "sandbox" in argv[-1]
            label = "1.0" if sandbox else self.brain_label
            return proc.Completed(0, json.dumps({"ai.unidroid.brain-comm.protocol": label} if label else {}))
        if argv[:2] == ["docker", "pull"]:
            return proc.Completed(1, "", "denied")
        if argv[:2] == ["docker", "run"] and any(a.endswith(":/ftbench/probe_client.py:ro") for a in argv):
            self.plan = json.loads(argv[-1])
            script = next(a for a in argv if a.endswith(":/ftbench/probe_client.py:ro")).split(":")[0]
            self.script_seen = Path(script).is_file()
            return self.probe
        if argv[:2] == ["docker", "run"] and "check" in argv:
            return self.check
        if argv[:3] == ["docker", "run", "-d"]:
            sockets = Path(next(a for a in argv if a.endswith(":/run/brain")).rsplit(":", 1)[0])
            if self.brain == "serves":
                os.mknod(sockets / "brain-0.sock", stat.S_IFSOCK | 0o600)
            return proc.Completed(0, "id") if self.brain != "no_start" else proc.Completed(125, "", "bad flag")
        if argv[:2] == ["docker", "inspect"]:
            return proc.Completed(0, "running 0 false" if self.brain == "serves" else "exited 1 false")
        if argv[:2] == ["docker", "logs"]:
            return proc.Completed(0, "ImportError: no module named torch\n")
        return proc.Completed(0)


def _check(tmp_path: Path, suite: Suite, fake: FakeDocker, **kw: Any) -> CheckReport:
    folder = tmp_path / "p"
    if not folder.exists():
        init_policy(folder, "blank")
    runner = DockerRunner(run=fake, sleep=lambda s: None, clock=iter(range(10_000)).__next__)
    checker = PolicyChecker(runner, clock=iter(range(0, 10_000, 3)).__next__)
    return checker.check(folder, IMAGE, suite=suite, **kw)


def _levels(report: CheckReport) -> dict[str, str]:
    return {f.what: f.level for f in report.findings}


def test_a_good_policy_passes_every_check(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    report = _check(tmp_path, suite, fake)
    assert report.ok, report.findings
    assert list(_levels(report)) == [
        "policy folder", "horizon", "brain-comm protocol", "brain-comm check", "policy start",
        "probe observation", "action shape", "actions", "latency", "determinism",
    ]  # fmt: skip
    assert report.load_s == 3
    assert fake.script_seen
    assert fake.plan is not None
    assert fake.plan["cameras"]["cam_wrist"] == [720, 1280]  # the client applies the policy's request itself
    assert fake.plan["socket"] == "/run/brain/brain-0.sock"
    assert next(c for c in fake.calls if c[:2] == ["docker", "rm"])[:3] == ["docker", "rm", "-f"]
    assert not list((Path(os.environ["FTBENCH_HOME"]) / "tmp").iterdir())  # socket folder and script removed


def test_probe_container_is_isolated(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    _check(tmp_path, suite, fake)
    probe = next(c for c in fake.calls if "sh" in c and "--entrypoint" in c)
    for flag in ("--network", "--read-only", "--cap-drop"):
        assert flag in probe
    assert probe[probe.index("--network") + 1] == "none"


def test_short_horizon_and_protocol_mismatch_fail(tmp_path: Path, suite: Suite) -> None:
    folder = tmp_path / "p"
    init_policy(folder, "blank")
    (folder / "agent.yaml").write_text((folder / "agent.yaml").read_text().replace("horizon: 8", "horizon: 4"))
    fake = FakeDocker()
    fake.brain_label = "0.9"
    fake.probe = proc.Completed(0, _probe_line(calls=[{"seconds": 0.1, "shape": [2, 4, 8], "min": 0, "max": 0}]))
    levels = _levels(_check(tmp_path, suite, fake))
    assert levels["horizon"] == "fail"
    assert levels["brain-comm protocol"] == "fail"


def test_unlabelled_image_is_a_warning(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    fake.brain_label = ""
    report = _check(tmp_path, suite, fake)
    assert _levels(report)["brain-comm protocol"] == "warn"
    assert report.ok


def test_a_failed_brain_comm_check_stops_before_starting(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    fake.check = proc.Completed(1, "", "sha256 mismatch for weights/model.bin\n")
    report = _check(tmp_path, suite, fake)
    assert not report.ok
    assert "sha256 mismatch" in next(f.detail for f in report.findings if f.what == "brain-comm check")
    assert not any(c[:3] == ["docker", "run", "-d"] for c in fake.calls)


@pytest.mark.parametrize(("brain", "detail"), [("dies", "exited with code 1"), ("no_start", "bad flag")])
def test_a_policy_that_does_not_start_is_reported(tmp_path: Path, suite: Suite, brain: str, detail: str) -> None:
    fake = FakeDocker()
    fake.brain = brain
    report = _check(tmp_path, suite, fake)
    assert detail in next(f.detail for f in report.findings if f.what == "policy start")
    assert "ImportError" in report.brain_log


def test_probe_failures(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    fake.probe = proc.Completed(1, "", "python: not found\n")
    report = _check(tmp_path, suite, fake)
    assert "did not report" in next(f.detail for f in report.findings if f.what == "probe")
    fake.probe = proc.Completed(0, _probe_line(ok=False, error="KeyError: 'cam_exterior_left'"))
    report = _check(tmp_path, suite, fake)
    detail = next(f.detail for f in report.findings if f.what == "probe")
    assert "KeyError" in detail
    assert detail.startswith("KeyError")


def test_no_probe_and_unknown_tasks_skip_the_probe(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    report = _check(tmp_path, suite, fake, probe=False)
    assert "probe observation" not in _levels(report)
    assert fake.plan is None
    other = suite.model_copy(
        update={"eval_config": suite.eval_config.model_copy(update={"task_name": "Some-Other-Task-v0"})}
    )
    report = _check(tmp_path, other, fake)
    assert _levels(report)["probe"] == "warn"


def test_missing_image_that_cannot_be_pulled(tmp_path: Path, suite: Suite) -> None:
    fake = FakeDocker()
    fake.present = False
    report = _check(tmp_path, suite, fake)
    assert _levels(report)["brain image"] == "fail"
    assert not any(c[:2] == ["docker", "run"] for c in fake.calls)


def test_bad_folder_fails_first(tmp_path: Path, suite: Suite) -> None:
    (tmp_path / "p").mkdir()
    report = _check(tmp_path, suite, FakeDocker())
    assert [(f.what, f.level) for f in report.findings] == [("policy folder", "fail")]
