# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

# mypy: ignore-errors
"""Fake sandbox entrypoint. Follows unidroid-sandbox's contract (exit codes, /out/sandbox_status.json, result files).

``/benchmark/<id>/fake.json`` picks the behaviour: ``{"mode": "scored" | "no_result" | "install" | "hang" |
"brain_timeout", "successes": int}``.
"""

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from brain_comm.client import BrainClient
from brain_comm.yaml_min import load_yaml

OUT = Path("/out")
CACHE = Path("/isaac-sim/kit/cache")


def status(stage: str, code: int, exit_code: int) -> None:
    (OUT / "sandbox_status.json").write_text(json.dumps({"stage": stage, "code": code, "exit_code": exit_code}))


def stop(stage: str, code: int, message: str) -> None:
    print(f"[sandbox] {message}", file=sys.stderr, flush=True)
    status(stage, code, code)
    sys.exit(code)


def main() -> None:
    bench_id = os.environ["UNIDROID_BENCHMARK_ID"]
    print(f"[sandbox] benchmark {bench_id}, timeout {os.environ['UNIDROID_EVAL_TIMEOUT']}s", flush=True)
    bundle = Path("/benchmark") / bench_id
    fake = json.loads((bundle / "fake.json").read_text())
    config = load_yaml(Path("/config/eval.yaml").read_text())
    for path in ("/src/eval", "/src/task", "/config/eval.yaml", str(bundle / "manifest.yaml")):
        if not Path(path).exists():
            stop("install", 4, f"{path} is not mounted")
    mode = fake["mode"]
    cached = CACHE / "shape"
    print(f"[sandbox] cache: {'warm' if cached.exists() else 'cold'}", flush=True)
    if CACHE.is_dir():
        (CACHE / "sub").mkdir(mode=0o700, exist_ok=True)  # Isaac Sim's own files are not open to other users either
        for path in (cached, CACHE / "sub" / "shader"):
            path.write_text((path.read_text() if path.exists() else "") + "x")
            path.chmod(0o600)
    if mode == "install":
        stop("install", 4, "installing the pinned task package failed")
    if mode == "hang":
        print("[sandbox] hanging", flush=True)
        time.sleep(3600)

    socket = Path(config["brain"]["socket_dir"]) / "brain-0.sock"
    client = BrainClient(socket, timeout_s=30)
    client.connect()
    episodes = int(config["num_episodes"]) * 6
    rows = []
    client.begin_episode([f"ep{i}" for i in range(episodes)], list(range(episodes)), ["pick up the cube"] * episodes)
    for step in range(3):
        actions = client.act({"state": np.zeros((episodes, 4), dtype=np.float32)}, step=step, seed=step)
        chunk = int(config["brain"]["open_loop_horizon"])
        if actions.ndim != 3 or actions.shape[0] != episodes or actions.shape[1] < chunk:  # as isaac-eval checks
            print(f"ValueError: action chunk has shape {actions.shape}; expected ({episodes}, >={chunk}, action_dim)")
            status("eval", 0, 1)
            sys.exit(1)
    client.end_episode([f"ep{i}" for i in range(episodes)])
    client.close()
    print("[INFO] scene task-a / all (6 envs)", flush=True)
    if mode == "brain_timeout":
        print("brain_comm.client.BrainTimeout: no answer within 30 s", flush=True)
        status("eval", 0, 1)
        sys.exit(1)
    if mode == "no_result":
        print("[sandbox] the evaluation ended without a result (exit 1)", file=sys.stderr, flush=True)
        status("eval", 0, 1)
        sys.exit(1)

    successes = int(fake.get("successes", 0))
    for i in range(episodes):
        skill = "pick" if i % 2 else "place"
        rows.append(
            {
                "job_id": f"{i:064x}",
                "task_id": f"task-{i % 6}",
                "success": i < successes,
                "progress": 0.5,
                "episode_score": 0.5 if i < successes else 0.1,
                "tags": {"skill": skill},
            }
        )

    def stats(group: list) -> dict:
        wins = sum(r["success"] for r in group)
        return {"episodes": len(group), "successes": wins, "success_rate": wins / len(group), "ci_low": 0, "ci_high": 1}

    axes = {
        "version": 1,
        "min_episodes": 5,
        "overall": stats(rows),
        "by_axis": {"skill": {lvl: stats([r for r in rows if r["tags"]["skill"] == lvl]) for lvl in ("pick", "place")}},
    }
    score = round(0.1 + 0.4 * successes / episodes, 4)
    (OUT / "eval").mkdir(exist_ok=True)
    (OUT / "eval" / "results.json").write_text(json.dumps({"metrics": {}, "report": {"episodes": rows}}))
    result = {
        "score": score,
        "log_version": 2,
        "summary": "fake",
        "metadata": {"total_episodes": episodes, "success_rate": successes / episodes, "axes": axes},
    }
    (OUT / "eval" / "evaluation_result.json").write_text(json.dumps(result))
    (OUT / "evaluation_result.json").write_text(json.dumps(result))
    status("eval", 0, 0)
    print("[sandbox] done (evaluation exit 0); result written", flush=True)


if __name__ == "__main__":
    main()
