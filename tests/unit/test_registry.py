# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from ftbench.core.errors import SetupError, UsageError
from ftbench.core.models import ScoreTolerance
from ftbench.suites.registry import DEFAULT_SUITE, Registry

pytestmark = pytest.mark.unit


class FakeEntryPoint:
    def __init__(self, name: str, factory: Callable[[], Path]) -> None:
        self.name = name
        self.value = f"plugin_pkg:{name}"
        self.dist = None
        self._factory = factory

    def load(self) -> Callable[[], Path]:
        return self._factory


def _write(tmp_path: Path, data: dict[str, Any], name: str = "suite.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data))
    return path


def test_builtin_suite_is_listed() -> None:
    entries = Registry(entry_points=[]).entries()
    assert [(e.suite.id, e.origin) for e in entries] == [(DEFAULT_SUITE, "built-in")]


@pytest.mark.parametrize(("ref", "tier"), [("tabletop-v1", "smoke"), ("tabletop-v1:full", "full")])
def test_resolve_picks_the_named_or_default_tier(ref: str, tier: str) -> None:
    _, name, chosen = Registry(entry_points=[]).resolve(ref)
    assert name == tier
    assert chosen.num_episodes == {"smoke": 1, "full": 3}[tier]


def test_unknown_suite_lists_the_known_ones() -> None:
    with pytest.raises(UsageError) as exc:
        Registry(entry_points=[]).get("tabletop-v9")
    assert exc.value.hint is not None
    assert DEFAULT_SUITE in exc.value.hint


def test_unknown_tier_lists_the_tiers() -> None:
    with pytest.raises(UsageError, match="no tier 'nightly'"):
        Registry(entry_points=[]).resolve("tabletop-v1:nightly")


def test_suite_file_by_path_with_and_without_tier(tmp_path: Path, suite_data: dict[str, Any]) -> None:
    path = _write(tmp_path, {**suite_data, "id": "custom-v2"})
    registry = Registry(entry_points=[])
    assert registry.get(str(path)).suite.id == "custom-v2"
    entry, tier, _ = registry.resolve(f"{path}:full")
    assert (entry.origin, tier) == (str(path), "full")


def test_invalid_suite_file_names_the_bad_field(tmp_path: Path, suite_data: dict[str, Any]) -> None:
    path = _write(tmp_path, {**suite_data, "bundle": {**suite_data["bundle"], "sha256": "short"}})
    with pytest.raises(SetupError, match=r"bundle\.sha256"):
        Registry(entry_points=[]).get(str(path))


def test_plugin_suites_are_added(tmp_path: Path, suite_data: dict[str, Any]) -> None:
    path = _write(tmp_path, {**suite_data, "id": "kitchen-v1"})
    registry = Registry(entry_points=[FakeEntryPoint("kitchen", lambda: path)])  # type: ignore[list-item]
    origins = {e.suite.id: e.origin for e in registry.entries()}
    assert origins["kitchen-v1"] == "plugin:plugin_pkg:kitchen"


def test_plugin_cannot_replace_a_builtin_suite(tmp_path: Path, suite_data: dict[str, Any]) -> None:
    path = _write(tmp_path, suite_data)
    with pytest.raises(SetupError, match="already provides"):
        Registry(entry_points=[FakeEntryPoint("evil", lambda: path)])  # type: ignore[list-item]


def test_broken_plugin_names_itself() -> None:
    def broken() -> Path:
        raise RuntimeError("boom")

    with pytest.raises(SetupError, match=r"'broken' .* boom"):
        Registry(entry_points=[FakeEntryPoint("broken", broken)])  # type: ignore[list-item]


def test_a_published_suite_keeps_its_digest() -> None:
    """Results and leaderboard entries name it. A new suite field must not change it: see ``Suite.sha256``."""
    suite = Registry(entry_points=[]).get_id("tabletop-v1").suite
    assert suite.sha256() == "baee65d28f26f71b278f2f9b85cf3578c23c809223c7708c89ede2a0cd01041b"
    newer = suite.model_copy(update={"score_tolerance": ScoreTolerance(score=0.03)})
    assert newer.sha256() != suite.sha256()
    driver = suite.model_copy(update={"sandbox": suite.sandbox.model_copy(update={"min_driver": "580.95.05"})})
    assert driver.sha256() != suite.sha256()
