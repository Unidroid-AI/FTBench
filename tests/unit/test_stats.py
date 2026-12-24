# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Statistics against hand-computed values. ``scripts/reference_stats.py`` checks the same functions against
numpy and scipy on random inputs."""

from __future__ import annotations

import math

import pytest

from ftbench.report.stats import Interval, bootstrap_mean, bootstrap_means, mcnemar_exact, quantile

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("values", "q", "expected"),
    [
        ([1.0, 2.0, 3.0, 4.0], 0.0, 1.0),
        ([1.0, 2.0, 3.0, 4.0], 1.0, 4.0),
        ([1.0, 2.0, 3.0, 4.0], 0.5, 2.5),  # h = 1.5: halfway between 2 and 3
        ([1.0, 2.0, 3.0, 4.0], 0.25, 1.75),  # h = 0.75
        ([0.0, 10.0], 0.025, 0.25),
        ([7.0], 0.975, 7.0),
    ],
)
def test_quantile_interpolates_like_numpy(values: list[float], q: float, expected: float) -> None:
    assert quantile(values, q) == pytest.approx(expected)


@pytest.mark.parametrize(("values", "q"), [([], 0.5), ([1.0], -0.1), ([1.0], 1.1)])
def test_quantile_refuses_bad_input(values: list[float], q: float) -> None:
    with pytest.raises(ValueError, match=r"no values|q must be"):
        quantile(values, q)


@pytest.mark.parametrize(
    ("only_a", "only_b", "p"),
    [
        (0, 0, 1.0),  # no discordant pairs: no evidence either way
        (1, 6, 0.125),  # 2 * (C(7,0) + C(7,1)) / 2^7 = 16/128
        (6, 1, 0.125),  # symmetric
        (0, 5, 0.0625),  # 2 * 1/32
        (2, 10, 0.03857421875),  # 2 * (1 + 12 + 66) / 4096
        (3, 3, 1.0),  # 2 * 42/64 > 1, capped
    ],
)
def test_mcnemar_exact_matches_hand_computed_values(only_a: int, only_b: int, p: float) -> None:
    assert mcnemar_exact(only_a, only_b) == pytest.approx(p, abs=1e-15)


def test_mcnemar_handles_large_counts_without_overflow() -> None:
    p = mcnemar_exact(400, 600)
    assert 0.0 < p < 1e-9
    assert mcnemar_exact(2000, 2000) == 1.0


def test_mcnemar_refuses_negative_counts() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        mcnemar_exact(-1, 2)


def test_bootstrap_of_constant_values_is_a_point() -> None:
    assert bootstrap_mean([0.4] * 12) == Interval(pytest.approx(0.4), pytest.approx(0.4), pytest.approx(0.4))  # type: ignore[arg-type]


def test_bootstrap_is_deterministic_and_seeded() -> None:
    values = [0.0, 0.1, 0.5, 0.9, 1.0, 0.3, 0.2]
    assert bootstrap_mean(values) == bootstrap_mean(values)
    assert bootstrap_means(values, resamples=50, seed=1) != bootstrap_means(values, resamples=50, seed=2)


def test_bootstrap_interval_is_near_the_normal_approximation() -> None:
    # 100 values, half 0 and half 1: mean 0.5, standard error sqrt(0.25 / 100) = 0.05, so about 0.40 to 0.60.
    interval = bootstrap_mean([0.0, 1.0] * 50)
    assert interval.estimate == 0.5
    assert interval.low == pytest.approx(0.5 - 1.96 * 0.05, abs=0.012)
    assert interval.high == pytest.approx(0.5 + 1.96 * 0.05, abs=0.012)


def test_bootstrap_always_contains_its_estimate() -> None:
    interval = bootstrap_mean([0.0] * 59 + [1.0], resamples=200)
    assert interval.contains(interval.estimate)
    assert interval.low == 0.0


def test_bootstrap_means_are_sorted_and_counted() -> None:
    means = bootstrap_means([1.0, 2.0, 3.0], resamples=300)
    assert len(means) == 300
    assert means == sorted(means)
    assert all(1.0 <= m <= 3.0 for m in means)
    assert not math.isnan(sum(means))


@pytest.mark.parametrize("kwargs", [{"values": []}, {"values": [1.0], "resamples": 0}])
def test_bootstrap_refuses_bad_input(kwargs: dict[str, object]) -> None:
    values = kwargs.pop("values")
    with pytest.raises(ValueError, match=r"no values|at least 1"):
        bootstrap_means(values, **kwargs)  # type: ignore[arg-type]
