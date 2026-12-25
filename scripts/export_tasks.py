# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Write a suite's task list (``src/ftbench/suites/tasks/<suite>.json``) from its downloaded bundle.

Run it once per suite version, after ``ftbench pull <suite>``. The file holds what the leaderboard check and the
website need: task ids, instructions, axis tags (from the pinned task package's own ``axes.py``) and a top-down
outline of every placement. It holds no assets and no renders.
"""

from __future__ import annotations

import argparse
import importlib
import itertools
import json
import sys
import types
from pathlib import Path
from typing import Any

import yaml

from ftbench.catalog import udcli
from ftbench.core import paths
from ftbench.core.models import Suite
from ftbench.suites.registry import Registry

OUT = Path(__file__).resolve().parents[1] / "src" / "ftbench" / "suites" / "tasks"
FAMILIES = {
    "center": "Centre",
    "count": "Count",
    "pick": "Pick up",
    "place": "Place",
    "relative": "Relative placement",
    "reorient": "Reorient",
    "sequence": "Sequence",
    "sort": "Sort",
    "stack": "Stack",
    "take": "Take out",
}
ROUND = ("bowl", "plate", "can", "mug", "pail", "pitcher", "bottle", "jar", "bagel", "pen_holder", "fruit", "onion")
GOAL_KEYS = ("container", "support", "reference")

Point = tuple[float, float]


def tagger(repo: Path) -> Any:
    """``franka_tabletop.axes.tags_of_scene`` without importing the package's Isaac-dependent ``__init__``."""
    root = next(repo.glob("source/*/franka_tabletop"))
    package = types.ModuleType("franka_tabletop")
    package.__path__ = [str(root)]
    scenes = types.ModuleType("franka_tabletop.scenes")
    scenes.__path__ = [str(root / "scenes")]
    sys.modules.update({"franka_tabletop": package, "franka_tabletop.scenes": scenes})
    return importlib.import_module("franka_tabletop.axes").tags_of_scene


def rotate(q: list[float], v: tuple[float, float, float]) -> tuple[float, float, float]:
    """Rotate ``v`` by the unit quaternion ``q`` (wxyz)."""
    w, x, y, z = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (
        vx + w * tx + y * tz - z * ty,
        vy + w * ty + z * tx - x * tz,
        vz + w * tz + x * ty - y * tx,
    )


def hull(points: list[Point]) -> list[Point]:
    """Convex hull, counter-clockwise (Andrew's monotone chain)."""
    pts = sorted(set(points))

    def half(seq: list[Point]) -> list[Point]:
        out: list[Point] = []
        for p in seq:
            while len(out) >= 2 and (
                (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0
            ):
                out.pop()
            out.append(p)
        return out

    return half(pts)[:-1] + half(pts[::-1])[:-1]


def outline(placement: dict[str, Any]) -> dict[str, Any]:
    """The placement seen from above, in the robot base frame [m]."""
    x, y, z = placement["position_m"]
    size, quat = placement["size_m"], placement["quat_wxyz"]
    up = max(range(3), key=lambda i: abs(rotate(quat, tuple(float(i == j) for j in range(3)))[2]))  # type: ignore[arg-type]
    a, b = (size[i] for i in range(3) if i != up)
    folder = placement.get("usd", "")
    shape: dict[str, Any]
    if any(f"/{name}/" in folder for name in ROUND) and max(a, b) <= 1.45 * min(a, b):
        shape = {"circle": [round(x, 3), round(y, 3), round((a + b) / 4, 3)]}
    else:
        corners = [
            rotate(quat, (sx * size[0] / 2, sy * size[1] / 2, sz * size[2] / 2))
            for sx, sy, sz in itertools.product((-1, 1), repeat=3)
        ]
        shape = {"polygon": [[round(x + p, 3), round(y + q, 3)] for p, q in hull([(c[0], c[1]) for c in corners])]}
    return {"name": placement["name"], "z": round(z, 3), **shape}


def mentioned(success: dict[str, Any]) -> tuple[set[str], set[str]]:
    """``(objects to move, containers and references)`` named by a success block."""
    objects: set[str] = set()
    goals: set[str] = set()
    for child in success.get("checks", []):
        child_objects, child_goals = mentioned(child)
        objects |= child_objects
        goals |= child_goals
    for key in ("object", "objects"):
        value = success.get(key)
        objects |= {value} if isinstance(value, str) else set(value or [])
    goals |= {success[key] for key in GOAL_KEYS if isinstance(success.get(key), str)}
    return objects, goals - {"table"}


def downloaded(suite: Suite) -> Path:
    cached = udcli.BenchHub().cached(suite.bundle.benchmark_id)
    if cached is None or cached.sha256 != suite.bundle.sha256:
        sys.exit(f"the pinned bundle is not downloaded: run `ftbench pull {suite.id}`")
    return cached.path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", help="Suite id, or the path of a suite file.")
    parser.add_argument("--bundle", type=Path, help="Folder of the pinned bundle, before it is on BenchHub.")
    parser.add_argument("--task-repo", type=Path, help="Checkout of the task package, before its commit is public.")
    parser.add_argument("--out", type=Path, default=OUT, help="Folder to write to.")
    args = parser.parse_args()
    suite = Registry().get(args.suite).suite
    bundle = args.bundle or downloaded(suite)
    repo = args.task_repo or paths.repo_cache() / f"{suite.task.name}-{suite.task.commit}"
    tags_of_scene = tagger(repo)
    benchmark = yaml.safe_load((bundle / "benchmark.yaml").read_text(encoding="utf-8"))
    stage = json.loads((bundle / "assets" / "stage.json").read_text(encoding="utf-8"))
    tables = {tuple(round(v, 3) for v in (*s["center_xy"], *s["table_m"][:2])) for s in stage["surfaces"]}
    if len(tables) != 1:
        sys.exit(f"the surfaces have different table tops: {sorted(tables)}")
    cx, cy, dx, dy = tables.pop()
    tasks = []
    for item in benchmark["tasks"]:
        scene = json.loads((bundle / "tasks" / f"{item['task_id']}.json").read_text(encoding="utf-8"))
        objects, goals = mentioned(scene["success"])
        placed = [p for p in scene["placements"] if p["kind"] != "anchor"]
        shapes = []
        for placement in sorted(placed, key=lambda p: p["position_m"][2]):
            name = placement["name"]
            role = "object" if name in objects else "goal" if name in goals else "other"
            shapes.append({**outline(placement), "role": role})
        tasks.append(
            {
                "id": item["task_id"],
                "instruction": scene["instruction"],
                "family": FAMILIES[item["task_id"].split("__", 1)[1].split("_", 1)[0]],
                "tags": tags_of_scene(scene),
                "layout": shapes,
            }
        )
    data = {
        "suite": suite.id,
        "bundle_sha256": suite.bundle.sha256,
        "episodes_version": benchmark["version"],
        "table": {"center": [cx, cy], "size": [dx, dy]},
        "tasks": tasks,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{suite.id}.json"
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path} ({len(tasks)} tasks, {path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
