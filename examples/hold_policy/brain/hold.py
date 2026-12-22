# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Hold the current arm pose with the gripper open."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from brain_comm.brain import Brain


class HoldBrain(Brain):
    """Repeats the observed joint positions for every step of the chunk."""

    def setup(self, device: str, weights_dir: Path, config: dict) -> None:
        self.horizon = int(config["horizon"])

    def begin_episode(self, episode_ids: list[str], seeds: list[int], instructions: list[str]) -> None:
        return None

    def act(self, obs: dict[str, np.ndarray], step: int) -> np.ndarray:
        arm = np.asarray(obs["joint_pos"], dtype=np.float32)  # [envs, 7] in rad
        target = np.concatenate([arm, np.zeros((arm.shape[0], 1), dtype=np.float32)], axis=1)  # finger 0 = open
        return np.repeat(target[:, None, :], self.horizon, axis=1)
