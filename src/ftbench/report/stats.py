# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Statistics for reports and comparisons. Standard library only, deterministic.

* **Wilson interval** for success rates (:func:`ftbench.results.load.wilson`).
* **Percentile bootstrap** over tasks for the score. The suite's score is the mean of per-task scores, so tasks are
  the resampling unit: it answers "how much would the score move on a different draw of tasks like these?".
* **Paired bootstrap** of per-task score differences for two runs of the same suite.
* **Exact McNemar test** on the episodes where exactly one of two runs succeeded.

Quantiles use linear interpolation between order statistics (numpy's default), so the results can be checked
against numpy and scipy (``scripts/reference_stats.py``).
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from ftbench.results.load import wilson

__all__ = ["Interval", "bootstrap_mean", "mcnemar_exact", "quantile", "wilson"]

RESAMPLES = 10_000
SEED = 20261222


@dataclass(frozen=True)
class Interval:
    """A point estimate with a 95% interval."""

    estimate: float
    low: float
    high: float

    def contains(self, value: float) -> bool:
        return self.low <= value <= self.high


def quantile(sorted_values: Sequence[float], q: float) -> float:
    """The ``q`` quantile of already sorted values, interpolating linearly between order statistics."""
    if not sorted_values:
        raise ValueError("no values")
    if not 0.0 <= q <= 1.0:
        raise ValueError(f"q must be in [0, 1], got {q}")
    h = (len(sorted_values) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (h - lo) * (sorted_values[hi] - sorted_values[lo])


def bootstrap_means(values: Sequence[float], *, resamples: int = RESAMPLES, seed: int = SEED) -> list[float]:
    """Sorted means of ``resamples`` resamples (with replacement) of ``values``. Same seed, same answer."""
    if not values:
        raise ValueError("no values")
    if resamples < 1:
        raise ValueError("resamples must be at least 1")
    rng = random.Random(seed)
    n = len(values)
    return sorted(math.fsum(rng.choices(values, k=n)) / n for _ in range(resamples))


def bootstrap_mean(values: Sequence[float], *, resamples: int = RESAMPLES, seed: int = SEED) -> Interval:
    """Mean of ``values`` with a 95% percentile-bootstrap interval."""
    means = bootstrap_means(values, resamples=resamples, seed=seed)
    estimate = math.fsum(values) / len(values)
    low, high = quantile(means, 0.025), quantile(means, 0.975)
    # Rounding in the resampled sums must not put the estimate outside its own interval.
    return Interval(estimate, min(low, estimate), max(high, estimate))


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts (episodes only A, or only B, succeeded).

    Under "no difference" each discordant episode is a fair coin, so this is a two-sided binomial test of
    ``min(only_a, only_b)`` out of ``only_a + only_b`` at p = 1/2. 1.0 when there are no discordant episodes.
    """
    if only_a < 0 or only_b < 0:
        raise ValueError("counts must be non-negative")
    n = only_a + only_b
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1))
    return min(1.0, 2 * tail / 2**n)
