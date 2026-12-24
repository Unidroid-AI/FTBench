---
title: Troubleshooting
description: Common problems and where to look.
---

Start with `ftbench doctor`. Every error names its cause and a fix, and the
[exit code](/FTBench/docs/reference/exit-codes/) says whose problem it is.

## Where the logs are

In the run folder: `logs/brain.log` (your policy), `logs/sandbox.log` (the simulator), `logs/check.log` (the check before
the run) and `outcome.json` (the reason for a failure). `ftbench run --verbose` shows the simulator's output live, and
`--keep-containers` leaves the containers for inspection.

## The policy

| Problem | What to do |
|---|---|
| It fails to load, or the action shape is wrong | Run `ftbench policy check`: it shows the same problem in about a minute |
| A Python package is missing | Isolated containers have no network. Add the package to your image |
| It cannot write a file | The root is read-only in isolated mode. Write to `/tmp` |
| "the simulator would refuse the policy's observation request" | Fix `cameras` or `image_hw` in `agent.yaml` |
| It times out | The limit is 120 s for one `act` call. Warm the model up in `setup()` |

## The machine

| Problem | What to do |
|---|---|
| "the sandbox sees no GPU" | Check the NVIDIA Container Toolkit with `ftbench doctor` |
| The GPU has no RT cores | Use an RTX GPU. There is no workaround |
| Out of GPU memory | The simulator and the policy share the GPU. Free it, or use a smaller policy |
| A container is killed | It reached its cap: see `--brain-memory` and `--sandbox-memory`. Keep the total below your free memory. Loading a model can need far more than running it: our pi0.5 policy peaked at about 12 GB, then settled at about 5 GB |
| The start seems stuck | The first run on a benchmark takes 5 to 15 minutes to start, because it fills [the simulator's cache](/FTBench/docs/reference/files/#the-simulators-cache). `--verbose` shows progress |

## Downloads

A sha256 mismatch means that the file is not the one the suite pins. FTBench does not use it. Run `ftbench pull` again; if
it happens twice, please [open an issue](https://github.com/Unidroid-AI/FTBench/issues).
