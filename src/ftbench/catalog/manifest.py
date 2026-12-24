# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Read a bundle folder: ``manifest.yaml`` (identity) and ``benchmark.yaml`` (tasks and the seed salt).

Only what FTBench shows or checks is read here. isaac-eval reads the full files inside the sandbox.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ftbench.core.errors import SetupError

MANIFEST = "manifest.yaml"
BENCHMARK = "benchmark.yaml"
SUPPORTED_FORMATS = frozenset({"isaac-eval"})
_REQUIRED = ("id", "name", "category", "format")


@dataclass(frozen=True)
class BundleInfo:
    id: str
    name: str
    category: str
    format: str
    schema: str | None
    version: str
    """``benchmark.yaml`` version: part of every episode id, so it fixes the episode list."""
    seed_salt: str
    """Mixed into every episode seed by isaac-eval."""
    task_count: int


def _load(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SetupError(
            f"{path} not found", hint="point at the bundle folder: the one that holds manifest.yaml"
        ) from None
    except (OSError, yaml.YAMLError) as exc:
        raise SetupError(f"cannot read {path}: {exc}") from None
    if not isinstance(data, dict):
        raise SetupError(f"{path} is not a YAML mapping")
    return data


def read_bundle(folder: Path) -> BundleInfo:
    """Check that ``folder`` is an isaac-eval bundle and return its identity. Raises :class:`SetupError`."""
    manifest = _load(folder / MANIFEST)
    missing = [key for key in _REQUIRED if not manifest.get(key)]
    if missing:
        raise SetupError(f"{folder / MANIFEST} is missing: {', '.join(missing)}")
    fmt = str(manifest["format"]).strip().lower()
    if fmt not in SUPPORTED_FORMATS:
        raise SetupError(
            f"bundle format {manifest['format']!r} is not supported",
            hint=f"FTBench runs these formats: {', '.join(sorted(SUPPORTED_FORMATS))}",
        )
    benchmark = _load(folder / BENCHMARK)
    tasks = benchmark.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise SetupError(f"{folder / BENCHMARK} lists no tasks")
    missing = [key for key in ("version", "seed_salt") if not benchmark.get(key)]
    if missing:
        raise SetupError(f"{folder / BENCHMARK} is missing: {', '.join(missing)}")
    return BundleInfo(
        id=str(manifest["id"]),
        name=str(manifest["name"]),
        category=str(manifest["category"]),
        format=fmt,
        schema=str(manifest["schema"]) if manifest.get("schema") else None,
        version=str(benchmark["version"]),
        seed_salt=str(benchmark["seed_salt"]),
        task_count=len(tasks),
    )
