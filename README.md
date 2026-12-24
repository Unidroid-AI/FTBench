<div align="center">

# FTBench

**Benchmark any robot policy. One command.**

Isolated, reproducible Isaac Lab evaluation with confidence intervals and per-skill breakdowns.

[Website](https://unidroid-ai.github.io/FTBench/) · [Docs](https://unidroid-ai.github.io/FTBench/docs/) ·
[Leaderboard](https://unidroid-ai.github.io/FTBench/leaderboard/) · by [Unidroid](https://unidroid.ai)

![License](https://img.shields.io/badge/license-BSD--3--Clause-blue)
![Python](https://img.shields.io/badge/python-3.11%2B-green)
![Status](https://img.shields.io/badge/status-alpha-orange)

</div>

> **Status: alpha.** Version 0.1 has one suite, `tabletop-v1`: 60 tasks for a Franka arm. Commands and options may
> still change between minor versions; the pins of a released suite never do.

## What it does

FTBench runs your policy against a pinned benchmark suite and gives you a score you can trust and reproduce:

- **One tool.** Install, check your machine, pick a suite, run, read the report.
- **Isolated.** Your policy runs in its own container with no network; the simulator runs in another.
- **Reproducible.** Every suite pins the benchmark bundle, the simulator image and the evaluator by digest or
  commit. Episodes and seeds are identical on every machine.
- **Honest statistics.** Score with a 95% interval, success rate, per-axis breakdown (skill, horizon, clutter,
  scene, instruction, layout) and paired comparison between two policies.
- **Open.** BSD-3-Clause.

## Quick start

```bash
pip install ftbench
ftbench doctor                 # checks the machine and names a fix for each problem
ftbench login                  # free API key from https://unidroid.ai/account?tab=keys

# A policy that holds the arm still, and an image to run it in. Replace act() in my_policy/brain/policy.py with yours.
ftbench policy init ./my_policy --template blank
docker build --target slim -t ftbench/brain-python:slim \
  "https://github.com/Unidroid-AI/FTBench.git#main:images/brain-python"

ftbench run tabletop-v1 --policy ./my_policy --brain-image ftbench/brain-python:slim --report
```

FTBench needs Python 3.11 or newer. On a stock Ubuntu, use `uv tool install --python 3.12 ftbench` instead of `pip`.
The first run also downloads the simulator image (about 60 GB on disk) and the benchmark bundle (1.2 GB). `tabletop-v1`
alone means its quick `smoke` tier; `tabletop-v1:full` is the tier that counts.

A policy is one Python class (a [brain-comm](https://github.com/Unidroid-AI/brain-comm) `Brain`) plus an
`agent.yaml`. Requirements: Linux, an NVIDIA RTX GPU (RT cores; A100 and H100 are not supported by Isaac Sim's
renderer), Docker and the NVIDIA Container Toolkit.

## Commands

```bash
ftbench doctor                 # GPU, Docker, NVIDIA toolkit, memory, disk, account, downloads
ftbench login
ftbench suites list
ftbench suites show tabletop-v1
ftbench pull tabletop-v1       # bundle (sha256 checked against the suite pin), repos, sandbox image
ftbench pull tabletop-v1 --bundle ./franka-tabletop-v2.zip   # or a local archive or folder

# Evaluate a policy that holds the arm still (the floor every policy should beat) on the smoke tier:
# every task once, with 48-step episodes (from a clone of this repository)
docker build -t ftbench/brain-minimal:dev images/brain-minimal
ftbench run tabletop-v1:smoke --policy examples/hold_policy --brain-image ftbench/brain-minimal:dev
```

Each run writes a folder under `./ftbench-runs/` with `ftbench-result.json` (score, success rate with a 95%
interval, per-axis breakdown, provenance), the raw isaac-eval outputs, `outcome.json` and the container logs.
The policy container has no network, a read-only root and no capabilities; `--isolation trusted` lifts that for
policies that call a remote server, and marks the result as not leaderboard-eligible.

Bring your own policy, or use a ready one ([docs/policies.md](https://github.com/Unidroid-AI/FTBench/blob/main/docs/policies.md) has the observation and action
interface, the templates and the image):

```bash
ftbench policy init ./my_policy --template blank   # or torch, openpi-remote, gr00t-remote
docker build --target slim -t ftbench/brain-python:slim images/brain-python
ftbench policy check ./my_policy --brain-image ftbench/brain-python:slim   # about a minute, no simulator
ftbench policy hash ./my_policy                    # pin the files in weights/ after changing them
ftbench policy presets                             # ready policies, pinned by image digest, commit and sha256
ftbench run tabletop-v1:smoke --policy-preset pi0.5-droid
```

Read a run, or compare two runs of the same suite tier:

```bash
ftbench report ftbench-runs/<run>                  # terminal summary + report.html in the run folder
ftbench report ftbench-runs/<run> --format md      # or json; --out to write a file, --open to view the HTML
ftbench compare ftbench-runs/<baseline> ftbench-runs/<new>   # B - A, paired episode by episode
ftbench compare <baseline> <new> --format html
ftbench run ... --report                           # write report.html when the run finishes
```

The score's 95% interval is a percentile bootstrap over tasks (the score is the mean of per-task scores);
success rates use Wilson intervals. `compare` refuses runs that did not play the same episodes, pairs every
episode by its id and seed, and reports the score difference with a paired-bootstrap interval, an exact McNemar
test on the episodes only one run solved, and how many episodes played out identically. HTML reports are one
self-contained file (no scripts, fonts or images fetched) that opens offline and prints in a light palette.

Put a full-tier run on the leaderboard (one JSON file in a pull request; nothing is uploaded):

```bash
ftbench submit ftbench-runs/<run> --name "My policy" --organization "My lab"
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
uv run pytest -m integration   # real containers with a fake simulator; needs Docker, no GPU
PYTHONPATH=src python scripts/reference_stats.py   # statistics vs numpy and scipy (needs both)
```

The website is in `site/` (Astro and Starlight, Node.js 22.23 or newer):

```bash
cd site && npm ci
npm run data          # checks leaderboard/ and writes the data and generated pages; data:sample for made-up rows
npm run dev           # or: build, check, links, lighthouse
```

After a new suite version, `python scripts/export_tasks.py <suite>` writes its task list from the bundle.

See [CONTRIBUTING.md](https://github.com/Unidroid-AI/FTBench/blob/main/CONTRIBUTING.md) and [DESIGN.md](https://github.com/Unidroid-AI/FTBench/blob/main/DESIGN.md).

## License

[BSD-3-Clause](https://github.com/Unidroid-AI/FTBench/blob/main/LICENSE). Benchmark bundles are downloaded from Unidroid BenchHub under their own terms; FTBench
does not redistribute them.
