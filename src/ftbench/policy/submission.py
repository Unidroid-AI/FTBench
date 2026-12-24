# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""A policy folder in brain-comm's submission layout, checked on the host before any container starts.

```
agent.yaml   entry (module:Class), horizon, action_dim, weight sha256s
brain/       Python sources, importable from this folder
weights/     files whose sha256 agent.yaml lists
train/       training code, kept for review, never run (may be empty)
```

``brain-comm check`` (inside the brain image) is the authority; this module catches the common mistakes early with
a clear message, and computes the policy digest that results record.
"""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ftbench.core.errors import PolicyError

REQUIRED_DIRS = ("brain", "weights", "train")
_CHUNK = 1 << 20


@dataclass(frozen=True)
class PolicyInfo:
    path: Path
    name: str
    entry: str
    horizon: int
    action_dim: int
    agent_yaml_sha256: str
    digest: str
    """sha256 over agent.yaml (which pins the weights) and every file under brain/."""
    max_gpu_mem_gb: float | None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_hashes(root: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_file() and "__pycache__" not in rel.parts and not path.name.endswith(".pyc"):
            hashes[rel.as_posix()] = _sha256_file(path)
    return hashes


def _unreadable(root: Path) -> list[str]:
    """Paths the containers could not read: they run as root with every capability dropped, so files must be
    world-readable and folders world-searchable."""
    bad = []
    for path in [root, *root.rglob("*")]:
        try:
            mode = path.lstat().st_mode
        except OSError:
            continue
        unreadable_dir = stat.S_ISDIR(mode) and (mode & 0o005) != 0o005
        unreadable_file = stat.S_ISREG(mode) and not mode & 0o004
        if unreadable_dir or unreadable_file:
            bad.append(path.relative_to(root).as_posix() or ".")
    return bad


def read_policy(folder: Path, *, name: str | None = None) -> PolicyInfo:
    """Check the layout and agent.yaml. Raises :class:`PolicyError` with the fix."""
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        raise PolicyError(f"{folder} is not a folder", hint="pass the policy folder that holds agent.yaml")
    agent = folder / "agent.yaml"
    try:
        raw = agent.read_bytes()
        config: Any = yaml.safe_load(raw)
    except FileNotFoundError:
        raise PolicyError(f"{folder} has no agent.yaml", hint="create one with `ftbench policy init`") from None
    except (OSError, yaml.YAMLError) as exc:
        raise PolicyError(f"cannot read {agent}: {exc}") from None
    if not isinstance(config, dict):
        raise PolicyError(f"{agent} is not a YAML mapping")
    problems = []
    entry = config.get("entry")
    if not isinstance(entry, str) or entry.count(":") != 1 or entry.startswith(":") or entry.endswith(":"):
        problems.append("entry must be 'module:Class'")
    for key in ("horizon", "action_dim"):
        value = config.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            problems.append(f"{key} must be an integer >= 1")
    if not isinstance(config.get("weights", {}), dict):
        problems.append("weights must map paths under weights/ to sha256")
    problems += [f"missing folder {d}/" for d in REQUIRED_DIRS if not (folder / d).is_dir()]
    if problems:
        raise PolicyError(f"{agent}: " + "; ".join(problems), hint="see the brain-comm submission layout")
    unreadable = _unreadable(folder)
    if unreadable:
        shown = ", ".join(unreadable[:5]) + (" …" if len(unreadable) > 5 else "")
        raise PolicyError(f"the policy containers cannot read: {shown}", hint=f"chmod -R a+rX {folder}")
    memory = config.get("max_gpu_mem_gb")
    agent_sha = _sha256_bytes(raw)
    digest_input = json.dumps({"agent.yaml": agent_sha, "brain": _tree_hashes(folder / "brain")}, sort_keys=True)
    return PolicyInfo(
        path=folder,
        name=name or folder.name,
        entry=str(entry),
        horizon=int(config["horizon"]),
        action_dim=int(config["action_dim"]),
        agent_yaml_sha256=agent_sha,
        digest=_sha256_bytes(digest_input.encode("utf-8")),
        max_gpu_mem_gb=float(memory) if isinstance(memory, (int, float)) and not isinstance(memory, bool) else None,
    )
