# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench policy init`` templates and ``ftbench policy hash``."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from ftbench.catalog import udcli
from ftbench.core.errors import PolicyError, UsageError

BRAIN_PYTHON = "ftbench/brain-python"
"""Local tag of ``images/brain-python``, built by the user until FTBench publishes it."""


@dataclass(frozen=True)
class Template:
    name: str
    summary: str
    image: str
    isolation: str


TEMPLATES: dict[str, Template] = {
    t.name: t
    for t in (
        Template(
            "blank", "numpy only: holds the arm; replace act() with your policy", f"{BRAIN_PYTHON}:slim", "isolated"
        ),
        Template("torch", "a small PyTorch network on the robot state, GPU-ready", f"{BRAIN_PYTHON}:torch", "isolated"),
        Template("openpi-remote", "forward to an OpenPI policy server (websocket)", f"{BRAIN_PYTHON}:slim", "trusted"),
        Template("gr00t-remote", "forward to an Isaac-GR00T policy server (ZeroMQ)", f"{BRAIN_PYTHON}:slim", "trusted"),
    )
}


def template_dir(name: str) -> Path:
    return Path(str(resources.files("ftbench.policy").joinpath("templates", name)))


def init_policy(target: Path, template: str) -> Template:
    """Copy a template into ``target`` (new or empty) and create the empty ``weights/`` folder."""
    if template not in TEMPLATES:
        raise UsageError(f"unknown template {template!r}", hint=f"choose one of {', '.join(TEMPLATES)}")
    target = target.expanduser()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise UsageError(f"{target} exists and is not an empty folder", hint="pass a new folder")
    shutil.copytree(template_dir(template), target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    (target / "weights").mkdir(exist_ok=True)
    for path in [target, *target.rglob("*")]:  # the brain container reads as root with no capabilities
        path.chmod(0o755 if path.is_dir() else 0o644)
    return TEMPLATES[template]


def hash_policy(folder: Path) -> dict[str, str]:
    """Hash every file under ``weights/`` and rewrite the ``weights:`` block of agent.yaml. Returns the new block."""
    folder = folder.expanduser()
    if not (folder / "agent.yaml").is_file():
        raise PolicyError(f"{folder} has no agent.yaml", hint="create one with `ftbench policy init`")
    if not (folder / "weights").is_dir():
        raise PolicyError(f"{folder} has no weights/ folder")
    return udcli.pin_weights(folder)
