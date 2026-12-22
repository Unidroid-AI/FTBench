# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Probe a live brain with task-shaped observations. Runs inside the brain image (its brain-comm and numpy),
connected to the brain's socket, and prints one JSON line. ``ftbench policy check`` starts it.

The cameras and image size come from the brain's own ``hello`` (the ``observation`` block of agent.yaml, as
brain-comm normalises it), checked with the rules isaac-eval and the task apply, so the probe sends what the
simulator would send, or reports why the simulator would refuse the request.

Usage: python probe_client.py '<json plan>'
"""

import contextlib
import json
import sys
import time
from typing import Any

MAX_CAMERAS = 16  # isaac_eval.benchmark.worker.MAX_CAMERAS
IMAGE_SIDE_RANGE = (16, 4096)  # isaac_eval.benchmark.worker.IMAGE_SIDE_RANGE


def camera_sizes(native: dict[str, list[int]], request: Any) -> dict[str, list[int]]:
    """Camera name to [H, W] the simulator would send for ``request`` (hello's ``observation``).

    Raises ValueError with the simulator's reason when it would refuse the request.
    """
    if not request:
        return dict(native)
    if not isinstance(request, dict):
        raise ValueError("the observation request must be a mapping")
    unknown = set(request) - {"cameras", "image_hw"}
    if unknown:
        raise ValueError(f"the observation request has unknown keys {sorted(unknown)}")
    names = request.get("cameras")
    if names is not None and (
        not isinstance(names, list)
        or len(names) > MAX_CAMERAS
        or not all(isinstance(n, str) and n.isidentifier() for n in names)
    ):
        raise ValueError(f"observation cameras must be at most {MAX_CAMERAS} identifier names")
    if names:
        missing = sorted(set(names) - set(native))
        if missing:
            raise ValueError(f"observation cameras {missing} are not in {sorted(native)}")
        chosen = {n: native[n] for n in native if n in names}
    else:
        chosen = dict(native)
    size = request.get("image_hw")
    if size is not None:
        low, high = IMAGE_SIDE_RANGE
        if not isinstance(size, list) or len(size) != 2 or not all(type(s) is int and low <= s <= high for s in size):
            raise ValueError(f"observation image_hw must be two integers in [{low}, {high}]")
        chosen = {n: list(size) for n in chosen}
    return chosen


def build_observation(plan: dict[str, Any], sizes: dict[str, list[int]], np: Any) -> dict[str, Any]:
    envs = int(plan["envs"])
    rng = np.random.default_rng(0)
    obs = {}
    for name, (height, width) in sizes.items():
        obs[name] = rng.integers(0, 256, size=(envs, height, width, 3), dtype=np.uint8)
    for name, width in plan["state"].items():
        obs[name] = (rng.standard_normal((envs, width)) * 0.1).astype(np.float32)
    for name, value in plan.get("fixed", {}).items():
        obs[name] = np.tile(np.asarray(value, dtype=np.float32), (envs, 1))
    return obs


def main() -> int:
    plan = json.loads(sys.argv[1])
    import numpy as np
    from brain_comm.client import BrainClient

    envs = int(plan["envs"])
    calls: list[dict[str, Any]] = []
    report: dict[str, Any] = {"ok": False, "hello": None, "calls": calls, "sent": None}
    client = BrainClient(plan["socket"], timeout_s=float(plan["timeout_s"]))
    try:
        hello = client.connect()
        report["hello"] = hello
        try:
            sizes = camera_sizes(plan["cameras"], hello.get("observation"))
        except ValueError as exc:
            report["error"] = f"the simulator would refuse the policy's observation request: {exc}"
            raise
        obs = build_observation(plan, sizes, np)
        report["sent"] = {name: list(value.shape[1:]) for name, value in obs.items()}
        chunks = []
        for _ in range(2):
            ids = [f"probe-{i}" for i in range(envs)]
            client.begin_episode(ids, [1000 + i for i in range(envs)], [plan["instruction"]] * envs)
            started = time.monotonic()
            actions = np.asarray(client.act(obs, 0, 1000))
            elapsed = time.monotonic() - started
            client.end_episode(ids)
            chunks.append(actions)
            calls.append(
                {
                    "seconds": elapsed,
                    "shape": list(actions.shape),
                    "dtype": str(actions.dtype),
                    "finite": bool(np.isfinite(actions).all()) if actions.dtype.kind == "f" else True,
                    "min": float(actions.min()) if actions.size else None,
                    "max": float(actions.max()) if actions.size else None,
                }
            )
        a, b = chunks
        report["deterministic"] = bool(a.shape == b.shape and np.array_equal(a, b))
        report["max_difference"] = float(np.abs(a - b).max()) if a.shape == b.shape and a.size else None
        report["ok"] = True
    except Exception as exc:  # every failure is reported, not raised
        report.setdefault("error", f"{type(exc).__module__}.{type(exc).__name__}: {exc}")
    finally:
        with contextlib.suppress(Exception):
            client.close()
    print("FTBENCH_PROBE " + json.dumps(report), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
