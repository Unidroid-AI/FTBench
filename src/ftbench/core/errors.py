# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Error taxonomy. The class says whose problem it is, and sets the CLI exit code.

* :class:`UsageError`: the command line (an unknown suite, a missing option).
* :class:`SetupError`: the machine or the inputs (GPU, Docker, a download, a pin). Nothing about the policy.
* :class:`PolicyError`: the policy (check failed, crash, no socket, timeout while acting).
* :class:`EvaluationError`: the evaluation ended without a valid result for another reason.
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    USAGE = 1
    SETUP = 2
    POLICY = 3
    EVALUATION = 4


class FTBenchError(Exception):
    """Base class. ``hint`` tells the user what to do about it."""

    exit_code: ExitCode = ExitCode.EVALUATION

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class UsageError(FTBenchError):
    exit_code = ExitCode.USAGE


class SetupError(FTBenchError):
    exit_code = ExitCode.SETUP


class PolicyError(FTBenchError):
    exit_code = ExitCode.POLICY


class EvaluationError(FTBenchError):
    exit_code = ExitCode.EVALUATION
