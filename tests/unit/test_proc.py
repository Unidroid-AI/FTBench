# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import sys

import pytest

from ftbench.core import proc

pytestmark = pytest.mark.unit


def test_run_captures_output_and_return_code() -> None:
    done = proc.run([sys.executable, "-c", "import sys; print('out'); sys.exit(3)"])
    assert (done.returncode, done.stdout.strip(), done.ok) == (3, "out", False)


def test_missing_program_is_127() -> None:
    assert proc.run(["ftbench-no-such-program"]).returncode == proc.NOT_FOUND
    assert proc.stream(["ftbench-no-such-program"]) == proc.NOT_FOUND


def test_timeout_is_124() -> None:
    done = proc.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)
    assert done.returncode == 124


def test_stream_passes_environment() -> None:
    script = "import os, sys; sys.exit(0 if os.environ['FTB_T'] == 'x' else 1)"
    code = proc.stream([sys.executable, "-c", script], env={"FTB_T": "x"})
    assert code == 0
