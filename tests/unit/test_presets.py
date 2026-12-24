# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Policy presets: loading, and pulling code and weights from a fake web server."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from ftbench.core.errors import SetupError, UsageError
from ftbench.core.models import RepoPin
from ftbench.policy import presets
from ftbench.policy.submission import read_policy

pytestmark = pytest.mark.unit
BASE = "https://weights.example/ckpt/"
FILES = {"params/a.bin": b"a" * 1000, "assets/norm.json": b"{}"}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FakeRepos:
    """Writes the preset's code the way RepoCache would check it out."""

    def __init__(self, root: Path, weights: dict[str, str]) -> None:
        self.root = root
        self.weights = weights
        self.fetched: list[RepoPin] = []

    def fetch(self, pin: RepoPin) -> Path:
        self.fetched.append(pin)
        code = self.root / "code"
        shutil.rmtree(code, ignore_errors=True)
        (code / "brain").mkdir(parents=True)
        (code / ".git").mkdir()
        (code / "brain" / "policy.py").write_text("class P: ...\n")
        agent = {"entry": "policy:P", "horizon": 15, "action_dim": 8, "weights": self.weights}
        (code / "agent.yaml").write_text(yaml.safe_dump(agent))
        return code


class Server:
    """httpx transport serving FILES, with Range support and switchable faults."""

    def __init__(self) -> None:
        self.files = dict(FILES)
        self.requests: list[httpx.Request] = []
        self.fail_after: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        rel = str(request.url).removeprefix(BASE)
        if rel not in self.files:
            return httpx.Response(404)
        data = self.files[rel]
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(len(data))})
        start = int(request.headers.get("range", "bytes=0-")[6:].rstrip("-") or 0)
        if self.fail_after is not None and start == 0 and rel == "params/a.bin":

            def broken() -> Any:
                yield data[: self.fail_after]
                raise httpx.ReadError("connection reset")

            return httpx.Response(200, content=broken())
        if start:
            return httpx.Response(206, content=data[start:])
        return httpx.Response(200, content=data)


def _preset(tmp_path: Path, **over: Any) -> presets.Preset:
    data = {
        "schema": "ftbench.preset/1",
        "id": "test-policy",
        "title": "Test",
        "brain_image": "ghcr.io/x/brain@sha256:" + "a" * 64,
        "code": {"repo": "https://github.com/x/code", "commit": "b" * 40},
        "weights": {"base_url": BASE},
        "licence": "test only",
        **over,
    }
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "preset.yaml"
    path.write_text(yaml.safe_dump(data))
    return presets.load_preset(str(path))


def _pull(tmp_path: Path, server: Server, weights: dict[str, str] | None = None) -> tuple[Path, list[int]]:
    seen: list[int] = []
    repos = FakeRepos(tmp_path, weights if weights is not None else {k: _sha(v) for k, v in FILES.items()})
    client = httpx.Client(transport=httpx.MockTransport(server))
    path = presets.pull_preset(
        _preset(tmp_path),
        repos=repos,  # type: ignore[arg-type]
        client=client,
        progress=lambda d, t: seen.append(d),
    )
    return path, seen


def test_builtin_presets_are_valid_and_pinned() -> None:
    found = presets.builtin_presets()
    assert "pi0.5-droid" in found
    for ref in found:
        p = presets.load_preset(ref)
        assert p.id == ref
        assert "@sha256:" in p.brain_image
        assert len(p.code.commit) == 40


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"brain_image": "ghcr.io/x/brain:latest"}, "pattern"),
        ({"weights": {"base_url": "http://plain/"}}, "https"),
        ({"surprise": 1}, "Extra inputs"),
    ],
)
def test_bad_preset_files_are_refused(tmp_path: Path, over: dict[str, Any], match: str) -> None:
    with pytest.raises(UsageError, match=match):
        _preset(tmp_path, **over)


def test_unknown_preset_lists_the_built_in_ones() -> None:
    with pytest.raises(UsageError) as info:
        presets.load_preset("nope")
    assert info.value.hint is not None
    assert "pi0.5-droid" in info.value.hint


def test_pull_fetches_checks_and_marks_ready(tmp_path: Path) -> None:
    server = Server()
    path, seen = _pull(tmp_path, server)
    assert path == presets.preset_dir(_preset(tmp_path))
    assert (path / "weights" / "params" / "a.bin").read_bytes() == FILES["params/a.bin"]
    assert not (path / ".git").exists()
    assert (path / "train").is_dir()
    assert seen[-1] == sum(len(v) for v in FILES.values())
    assert presets.is_ready(_preset(tmp_path))
    read_policy(path)
    count = len(server.requests)
    _pull(tmp_path, server)  # ready: nothing is fetched again
    assert len(server.requests) == count


def test_a_wrong_digest_deletes_the_file(tmp_path: Path) -> None:
    weights = {k: _sha(v) for k, v in FILES.items()} | {"assets/norm.json": "0" * 64}
    with pytest.raises(SetupError, match=r"norm\.json has sha256"):
        _pull(tmp_path, Server(), weights)
    target = presets.preset_dir(_preset(tmp_path))
    assert not (target / "weights" / "assets" / "norm.json.part").exists()
    assert not presets.is_ready(_preset(tmp_path))


def test_an_interrupted_download_resumes(tmp_path: Path) -> None:
    server = Server()
    server.fail_after = 400
    with pytest.raises(SetupError, match=r"a\.bin failed: ReadError") as info:
        _pull(tmp_path, server)
    assert info.value.hint == "run the pull again to resume"
    part = presets.preset_dir(_preset(tmp_path)) / "weights" / "params" / "a.bin.part"
    assert part.stat().st_size == 400
    server.fail_after = None
    path, _ = _pull(tmp_path, server)
    assert (path / "weights" / "params" / "a.bin").read_bytes() == FILES["params/a.bin"]
    assert any(r.headers.get("range") == "bytes=400-" for r in server.requests)


def test_missing_files_and_unsafe_paths_are_refused(tmp_path: Path) -> None:
    server = Server()
    del server.files["assets/norm.json"]
    with pytest.raises(SetupError, match="HTTP 404"):
        _pull(tmp_path, server)
    with pytest.raises(SetupError, match="unsafe weight path"):
        _pull(tmp_path / "x", Server(), {"../escape": "0" * 64})
    with pytest.raises(SetupError, match="lists no weights"):
        _pull(tmp_path / "y", Server(), {})
