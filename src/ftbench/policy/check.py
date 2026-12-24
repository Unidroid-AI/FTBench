# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench policy check``: everything about a policy that can be checked without the simulator.

1. The folder and ``agent.yaml`` (layout, entry, horizon against the suite's chunk).
2. The brain image (present or pulled, brain-comm protocol against the sandbox's).
3. ``brain-comm check`` in the image (weight hashes, the image's own hook), as ``ftbench run`` does.
4. The policy loads and opens its socket (load time).
5. A task-shaped probe (:mod:`ftbench.policy.probe`): shapes, NaNs, latency, determinism.

Containers run with the same isolation as ``ftbench run`` and are always removed.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ftbench.core import paths
from ftbench.core.errors import FTBenchError, PolicyError
from ftbench.core.models import Suite
from ftbench.policy.probe import PROBES, Finding, assess, client_script, observation_plan, parse_probe_output
from ftbench.policy.submission import PolicyInfo, read_policy
from ftbench.runner import commands
from ftbench.runner.base import EventSink, RunEvent
from ftbench.runner.commands import Isolation, Limits
from ftbench.runner.docker import CHECK_TIMEOUT_S, PROTOCOL_LABEL, DockerRunner, open_dir

PROBE_GRACE_S = 120


@dataclass
class CheckReport:
    policy: PolicyInfo | None = None
    findings: list[Finding] = field(default_factory=list)
    load_s: float | None = None
    brain_log: str = ""

    @property
    def ok(self) -> bool:
        return not any(f.level == "fail" for f in self.findings)

    def add(self, level: str, what: str, detail: str = "") -> None:
        self.findings.append(Finding(level, what, detail))


class PolicyChecker:
    def __init__(self, runner: DockerRunner | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.runner = runner or DockerRunner()
        self.docker = self.runner.docker
        self._clock = clock

    def check(
        self,
        policy_dir: Path,
        brain_image: str,
        *,
        suite: Suite,
        gpus: str = "all",
        limits: Limits | None = None,
        isolation: Isolation = "isolated",
        probe: bool = True,
        on_event: EventSink = lambda e: None,
    ) -> CheckReport:
        report = CheckReport()
        limits = limits or Limits()
        chunk = suite.eval_config.brain.open_loop_horizon

        on_event(RunEvent("stage", "Checking the policy folder"))
        try:
            policy = read_policy(policy_dir)
        except PolicyError as exc:
            report.add("fail", "policy folder", exc.message)
            return report
        report.policy = policy
        report.add("ok", "policy folder", f"{policy.name}: entry {policy.entry}, digest {policy.digest[:12]}")
        if policy.horizon < chunk:
            report.add("fail", "horizon", f"{policy.horizon} is shorter than {suite.id}'s open-loop chunk of {chunk}")
        else:
            report.add("ok", "horizon", f"{policy.horizon} (the suite executes chunks of {chunk})")

        on_event(RunEvent("stage", "Brain image"))
        try:
            if self.docker.image_id(brain_image) is None:
                if "@sha256:" in brain_image:
                    self.runner.images.pull(brain_image)
                else:
                    self.runner.pull_tag(brain_image)
        except FTBenchError as exc:
            report.add("fail", "brain image", exc.message)
            return report
        self._protocol(report, brain_image, suite)

        name = f"ftbench-check-{secrets.token_hex(4)}"
        sockets = open_dir(paths.home() / "tmp" / name)
        brain_cache = open_dir(paths.home() / "cache" / "brain" / policy.digest[:16])
        mounts = commands.Mounts(
            policy=str(policy.path), brain_cache=str(brain_cache), sockets=str(sockets),
            config="", out="", bundle="", evaluator="", task="",
        )  # fmt: skip
        try:
            if self._brain_comm_check(report, brain_image, mounts, limits, on_event):
                self._start_and_probe(
                    report, policy, brain_image, mounts, name, sockets, suite, gpus, limits, isolation, probe, on_event
                )
        finally:
            report.brain_log = self.docker.logs(name, 200)
            self.docker.remove(name)
            self.docker.run(commands.chown_cmd(brain_image, [str(brain_cache)], os.getuid(), os.getgid()), timeout=600)
            shutil.rmtree(sockets, ignore_errors=True)
        return report

    def _protocol(self, report: CheckReport, brain_image: str, suite: Suite) -> None:
        brain = self.docker.labels(brain_image).get(PROTOCOL_LABEL, "")
        sandbox = self.docker.labels(suite.sandbox.image).get(PROTOCOL_LABEL, "")
        if not brain:
            report.add("warn", "brain-comm protocol", f"the image has no {PROTOCOL_LABEL} label; unchecked")
        elif not sandbox:
            report.add("warn", "brain-comm protocol", f"{brain}; the sandbox image is not pulled, so unchecked")
        elif brain != sandbox:
            report.add("fail", "brain-comm protocol", f"the image speaks {brain}, the sandbox {sandbox}")
        else:
            report.add("ok", "brain-comm protocol", f"{brain}, the same as the sandbox")

    def _brain_comm_check(
        self, report: CheckReport, image: str, mounts: commands.Mounts, limits: Limits, on_event: EventSink
    ) -> bool:
        on_event(RunEvent("stage", "brain-comm check"))
        done = self.docker.run(commands.check_cmd(image, mounts, limits), timeout=CHECK_TIMEOUT_S)
        if done.ok:
            report.add("ok", "brain-comm check", "agent.yaml, weight hashes and the image's own check pass")
            return True
        lines = [ln for ln in (done.stdout + done.stderr).splitlines() if ln.strip()]
        report.add("fail", "brain-comm check", "\n".join(lines[-8:]) or f"exit code {done.returncode}")
        return False

    def _start_and_probe(
        self,
        report: CheckReport,
        policy: PolicyInfo,
        image: str,
        mounts: commands.Mounts,
        name: str,
        sockets: Path,
        suite: Suite,
        gpus: str,
        limits: Limits,
        isolation: Isolation,
        probe: bool,
        on_event: EventSink,
    ) -> None:
        brain_cfg = suite.eval_config.brain
        on_event(RunEvent("stage", "Starting the policy"))
        started = self.docker.run(
            commands.brain_cmd(
                name, image, mounts, socket_dir=brain_cfg.socket_dir, gpus=gpus, replicas=1, limits=limits,
                isolation=isolation,
            )
        )  # fmt: skip
        if not started.ok:
            report.add("fail", "policy start", started.stderr.strip()[-500:] or f"exit code {started.returncode}")
            return
        began = self._clock()
        try:
            self.runner.wait_for_sockets(name, sockets, 1, brain_cfg.connect_wait_s, on_event)
        except PolicyError as exc:
            report.add("fail", "policy start", exc.message)
            return
        report.load_s = self._clock() - began
        report.add("ok", "policy start", f"socket open after {report.load_s:.1f} s")
        if not probe:
            return
        spec = PROBES.get(suite.eval_config.task_name)
        if spec is None:
            report.add("warn", "probe", f"no probe observation is defined for {suite.eval_config.task_name}")
            return
        on_event(RunEvent("stage", "Probing with task-shaped observations"))
        plan = observation_plan(spec)
        plan.update(socket=f"{brain_cfg.socket_dir}/brain-0.sock", timeout_s=brain_cfg.step_timeout_s)
        script = sockets.parent / f"{name}-probe.py"
        script.write_text(client_script(), encoding="utf-8")
        script.chmod(0o644)
        try:
            done = self.docker.run(
                commands.probe_cmd(image, str(sockets), brain_cfg.socket_dir, str(script), json.dumps(plan)),
                timeout=2 * brain_cfg.step_timeout_s + PROBE_GRACE_S,
            )
        finally:
            script.unlink(missing_ok=True)
        result = parse_probe_output(done.stdout)
        if result is None:
            tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-6:])
            report.add("fail", "probe", f"the probe client did not report (exit {done.returncode}): {tail}")
            return
        report.findings += assess(
            result,
            horizon=policy.horizon,
            action_dim=policy.action_dim,
            chunk=brain_cfg.open_loop_horizon,
            step_timeout_s=brain_cfg.step_timeout_s,
        )
