# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""``ftbench policy init`` templates: scaffolding, hashing, and each brain against fake inputs and servers."""

from __future__ import annotations

import importlib.util
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import msgpack
import msgpack_numpy
import numpy as np
import pytest
import yaml
import zmq
from websockets.sync.server import ServerConnection, serve

from ftbench.core.errors import PolicyError, UsageError
from ftbench.policy.scaffold import TEMPLATES, hash_policy, init_policy, template_dir
from ftbench.policy.submission import read_policy

pytestmark = pytest.mark.unit
N = 2


def _load(template: str) -> ModuleType:
    path = template_dir(template) / "brain" / "policy.py"
    spec = importlib.util.spec_from_file_location(f"template_{template.replace('-', '_')}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _config(template: str, **over: Any) -> dict[str, Any]:
    config: dict[str, Any] = yaml.safe_load((template_dir(template) / "agent.yaml").read_text())
    return {**config, **over}


def _obs(config: dict[str, Any]) -> dict[str, np.ndarray]:
    h, w = (int(v) for v in config["observation"]["image_hw"].split("x"))
    rng = np.random.default_rng(1)
    obs = {
        name: rng.integers(0, 256, (N, h, w, 3), dtype=np.uint8) for name in config["observation"]["cameras"].split(",")
    }
    obs["joint_pos"] = rng.standard_normal((N, 7)).astype(np.float32)
    obs["gripper_pos"] = np.zeros((N, 1), np.float32)
    obs["eef_pose"] = np.tile(np.array([0.5, 0, 0.3, 1, 0, 0, 0], np.float32), (N, 1))
    return obs


@pytest.mark.parametrize("name", list(TEMPLATES))
def test_init_makes_a_valid_readable_policy(tmp_path: Path, name: str) -> None:
    target = tmp_path / "p"
    init_policy(target, name)
    info = read_policy(target)
    assert info.horizon >= 8
    assert info.action_dim == 8
    assert (target / "weights").is_dir()
    assert all(p.stat().st_mode & 0o004 for p in target.rglob("*"))


def test_init_refuses_unknown_templates_and_used_folders(tmp_path: Path) -> None:
    with pytest.raises(UsageError, match="unknown template"):
        init_policy(tmp_path / "a", "nope")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "x").write_text("")
    with pytest.raises(UsageError, match="not an empty folder"):
        init_policy(tmp_path / "b", "blank")


def test_hash_pins_weights_and_keeps_the_rest(tmp_path: Path) -> None:
    target = tmp_path / "p"
    init_policy(target, "blank")
    assert hash_policy(target) == {}
    assert yaml.safe_load((target / "agent.yaml").read_text())["weights"] == {}
    (target / "weights" / "model.bin").write_bytes(b"abc")
    pinned = hash_policy(target)
    assert pinned == {"model.bin": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"}
    config = yaml.safe_load((target / "agent.yaml").read_text())
    assert config["weights"] == pinned
    assert config["observation"]["cameras"] == "cam_wrist"
    assert "# Cameras the simulator renders" in (target / "agent.yaml").read_text()
    read_policy(target)


def test_hash_refuses_files_that_cannot_be_submitted(tmp_path: Path) -> None:
    target = tmp_path / "p"
    init_policy(target, "blank")
    (target / "weights" / ".hidden").write_text("x")
    (target / "weights" / "link").symlink_to(target / "agent.yaml")
    with pytest.raises(PolicyError, match="symlink"):
        hash_policy(target)
    with pytest.raises(PolicyError, match=r"no agent\.yaml"):
        hash_policy(tmp_path)


def test_blank_holds_the_arm_with_the_gripper_open() -> None:
    config = _config("blank")
    brain = _load("blank").Policy()
    brain.setup("cpu", Path("/nonexistent"), config)
    brain.begin_episode(["a", "b"], [1, 2], ["x", "y"])
    obs = _obs(config)
    actions = brain.act(obs, 0)
    assert actions.shape == (N, 8, 8)
    assert actions.dtype == np.float32
    np.testing.assert_array_equal(actions[:, 3, :7], obs["joint_pos"])
    assert not actions[..., 7].any()


def test_torch_template_starts_by_holding_the_arm() -> None:
    torch = pytest.importorskip("torch")
    config = _config("torch")
    brain = _load("torch").Policy()
    brain.setup("cpu", Path("/nonexistent"), config)
    obs = _obs(config)
    actions = brain.act(obs, 0)
    assert actions.shape == (N, 8, 8)
    np.testing.assert_allclose(actions[:, 0, :7], obs["joint_pos"], atol=1e-6)
    assert torch.is_tensor(brain.net.head.weight)


# ------------------------------------------------------------------ OpenPI


@pytest.fixture
def openpi_server() -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """A websocket server that speaks like openpi's serve_policy.py and records each request."""
    mod = _load("openpi-remote")
    seen: list[dict[str, Any]] = []

    def handler(ws: ServerConnection) -> None:
        ws.send(msgpack.packb({"policy": "fake"}, default=mod._pack))
        for message in ws:
            request = msgpack.unpackb(message, object_hook=mod._unpack)
            seen.append(request)
            if request["prompt"] == "explode":
                ws.send("Traceback: boom")
                continue
            actions = np.full((15, 8), 0.25, np.float32)
            actions[:, 7] = 0.9
            ws.send(msgpack.packb({"actions": actions}, default=mod._pack))

    with serve(handler, "127.0.0.1", 0) as server:
        port = server.socket.getsockname()[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"ws://127.0.0.1:{port}", seen
        server.shutdown()


def test_openpi_adapter_sends_the_droid_example_and_returns_a_chunk(
    openpi_server: tuple[str, list[dict[str, Any]]],
) -> None:
    uri, seen = openpi_server
    config = _config("openpi-remote", server=uri, connect_wait_s=5)
    brain = _load("openpi-remote").OpenPIRemote()
    brain.setup("cpu", Path("/nonexistent"), config)
    assert brain.metadata == {"policy": "fake"}
    brain.begin_episode(["a", "b"], [1, 2], ["pick", "place"])
    obs = _obs(config)
    actions = brain.act(obs, 0)
    assert actions.shape == (N, 15, 8)
    assert set(np.unique(actions[..., 7])) == {1.0}  # gripper snapped
    first = seen[0]
    assert first["prompt"] == "pick"
    assert first["observation/exterior_image_1_left"].shape == (224, 224, 3)
    assert first["observation/wrist_image_left"].dtype == np.uint8
    np.testing.assert_array_equal(first["observation/joint_position"], obs["joint_pos"][0])
    np.testing.assert_array_equal(first["observation/exterior_image_1_left"][49:175], obs["cam_exterior_left"][0])
    assert not first["observation/exterior_image_1_left"][:49].any()  # zero padding above
    brain.begin_episode(["a"], [1], ["explode"])
    with pytest.raises(RuntimeError, match="reported an error"):
        brain.act({k: v[:1] for k, v in obs.items()}, 0)


def test_openpi_adapter_gives_up_when_no_server_answers() -> None:
    brain = _load("openpi-remote").OpenPIRemote()
    with pytest.raises(RuntimeError, match="no OpenPI server"):
        brain.setup("cpu", Path("/nonexistent"), _config("openpi-remote", server="ws://127.0.0.1:9", connect_wait_s=0))


def test_pad_refuses_images_larger_than_the_canvas() -> None:
    mod = _load("openpi-remote")
    with pytest.raises(ValueError, match=r"observation\.image_hw"):
        mod.pad_to(np.zeros((300, 10, 3), np.uint8), 224, 224)
    same = np.ones((224, 224, 3), np.uint8)
    assert mod.pad_to(same, 224, 224) is same


# ------------------------------------------------------------------ GR00T


@pytest.fixture
def gr00t_server() -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """A ZeroMQ REP server that answers like Isaac-GR00T's policy server and records each request."""
    context = zmq.Context()
    socket = context.socket(zmq.REP)
    port = socket.bind_to_random_port("tcp://127.0.0.1")
    seen: list[dict[str, Any]] = []
    stop = threading.Event()

    def loop() -> None:
        socket.setsockopt(zmq.RCVTIMEO, 100)
        while not stop.is_set():
            try:
                request = msgpack.unpackb(socket.recv(), object_hook=msgpack_numpy.decode, raw=False)
            except zmq.Again:
                continue
            seen.append(request)
            if request.get("api_token") == "bad":
                socket.send(msgpack.packb({"error": "unauthorised"}))
                continue
            actions = {
                "action.joint_position": np.full((1, 16, 7), 0.5, np.float32),
                "gripper_position": np.full((16,), 0.7, np.float32),
            }
            socket.send(msgpack.packb([actions, {}], default=msgpack_numpy.encode))

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    yield f"tcp://127.0.0.1:{port}", seen
    stop.set()
    thread.join()
    socket.close(0)
    context.term()


def test_gr00t_adapter_sends_robolab_style_requests(gr00t_server: tuple[str, list[dict[str, Any]]]) -> None:
    address, seen = gr00t_server
    config = _config("gr00t-remote", server=address)
    brain = _load("gr00t-remote").GR00TRemote()
    brain.setup("cpu", Path("/nonexistent"), config)
    brain.begin_episode(["a", "b"], [1, 2], ["pick", "place"])
    obs = _obs(config)
    actions = brain.act(obs, 0)
    assert actions.shape == (N, 8, 8)
    np.testing.assert_allclose(actions[..., :7], 0.5)
    assert set(np.unique(actions[..., 7])) == {1.0}
    request = seen[1]
    assert request["endpoint"] == "get_action"
    observation = request["data"]["observation"]
    assert observation["video.wrist_image_left"].shape == (1, 1, 180, 320, 3)
    assert observation["state.eef_9d"].shape == (1, 1, 9)
    assert observation["annotation.language.language_instruction"] == ["place"]
    assert "api_token" not in request


def test_gr00t_adapter_reports_server_errors(gr00t_server: tuple[str, list[dict[str, Any]]]) -> None:
    address, _ = gr00t_server
    brain = _load("gr00t-remote").GR00TRemote()
    brain.setup("cpu", Path("/nonexistent"), _config("gr00t-remote", server=address, api_token="bad"))
    brain.begin_episode(["a"], [1], ["x"])
    obs = _obs(_config("gr00t-remote"))
    with pytest.raises(RuntimeError, match="unauthorised"):
        brain.act({k: v[:1] for k, v in obs.items()}, 0)


def test_gr00t_adapter_times_out_and_can_send_again() -> None:
    brain = _load("gr00t-remote").GR00TRemote()
    brain.setup("cpu", Path("/nonexistent"), _config("gr00t-remote", server="tcp://127.0.0.1:9", request_timeout_s=0.1))
    brain.begin_episode(["a"], [1], ["x"])
    obs = {k: v[:1] for k, v in _obs(_config("gr00t-remote")).items()}
    for _ in range(2):  # a stuck REQ socket would raise zmq.ZMQError on the second send
        with pytest.raises(RuntimeError, match="no answer"):
            brain.act(obs, 0)


def test_eef_9d_of_the_identity_pose_is_the_droid_correction() -> None:
    mod = _load("gr00t-remote")
    out = mod.eef_9d(np.array([1, 2, 3, 1, 0, 0, 0], np.float32))
    np.testing.assert_allclose(out[:3], [1, 2, 3])
    np.testing.assert_allclose(out[3:], mod.DROID_EEF_ROTATION_CORRECT[:2].reshape(6))
