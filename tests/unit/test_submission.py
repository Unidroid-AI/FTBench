# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ftbench.core.errors import PolicyError
from ftbench.policy.submission import read_policy

pytestmark = pytest.mark.unit
ZERO = Path(__file__).resolve().parents[2] / "examples" / "zero_policy"


@pytest.fixture
def zero(tmp_path: Path) -> Path:
    return Path(shutil.copytree(ZERO, tmp_path / "zero"))


def test_reads_the_zero_policy(zero: Path) -> None:
    info = read_policy(zero)
    assert (info.name, info.entry, info.horizon, info.action_dim, info.max_gpu_mem_gb) == (
        "zero",
        "zero:ZeroBrain",
        8,
        8,
        1.0,
    )
    assert read_policy(zero, name="baseline").name == "baseline"


def test_digest_covers_the_brain_sources_and_agent_yaml(zero: Path) -> None:
    first = read_policy(zero).digest
    assert read_policy(zero).digest == first
    (zero / "brain" / "__pycache__").mkdir()
    (zero / "brain" / "__pycache__" / "zero.cpython-312.pyc").write_bytes(b"x")
    assert read_policy(zero).digest == first  # caches are not part of the policy
    (zero / "brain" / "zero.py").write_text((zero / "brain" / "zero.py").read_text() + "\n# tweak\n")
    second = read_policy(zero).digest
    assert second != first
    (zero / "agent.yaml").write_text((zero / "agent.yaml").read_text().replace("horizon: 8", "horizon: 9"))
    assert read_policy(zero).digest != second


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: (p / "agent.yaml").unlink(), "has no agent.yaml"),
        (lambda p: shutil.rmtree(p / "train"), "missing folder train/"),
        (lambda p: (p / "agent.yaml").write_text("entry: zero\nhorizon: 0\naction_dim: 8\n"), "entry must be"),
        (lambda p: (p / "agent.yaml").write_text("- a list\n"), "not a YAML mapping"),
        (lambda p: (p / "agent.yaml").write_text("entry: a:B\nhorizon: 1\naction_dim: 1\nweights: []\n"), "weights"),
    ],
)
def test_layout_problems_are_policy_errors(zero: Path, change: object, message: str) -> None:
    change(zero)  # type: ignore[operator]
    with pytest.raises(PolicyError, match=message):
        read_policy(zero)


def test_files_the_container_cannot_read_are_named(zero: Path) -> None:
    (zero / "weights" / "secret.bin").write_bytes(b"x")
    (zero / "weights" / "secret.bin").chmod(0o600)
    with pytest.raises(PolicyError) as exc:
        read_policy(zero)
    assert "weights/secret.bin" in exc.value.message
    assert exc.value.hint is not None
    assert exc.value.hint.startswith("chmod -R a+rX")


def test_not_a_folder(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="not a folder"):
        read_policy(tmp_path / "nope")
