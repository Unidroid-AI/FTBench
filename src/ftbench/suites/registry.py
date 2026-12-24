# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Find suites by id, and parse ``<suite>[:<tier>]`` references.

Suites come from three places, in this order of precedence:

1. a path to a suite YAML file (``./my-suite.yaml``);
2. the built-in suites in ``ftbench/suites/data``;
3. other installed packages, through the ``ftbench.suites`` entry-point group. Each entry point names a
   callable that returns the path of a suite YAML file. A plugin cannot replace a built-in id.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib import metadata, resources
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ftbench.core.errors import SetupError, UsageError
from ftbench.core.models import Suite, Tier

ENTRY_POINT_GROUP = "ftbench.suites"
DEFAULT_SUITE = "tabletop-v1"


@dataclass(frozen=True)
class SuiteEntry:
    suite: Suite
    origin: str
    """``built-in``, ``plugin:<distribution>`` or the file path."""


def _format_errors(exc: ValidationError) -> str:
    lines = []
    for err in exc.errors():
        where = ".".join(str(part) for part in err["loc"]) or "(top level)"
        lines.append(f"  {where}: {err['msg']}")
    return "\n".join(lines)


def load_suite_text(text: str, origin: str) -> Suite:
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SetupError(f"{origin} is not valid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise SetupError(f"{origin} is not a YAML mapping")
    try:
        return Suite.model_validate(data)
    except ValidationError as exc:
        raise SetupError(f"{origin} is not a valid suite:\n{_format_errors(exc)}") from None


def load_suite_file(path: Path) -> Suite:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc.strerror or exc}") from None
    return load_suite_text(text, str(path))


def _builtin() -> list[SuiteEntry]:
    entries = []
    for item in sorted(resources.files("ftbench.suites").joinpath("data").iterdir(), key=lambda p: p.name):
        if item.name.endswith(".yaml"):
            entries.append(SuiteEntry(load_suite_text(item.read_text(encoding="utf-8"), item.name), "built-in"))
    return entries


def _plugins(entry_points: Iterable[metadata.EntryPoint]) -> list[SuiteEntry]:
    entries = []
    for ep in entry_points:
        dist = ep.dist.name if ep.dist is not None else ep.value
        try:
            factory: Callable[[], Path | str] = ep.load()
            path = Path(factory())
        except Exception as exc:  # a broken plugin must not break `ftbench suites list`
            raise SetupError(f"suite plugin {ep.name!r} from {dist} failed to load: {exc}") from None
        entries.append(SuiteEntry(load_suite_file(path), f"plugin:{dist}"))
    return entries


class Registry:
    def __init__(self, entry_points: Iterable[metadata.EntryPoint] | None = None) -> None:
        eps = metadata.entry_points(group=ENTRY_POINT_GROUP) if entry_points is None else entry_points
        self._entries: dict[str, SuiteEntry] = {}
        for entry in _builtin():
            self._entries[entry.suite.id] = entry
        for entry in _plugins(eps):
            if entry.suite.id in self._entries:
                raise SetupError(
                    f"{entry.origin} registers suite {entry.suite.id!r}, which {self._entries[entry.suite.id].origin}"
                    " already provides",
                    hint="give the plugin suite its own id",
                )
            self._entries[entry.suite.id] = entry

    def entries(self) -> list[SuiteEntry]:
        return sorted(self._entries.values(), key=lambda e: e.suite.id)

    def get(self, ref: str) -> SuiteEntry:
        """A suite by id, or by the path of a suite YAML file."""
        if ref.endswith((".yaml", ".yml")) or "/" in ref:
            path = Path(ref).expanduser()
            return SuiteEntry(load_suite_file(path), str(path))
        return self.get_id(ref)

    def get_id(self, suite_id: str) -> SuiteEntry:
        """A registered suite by id only (never a path), for ids that come from files."""
        try:
            return self._entries[suite_id]
        except KeyError:
            known = ", ".join(self._entries) or "none"
            raise UsageError(
                f"unknown suite {suite_id!r}", hint=f"known suites: {known} (see `ftbench suites list`)"
            ) from None

    def resolve(self, ref: str) -> tuple[SuiteEntry, str, Tier]:
        """Parse ``<suite>[:<tier>]``. Without a tier, the suite's ``default_tier``."""
        suite_ref, _, tier_name = ref.rpartition(":") if self._has_tier(ref) else (ref, "", "")
        entry = self.get(suite_ref)
        name = tier_name or entry.suite.default_tier
        tier = entry.suite.tiers.get(name)
        if tier is None:
            raise UsageError(
                f"suite {entry.suite.id} has no tier {name!r}", hint=f"tiers: {', '.join(entry.suite.tiers)}"
            )
        return entry, name, tier

    @staticmethod
    def _has_tier(ref: str) -> bool:
        head, sep, tail = ref.rpartition(":")
        return bool(sep) and bool(head) and "/" not in tail and not tail.endswith((".yaml", ".yml"))
