# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The probe's observation, its report line, and what a report means."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest

from ftbench.policy import probe
from ftbench.policy.probe import (
    PROBE_ENVS,
    PROBE_MARK,
    PROBES,
    ProbeResult,
    ProbeSpec,
    assess,
    client_script,
    observation_plan,
    parse_probe_output,
)

pytestmark = pytest.mark.unit
FRANKA = PROBES["Unidroid-FrankaTabletop-Envhub-Play-v0"]


def _client() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "probe_client", Path(probe.__file__).parent / "data" / "probe_client.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NATIVE = observation_plan(FRANKA)["cameras"]


def test_plan_has_every_camera_at_native_size_and_the_state() -> None:
    plan = observation_plan(FRANKA)
    assert plan["cameras"] == {name: [720, 1280] for name in FRANKA.cameras}
    assert plan["state"] == {"joint_pos": 7, "gripper_pos": 1, "eef_pose": 7}
    assert plan["envs"] == PROBE_ENVS
    assert len(plan["fixed"]["joint_pos"]) == 7


@pytest.mark.parametrize(
    ("request_", "expected"),
    [
        (None, NATIVE),
        ({}, NATIVE),
        ({"cameras": ["cam_wrist"]}, {"cam_wrist": [720, 1280]}),
        ({"image_hw": [64, 96]}, {name: [64, 96] for name in NATIVE}),
        ({"cameras": ["cam_wrist", "cam_exterior_left"], "image_hw": [16, 4096]},
         {"cam_exterior_left": [16, 4096], "cam_wrist": [16, 4096]}),
    ],
)  # fmt: skip
def test_client_applies_the_policys_request_like_the_simulator(request_: Any, expected: dict[str, list[int]]) -> None:
    assert _client().camera_sizes(NATIVE, request_) == expected


@pytest.mark.parametrize(
    ("request_", "reason"),
    [
        ({"cameras": ["cam_left"]}, "not in"),
        ({"cameras": ["bad-name"]}, "identifier names"),
        ({"image_hw": [8, 64]}, r"\[16, 4096\]"),
        ({"image_hw": [64]}, "two integers"),
        ({"fps": 10}, "unknown keys"),
        (["cam_wrist"], "mapping"),
    ],
)
def test_client_refuses_what_the_simulator_refuses(request_: Any, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        _client().camera_sizes(NATIVE, request_)


def test_client_builds_batched_observations() -> None:
    plan = observation_plan(FRANKA)
    obs = _client().build_observation(plan, {"cam_wrist": [64, 64]}, np)
    assert obs["cam_wrist"].shape == (PROBE_ENVS, 64, 64, 3)
    assert obs["cam_wrist"].dtype == np.uint8
    assert obs["eef_pose"].shape == (PROBE_ENVS, 7)
    np.testing.assert_allclose(obs["joint_pos"][1], plan["fixed"]["joint_pos"], rtol=1e-6)


def _report(**over: Any) -> str:
    call = {"seconds": 0.2, "shape": [2, 8, 8], "dtype": "float32", "finite": True, "min": -1.0, "max": 1.0}
    data = {
        "ok": True,
        "hello": {"protocol": "1.0"},
        "calls": [call, dict(call, seconds=0.1)],
        "deterministic": True,
        "sent": {"cam_wrist": [64, 64, 3], "joint_pos": [7]},
    }
    data.update(over)
    return "noise\n" + PROBE_MARK + json.dumps(data) + "\n"


def test_report_line_is_found_after_other_output() -> None:
    result = parse_probe_output(_report())
    assert result is not None
    assert result.ok
    assert (result.first_call_s, result.later_call_s) == (0.2, 0.1)
    assert result.hello == {"protocol": "1.0"}


@pytest.mark.parametrize("stdout", ["", "Traceback ...\n", PROBE_MARK + "{not json\n"])
def test_no_report_line_means_none(stdout: str) -> None:
    assert parse_probe_output(stdout) is None


def _levels(stdout: str, **kw: Any) -> dict[str, str]:
    result = parse_probe_output(stdout)
    assert result is not None
    args = {"horizon": 8, "action_dim": 8, "chunk": 8, "step_timeout_s": 120.0, **kw}
    return {f.what: f.level for f in assess(result, **args)}


def test_a_good_report_passes() -> None:
    assert set(_levels(_report()).values()) == {"ok"}


def test_each_problem_is_named() -> None:
    assert _levels(_report(), horizon=15)["action shape"] == "fail"
    assert _levels(_report(), horizon=4)["horizon"] == "fail"
    bad = _report(calls=[{"seconds": 0.1, "shape": [2, 8, 8], "finite": False, "min": 0, "max": 0}])
    assert _levels(bad)["actions"] == "fail"
    assert _levels(_report(), step_timeout_s=0.3)["latency"] == "warn"
    assert _levels(_report(), step_timeout_s=0.15)["latency"] == "fail"
    assert _levels(_report(deterministic=False, max_difference=0.5))["determinism"] == "warn"


def test_a_failed_probe_says_what_the_policy_received() -> None:
    result = ProbeResult(False, "KeyError: 'cam_left'", None, [], None, None, {"cam_wrist": [64, 64, 3]})
    (finding,) = assess(result, horizon=8, action_dim=8, chunk=8, step_timeout_s=1)
    assert finding.level == "fail"
    assert finding.detail == "KeyError: 'cam_left'; it received cam_wrist 64x64"


def test_the_observation_finding_describes_what_was_sent() -> None:
    result = parse_probe_output(_report())
    assert result is not None
    findings = assess(result, horizon=8, action_dim=8, chunk=8, step_timeout_s=120)
    assert findings[0].what == "probe observation"
    assert findings[0].detail == f"{PROBE_ENVS} envs; cam_wrist 64x64, joint_pos [7]"


def test_client_script_prints_the_mark() -> None:
    script = client_script()
    assert PROBE_MARK.strip() in script
    assert 'if __name__ == "__main__":' in script


def test_probe_specs_are_well_formed() -> None:
    for spec in PROBES.values():
        assert isinstance(spec, ProbeSpec)
        for name, width in spec.state.items():
            assert len(spec.fixed.get(name, [0.0] * width)) == width
