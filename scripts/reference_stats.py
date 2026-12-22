# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Check FTBench's standard-library statistics against numpy and scipy on random inputs.

FTBench itself does not depend on numpy or scipy; this script is the reference check behind ``report/stats.py``.
Run it in any environment that has numpy and scipy:

    PYTHONPATH=src python scripts/reference_stats.py

It exits 0 when every check passes and prints one line per check.
"""

from __future__ import annotations

import sys


def main() -> int:
    import numpy as np
    from scipy import stats as sps

    from ftbench.report.stats import bootstrap_mean, mcnemar_exact, quantile
    from ftbench.results.load import wilson

    rng = np.random.default_rng(20261222)
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str) -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
        if not ok:
            failures.append(name)

    # Quantiles: linear interpolation, numpy's default method.
    worst = 0.0
    for _ in range(2000):
        values = np.sort(rng.random(rng.integers(1, 200)))
        q = float(rng.random())
        worst = max(worst, abs(quantile(values.tolist(), q) - float(np.quantile(values, q))))
    check("quantile vs numpy.quantile", worst < 1e-12, f"max abs difference {worst:.2e} over 2000 cases")

    # Wilson interval vs scipy's binomtest(...).proportion_ci(method="wilson").
    worst = 0.0
    for n in range(1, 301):
        for k in sorted({0, 1, n // 3, n // 2, n - 1, n}):
            if not 0 <= k <= n:
                continue
            ci = sps.binomtest(k, n).proportion_ci(confidence_level=0.95, method="wilson")
            low, high = wilson(k, n)
            worst = max(worst, abs(low - ci.low), abs(high - ci.high))
    check("Wilson vs scipy binomtest", worst < 1e-9, f"max abs difference {worst:.2e} for n = 1..300")

    # Exact McNemar = two-sided exact binomial test of the discordant pairs at p = 1/2.
    worst = 0.0
    for b in range(0, 61):
        for c in range(0, 61):
            ref = 1.0 if b + c == 0 else float(sps.binomtest(b, b + c, 0.5).pvalue)
            worst = max(worst, abs(mcnemar_exact(b, c) - ref))
    check("McNemar vs scipy binomtest", worst < 1e-12, f"max abs difference {worst:.2e} for 0..60 x 0..60")

    # Bootstrap: the same percentile method in numpy with many more resamples. The random streams differ, and
    # for 0/1 data the resampled means only take values k/n, so the 2.5% point can sit on a jump. The check is
    # therefore on position: our limits must fall between numpy's 2.0% and 3.0% (and 97.0% and 98.0%) points.
    outside = 0
    cases = 40
    for case in range(cases):
        n = int(rng.integers(10, 120))
        values = rng.beta(0.6, 1.4, n) if case % 2 else rng.integers(0, 2, n).astype(float)
        means = values[rng.integers(0, n, size=(200_000, n))].mean(axis=1)
        lo_band = np.quantile(means, [0.02, 0.03])
        hi_band = np.quantile(means, [0.97, 0.98])
        ours = bootstrap_mean(values.tolist())
        outside += not (lo_band[0] <= ours.low <= lo_band[1] and hi_band[0] <= ours.high <= hi_band[1])
    check("bootstrap vs numpy (200k resamples)", outside == 0, f"{outside} of {cases} intervals outside the bands")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
