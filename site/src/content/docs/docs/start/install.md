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
| Disk | About 60 GB for the simulator image, 3 GB for the benchmark bundle and 4 GB for the simulator's cache |
| Python | 3.11 or newer |

Data-centre GPUs without RT cores (A100, H100, H200, V100 and similar) cannot render the cameras.

## Install

In a virtual environment with Python 3.11 or newer:

```bash
pip install ftbench
```

Ubuntu 22.04 comes with Python 3.10, and Ubuntu 24.04 does not let `pip` install into the system Python. On both,
[uv](https://docs.astral.sh/uv/) installs the command with its own Python:

```bash
uv tool install --python 3.12 ftbench
```

To work on FTBench itself, install it from a clone with [uv](https://docs.astral.sh/uv/):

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
[unidroid.ai/account?tab=keys](https://unidroid.ai/account?tab=keys), then:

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
