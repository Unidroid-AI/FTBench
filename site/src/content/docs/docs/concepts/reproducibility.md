---
title: Reproducibility
description: What is identical between runs and what is not.
---

## The same every time

- **Episodes.** Their ids, seeds and order come from the bundle, so every run of a tier plays the same list.
- **Software.** The simulator image, evaluator, task code and bundle are checked against the suite's pins before a run.
- **Your policy.** The result records a sha256 over `agent.yaml` and `brain/`. `agent.yaml` lists the sha256 of every
  weight file, so the digest covers the weights too.

## What can still differ

GPU physics and rendering are not guaranteed to be bit-identical across GPUs and drivers, and some policies sample. So a
repeated run can give a slightly different score.

`ftbench compare` counts the episodes that played out identically in both runs, from a hash of the recorded motion.
`ftbench policy check` tells you whether your policy answers the same input twice with the same actions.

## Reproduce a leaderboard entry

Open the entry on the [leaderboard](/FTBench/leaderboard/), get its policy folder from the code link, and run the command
shown there. Then compare the policy sha256 in your report with the one on the board.
