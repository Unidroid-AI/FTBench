# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ftbench.catalog.manifest import read_bundle
from ftbench.core.errors import SetupError

pytestmark = pytest.mark.unit
BundleFactory = Callable[..., Path]


def test_reads_identity_and_task_count(make_bundle: BundleFactory) -> None:
    info = read_bundle(make_bundle(tasks=5))
    assert (info.id, info.format, info.schema, info.version, info.seed_salt, info.task_count) == (
        "franka-tabletop-v2",
        "isaac-eval",
        "tabletop/2",
        "test-v1",
        "salt",
        5,
    )


def test_missing_manifest_says_which_folder_to_pass(tmp_path: Path) -> None:
    with pytest.raises(SetupError) as exc:
        read_bundle(tmp_path)
    assert exc.value.hint is not None
    assert "manifest.yaml" in exc.value.hint


@pytest.mark.parametrize(
    ("manifest", "benchmark", "message"),
    [
        ({"format": "mujoco"}, None, "not supported"),
        ({"name": None}, None, "missing: name"),
        (None, {"tasks": []}, "lists no tasks"),
        (None, {"seed_salt": None}, "missing: seed_salt"),
    ],
)
def test_rejects_bundles_isaac_eval_cannot_run(
    make_bundle: BundleFactory, manifest: dict[str, Any] | None, benchmark: dict[str, Any] | None, message: str
) -> None:
    with pytest.raises(SetupError, match=message):
        read_bundle(make_bundle(manifest=manifest, benchmark=benchmark))


def test_rejects_a_manifest_that_is_not_a_mapping(tmp_path: Path) -> None:
    (tmp_path / "manifest.yaml").write_text("- just\n- a list\n")
    with pytest.raises(SetupError, match="not a YAML mapping"):
        read_bundle(tmp_path)
