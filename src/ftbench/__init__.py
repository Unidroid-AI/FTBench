# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""FTBench: benchmark any robot policy in isolated, reproducible Isaac Lab simulation."""

__version__ = "0.1.0.dev0"

RESULT_SCHEMA = "ftbench.result/1"
"""Version of ``ftbench-result.json``. A breaking change gets a new number, never an edit."""

SUITE_SCHEMA = "ftbench.suite/1"
"""Version of the suite file format."""

__all__ = ["RESULT_SCHEMA", "SUITE_SCHEMA", "__version__"]
