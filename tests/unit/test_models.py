# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from ftbench import SUITE_SCHEMA
from ftbench.core.models import RepoPin, Suite

pytestmark = pytest.mark.unit


def test_builtin_suite_matches_the_schema_version(suite: Suite) -> None:
    assert suite.schema_ == SUITE_SCHEMA
    assert suite.version == 1


def test_suite_digest_is_stable_and_covers_every_pin(suite_data: dict[str, Any]) -> None:
    base = Suite.model_validate(suite_data).sha256()
    assert base == Suite.model_validate(copy.deepcopy(suite_data)).sha256()
    changed = copy.deepcopy(suite_data)
    changed["task"]["commit"] = "0" * 40
    assert Suite.model_validate(changed).sha256() != base


def test_eval_config_render_fills_bundle_and_episodes(suite: Suite) -> None:
    rendered = suite.eval_config.render(benchmark_id="franka-tabletop-v2", num_episodes=3)
    assert rendered["benchmark_env_id"] == "franka-tabletop-v2"
    assert rendered["num_episodes"] == 3
    assert rendered["runtime"] == "brain"
    assert rendered["brain"]["socket_dir"] == "/run/brain"
    assert (rendered["max_episode_steps"], rendered["max_episode_time_s"]) == (600, 40.0)


def test_a_shorter_tier_scales_the_time_limit_with_the_steps(suite: Suite) -> None:
    rendered = suite.eval_config.render(benchmark_id="b", num_episodes=1, max_episode_steps=48)
    assert (rendered["max_episode_steps"], rendered["max_episode_time_s"]) == (48, 3.2)


@pytest.mark.parametrize(
    ("tier", "message"),
    [
        ({"num_episodes": 1, "max_episode_steps": 48, "leaderboard": True}, "must run full-length episodes"),
        ({"num_episodes": 1, "max_episode_steps": 4}, "between 8 and 600"),
        ({"num_episodes": 1, "max_episode_steps": 601}, "between 8 and 600"),
    ],
)
def test_tier_episode_length_is_checked(suite_data: dict[str, Any], tier: dict[str, Any], message: str) -> None:
    data = copy.deepcopy(suite_data)
    data["tiers"]["quick"] = tier
    with pytest.raises(ValidationError, match=message):
        Suite.model_validate(data)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("bundle", "sha256"), "abc"),
        (("sandbox", "image"), "ghcr.io/unidroid-ai/sandbox-isaaclab:6.1-3.0"),  # a tag is not a pin
        (("evaluator", "commit"), "main"),
        (("evaluator", "repo"), "git@github.com:Unidroid-AI/isaac-eval.git"),
        (("eval_config", "seeds"), [1]),  # ignored in brain mode, so refused
        (("eval_config", "brain", "socket_dir"), "/tmp/brain"),
        (("tiers", "smoke", "num_episodes"), 0),
        (("default_tier",), "nightly"),
        (("unknown_key",), 1),
    ],
)
def test_suite_rejects_invalid_pins_and_unknown_keys(
    suite_data: dict[str, Any], path: tuple[str, ...], value: Any
) -> None:
    data = copy.deepcopy(suite_data)
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValidationError):
        Suite.model_validate(data)


def test_repo_pin_name_strips_git_suffix() -> None:
    pin = RepoPin(repo="https://github.com/Unidroid-AI/isaac-eval.git", commit="a" * 40)
    assert pin.name == "isaac-eval"
