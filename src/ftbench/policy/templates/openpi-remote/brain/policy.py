# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Serve an OpenPI policy server through brain-comm (websocket + msgpack, as ``openpi_client`` speaks it).

One request per env per call, with the keys of OpenPI's DROID example::

    observation/exterior_image_1_left  uint8 [224, 224, 3]  (resized by the simulator, zero-padded here)
    observation/wrist_image_left       uint8 [224, 224, 3]
    observation/joint_position         float32 [7]
    observation/gripper_position       float32 [1]
    prompt                             str

The server must answer ``{"actions": [H, 8]}`` with absolute joint targets and the gripper last, as OpenPI's
joint-position DROID configs do (``pi05_droid_jointpos``). A velocity-action config will not work as is.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import msgpack
import numpy as np
from brain_comm.brain import Brain
from websockets.sync.client import connect

PAD_HW = (224, 224)


def _pack(obj: Any) -> Any:
    """openpi_client.msgpack_numpy.pack_array."""
    if isinstance(obj, np.ndarray):
        if obj.dtype.kind in ("V", "O", "c"):
            raise ValueError(f"unsupported dtype {obj.dtype}")
        return {b"__ndarray__": True, b"data": obj.tobytes(), b"dtype": obj.dtype.str, b"shape": obj.shape}
    if isinstance(obj, np.generic):
        return {b"__npgeneric__": True, b"data": obj.item(), b"dtype": obj.dtype.str}
    return obj


def _unpack(obj: dict) -> Any:
    """openpi_client.msgpack_numpy.unpack_array."""
    if b"__ndarray__" in obj:
        return np.ndarray(buffer=obj[b"data"], dtype=np.dtype(obj[b"dtype"]), shape=obj[b"shape"])
    if b"__npgeneric__" in obj:
        return np.dtype(obj[b"dtype"]).type(obj[b"data"])
    return obj


def pad_to(image: np.ndarray, height: int, width: int) -> np.ndarray:
    """Centre ``image`` [h, w, 3] on a black canvas of ``height`` x ``width`` (it must not be larger)."""
    h, w = image.shape[:2]
    if (h, w) == (height, width):
        return image
    if h > height or w > width:
        raise ValueError(f"image {h}x{w} is larger than {height}x{width}; set observation.image_hw in agent.yaml")
    canvas = np.zeros((height, width, image.shape[2]), dtype=np.uint8)
    top, left = (height - h) // 2, (width - w) // 2
    canvas[top : top + h, left : left + w] = image
    return canvas


class OpenPIRemote(Brain):
    def setup(self, device: str, weights_dir: Path, config: dict) -> None:
        self.horizon = int(config["horizon"])
        self.action_dim = int(config["action_dim"])
        self.uri = str(config.get("server", "ws://127.0.0.1:8000"))
        deadline = time.monotonic() + float(config.get("connect_wait_s", 300))
        while True:
            try:
                self.ws = connect(self.uri, compression=None, max_size=None, open_timeout=10)
                self.metadata = msgpack.unpackb(self.ws.recv(), object_hook=_unpack)
                break
            except (OSError, TimeoutError):
                if time.monotonic() > deadline:
                    raise RuntimeError(f"no OpenPI server answered at {self.uri}") from None
                time.sleep(2)
        self.instructions: list[str] = []

    def begin_episode(self, episode_ids: list[str], seeds: list[int], instructions: list[str]) -> None:
        self.instructions = list(instructions)

    def _infer(self, request: dict) -> np.ndarray:
        self.ws.send(msgpack.packb(request, default=_pack))
        reply = self.ws.recv()
        if isinstance(reply, str):
            raise RuntimeError(f"the OpenPI server reported an error:\n{reply}")
        actions = np.asarray(msgpack.unpackb(reply, object_hook=_unpack)["actions"], dtype=np.float32)
        if actions.ndim != 2 or actions.shape[0] < self.horizon or actions.shape[1] < self.action_dim:
            raise RuntimeError(f"the server returned actions of shape {actions.shape}")
        return actions[: self.horizon, : self.action_dim]

    def act(self, obs: dict[str, np.ndarray], step: int) -> np.ndarray:
        rows = []
        for i in range(obs["joint_pos"].shape[0]):
            rows.append(
                self._infer(
                    {
                        "observation/exterior_image_1_left": pad_to(obs["cam_exterior_left"][i], *PAD_HW),
                        "observation/wrist_image_left": pad_to(obs["cam_wrist"][i], *PAD_HW),
                        "observation/joint_position": np.asarray(obs["joint_pos"][i], dtype=np.float32),
                        "observation/gripper_position": np.asarray(obs["gripper_pos"][i], dtype=np.float32),
                        "prompt": self.instructions[i],
                    }
                )
            )
        chunk = np.stack(rows)
        chunk[..., -1] = (chunk[..., -1] > 0.5).astype(np.float32)  # the gripper is a switch
        return chunk

    def end_episode(self, episode_ids: list[str]) -> None:
        return None
