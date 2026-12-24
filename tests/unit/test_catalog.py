# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from unidroid_cli.http import ApiError

from ftbench.catalog import udcli
from ftbench.catalog.benchhub import BenchHubSource
from ftbench.catalog.local import LocalSource, sha256_file
from ftbench.catalog.udcli import BenchHub, CachedBundle, Progress, RemoteBundle, bundle_root
from ftbench.core.errors import SetupError
from ftbench.core.models import BundlePin

pytestmark = pytest.mark.unit
BundleFactory = Callable[..., Path]

PIN = BundlePin(benchmark_id="franka-tabletop-v2", sha256="a" * 64, size_bytes=10)


class FakeHub:
    """Serves one bundle folder. ``served_sha`` is what the server claims; ``stored_sha`` what the cache records."""

    def __init__(self, folder: Path, *, served_sha: str = PIN.sha256, can_download: bool = True) -> None:
        self.folder = folder
        self.served_sha = served_sha
        self.stored_sha = served_sha
        self.can_download = can_download
        self.cache: CachedBundle | None = None
        self.calls: list[str] = []

    def cached(self, benchmark_id: str) -> CachedBundle | None:
        return self.cache

    def info(self, benchmark_id: str) -> RemoteBundle:
        self.calls.append("info")
        return RemoteBundle(benchmark_id, self.served_sha, 10, "public", self.can_download, "private window closed")

    def download(self, benchmark_id: str, progress: Progress | None = None) -> Path:
        self.calls.append("download")
        if progress:
            progress(10, 10)
        self.cache = CachedBundle(self.folder, self.stored_sha)
        return self.folder


def test_cached_bundle_matching_the_pin_needs_no_network(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle())
    hub.cache = CachedBundle(hub.folder, PIN.sha256)
    handle = BenchHubSource(hub, has_key=False).resolve(PIN)
    assert handle.verified
    assert handle.info.task_count == 3
    assert hub.calls == []


def test_downloads_when_not_cached_and_reports_progress(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle())
    seen: list[tuple[int, int]] = []
    handle = BenchHubSource(hub, has_key=True).resolve(PIN, progress=lambda d, t: seen.append((d, t)))
    assert hub.calls == ["info", "download"]
    assert seen == [(10, 10)]
    assert handle.sha256 == PIN.sha256
    assert handle.source == "benchhub"


def test_refuses_a_bundle_the_server_replaced(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle(), served_sha="b" * 64)
    with pytest.raises(SetupError, match="different franka-tabletop-v2"):
        BenchHubSource(hub, has_key=True).resolve(PIN)
    assert "download" not in hub.calls


def test_stale_cache_is_replaced_by_the_pinned_download(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle())
    hub.cache = CachedBundle(hub.folder, "c" * 64)
    BenchHubSource(hub, has_key=True).resolve(PIN)
    assert hub.calls == ["info", "download"]


def test_download_without_a_key_says_how_to_log_in(make_bundle: BundleFactory) -> None:
    with pytest.raises(SetupError) as exc:
        BenchHubSource(FakeHub(make_bundle()), has_key=False).resolve(PIN)
    assert exc.value.hint == udcli.LOGIN_HINT


def test_refused_access_passes_on_the_server_reason(make_bundle: BundleFactory) -> None:
    with pytest.raises(SetupError, match="private window closed"):
        BenchHubSource(FakeHub(make_bundle(), can_download=False), has_key=True).resolve(PIN)


def test_download_recorded_with_another_digest_is_refused(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle())
    hub.stored_sha = "d" * 64
    with pytest.raises(SetupError, match="does not match the pinned sha256"):
        BenchHubSource(hub, has_key=True).resolve(PIN)


def test_bundle_with_another_id_is_refused(make_bundle: BundleFactory) -> None:
    hub = FakeHub(make_bundle(bundle_id="other-bundle"))
    hub.cache = CachedBundle(hub.folder, PIN.sha256)
    with pytest.raises(SetupError, match="other-bundle"):
        BenchHubSource(hub).resolve(PIN)


# ---------------------------------------------------------------- local


def _zip(folder: Path, out: Path, *, prefix: str = "") -> Path:
    with zipfile.ZipFile(out, "w") as zf:
        for path in sorted(folder.rglob("*")):
            zf.write(path, prefix + path.relative_to(folder).as_posix())
    return out


def test_local_folder_is_usable_but_unverified(make_bundle: BundleFactory) -> None:
    handle = LocalSource(make_bundle()).resolve(PIN)
    assert (handle.source, handle.sha256, handle.verified) == ("local", None, False)


@pytest.mark.parametrize("prefix", ["", "franka-tabletop-v2/"])
def test_local_archive_matching_the_pin_is_verified_and_unpacked_once(
    make_bundle: BundleFactory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    extractions: list[Path] = []
    real_extract = udcli.safe_extract

    def counting_extract(archive: Path, target: Path) -> None:
        extractions.append(archive)
        real_extract(archive, target)

    monkeypatch.setattr("ftbench.catalog.local.safe_extract", counting_extract)
    archive = _zip(make_bundle(), tmp_path / "bundle.zip", prefix=prefix)
    pin = PIN.model_copy(update={"sha256": sha256_file(archive)})
    source = LocalSource(archive, cache=tmp_path / "cache")
    first = source.resolve(pin)
    second = source.resolve(pin)
    assert first.verified
    assert (first.path / "manifest.yaml").is_file()
    assert second.path == first.path
    assert len(extractions) == 1


def test_local_archive_with_another_digest_is_unverified(make_bundle: BundleFactory, tmp_path: Path) -> None:
    archive = _zip(make_bundle(), tmp_path / "bundle.zip")
    handle = LocalSource(archive, cache=tmp_path / "cache").resolve(PIN)
    assert handle.sha256 == sha256_file(archive)
    assert not handle.verified


def test_unsafe_archive_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../escape.txt", "x")
    with pytest.raises(SetupError, match="not a safe archive"):
        LocalSource(archive, cache=tmp_path / "cache").resolve(PIN)
    assert not (tmp_path / "escape.txt").exists()


def test_local_path_that_is_not_a_bundle(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hi")
    with pytest.raises(SetupError, match="neither a bundle folder nor an archive"):
        LocalSource(tmp_path / "notes.txt").resolve(PIN)


# ---------------------------------------------------------------- udcli facade


def test_reads_udcli_cache_metadata(make_bundle: BundleFactory, tmp_path: Path) -> None:
    cache = tmp_path / "bench-cache"
    target = cache / "franka-tabletop-v2"
    (target / "bundle").mkdir(parents=True)
    shutil.copytree(make_bundle(), target / "bundle" / "wrapped")
    hub = BenchHub(cache_dir=cache)
    assert hub.cached("franka-tabletop-v2") is None  # no meta.json yet
    (target / "meta.json").write_text(json.dumps({"sha256": PIN.sha256}))
    cached = hub.cached("franka-tabletop-v2")
    assert cached == CachedBundle(target / "bundle" / "wrapped", PIN.sha256)


def test_bundle_root_keeps_a_folder_with_several_entries(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert bundle_root(tmp_path) == tmp_path


@pytest.mark.parametrize(
    ("status", "expected"),
    [(0, "network"), (401, udcli.LOGIN_HINT), (404, None), (500, None)],
)
def test_api_errors_become_setup_errors_with_hints(status: int, expected: str | None) -> None:
    error = udcli._setup_error(ApiError(status, "detail"), "thing")
    assert "detail" in error.message
    if expected is None:
        assert error.hint is None
    else:
        assert error.hint is not None
        assert expected in error.hint


def test_save_api_key_keeps_other_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    from unidroid_cli import config

    config.save_credentials({"api_url": "https://example.test"})
    udcli.save_api_key("unidroid_test")
    assert config.load_credentials() == {"api_url": "https://example.test", "api_key": "unidroid_test"}
    monkeypatch.delenv("UNIDROID_API_URL")
    assert udcli.api_key() == "unidroid_test"


class FakeApi:
    def __init__(self, api_url: str | None = None, api_key: str | None = None, require_key: bool = True) -> None:
        if require_key and not api_key:
            raise ApiError(401, "not logged in")
        self.key = api_key

    def get(self, path: str) -> dict[str, object]:
        if path == "/v1/auth/me":
            return {"email": "dev@example.test"}
        return {
            "id": "franka-tabletop-v2",
            "sha256": PIN.sha256,
            "size_bytes": 10,
            "visibility": "public",
            "access": {"can_download": True, "reason": "public benchmark"},
        }


def test_benchhub_info_download_and_whoami_through_udcli(
    monkeypatch: pytest.MonkeyPatch, make_bundle: BundleFactory, tmp_path: Path
) -> None:
    from unidroid_cli import bench

    folder = make_bundle()
    monkeypatch.setattr(udcli, "_Api", FakeApi)
    monkeypatch.setattr(bench, "download", lambda api, bench_id, cache_dir, progress=None: folder)
    hub = BenchHub(api_key="unidroid_x", cache_dir=tmp_path)
    assert hub.info("franka-tabletop-v2") == RemoteBundle(
        "franka-tabletop-v2", PIN.sha256, 10, "public", True, "public benchmark"
    )
    assert hub.download("franka-tabletop-v2") == folder
    assert hub.whoami("unidroid_x") == {"email": "dev@example.test"}


def test_benchhub_download_errors_become_setup_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from unidroid_cli import bench

    def broken(api: object, bench_id: str, cache_dir: Path, progress: object = None) -> Path:
        raise bench.BenchError("connection reset")

    monkeypatch.setattr(udcli, "_Api", FakeApi)
    monkeypatch.setattr(bench, "download", broken)
    with pytest.raises(SetupError) as exc:
        BenchHub(api_key="unidroid_x", cache_dir=tmp_path).download("franka-tabletop-v2")
    assert exc.value.hint == "run the command again to resume"
    with pytest.raises(SetupError) as exc:
        BenchHub(cache_dir=tmp_path).download("franka-tabletop-v2")  # no key
    assert exc.value.hint == udcli.LOGIN_HINT
