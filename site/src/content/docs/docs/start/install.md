---
title: Install
description: Requirements, installation and the first downloads.
---

## Requirements

| | Needed |
|---|---|
| System | Linux with Docker Engine and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) |
| GPU | An NVIDIA RTX GPU **with RT cores**, 24 GB or more. The simulator and your policy share it |
| Memory | 32 GB or more. The default container caps are 32 GB for the simulator and 16 GB for the policy |
| Disk | About 60 GB for the simulator image and 3 GB for the benchmark bundle |
| Python | 3.11 or newer |

Data-centre GPUs without RT cores (A100, H100, H200, V100 and similar) cannot render the cameras.

## Install

From version 0.1:

```bash
pip install ftbench
```

Before that, from a clone, with [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/Unidroid-AI/FTBench
cd FTBench
uv sync
source .venv/bin/activate
```

FTBench itself is small. It needs no Isaac Sim, PyTorch or CUDA on your machine: those live in the containers.

## Check the machine

```bash
ftbench doctor
```

It checks the GPU, Docker, memory, disk, your account and the suite's downloads, and prints a fix next to every
problem. It exits with code 2 when something would stop a run.

## Log in and download

Bundles come from Unidroid BenchHub. Create a free API key at
[unidroid.ai/account/api-keys](https://unidroid.ai/account/api-keys), then:

```bash
ftbench login
ftbench pull tabletop-v1
```

`pull` fetches the bundle, the evaluator and task code, and the simulator image. It checks each against the suite's
pin and refuses anything that differs. You can skip it: `ftbench run` pulls whatever is missing.

Without an account, use a bundle you already have:

```bash
ftbench pull tabletop-v1 --bundle ./franka-tabletop-v2.zip
```
