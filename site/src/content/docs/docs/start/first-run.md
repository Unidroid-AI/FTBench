---
title: Your first run
description: Evaluate a policy that holds the arm still, end to end.
---

This run uses a policy that does nothing. It proves that your machine works, and it gives you the floor that every real
policy should beat.

## 1. Make a policy

```bash
ftbench policy init ./my_policy --template blank
docker build --target slim -t ftbench/brain-python:slim \
  "https://github.com/Unidroid-AI/FTBench.git#main:images/brain-python"
```

The second command builds the small image the policy runs in. From a clone, use `images/brain-python` as the last argument.

`my_policy/brain/policy.py` holds a class with an `act()` method. The template holds the joints where they are.

## 2. Check it

```bash
ftbench policy check ./my_policy --brain-image ftbench/brain-python:slim
```

This takes about a minute and does not start the simulator. It loads the policy in its container and sends it two
realistic observations.

## 3. Run it

```bash
ftbench run tabletop-v1:smoke --policy ./my_policy \
  --brain-image ftbench/brain-python:slim --report
```

The `smoke` tier plays every task once, with episodes cut to 48 steps. On our RTX A6000 it took 18 minutes the first
time, most of it building scenes, and 7 minutes after that, because FTBench keeps
[the simulator's cache](/FTBench/docs/reference/files/#the-simulators-cache). The run ends with a summary and a folder
under `./ftbench-runs/`.

:::note
A smoke score is only a check that things work. Few tasks can be finished in 48 steps, so do not compare it with a
`full` score.
:::

The do-nothing policy scores 0.028 with no successes. The score is not zero because a few tasks have a subgoal that is
already met at the start.

## 4. Run the full tier

```bash
ftbench run tabletop-v1:full --policy ./my_policy \
  --brain-image ftbench/brain-python:slim --report
```

180 episodes of up to 600 steps, with a limit of eight hours. This is the tier the leaderboard uses. On our RTX A6000,
this policy took 58 minutes and a pi0.5 policy took 94 minutes.

The do-nothing policy scores 0.028 here too, with 0 of 180 successes. Read your policy's score against that floor.
