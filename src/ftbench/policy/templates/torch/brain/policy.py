# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""A PyTorch starting point: a small network from robot state to a chunk of joint targets.

It loads ``weights/model.pt`` (a ``state_dict``) when agent.yaml lists it, and otherwise starts from a seeded
initialisation whose last layer is zero, so it holds the arm still. Train your own and run
``ftbench policy hash .`` to pin the file. See the blank template's docstring for the observation and action.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from brain_comm.brain import Brain
from torch import nn

STATE_DIM = 8  # 7 arm joints + gripper


class ChunkNet(nn.Module):
    def __init__(self, horizon: int, action_dim: int, hidden: int = 256) -> None:
        super().__init__()
        self.horizon, self.action_dim = horizon, action_dim
        self.body = nn.Sequential(nn.Linear(STATE_DIM, hidden), nn.ReLU(), nn.Linear(hidden, hidden), nn.ReLU())
        self.head = nn.Linear(hidden, horizon * action_dim)

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        delta = self.head(self.body(state)).view(-1, self.horizon, self.action_dim)
        base = torch.cat([state[:, :7], torch.zeros_like(state[:, 7:])], dim=1)  # current joints, gripper open
        return base[:, None, :] + delta


class Policy(Brain):
    def setup(self, device: str, weights_dir: Path, config: dict) -> None:
        torch.manual_seed(0)
        self.device = torch.device(device if torch.cuda.is_available() else "cpu")
        self.net = ChunkNet(int(config["horizon"]), int(config["action_dim"]))
        weights = weights_dir / "model.pt"
        if "model.pt" in (config.get("weights") or {}):
            self.net.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
        else:
            nn.init.zeros_(self.net.head.weight)
            nn.init.zeros_(self.net.head.bias)
        self.net.to(self.device).eval()

    def begin_episode(self, episode_ids: list[str], seeds: list[int], instructions: list[str]) -> None:
        self.instructions = list(instructions)

    @torch.inference_mode()
    def act(self, obs: dict[str, np.ndarray], step: int) -> np.ndarray:
        state = np.concatenate([obs["joint_pos"], obs["gripper_pos"]], axis=1).astype(np.float32)
        out = self.net(torch.from_numpy(state).to(self.device))
        return out.float().cpu().numpy()
