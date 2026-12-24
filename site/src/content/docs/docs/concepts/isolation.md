---
title: Isolation
description: What the policy container can and cannot do.
---

Every run uses two containers that share one folder with a Unix socket.

| | Policy container | Simulator container |
|---|---|---|
| Runs | Your code, through `brain-comm serve` | Isaac Sim, the evaluator and the task |
| Network | None | Yes: Isaac Sim fetches a few assets |
| Root filesystem | Read-only | Writable |
| Sees | Your policy folder (read-only), a cache, the socket | The bundle, evaluator and task (read-only), the output folder, the socket, its own cache from earlier runs |
| Memory cap | 16 GB (`--brain-memory`) | 32 GB (`--sandbox-memory`) |

The policy container also drops all Linux capabilities and cannot gain privileges. The policy receives observations and an
instruction, and returns actions. It has no access to the scene files, the success tests, the results or the
simulator's cache.

## Trusted mode

`--isolation trusted` gives the policy container the host network and a writable root filesystem. You need it for a
policy that calls a remote model server. The result records it, and it cannot go on the leaderboard.
