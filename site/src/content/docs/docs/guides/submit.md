---
title: Submit to the leaderboard
description: The entry file, the checks and common refusals.
---

The steps are on the [Submit](/FTBench/submit/) page. This guide covers what gets checked.

```bash
ftbench submit ftbench-runs/<run> --name "My policy" --organization "My lab"
```

The command writes `leaderboard/<suite>/<slug>.json` and uploads nothing.

## What is in the file

Your result (score, counts, pins, GPU and driver, timings), the policy's digest and image, and the episodes, successes
and score of each task. Read it before you publish it.

## Common refusals

| Message | Fix |
|---|---|
| tier smoke is not a leaderboard tier | Run `tabletop-v1:full` |
| isolation is trusted | Run in the default isolated mode. Policies on a remote server cannot be listed |
| the policy image is not pinned by digest | Push the image and pass `--brain-image name@sha256:…` |
| the run is marked as not leaderboard-eligible | The message gives the reason, for example `--sandbox-env` |
| suite sha256 is … | Your FTBench version has another suite definition. Upgrade and run again |

## Check a file yourself

From a clone of the repository:

```bash
uv run python scripts/export_site_data.py --check
```
