# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Task-shaped observations for ``ftbench policy check``, and what the probe's answer means.

The probe sends a policy what the simulator would (camera frames, robot state, an instruction) a few seconds
after the policy loads, instead of after the simulator's 5 to 15 minute start. It catches wrong observation keys,
wrong action shapes, NaNs and slow first calls early. It cannot judge whether the actions are any good.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources
from typing import Any

PROBE_MARK = "FTBENCH_PROBE "
PROBE_ENVS = 2
"""Two envs, so batching code is exercised."""


@dataclass(frozen=True)
class ProbeSpec:
    """The observation a task sends to the brain each step."""

    cameras: dict[str, tuple[int, int]]
    """Camera name to native (height, width). Frames are uint8, shape [N, H, W, 3]."""
    state: dict[str, int]
    """State name to width. Float32, shape [N, width]."""
    instruction: str
    fixed: dict[str, list[float]] = field(default_factory=dict)
    """State entries given a realistic value instead of noise, e.g. a home joint configuration."""


PROBES: dict[str, ProbeSpec] = {
    # task-franka-tabletop: core/sensors.py (720x1280 cameras), env_cfg.py (observation terms).
    "Unidroid-FrankaTabletop-Envhub-Play-v0": ProbeSpec(
        cameras={"cam_exterior_left": (720, 1280), "cam_exterior_right": (720, 1280), "cam_wrist": (720, 1280)},
        state={"joint_pos": 7, "gripper_pos": 1, "eef_pose": 7},
        instruction="Pick up the red block and put it in the bowl.",
        fixed={"joint_pos": [0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785], "gripper_pos": [0.0]},
    ),
}


def client_script() -> str:
    return resources.files("ftbench.policy").joinpath("data/probe_client.py").read_text(encoding="utf-8")


def observation_plan(spec: ProbeSpec) -> dict[str, Any]:
    """What the probe client needs: every camera at its native size (the client applies the policy's own
    request from ``hello``, as the simulator does), the state entries, and an instruction."""
    return {
        "cameras": {name: list(hw) for name, hw in spec.cameras.items()},
        "state": dict(spec.state),
        "fixed": dict(spec.fixed),
        "instruction": spec.instruction,
        "envs": PROBE_ENVS,
    }


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    error: str | None
    hello: dict[str, Any] | None
    calls: list[dict[str, Any]]
    deterministic: bool | None
    max_difference: float | None
    sent: dict[str, list[int]] | None = None
    """Observation name to per-env shape, as sent (None when the probe failed before sending)."""

    @property
    def first_call_s(self) -> float | None:
        return self.calls[0]["seconds"] if self.calls else None

    @property
    def later_call_s(self) -> float | None:
        return self.calls[-1]["seconds"] if len(self.calls) > 1 else None


def parse_probe_output(stdout: str) -> ProbeResult | None:
    """The probe's JSON line, or None when it printed none (it crashed before reporting)."""
    for line in reversed(stdout.splitlines()):
        if line.startswith(PROBE_MARK):
            try:
                data = json.loads(line[len(PROBE_MARK) :])
            except ValueError:
                return None
            return ProbeResult(
                ok=bool(data.get("ok")),
                error=data.get("error"),
                hello=data.get("hello") if isinstance(data.get("hello"), dict) else None,
                calls=[c for c in data.get("calls", []) if isinstance(c, dict)],
                deterministic=data.get("deterministic"),
                max_difference=data.get("max_difference"),
                sent=data.get("sent") if isinstance(data.get("sent"), dict) else None,
            )
    return None


def describe_sent(sent: dict[str, list[int]] | None) -> str:
    """``cam_wrist 64x64, joint_pos [7]``: images by size, the rest by shape."""
    if not sent:
        return ""
    return ", ".join(
        f"{name} {shape[0]}x{shape[1]}" if len(shape) == 3 else f"{name} {shape}" for name, shape in sent.items()
    )


@dataclass(frozen=True)
class Finding:
    level: str
    """``ok``, ``warn`` or ``fail``."""
    what: str
    detail: str = ""


def assess(
    result: ProbeResult,
    *,
    horizon: int,
    action_dim: int,
    chunk: int,
    step_timeout_s: float,
) -> list[Finding]:
    """What the probe's answer says about the policy, against agent.yaml and the suite."""
    sent = describe_sent(result.sent)
    if not result.ok:
        received = f"; it received {sent}" if sent else ""
        return [Finding("fail", "probe", f"{result.error or 'the probe failed'}{received}")]
    findings: list[Finding] = [Finding("ok", "probe observation", f"{PROBE_ENVS} envs; {sent}")]
    expected = [PROBE_ENVS, horizon, action_dim]
    shapes = {tuple(c["shape"]) for c in result.calls}
    if any(list(s) != expected for s in shapes):
        findings.append(Finding("fail", "action shape", f"got {sorted(shapes)}, agent.yaml promises {tuple(expected)}"))
    else:
        findings.append(Finding("ok", "action shape", f"{tuple(expected)} (envs, horizon, action_dim)"))
    if horizon < chunk:
        findings.append(Finding("fail", "horizon", f"{horizon} is shorter than the suite's open-loop chunk {chunk}"))
    if not all(c.get("finite", True) for c in result.calls):
        findings.append(Finding("fail", "actions", "contain NaN or Inf"))
    else:
        lo = min(c["min"] for c in result.calls if c.get("min") is not None)
        hi = max(c["max"] for c in result.calls if c.get("max") is not None)
        findings.append(Finding("ok", "actions", f"finite, range {lo:.3g} to {hi:.3g}"))
    first, later = result.first_call_s, result.later_call_s
    if first is not None:
        detail = f"first call {first:.2f} s" + (f", next {later:.2f} s" if later is not None else "")
        slowest = max(first, later or 0.0)
        if slowest > step_timeout_s:
            findings.append(Finding("fail", "latency", f"{detail}; the suite's step timeout is {step_timeout_s:g} s"))
        elif slowest > step_timeout_s / 2:
            findings.append(
                Finding("warn", "latency", f"{detail}; over half the suite's step timeout ({step_timeout_s:g} s)")
            )
        else:
            findings.append(Finding("ok", "latency", detail))
    if result.deterministic is False:
        diff = f" (max difference {result.max_difference:.3g})" if result.max_difference is not None else ""
        findings.append(
            Finding("warn", "determinism", f"two identical calls gave different actions{diff}; scores may vary")
        )
    elif result.deterministic:
        findings.append(Finding("ok", "determinism", "two identical calls gave identical actions"))
    return findings
