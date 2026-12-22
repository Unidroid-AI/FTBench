---
title: Suites and tiers
description: What a suite pins, and why it never changes.
---

## Suite

A suite is a versioned benchmark. Its file pins everything that affects a score:

- the **bundle** (scenes, objects, instructions and success tests), by sha256;
- the **sandbox image** (Isaac Sim, Isaac Lab), by digest;
- the **evaluator** and **task code**, by commit;
- the **scorer** and the evaluation settings.

A released suite is never edited. Any change to a pin is a new version (`tabletop-v2`) with its own leaderboard.

```bash
ftbench suites list
ftbench suites show tabletop-v1
```

## Tier

A tier is a run size, named after a colon: `tabletop-v1:smoke`.

| Tier | Episodes | Use |
|---|---|---|
| `smoke` (default) | 60, cut to 48 steps | Does my policy run at all? |
| `full` | 180, up to 600 steps | Real scores and the leaderboard |

## Your own suite

`ftbench run ./my-suite.yaml` accepts a suite file by path. The format is described by the
[suite schema](/FTBench/schemas/suite-v1.json). A Python package can also register suites through the `ftbench.suites`
entry-point group. Only built-in suites have a leaderboard.
