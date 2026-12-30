# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from typer.testing import CliRunner

from ftbench.cli.app import app
from ftbench.core.errors import ExitCode, UsageError
from ftbench.core.models import Suite
from ftbench.leaderboard import build_entry, load_board, load_entry, problems_of, slugify
from ftbench.report.compare import compare
from ftbench.report.run import load_run
from ftbench.suites.registry import Registry
from ftbench.suites.tasklist import load_tasks

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]
Edit = Callable[[dict[str, Any]], None]


@pytest.fixture(scope="module")
def exporter() -> ModuleType:
    spec = importlib.util.spec_from_file_location("export_site_data", ROOT / "scripts" / "export_site_data.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def board(tmp_path: Path, exporter: ModuleType) -> Path:
    exporter.sample_board(tmp_path / "board", entries=3)
    return tmp_path / "board"


def first(board: Path) -> Path:
    return board / "tabletop-v1" / "sample-policy-1.json"


def edit(path: Path, change: Edit) -> None:
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def test_task_list_matches_the_suite(suite: Suite) -> None:
    tasks = load_tasks(suite.id)
    assert tasks is not None
    assert tasks.bundle_sha256 == suite.bundle.sha256
    assert len({t.id for t in tasks.tasks}) == 60
    for task in tasks.tasks:
        assert set(task.tags) == {"skill", "horizon", "clutter", "scene"}
        assert any(s.role == "object" for s in task.layout)
        assert all((s.circle is None) != (s.polygon is None) for s in task.layout)
    assert load_tasks("unknown-v1") is None


def test_board_is_ranked_and_recomputed(board: Path) -> None:
    rows = load_board(board, Registry(entry_points=[]))["tabletop-v1"]
    assert [r.rank for r in rows] == [1, 2, 3]
    scores = [r.score.estimate for r in rows]
    assert scores == sorted(scores, reverse=True)
    top = rows[0]
    assert top.score.low < top.score.estimate < top.score.high
    for levels in top.axes.values():
        assert sum(level["episodes"] for level in levels.values()) == 180
        assert sum(level["successes"] for level in levels.values()) == top.entry.result.metrics.successes


def test_equal_scores_share_a_rank(board: Path) -> None:
    copy = board / "tabletop-v1" / "copy.json"
    copy.write_text(first(board).read_text())
    edit(copy, lambda d: d["result"]["policy"].update(digest="f" * 64))
    rows = load_board(board, Registry(entry_points=[]))["tabletop-v1"]
    assert [r.rank for r in rows] == [1, 1, 3, 4]


def _drop_task(d: dict[str, Any]) -> None:
    d["tasks"].pop()


def _repeat_task(d: dict[str, Any]) -> None:
    d["tasks"][1] = d["tasks"][0]


def _inflate(d: dict[str, Any]) -> None:
    d["result"]["score"] = 0.99


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_drop_task, r"1 task\(s\) missing"),
        (_repeat_task, "a task is listed twice"),
        (_inflate, "the per-task scores give"),
        (lambda d: d["tasks"][0].update(id="made_up"), r"1 unknown task\(s\)"),
        (lambda d: d["tasks"][0].update(episodes=1, successes=0), "has 1 episodes, not 3"),
        (lambda d: d["tasks"][0].update(successes=9), "more successes than episodes"),
        (lambda d: d["result"]["metrics"].update(successes=180), "successes do not add up"),
        (lambda d: d["result"]["suite"].update(tier="smoke"), "tier smoke is not a leaderboard tier"),
        (lambda d: d["result"]["suite"].update(tier="huge"), "has no tier 'huge'"),
        (lambda d: d["result"]["suite"].update(id="other-v1"), "unknown suite 'other-v1'"),
        (lambda d: d["result"]["suite"].update(suite_sha256="0" * 64), "suite sha256 is 0000"),
        (lambda d: d["result"]["suite"].update(bundle_verified=False), "bundle_verified is False"),
        (lambda d: d["result"]["suite"].update(episodes_version="x"), "episodes version is x"),
        (lambda d: d["result"]["provenance"].update(isolation="trusted"), "isolation is trusted"),
        (lambda d: d["result"]["provenance"].update(eval_commit="0" * 40), "evaluator commit is"),
        (lambda d: d["result"].update(leaderboard_eligible=False, notes=["extra env"]), "eligible: extra env"),
        (lambda d: d["result"]["policy"].update(image="local:dev"), "not pinned by digest"),
        (lambda d: d["verified"].update(score=0.0), "the verification run scored 0.000"),
        (lambda d: d.update(extra=1), "Extra inputs are not permitted"),
        (lambda d: d.update(name="<script>"), "String should match pattern"),
        (lambda d: d.update(links={"code": "javascript:alert(1)"}), "String should match pattern"),
    ],
)
def test_bad_entries_are_refused(board: Path, change: Edit, message: str) -> None:
    edit(first(board), change)
    with pytest.raises(UsageError, match=message):
        load_board(board, Registry(entry_points=[]))


def test_misplaced_and_repeated_files_are_refused(board: Path) -> None:
    (board / "tabletop-v1" / "Again.json").write_text(first(board).read_text())
    (board / "tabletop-v1" / "again.json").write_text(first(board).read_text())
    (board / "other-v1").mkdir()
    (board / "other-v1" / "moved.json").write_text(first(board).read_text())
    with pytest.raises(UsageError) as info:
        load_board(board, Registry(entry_points=[]))
    text = info.value.message
    assert "Again.json: expected <suite>/<slug>.json" in text
    assert "the same policy is already listed" in text
    assert "the result is for suite tabletop-v1" in text


def test_unreadable_entries(tmp_path: Path) -> None:
    with pytest.raises(UsageError, match="cannot read"):
        load_entry(tmp_path / "missing.json")
    (tmp_path / "bad.json").write_text("{")
    with pytest.raises(UsageError, match="not a valid leaderboard entry"):
        load_entry(tmp_path / "bad.json")
    (tmp_path / "big.json").write_text(" " * (1024 * 1024 + 1))
    with pytest.raises(UsageError, match="larger than"):
        load_entry(tmp_path / "big.json")


def test_repository_leaderboard_is_valid() -> None:
    load_board(ROOT / "leaderboard", Registry(entry_points=[]))


# ---------------------------------------------------------------- submit


@pytest.fixture
def full_run(tmp_path: Path, board: Path) -> Path:
    """A run folder of a scored full-tier run, made from a sample entry."""
    entry = json.loads(first(board).read_text())
    rows = []
    for task in entry["tasks"]:
        for index in range(task["episodes"]):
            rows.append({"job_id": f"{task['id']}-{index}", "task_id": task["id"], "success": index < task["successes"],
                         "episode_score": task["score"]})  # fmt: skip
    run = tmp_path / "run"
    (run / "out" / "eval").mkdir(parents=True)
    (run / "ftbench-result.json").write_text(json.dumps(entry["result"]))
    (run / "out" / "eval" / "results.json").write_text(json.dumps({"report": {"episodes": rows}}))
    return run


def test_submit_writes_an_entry_the_check_accepts(full_run: Path, tmp_path: Path) -> None:
    out = tmp_path / "leaderboard"
    args = ["submit", str(full_run), "--name", "My Policy 2.0", "--org", "Lab", "--code", "https://example.com/x"]
    done = CliRunner().invoke(app, [*args, "--out", str(out)])
    assert done.exit_code == 0, done.output
    rows = load_board(out, Registry(entry_points=[]))["tabletop-v1"]
    assert rows[0].slug == "my-policy-2-0"
    assert rows[0].entry.verified is None
    again = CliRunner().invoke(app, [*args, "--out", str(out)])
    assert isinstance(again.exception, UsageError)
    assert "exists" in again.exception.message
    assert CliRunner().invoke(app, [*args, "--out", str(out), "--force"]).exit_code == 0


def test_submit_refuses_a_smoke_run(full_run: Path, tmp_path: Path) -> None:
    edit(full_run / "ftbench-result.json", lambda d: d["suite"].update(tier="smoke"))
    done = CliRunner().invoke(app, ["submit", str(full_run), "--name", "x", "--org", "y", "--out", str(tmp_path / "o")])
    assert isinstance(done.exception, UsageError)
    assert "tier smoke is not a leaderboard tier" in done.exception.message
    assert not (tmp_path / "o").exists()


def test_submit_refuses_bad_text(full_run: Path) -> None:
    done = CliRunner().invoke(app, ["submit", str(full_run), "--name", "x", "--org", "y", "--code", "http://x.y"])
    assert isinstance(done.exception, UsageError)
    assert "https://" in done.exception.message
    with pytest.raises(UsageError, match="cannot build the entry"):
        build_entry(load_run(full_run), name="a" * 81, organization="y", submitted="2026-01-01")


def test_submit_needs_episodes(full_run: Path) -> None:
    (full_run / "out" / "eval" / "results.json").unlink()
    with pytest.raises(UsageError, match="no usable per-episode results"):
        build_entry(load_run(full_run), name="x", organization="y", submitted="2026-01-01")


def test_slugs_and_unknown_suites(board: Path) -> None:
    assert slugify("  pi0.5 (DROID) ") == "pi0-5-droid"
    entry = load_entry(first(board))
    assert problems_of(entry, Registry(entry_points=[])) == []


# ---------------------------------------------------------------- site data


def test_export_writes_the_site_data(tmp_path: Path, board: Path, exporter: ModuleType) -> None:
    exporter.export(tmp_path / "site", board, sample=True)
    data = json.loads((tmp_path / "site" / "src" / "generated" / "site.json").read_text())
    assert data["sample"] is True
    assert len(data["leaderboard"]["tabletop-v1"]) == 3
    assert len(data["suites"][0]["tasks"]) == 60
    docs = tmp_path / "site" / "src" / "content" / "docs" / "docs"
    cli = (docs / "reference" / "cli.md").read_text()
    for command in ("run", "submit", "policy check", "suites show"):
        assert f"## `ftbench {command}`" in cli
    assert (docs / "guides" / "policies.md").read_text().startswith("---\ntitle: Write a policy\n")
    assert "### Added" in (docs / "project" / "changelog.md").read_text()
    codes = (docs / "reference" / "exit-codes.md").read_text()
    assert all(f"| {int(code)} |" in codes for code in ExitCode)
    schema = json.loads((tmp_path / "site" / "public" / "schemas" / "entry-v1.json").read_text())
    assert schema["$id"].endswith("/schemas/entry-v1.json")
    suite = data["suites"][0]
    assert all(shape["label"] for task in suite["tasks"] for shape in task["layout"])
    assert {task["tags"]["scene"] for task in suite["tasks"]} == set(suite["facts"]["scenes"])
    shown = [suite["facts"]["hero_task"], suite["facts"]["feature_task"], *suite["facts"]["example_tasks"]]
    assert set(shown) <= set(range(1, len(suite["tasks"]) + 1))
    for page in ("report", "compare"):
        text = (tmp_path / "site" / "public" / "examples" / f"{page}.html").read_text()
        assert exporter.EXAMPLE_NOTICE in text
        assert 'content="noindex"' in text


def test_the_example_comparison_adds_up(tmp_path: Path, exporter: ModuleType) -> None:
    data = exporter.example_data(compare(*(load_run(run) for run in exporter.example_runs(tmp_path))))
    assert data["episodes"] == exporter.EXAMPLE_OUTCOMES
    _, low, high = data["delta"]
    assert low < 0 < high, "the home page says that the interval includes zero"


def test_export_needs_facts_and_names(tmp_path: Path, exporter: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert exporter.object_label("soup_can_02", {"soup_can": "soup"}) == "soup"
    with pytest.raises(SystemExit, match="has no short name"):
        exporter.object_label("anvil", {})
    monkeypatch.setattr(exporter, "SUITE_FACTS", tmp_path)
    with pytest.raises(SystemExit, match="no facts about tabletop-v1"):
        exporter.suite_facts(Registry(entry_points=[]).entries()[0].suite, None)


def test_check_mode_reports_a_bad_file(
    board: Path, exporter: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["export_site_data.py", "--check", "--leaderboard", str(board)])
    assert exporter.main() == 0
    edit(first(board), _inflate)
    assert exporter.main() == int(ExitCode.USAGE)
    assert "the per-task scores give" in capsys.readouterr().err
