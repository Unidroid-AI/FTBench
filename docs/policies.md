# Policies

A policy is a folder and an image:

- **The folder** holds `agent.yaml`, `brain/` (your Python code), `weights/` (files pinned by sha256 in
  `agent.yaml`) and `train/` (how the weights were made). It is mounted read-only into the policy container.
- **The image** has Python, your dependencies and [brain-comm](https://github.com/Unidroid-AI/brain-comm). It
  starts `brain-comm serve`, which imports `entry` from `agent.yaml` and answers the simulator over a Unix
  socket. Its `ai.unidroid.brain-comm.protocol` label must equal the sandbox image's.

## Start from a template

```bash
ftbench policy init ./my_policy --template blank     # numpy only
docker build --target slim -t ftbench/brain-python:slim \
  "https://github.com/Unidroid-AI/FTBench.git#main:images/brain-python"
ftbench policy check ./my_policy --brain-image ftbench/brain-python:slim
ftbench run tabletop-v1:smoke --policy ./my_policy --brain-image ftbench/brain-python:slim
```

| Template | What it is | Image | Isolation |
|---|---|---|---|
| `blank` | Holds the arm still with the gripper open; replace `act()` | `ftbench/brain-python:slim` | isolated |
| `torch` | A small PyTorch network from the robot state to a chunk of joint targets; loads `weights/model.pt` if pinned | `ftbench/brain-python:torch` | isolated |
| `openpi-remote` | Forwards each call to an [OpenPI](https://github.com/Physical-Intelligence/openpi) policy server over its websocket protocol | `ftbench/brain-python:slim` | trusted |
| `gr00t-remote` | Forwards each call to an Isaac-GR00T policy server over ZeroMQ, with the request format of NVIDIA RoboLab's DROID client | `ftbench/brain-python:slim` | trusted |

`images/brain-python` builds two targets: `slim` (Python 3.12, numpy, msgpack, websockets, pyzmq, brain-comm
1.0; about 290 MB) and `torch` (adds PyTorch 2.7.1 for CUDA 12.8; about 11 GB). Add your own dependencies with a
`FROM ftbench/brain-python:<target>` image: isolated runs have no network, so nothing can be installed at start.

After adding or changing files in `weights/`, pin them:

```bash
ftbench policy hash ./my_policy     # rewrites only the weights: block of agent.yaml
```

## The Franka tabletop interface (`tabletop-v1`)

Every call gets arrays batched on axis 0, one row per simulated env:

| Key | Type | Meaning |
|---|---|---|
| `cam_exterior_left`, `cam_exterior_right`, `cam_wrist` | uint8 `[N, H, W, 3]` | 720x1280 RGB, or the cameras and size `agent.yaml` asks for |
| `joint_pos` | float32 `[N, 7]` | arm joint positions [rad] |
| `gripper_pos` | float32 `[N, 1]` | 0 open to 1 closed |
| `eef_pose` | float32 `[N, 7]` | tool position [m] and wxyz quaternion in the robot base frame |

`begin_episode` gets one natural-language instruction per env. `act` returns float32
`[N, horizon, 8]`: absolute joint targets for the 7 arm joints [rad], then the gripper (above 0.5 closes it). The
suite executes the first 8 actions of each chunk, so `horizon` must be 8 or more.

Ask only for the cameras you use, at the size you use; every camera is rendered on every policy step:

```yaml
observation:
  cameras: cam_exterior_left,cam_wrist
  image_hw: 126x224
```

## Check before you run

`ftbench policy check` finds most problems in about a minute instead of after the simulator's 5 to 15 minute
start:

1. the folder and `agent.yaml` (layout, entry, horizon against the suite's chunk of 8);
2. the image (present or pullable, brain-comm protocol equal to the sandbox's);
3. `brain-comm check` in the image (weight hashes, the image's own check hook), with the same isolation as a run;
4. the policy loads and opens its socket (the load time is reported);
5. a probe: two task-shaped calls with 2 envs, random frames for the cameras and size the policy requests (checked
   with the simulator's own rules, so a request the simulator would refuse fails here), a realistic arm pose and
   an instruction. It checks the action shape, NaN and Inf, the latency against the suite's step timeout, and
   whether two identical calls give identical actions.

A probe proves the policy speaks the task's interface, not that it is any good. Exit code 0 means no check
failed, 3 that one did. `--no-probe` skips step 5, `--json` prints the findings for scripts.

## Presets

A preset is a ready policy that FTBench fetches and verifies itself: the brain image pinned by digest, the
policy code by commit, and the weights by the sha256 list in that code's `agent.yaml`.

```bash
ftbench policy presets
ftbench policy pull pi0.5-droid                 # code + 12.4 GB of weights into ~/.ftbench/cache/policies
ftbench run tabletop-v1 --policy-preset pi0.5-droid
```

| Preset | Policy |
|---|---|
| `pi0.5-droid` | Physical Intelligence's released `pi05_droid_jointpos` checkpoint through Unidroid's pi0.5 brain image and the [template-pi05](https://github.com/Unidroid-AI/template-pi05) code; zero-shot on this suite |

Downloads resume after an interruption, and a file whose sha256 does not match is deleted. A preset file
(`schema: ftbench.preset/1`) can also be passed by path.

## Isolation

| `--isolation` | Policy container | Leaderboard |
|---|---|---|
| `isolated` (default) | no network, read-only root, no capabilities, memory and process caps | eligible |
| `trusted` | host network (for a remote policy server) and a writable root; still no capabilities and the same caps | not eligible; recorded in the result |

## Known limits

- **Remote adapters are tested against fake servers only.** The OpenPI template expects a joint-position config
  (`pi05_droid_jointpos`) that returns absolute joint targets; a velocity config will not work as is. The GR00T
  template's end-effector rotation correction comes from RoboLab, whose tool frame may differ from this task's
  `eef_pose`; check it against your model's training data.
- **Docker is the only runner.** Running Isaac Sim natively (without the sandbox image) is deferred: the public
  `isaacsim` wheel renders cameras differently from the pinned 6.1 binary, and scores were not comparable.
