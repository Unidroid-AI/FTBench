# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Typed facade over ``unidroid-cli`` (udcli), the only module that imports it.

udcli owns the API key, the HTTP client, the resumable download and safe extraction. FTBench adds a pinned
sha256 check on top (:mod:`ftbench.catalog.benchhub`). Errors come out as :class:`~ftbench.core.errors.SetupError`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from unidroid_cli import agent as _agent
from unidroid_cli import bench as _bench
from unidroid_cli import config as _config
from unidroid_cli.http import Api as _Api
from unidroid_cli.http import ApiError as _ApiError
from unidroid_cli.safe_extract import UnsafeArchive as _UnsafeArchive
from unidroid_cli.safe_extract import safe_extract as _safe_extract

from ftbench.core.errors import PolicyError, SetupError

Progress = Callable[[int, int], None]
"""Called with (bytes done, bytes total) while a bundle downloads."""

API_KEYS_URL = "https://unidroid.ai/account/api-keys"
KEY_PREFIX = "unidroid_"
LOGIN_HINT = f"run `ftbench login` with a free API key from {API_KEYS_URL}"


@dataclass(frozen=True)
class RemoteBundle:
    """What BenchHub says about a bundle, before downloading it."""

    benchmark_id: str
    sha256: str
    size_bytes: int
    visibility: str
    can_download: bool
    reason: str


@dataclass(frozen=True)
class CachedBundle:
    path: Path
    sha256: str


class Hub(Protocol):
    """The BenchHub operations FTBench uses. :class:`BenchHub` is the real one; tests pass a fake."""

    def cached(self, benchmark_id: str) -> CachedBundle | None: ...
    def info(self, benchmark_id: str) -> RemoteBundle: ...
    def download(self, benchmark_id: str, progress: Progress | None = None) -> Path: ...


def _setup_error(exc: _ApiError, what: str) -> SetupError:
    status, detail = int(exc.status), str(exc.detail)
    if status == 0:
        return SetupError(f"{what}: {detail}", hint="check the network connection, or set UNIDROID_API_URL")
    if status == 401:
        return SetupError(f"{what}: not logged in or the API key was refused ({detail})", hint=LOGIN_HINT)
    if status == 404:
        return SetupError(f"{what}: not found on BenchHub ({detail})")
    return SetupError(f"{what}: BenchHub answered {status}: {detail}")


def bundle_root(folder: Path) -> Path:
    """``folder`` when ``manifest.yaml`` is at its root, or its single sub-folder when the archive wrapped it."""
    if (folder / "manifest.yaml").is_file():
        return folder
    children = [p for p in folder.iterdir() if p.is_dir() and p.name != "__MACOSX"]
    files = [p for p in folder.iterdir() if p.is_file()]
    if not files and len(children) == 1 and (children[0] / "manifest.yaml").is_file():
        return children[0]
    return folder


class BenchHub:
    """BenchHub through udcli. Uses udcli's credentials, API URL and bundle cache."""

    def __init__(self, api_url: str | None = None, api_key: str | None = None, cache_dir: Path | None = None) -> None:
        self._api_url = api_url
        self._api_key = api_key
        self.cache_dir = cache_dir or Path(_config.bench_cache_dir())

    def _api(self, *, require_key: bool) -> Any:
        try:
            return _Api(self._api_url, self._api_key, require_key=require_key)
        except _ApiError as exc:
            raise _setup_error(exc, "BenchHub") from None

    def cached(self, benchmark_id: str) -> CachedBundle | None:
        target = self.cache_dir / benchmark_id
        try:
            meta = json.loads((target / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        sha = meta.get("sha256") if isinstance(meta, dict) else None
        if not isinstance(sha, str) or not (target / "bundle").is_dir():
            return None
        return CachedBundle(path=bundle_root(target / "bundle"), sha256=sha)

    def info(self, benchmark_id: str) -> RemoteBundle:
        try:
            data = self._api(require_key=False).get(f"/v1/benchmarks/{benchmark_id}")
        except _ApiError as exc:
            raise _setup_error(exc, f"benchmark {benchmark_id}") from None
        access = data.get("access") or {}
        return RemoteBundle(
            benchmark_id=str(data["id"]),
            sha256=str(data["sha256"]),
            size_bytes=int(data["size_bytes"]),
            visibility=str(data.get("visibility", "")),
            can_download=bool(access.get("can_download", False)),
            reason=str(access.get("reason", "")),
        )

    def download(self, benchmark_id: str, progress: Progress | None = None) -> Path:
        api = self._api(require_key=True)
        try:
            path = _bench.download(api, benchmark_id, self.cache_dir, progress=progress)
        except _ApiError as exc:
            raise _setup_error(exc, f"downloading {benchmark_id}") from None
        except _bench.BenchError as exc:
            raise SetupError(
                f"downloading {benchmark_id} failed: {exc}", hint="run the command again to resume"
            ) from None
        return bundle_root(Path(path))

    def whoami(self, api_key: str) -> dict[str, Any]:
        """The account behind ``api_key``. Raises :class:`SetupError` when the key is refused."""
        try:
            me = _Api(self._api_url, api_key).get("/v1/auth/me")
        except _ApiError as exc:
            raise _setup_error(exc, "login") from None
        return dict(me)


def api_key() -> str | None:
    """The key udcli would use: ``UNIDROID_API_KEY``, else udcli's credentials file."""
    key = _config.api_key()
    return str(key) if key else None


def save_api_key(key: str) -> Path:
    """Store ``key`` in udcli's credentials file (private to the user), keeping its other settings."""
    data = dict(_config.load_credentials())
    data["api_key"] = key
    return Path(_config.save_credentials(data))


def safe_extract(archive: Path, target: Path) -> None:
    """Unpack ``archive``, refusing members that would land outside ``target``."""
    try:
        _safe_extract(archive, target)
    except _UnsafeArchive as exc:
        raise SetupError(f"{archive} is not a safe archive: {exc}") from None


def pin_weights(folder: Path) -> dict[str, str]:
    """Hash every file under ``folder/weights`` with udcli's rules and rewrite agent.yaml's ``weights:`` block.

    Returns the new ``{path: sha256}`` block. Raises :class:`PolicyError` when weights/ holds a file that cannot
    be submitted (a symlink, a hidden file, an unsafe name).
    """
    agent = folder / "agent.yaml"
    try:
        local = _agent.hash_weights(folder)
    except _agent.AgentError as exc:
        raise PolicyError(str(exc), hint="weights/ may hold only regular files with safe names") from None
    weights = {str(path): str(item.sha256) for path, item in local.items()}
    text = str(_agent.rewrite_weights_block(agent.read_text(encoding="utf-8"), weights))
    if not weights:  # an empty block would read as null
        text = "\n".join("weights: {}" if line.rstrip() == "weights:" else line for line in text.split("\n"))
    agent.write_text(text, encoding="utf-8")
    return weights
