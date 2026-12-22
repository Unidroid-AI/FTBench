# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Serve an Isaac-GR00T policy server through brain-comm.

The request follows the DROID joint-position client in NVIDIA's RoboLab (``policies/gr00t/client.py``,
Apache-2.0): one ``get_action`` request per env, with ``video.*`` frames [1, 1, H, W, 3], ``state.*`` vectors
[1, 1, D] and the instruction. The answer's ``joint_position`` [.., H, 7] and ``gripper_position`` [.., H, 1]
become the action chunk.

The end-effector rotation correction below is RoboLab's. This task reports the tool frame (``eef_pose``), which
may differ from RoboLab's; check it against your model's training data before trusting the scores.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import msgpack
import msgpack_numpy
import numpy as np
import zmq
from brain_comm.brain import Brain

DROID_EEF_ROTATION_CORRECT = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]], dtype=np.float64)


def quat_wxyz_to_matrix(quat: np.ndarray) -> np.ndarray:
    w, x, y, z = np.asarray(quat, dtype=np.float64).reshape(4) / np.linalg.norm(quat)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def eef_9d(pose: np.ndarray) -> np.ndarray:
    """xyz + the first two rows of the corrected rotation matrix, from an [xyz, wxyz] pose."""
    rot = quat_wxyz_to_matrix(pose[3:7]) @ DROID_EEF_ROTATION_CORRECT
    return np.concatenate([np.asarray(pose[:3], dtype=np.float64), rot[:2, :].reshape(6)]).astype(np.float32)


def _chunk(actions: dict, name: str) -> np.ndarray:
    value = actions.get(f"action.{name}", actions.get(name))
    if value is None:
        raise RuntimeError(f"the server's answer has no {name}; keys: {sorted(actions)}")
    array = np.asarray(value, dtype=np.float32)
    if array.ndim == 3:
        array = array[0]
    return array.reshape(-1, 1) if array.ndim == 1 else array


class GR00TRemote(Brain):
    def setup(self, device: str, weights_dir: Path, config: dict) -> None:
        self.horizon = int(config["horizon"])
        self.address = str(config.get("server", "tcp://127.0.0.1:5555"))
        self.token = str(config.get("api_token") or "")
        self.timeout_ms = int(float(config.get("request_timeout_s", 60)) * 1000)
        self.context = zmq.Context()
        self._open()
        self.instructions: list[str] = []

    def _open(self) -> None:
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, self.timeout_ms)
        self.socket.setsockopt(zmq.LINGER, 0)
        self.socket.connect(self.address)

    def _call(self, request: dict) -> Any:
        if self.token:
            request["api_token"] = self.token
        self.socket.send(msgpack.packb(request, default=msgpack_numpy.encode))
        try:
            message = self.socket.recv()
        except zmq.Again:
            self.socket.close()
            self._open()  # a REQ socket that missed its reply cannot send again
            raise RuntimeError(f"no answer from the GR00T server at {self.address}") from None
        if message == b"ERROR":
            raise RuntimeError("the GR00T server reported an error")
        reply = msgpack.unpackb(message, object_hook=msgpack_numpy.decode, raw=False)
        if isinstance(reply, dict) and "error" in reply:
            raise RuntimeError(f"the GR00T server reported: {reply['error']}")
        return reply

    def begin_episode(self, episode_ids: list[str], seeds: list[int], instructions: list[str]) -> None:
        self.instructions = list(instructions)

    def act(self, obs: dict[str, np.ndarray], step: int) -> np.ndarray:
        rows = []
        for i in range(obs["joint_pos"].shape[0]):
            observation = {
                "video.exterior_image_1_left": obs["cam_exterior_left"][i][None, None].astype(np.uint8),
                "video.wrist_image_left": obs["cam_wrist"][i][None, None].astype(np.uint8),
                "state.eef_9d": eef_9d(obs["eef_pose"][i])[None, None],
                "state.joint_position": obs["joint_pos"][i][None, None].astype(np.float32),
                "state.gripper_position": obs["gripper_pos"][i][None, None].astype(np.float32),
                "annotation.language.language_instruction": [self.instructions[i]],
            }
            reply = self._call({"endpoint": "get_action", "data": {"observation": observation, "options": None}})
            actions = reply[0] if isinstance(reply, (list, tuple)) else reply
            chunk = np.concatenate([_chunk(actions, "joint_position"), _chunk(actions, "gripper_position")], axis=1)
            if chunk.shape[0] < self.horizon or chunk.shape[1] != 8:
                raise RuntimeError(f"the server returned a chunk of shape {chunk.shape}")
            rows.append(chunk[: self.horizon])
        out = np.stack(rows).astype(np.float32)
        out[..., -1] = (out[..., -1] > 0.5).astype(np.float32)
        return out
