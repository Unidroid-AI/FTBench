# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Policy presets: a ready policy that FTBench fetches and verifies itself.

A preset pins the brain image by digest, the policy code by commit, and the weights by the sha256 list in the
code's own ``agent.yaml`` (the brain-comm ``weights:`` block). ``ftbench policy pull`` puts the result in
``~/.ftbench/cache/policies/<id>-<commit>/`` as an ordinary policy folder, so ``ftbench run --policy-preset``
runs exactly what ``--policy <folder> --brain-image <image>`` would.

Built-in presets live in ``policy/presets/*.yaml``; any preset file can also be passed by path.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import httpx
import yaml
from pydantic import Field, ValidationError, field_validator

from ftbench.core import paths
from ftbench.core.errors import SetupError, UsageError
from ftbench.core.models import RepoPin, _Model
from ftbench.runner.pins import RepoCache

PRESET_SCHEMA = "ftbench.preset/1"
READY_MARK = ".ftbench-ready"
_CHUNK = 1 << 20
Progress = Callable[[int, int], None]


class WeightSource(_Model):
    base_url: str
    """Files are fetched from ``base_url + <path in agent.yaml's weights:>``."""

    @field_validator("base_url")
    @classmethod
    def _https(cls, value: str) -> str:
        if not value.startswith("https://") or not value.endswith("/"):
            raise ValueError("base_url must be an https:// URL ending in /")
        return value


class Preset(_Model):
    schema_: Literal["ftbench.preset/1"] = Field(alias="schema")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9.\-]{1,63}$")
    title: str
    description: str = ""
    brain_image: str = Field(pattern=r"^[a-z0-9./\-_:]+@sha256:[0-9a-f]{64}$")
    """Pinned by digest, so everyone runs the same runtime."""
    code: RepoPin
    weights: WeightSource
    licence: str
    """Who may use the weights and code, and where their terms are."""


def builtin_dir() -> Path:
    return Path(str(resources.files("ftbench.policy").joinpath("presets")))


def builtin_presets() -> dict[str, Path]:
    return {p.stem: p for p in sorted(builtin_dir().glob("*.yaml"))}


def load_preset(ref: str) -> Preset:
    """A built-in preset by id, or a preset file by path."""
    path = builtin_presets().get(ref) or Path(ref).expanduser()
    if not path.is_file():
        known = ", ".join(builtin_presets()) or "none"
        raise UsageError(f"unknown policy preset {ref!r}", hint=f"built-in presets: {known}; or pass a preset file")
    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Preset.model_validate(data)
    except (OSError, yaml.YAMLError) as exc:
        raise UsageError(f"cannot read preset {path}: {exc}") from None
    except ValidationError as exc:
        raise UsageError(f"{path} is not a valid preset: {exc.errors()[0]['msg']}") from None


def preset_dir(preset: Preset) -> Path:
    return paths.home() / "cache" / "policies" / f"{preset.id}-{preset.code.commit[:12]}"


def _weight_list(agent_yaml: Path) -> dict[str, str]:
    agent: Any = yaml.safe_load(agent_yaml.read_text(encoding="utf-8")) or {}
    weights = agent.get("weights") or {}
    if not isinstance(weights, dict) or not weights:
        raise SetupError(f"{agent_yaml} lists no weights to fetch")
    for rel, digest in weights.items():
        parts = PurePosixPath(str(rel)).parts
        if not parts or parts[0] in ("/", "..") or ".." in parts or "\\" in str(rel):
            raise SetupError(f"{agent_yaml} lists an unsafe weight path: {rel!r}")
        if not isinstance(digest, str) or len(digest) != 64:
            raise SetupError(f"{agent_yaml} has no sha256 for {rel}")
    return {str(k): str(v) for k, v in weights.items()}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def is_ready(preset: Preset) -> bool:
    return (preset_dir(preset) / READY_MARK).is_file()


def pull_preset(
    preset: Preset,
    *,
    repos: RepoCache | None = None,
    client: httpx.Client | None = None,
    progress: Progress = lambda done, total: None,
) -> Path:
    """Fetch the code and every weight file, check each sha256, and return the policy folder."""
    target = preset_dir(preset)
    if (target / READY_MARK).is_file():
        return target
    code = (repos or RepoCache()).fetch(preset.code)
    target.mkdir(parents=True, exist_ok=True)
    for item in code.iterdir():
        if item.name in (".git", "weights"):
            continue
        dest = target / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)
    for folder in ("weights", "train", "brain"):
        (target / folder).mkdir(exist_ok=True)
    files = _weight_list(target / "agent.yaml")
    owned = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=httpx.Timeout(60.0, connect=20.0))
    try:
        sizes: dict[str, int] = {}
        for rel in files:
            head = http.head(preset.weights.base_url + rel)
            if head.status_code != 200:
                raise SetupError(f"{preset.weights.base_url}{rel} answered HTTP {head.status_code}")
            sizes[rel] = int(head.headers.get("content-length", 0))
        total, done = sum(sizes.values()), 0
        for rel, digest in files.items():
            dest = target / "weights" / rel
            if dest.is_file() and _sha256(dest) == digest:
                done += sizes[rel]
                progress(done, total)
                continue
            done = _download(http, preset.weights.base_url + rel, dest, digest, done, total, progress)
    finally:
        if owned:
            http.close()
    _make_readable(target)
    (target / READY_MARK).write_text(preset.code.commit + "\n", encoding="utf-8")
    return target


def _download(http: httpx.Client, url: str, dest: Path, digest: str, done: int, total: int, progress: Progress) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        with http.stream("GET", url, headers=headers) as response:
            if response.status_code == 416:  # the part file is already complete
                pass
            elif response.status_code not in (200, 206):
                raise SetupError(f"{url} answered HTTP {response.status_code}")
            else:
                mode = "ab" if response.status_code == 206 else "wb"
                if mode == "wb":
                    have = 0
                done += have
                with part.open(mode) as fh:
                    for chunk in response.iter_bytes():
                        fh.write(chunk)
                        done += len(chunk)
                        progress(done, total)
    except httpx.HTTPError as exc:
        raise SetupError(
            f"downloading {url} failed: {type(exc).__name__}", hint="run the pull again to resume"
        ) from None
    actual = _sha256(part)
    if actual != digest:
        part.unlink(missing_ok=True)
        raise SetupError(f"{dest.name} has sha256 {actual[:12]}…, agent.yaml pins {digest[:12]}…; it was deleted")
    part.replace(dest)
    return done


def _make_readable(root: Path) -> None:
    """The brain container reads the folder as root with every capability dropped."""
    for path in [root, *root.rglob("*")]:
        mode = path.stat().st_mode
        path.chmod(mode | (0o755 if path.is_dir() else 0o644))
