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
| `run.yaml` | What was asked for |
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
| `~/.ftbench` | `FTBENCH_HOME` | Code pinned by suites, and policy presets |
| `./ftbench-runs` | `FTBENCH_RUNS` | Run folders (`--out` overrides it) |
| `~/.unidroid/bench-cache` | `UNIDROID_CACHE_DIR` | Bundles, shared with the `udcli` command |
| | `UNIDROID_API_KEY` | API key, instead of `ftbench login` |
