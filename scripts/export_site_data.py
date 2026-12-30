# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Check the leaderboard and write everything the website builds from (``npm run data`` in ``site/`` runs this).

* ``src/generated/site.json``: suites, task lists, the ranked leaderboard, presets and versions, with the page texts and
  measured facts of ``src/suites/<suite>.json`` and the short object names of ``src/suites/names.json``;
* ``src/generated/tokens.css``: the design tokens of ``ftbench.report.theme``, shared with the HTML report;
* ``src/content/docs/docs/reference/{cli,exit-codes}.md``: read from the ``ftbench`` command and error classes;
* ``src/content/docs/docs/{guides/policies,project/changelog}.md``: from ``docs/`` and ``changelog.d/``;
* ``public/schemas/*.json``: JSON Schemas of the result, suite and entry files;
* ``public/examples/{report,compare}.html``: reports of two made-up runs, by the same code as ``ftbench report``.

``--check`` only checks the leaderboard files. ``--sample`` replaces the leaderboard with made-up entries to work on
the page's design; the site then shows a "sample data" banner on every page, and the Pages workflow never uses it.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import click
import typer

from ftbench import RESULT_SCHEMA, SUITE_SCHEMA, __version__
from ftbench.cli.app import app
from ftbench.core.errors import ExitCode, FTBenchError
from ftbench.core.models import Result, Suite
from ftbench.leaderboard import ENTRY_SCHEMA, VERIFY_TOLERANCE, Entry, Row, entry_json, load_board, verify_tolerance
from ftbench.policy.presets import builtin_presets, load_preset
from ftbench.report.compare import Comparison, compare
from ftbench.report.html import compare_html, run_html
from ftbench.report.run import EPISODES_PATH, RESULT_NAME, load_run, summarize
from ftbench.report.stats import Interval, wilson
from ftbench.report.theme import site_css
from ftbench.results.episodes import episodes_from_rows, suite_score
from ftbench.suites.registry import Registry
from ftbench.suites.tasklist import TaskList, load_tasks

ROOT = Path(__file__).resolve().parents[1]
SUITE_FACTS = ROOT / "site" / "src" / "suites"
EXIT_CODES = {
    ExitCode.OK: ("Success", "The command finished; `run` produced a score."),
    ExitCode.USAGE: ("Usage", "The command line is wrong: an unknown suite, a missing option, a bad file."),
    ExitCode.SETUP: ("Setup", "The machine or the inputs: GPU, Docker, a download, a pin. Not the policy."),
    ExitCode.POLICY: ("Policy", "The policy failed a check, crashed, or timed out."),
    ExitCode.EVALUATION: ("Evaluation", "The evaluation ended without a valid result for another reason."),
}


# ---------------------------------------------------------------- data


def interval(value: Interval) -> list[float]:
    return [round(v, 6) for v in (value.estimate, value.low, value.high)]


def row_data(row: Row) -> dict[str, Any]:
    entry, result = row.entry, row.entry.result
    p = result.provenance
    return {
        "slug": row.slug,
        "rank": row.rank,
        "name": entry.name,
        "organization": entry.organization,
        "submitted": entry.submitted,
        "links": entry.links.model_dump(exclude_none=True),
        "verified": entry.verified.model_dump() if entry.verified else None,
        "score": interval(row.score),
        "success": interval(row.success),
        "episodes": result.metrics.episodes,
        "successes": result.metrics.successes,
        "axes": row.axes,
        "policy_digest": result.policy.digest,
        "policy_image": result.policy.image,
        "tier": result.suite.tier,
        "gpu": p.gpu,
        "driver": p.driver,
        "ftbench": p.ftbench,
        "elapsed_s": p.elapsed_s,
    }


def object_label(name: str, names: dict[str, str]) -> str:
    """The short name of a bundle object: ``tomato_soup_can_02`` (a second copy) is a "soup"."""
    label = names.get(name) or names.get(re.sub(r"_0\d$", "", name))
    if label is None:
        raise SystemExit(f"{name} has no short name: add it to site/src/suites/names.json")
    return label


def suite_facts(suite: Suite, tasks: TaskList | None) -> dict[str, Any]:
    """What the pages say about a suite that its pinned file does not hold: texts, scene names, measured numbers."""
    path = SUITE_FACTS / f"{suite.id}.json"
    if not path.is_file():
        raise SystemExit(f"the website has no facts about {suite.id}: write site/src/suites/{path.name}")
    facts: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    missing = {t.tags["scene"] for t in tasks.tasks if "scene" in t.tags} - set(facts["scenes"]) if tasks else set()
    if missing:
        raise SystemExit(f"{path.name} has no name for the scenes {', '.join(sorted(missing))}")
    return facts


def suite_data(suite: Suite) -> dict[str, Any]:
    tasks = load_tasks(suite.id)
    if tasks is not None and tasks.bundle_sha256 != suite.bundle.sha256:
        raise SystemExit(f"the task list of {suite.id} is for another bundle: run scripts/export_tasks.py {suite.id}")
    names = json.loads((SUITE_FACTS / "names.json").read_text(encoding="utf-8"))
    task_rows = [t.model_dump(exclude_none=True) for t in tasks.tasks] if tasks else []
    for task in task_rows:
        for shape in task["layout"]:
            shape["label"] = object_label(shape["name"], names)
    return {
        **suite.model_dump(mode="json", by_alias=True),
        "facts": suite_facts(suite, tasks),
        "suite_sha256": suite.sha256(),
        "verify_tolerance": verify_tolerance(suite),
        "table": tasks.table.model_dump() if tasks else None,
        "tasks": task_rows,
    }


def example_data(c: Comparison) -> dict[str, Any]:
    assert c.a.score is not None
    assert c.b.score is not None
    return {
        "suite": c.a.result.suite.id,
        "tier": c.a.result.suite.tier,
        "a": interval(c.a.score),
        "b": interval(c.b.score),
        "delta": interval(c.delta),
        "episodes": {"both": c.both, "only_a": c.only_a, "only_b": c.only_b, "neither": c.neither},
    }


def site_data(board_root: Path, *, sample: bool, example: Comparison) -> dict[str, Any]:
    registry = Registry(entry_points=[])  # only built-in suites are published
    board = load_board(board_root, registry) if board_root.is_dir() else {}
    suites = [suite_data(entry.suite) for entry in registry.entries()]
    return {
        "sample": sample,
        "version": __version__,
        "schemas": {"result": RESULT_SCHEMA, "suite": SUITE_SCHEMA, "entry": ENTRY_SCHEMA},
        "verify_tolerance": VERIFY_TOLERANCE,
        "example": example_data(example),
        "suites": suites,
        "leaderboard": {s["id"]: [row_data(r) for r in board.get(s["id"], [])] for s in suites},
        "presets": [
            {"id": p.id, "title": p.title, "description": p.description, "licence": p.licence}
            for p in map(load_preset, builtin_presets())
        ],
    }


# ---------------------------------------------------------------- reference pages


def _cell(text: str) -> str:
    """Text for a Markdown table cell: pipes, angle brackets and braces must not become markup."""
    text = " ".join(text.split())
    return text.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def _default(param: Any) -> str:
    if param.required:
        return "required"
    if param.default is True:
        return "on"
    if isinstance(param.default, (str, int, float, Path)) and param.default is not False:
        return f"`{param.default}`"
    return ""


def _command_section(command: Any, path: str) -> list[str]:
    lines = [f"## `{path}`", "", (command.help or "").strip().replace("<", "&lt;"), ""]
    ctx = click.Context(command, info_name=path)
    usage = " ".join(command.collect_usage_pieces(ctx))
    lines += ["```bash", f"{path} {usage}".rstrip(), "```", ""]
    arguments = [p for p in command.params if p.param_type_name == "argument"]
    options = [p for p in command.params if p.param_type_name == "option" and p.name != "help"]
    if arguments:
        lines += ["| Argument | Description |", "|---|---|"]
        for param in arguments:
            lines.append(f"| `{param.name}` | {_cell(getattr(param, 'help', None) or '')} |")
        lines.append("")
    if options:
        lines += ["| Option | Description | Default |", "|---|---|---|"]
        for param in options:
            names = ", ".join(f"`{name}`" for name in [*param.opts, *param.secondary_opts])
            lines.append(f"| {names} | {_cell(getattr(param, 'help', None) or '')} | {_default(param)} |")
        lines.append("")
    return lines


def cli_reference() -> str:
    root = typer.main.get_command(app)
    lines = [
        "---",
        "title: Command line",
        "description: Every ftbench command, argument and option.",
        "---",
        "",
        f"Generated from `ftbench` {__version__}. Every command also takes `--help`.",
        "",
    ]

    def walk(command: Any, path: str) -> None:
        children = getattr(command, "commands", None)
        if children is None:
            lines.extend(_command_section(command, path))
            return
        for name, child in children.items():
            walk(child, f"{path} {name}")

    walk(root, "ftbench")
    return "\n".join(lines).rstrip() + "\n"


def exit_codes_reference() -> str:
    lines = [
        "---",
        "title: Exit codes",
        "description: What each ftbench exit code means, for scripts and CI.",
        "---",
        "",
        "The exit code says whose problem it is. Every error message also names its cause and a fix.",
        "",
        "| Code | Name | Meaning |",
        "|---|---|---|",
    ]
    lines += [f"| {int(code)} | {name} | {text} |" for code, (name, text) in EXIT_CODES.items()]
    return "\n".join(lines) + "\n"


def copied_page(source: Path, *, title: str, description: str) -> str:
    """A repository Markdown file as a docs page: front matter instead of its first heading."""
    text = source.read_text(encoding="utf-8")
    heading, _, body = text.partition("\n")
    if not heading.startswith("# "):
        raise SystemExit(f"{source} does not start with a heading")
    return f"---\ntitle: {title}\ndescription: {description}\n---\n{body}"


def changelog_page(root: Path) -> str:
    """Released notes from ``CHANGELOG.md`` when it exists, after the fragments that wait for the next release."""
    lines = ["---", "title: Changelog", "description: What changed in FTBench.", "---", ""]
    kinds = ("added", "changed", "fixed", "removed")
    groups = {kind: sorted((root / "changelog.d").glob(f"*.{kind}.md")) for kind in kinds}
    if any(groups.values()):
        lines += ["## Unreleased", ""]
    for kind, files in groups.items():
        if files:
            lines += [f"### {kind.capitalize()}", ""]
            lines += ["- " + " ".join(f.read_text(encoding="utf-8").split()) for f in files] + [""]
    released = root / "CHANGELOG.md"
    if released.is_file():
        lines.append(released.read_text(encoding="utf-8").removeprefix("# Changelog").strip())
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- sample data


def made_up_result(
    suite: Suite, tasks: TaskList, tier_name: str, name: str, digest: str, score: float, successes: int
) -> dict[str, Any]:
    """A result file that passes every check, with values nobody can take for a real machine or image."""
    tier = suite.tiers[tier_name]
    episodes = tier.num_episodes * len(tasks.tasks)
    return {
        "schema": RESULT_SCHEMA,
        "suite": {
            "id": suite.id, "tier": tier_name, "suite_sha256": suite.sha256(),
            "bundle_id": suite.bundle.benchmark_id, "bundle_sha256": suite.bundle.sha256, "bundle_verified": True,
            "episodes_version": tasks.episodes_version, "num_episodes": tier.num_episodes,
            "max_episode_steps": suite.eval_config.max_episode_steps,
        },
        "policy": {
            "name": name, "digest": digest, "agent_yaml_sha256": digest,
            "image": f"registry.example/sample@sha256:{digest}", "image_id": f"sha256:{digest}",
        },
        "score": score,
        "metrics": {
            "episodes": episodes, "successes": successes, "success_rate": successes / episodes,
            "success_ci95": wilson(successes, episodes),
        },
        "leaderboard_eligible": True,
        "provenance": {
            "ftbench": __version__, "runner": "docker", "isolation": "isolated",
            "sandbox_image": suite.sandbox.image, "sandbox_image_id": "sha256:" + "0" * 64,
            "eval_commit": suite.evaluator.commit, "task_commit": suite.task.commit,
            "brain_comm_protocol": "1.0", "gpu": "Sample GPU", "driver": "0.0",
            "started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T02:00:00Z", "elapsed_s": 7200.0,
        },
    }  # fmt: skip


def sample_board(root: Path, *, entries: int = 5) -> None:
    """Made-up entries that pass every check. For designing and testing the page only."""
    registry = Registry(entry_points=[])
    suite = registry.entries()[0].suite
    tasks = load_tasks(suite.id)
    assert tasks is not None
    tier_name, tier = next((n, t) for n, t in suite.tiers.items() if t.leaderboard)
    for index in range(entries):
        rng = random.Random(index)
        skill = 0.55 - 0.1 * index
        rows, successes = [], 0
        for task in tasks.tasks:
            chance = max(0.0, skill - {"single": 0.0, "multi": 0.2, "many": 0.35}[task.tags["horizon"]])
            won = sum(rng.random() < chance for _ in range(tier.num_episodes))
            score = min(1.0, (won * 0.85 + (tier.num_episodes - won) * 0.15 * rng.random()) / tier.num_episodes)
            successes += won
            rows.append({"id": task.id, "episodes": tier.num_episodes, "successes": won, "score": score})
        score = sum(float(str(r["score"])) for r in rows) / len(rows)
        digest = f"{index + 1:x}" * 64
        result = made_up_result(suite, tasks, tier_name, f"sample-{index + 1}", digest, score, successes)
        verified = {"by": "Sample", "date": "2026-01-02", "score": score, "run_sha256": digest}
        entry = Entry.model_validate(
            {
                "schema": ENTRY_SCHEMA,
                "name": f"Sample policy {chr(ord('A') + index)}",
                "organization": "Made-up data",
                "submitted": "2026-01-01",
                "links": {"code": "https://example.com/"} if index % 2 == 0 else {},
                "result": result,
                "tasks": rows,
                "verified": verified if index % 2 == 0 else None,
            }
        )
        path = root / suite.id / f"sample-policy-{index + 1}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(entry_json(entry), encoding="utf-8")


# ---------------------------------------------------------------- example runs


EXAMPLE_OUTCOMES = {"both": 43, "only_a": 18, "only_b": 27, "neither": 92}
"""How many of the 180 episodes each made-up policy solves: B is a little ahead, and the gap could be chance."""
EXAMPLE_SEED = 6
EXAMPLE_NOTICE = (
    "Example data. Both policies and every number on this page are made up, to show what a report looks like."
)


def example_runs(root: Path) -> tuple[Path, Path]:
    """Two run folders of made-up policies on the leaderboard tier of the first suite."""
    suite = Registry(entry_points=[]).entries()[0].suite
    tasks = load_tasks(suite.id)
    assert tasks is not None
    tier_name, tier = next((n, t) for n, t in suite.tiers.items() if t.leaderboard)
    rng = random.Random(EXAMPLE_SEED)
    hard = {"single": 0.0, "multi": 0.05, "many": 0.45}
    # Easy tasks come first, so that the repeats of one task mostly end the same way, as they do in real runs.
    ease = {t.id: hard[t.tags["horizon"]] + rng.random() for t in tasks.tasks}
    order = sorted(((t, i) for t in tasks.tasks for i in range(tier.num_episodes)),
                   key=lambda e: ease[e[0].id] + 0.25 * rng.random())  # fmt: skip
    middle = ["only_a"] * EXAMPLE_OUTCOMES["only_a"] + ["only_b"] * EXAMPLE_OUTCOMES["only_b"]
    rng.shuffle(middle)
    outcomes = ["both"] * EXAMPLE_OUTCOMES["both"] + middle + ["neither"] * EXAMPLE_OUTCOMES["neither"]
    assert len(outcomes) == len(order)
    folders = []
    for policy, digit in (("a", "a"), ("b", "b")):
        rows = []
        for (task, index), outcome in zip(order, outcomes, strict=True):
            won = outcome in ("both", f"only_{policy}")
            progress = 1.0 if won else rng.choice((0.0, 0.0, 0.25, 0.5))
            score = round(rng.uniform(0.86, 0.96) if won else 0.7 * progress, 4)
            rows.append({
                "job_id": f"{task.id}-{index}", "task_id": task.id, "episode_index": index, "seed": index,
                "instruction": task.instruction, "success": won, "progress": progress, "episode_score": score,
                "steps": suite.eval_config.max_episode_steps, "trajectory_hash": f"{policy}-{task.id}-{index}",
                "tags": task.tags,
            })  # fmt: skip
        rows.sort(key=lambda r: str(r["job_id"]))
        episodes = episodes_from_rows(rows)
        solved = sum(e.success for e in episodes)
        result = made_up_result(
            suite, tasks, tier_name, f"example-policy-{policy}", digit * 64, suite_score(episodes), solved
        )
        by_axis: dict[str, dict[str, Any]] = {}
        for axis in ("skill", "horizon", "clutter", "scene"):
            for level in sorted({t.tags[axis] for t in tasks.tasks}):
                wins = [e.success for e in episodes if e.tags[axis] == level]
                low, high = wilson(sum(wins), len(wins))
                by_axis.setdefault(axis, {})[level] = {
                    "episodes": len(wins), "successes": sum(wins), "success_rate": sum(wins) / len(wins),
                    "ci_low": low, "ci_high": high,
                }  # fmt: skip
        result["axes"] = {"version": 1, "min_episodes": 5, "overall": {}, "by_axis": by_axis}
        folder = root / f"example-policy-{policy}"
        write(folder / RESULT_NAME, json.dumps(result))
        write(folder / EPISODES_PATH, json.dumps({"report": {"episodes": rows}}))
        folders.append(folder)
    return folders[0], folders[1]


# ---------------------------------------------------------------- main


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def export(site: Path, board_root: Path, *, sample: bool = False) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        run_a, run_b = (load_run(folder) for folder in example_runs(Path(tmp)))
    example = compare(run_a, run_b)
    pages = {
        "report": run_html(summarize(run_b), notice=EXAMPLE_NOTICE),
        "compare": compare_html(example, notice=EXAMPLE_NOTICE),
    }
    for name, page in pages.items():
        write(site / "public" / "examples" / f"{name}.html", page)
    data = site_data(board_root, sample=sample, example=example)
    write(site / "src" / "generated" / "site.json", json.dumps(data, ensure_ascii=False))
    write(site / "src" / "generated" / "tokens.css", site_css())
    docs = site / "src" / "content" / "docs" / "docs"
    write(docs / "reference" / "cli.md", cli_reference())
    write(docs / "reference" / "exit-codes.md", exit_codes_reference())
    write(docs / "project" / "changelog.md", changelog_page(ROOT))
    write(
        docs / "guides" / "policies.md",
        copied_page(
            ROOT / "docs" / "policies.md",
            title="Write a policy",
            description="The policy interface, templates, checks and presets.",
        ),
    )
    for name, model in (("result-v1", Result), ("suite-v1", Suite), ("entry-v1", Entry)):
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"https://unidroid-ai.github.io/FTBench/schemas/{name}.json",
            **model.model_json_schema(by_alias=True),
        }
        write(site / "public" / "schemas" / f"{name}.json", json.dumps(schema, indent=2) + "\n")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", type=Path, default=ROOT / "site")
    parser.add_argument("--leaderboard", type=Path, default=ROOT / "leaderboard")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check the leaderboard files and write nothing")
    mode.add_argument("--sample", action="store_true", help="made-up leaderboard entries, with a banner on the site")
    args = parser.parse_args()
    try:
        if args.check:
            board = load_board(args.leaderboard, Registry(entry_points=[]))
            print(f"leaderboard ok: {sum(len(rows) for rows in board.values())} entries")
            return 0
        if args.sample:
            with tempfile.TemporaryDirectory() as tmp:
                sample_board(Path(tmp))
                data = export(args.site, Path(tmp), sample=True)
        else:
            data = export(args.site, args.leaderboard)
    except FTBenchError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return int(exc.exit_code)
    print(f"wrote the site data: {sum(len(rows) for rows in data['leaderboard'].values())} leaderboard entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
