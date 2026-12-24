---
title: Files and folders
description: Run folders, caches, environment variables and schemas.
---

## Run folder

`ftbench-runs/<time>_<suite>-<tier>_<policy>/`

| File | Content |
|---|---|
| `ftbench-result.json` | The result: score, counts, axes, pins and provenance. Only for scored runs |
| `outcome.json` | How the run ended, also when it failed |
| `run.yaml` | What was asked for, and whether the simulator's cache was `cold` or `warm` |
| `config/eval.yaml` | The settings passed to the evaluator |
| `out/evaluation_result.json` | The evaluator's own result |
| `out/eval/results.json` | One row per episode |
| `logs/` | Logs of the policy, the simulator and the check |
| `report.html` | Written by `ftbench report` or `ftbench run --report` |

## Schemas

| File | Schema |
|---|---|
| `ftbench-result.json` | [result-v1.json](/FTBench/schemas/result-v1.json) |
| A suite file | [suite-v1.json](/FTBench/schemas/suite-v1.json) |
| A leaderboard entry | [entry-v1.json](/FTBench/schemas/entry-v1.json) |

## Folders and environment variables

| Default | Variable | Content |
|---|---|---|
| `~/.ftbench` | `FTBENCH_HOME` | Code pinned by suites, policy presets and the simulator's cache |
| `./ftbench-runs` | `FTBENCH_RUNS` | Run folders (`--out` overrides it) |
| `~/.unidroid/bench-cache` | `UNIDROID_CACHE_DIR` | Bundles, shared with the `udcli` command |
| | `UNIDROID_API_KEY` | API key, instead of `ftbench login` |

### The simulator's cache

Isaac Sim prepares collision shapes and shaders the first time it loads a scene. FTBench keeps that work in
`~/.ftbench/cache/sim`, one folder per simulator image and bundle, so later runs start faster. The folder for
`tabletop-v1` takes about 4 GB.

- The three most recently used folders stay. You can delete `~/.ftbench/cache/sim` whenever no run is active.
- A new folder is only started with at least 10 GB of free disk space.
- If two runs use the same folder at the same time, the second one runs without a cache.
- A run that is interrupted, times out or ends without a result deletes its folder, so the next run starts clean.
- `ftbench run --no-sim-cache` ignores the cache and starts from nothing.
