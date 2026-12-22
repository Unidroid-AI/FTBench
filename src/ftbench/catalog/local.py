# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Bundles from the local disk: an unpacked folder, or a ``.zip`` / ``.tar.gz`` archive.

An archive whose sha256 equals the suite's pin is as good as a BenchHub download (``verified``). A folder
cannot be checked against the pin, so runs on it are marked unverified and cannot be submitted.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ftbench.catalog.base import BundleHandle
from ftbench.catalog.manifest import read_bundle
from ftbench.catalog.udcli import Progress, bundle_root, safe_extract
from ftbench.core import paths
from ftbench.core.errors import SetupError
from ftbench.core.models import BundlePin

ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz")
_CHUNK = 8 << 20


def sha256_file(path: Path, progress: Progress | None = None) -> str:
    total = path.stat().st_size
    digest = hashlib.sha256()
    done = 0
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, total)
    return digest.hexdigest()


def is_archive(path: Path) -> bool:
    return path.is_file() and path.name.lower().endswith(ARCHIVE_SUFFIXES)


class LocalSource:
    name = "local"

    def __init__(self, path: Path, *, cache: Path | None = None) -> None:
        self.path = path.expanduser()
        self.cache = cache or paths.home() / "cache" / "bundles"

    def resolve(self, pin: BundlePin, *, progress: Progress | None = None) -> BundleHandle:
        if self.path.is_dir():
            folder = bundle_root(self.path)
            return BundleHandle(path=folder, info=read_bundle(folder), source=self.name, sha256=None, verified=False)
        if not is_archive(self.path):
            raise SetupError(
                f"{self.path} is neither a bundle folder nor an archive",
                hint=f"pass a folder that holds manifest.yaml, or one of: {', '.join(ARCHIVE_SUFFIXES)}",
            )
        sha = sha256_file(self.path, progress)
        target = self.cache / sha
        done_marker = self.cache / f"{sha}.complete"  # outside target, so bundle_root still sees one folder
        if not done_marker.is_file():
            scratch = self.cache / f".{sha}.unpack"
            shutil.rmtree(scratch, ignore_errors=True)
            safe_extract(self.path, scratch)
            shutil.rmtree(target, ignore_errors=True)
            scratch.rename(target)
            done_marker.touch()
        folder = bundle_root(target)
        return BundleHandle(
            path=folder, info=read_bundle(folder), source=self.name, sha256=sha, verified=sha == pin.sha256
        )
