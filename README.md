<div align="center">

# FTBench

**Benchmark any robot policy. One command.**

Isolated, reproducible Isaac Lab evaluation with confidence intervals and per-skill breakdowns.

[Website](https://unidroid-ai.github.io/FTBench/) · [Docs](https://unidroid-ai.github.io/FTBench/docs/) ·
[Leaderboard](https://unidroid-ai.github.io/FTBench/leaderboard/) · by [Unidroid](https://unidroid.ai)

![License](https://img.shields.io/badge/license-BSD--3--Clause-blue)
![Python](https://img.shields.io/badge/python-3.11%2B-green)
![Status](https://img.shields.io/badge/status-pre--alpha-orange)

</div>

> **Status: pre-alpha.** Machine checks, suites and downloads work today (`doctor`, `login`, `suites`, `pull`).
> `ftbench run` and reports are next; the quick start below describes the planned 0.1 release.

## What it does

FTBench runs your policy against a pinned benchmark suite and gives you a score you can trust and reproduce:

- **One tool.** Install, check your machine, pick a suite, run, read the report.
- **Isolated.** Your policy runs in its own container with no network; the simulator runs in another.
- **Reproducible.** Every suite pins the benchmark bundle, the simulator image and the evaluator by digest or
  commit. Episodes and seeds are identical on every machine.
- **Honest statistics.** Score with a 95% interval, success rate, per-axis breakdown (skill, horizon, clutter,
  scene, instruction, layout) and paired comparison between two policies.
- **Open.** BSD-3-Clause.

## Quick start (planned)

```bash
pip install ftbench
ftbench doctor
ftbench run tabletop-v1 --policy ./my_policy
```

A policy is one Python class (a [brain-comm](https://github.com/Unidroid-AI/brain-comm) `Brain`) plus an
`agent.yaml`. Requirements: Linux, an NVIDIA RTX GPU (RT cores; A100 and H100 are not supported by Isaac Sim's
renderer), Docker and the NVIDIA Container Toolkit.

## Works today

```bash
ftbench doctor                 # GPU, Docker, NVIDIA toolkit, memory, disk, account, downloads
ftbench login                  # free API key from https://unidroid.ai/account/api-keys
ftbench suites list
ftbench suites show tabletop-v1
ftbench pull tabletop-v1       # bundle (sha256 checked against the suite pin), repos, sandbox image
ftbench pull tabletop-v1 --bundle ./franka-tabletop-v2.zip   # or a local archive or folder
```

Exit codes: 0 success, 1 usage, 2 setup (machine or downloads), 3 policy, 4 evaluation.

## Built on

| Project | Role |
|---|---|
| [brain-comm](https://github.com/Unidroid-AI/brain-comm) | The policy interface and wire protocol |
| [isaac-eval](https://github.com/Unidroid-AI/isaac-eval) | Episode scheduling, the lockstep loop and scoring |
| [unidroid-sandbox](https://github.com/Unidroid-AI/unidroid-sandbox) | The pinned Isaac Sim 6.1 + Isaac Lab 3.0 image |
| [task-franka-tabletop](https://github.com/Unidroid-AI/task-franka-tabletop) | The Franka tabletop task |
| [unidroid-cli](https://github.com/Unidroid-AI/unidroid-cli) | Benchmark bundle downloads from Unidroid BenchHub |

## Development

```bash
uv sync --extra dev
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest -m unit
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [DESIGN.md](DESIGN.md).

## License

[BSD-3-Clause](LICENSE). Benchmark bundles are downloaded from Unidroid BenchHub under their own terms; FTBench
does not redistribute them.
