# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""A starting point: hold the arm where it is, gripper open. Replace ``act`` with your policy.

Observation (arrays batched on axis 0, one row per simulated env):
    cam_exterior_left, cam_exterior_right, cam_wrist  uint8 [N, H, W, 3]  (only those listed in agent.yaml)
    joint_pos    float32 [N, 7]  arm joint positions [rad]
    gripper_pos  float32 [N, 1]  0 open .. 1 closed
    eef_pose     float32 [N, 7]  tool position [m] and wxyz quaternion, in the robot base frame

Action: float32 [N, horizon, 8]: absolute joint targets [rad] for 7 joints, then the gripper (> 0.5 closes).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from brain_comm.brain import Brain


class Policy(Brain):
    def setup(self, device: str, weights_dir: Path, config: dict) -> None:
        self.horizon = int(config["horizon"])
        self.action_dim = int(config["action_dim"])

    def begin_episode(self, episode_ids: list[str], seeds: list[int], instructions: list[str]) -> None:
        self.instructions = list(instructions)

    def act(self, obs: dict[str, np.ndarray], step: int) -> np.ndarray:
        joints = np.asarray(obs["joint_pos"], dtype=np.float32)  # [N, 7]
        target = np.concatenate([joints, np.zeros((joints.shape[0], 1), np.float32)], axis=1)  # gripper open
        return np.repeat(target[:, None, :], self.horizon, axis=1)  # [N, horizon, 8]
