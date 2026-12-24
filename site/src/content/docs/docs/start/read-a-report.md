---
title: Read a report
description: What the numbers in a report mean and which ones to trust.
---

```bash
ftbench report ftbench-runs/<run>
```

This prints a summary and writes `report.html`, a single file that opens offline. `--format md` and `--format json` are
for papers and scripts.

## The headline

| Number | Meaning |
|---|---|
| **Score** | Mean of the task scores, 0 to 1. Partial progress earns credit |
| **95% interval** | How much the score could move with other tasks like these |
| **Success rate** | Share of episodes that finished the task, with a Wilson interval |

A score can be well above the success rate: a policy that often gets halfway earns progress credit.

## By axis

Success split by skill, horizon, clutter and scene. Look at the episode count and the interval before you read anything
into a difference: a level with 24 episodes has an interval of up to 40 points.

## Provenance

The digests and commits of everything that ran, the GPU and driver, and whether the run can go on the leaderboard. If it
cannot, the report says why.

The formulas are on the [Methodology](/FTBench/methodology/) page.
