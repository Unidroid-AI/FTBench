# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from conftest import RunFactory, episode_row
from ftbench.cli import app as cli
from ftbench.core.errors import EvaluationError, ExitCode, UsageError
from ftbench.core.models import ScoreTolerance
from ftbench.report import html, text
from ftbench.report.compare import compare
from ftbench.report.run import load_run, summarize
from ftbench.report.theme import PAPER_TOKENS, PRINT_TOKENS, TOKENS, contrast, failing_pairs
from ftbench.results.episodes import episodes_from_rows, suite_score, task_scores

pytestmark = pytest.mark.unit
runner = CliRunner()


def rows_for(scores: list[list[float]], *, success_at: float = 0.9) -> list[dict[str, Any]]:
    """Rows for tasks given as lists of episode scores; an episode succeeds when its score reaches ``success_at``."""
    return [
        episode_row(task, i, score, score >= success_at, skill="pick" if task % 2 else "place")
        for task, episodes in enumerate(scores)
        for i, score in enumerate(episodes)
    ]


BASE = [[0.2, 0.4], [1.0, 0.95], [0.0, 0.0], [0.5, 0.7], [0.3, 0.1], [0.9, 0.2]]
BETTER = [[0.6, 0.4], [1.0, 1.0], [0.2, 0.95], [0.5, 0.95], [0.3, 0.1], [0.9, 0.9]]


# --------------------------------------------------------------------- episodes


def test_suite_score_is_the_mean_of_task_means() -> None:
    episodes = episodes_from_rows(rows_for([[0.0, 1.0], [0.25, 0.25, 0.25]]))
    assert task_scores(episodes) == {
        "00000000__pick_up_cube_0": 0.5,
        "00000001__pick_up_cube_1": 0.25,
    }
    assert suite_score(episodes) == pytest.approx(0.375)  # not the episode mean, 0.35


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"job_id": ""}, "no job_id"),
        ({"task_id": None}, "no task_id"),
        ({"success": "yes"}, "no success flag"),
        ({"episode_score": 1.5}, "episode_score"),
        ({"episode_score": float("nan")}, "episode_score"),
        ({"progress": -0.5}, "progress"),
    ],
)
def test_malformed_episode_rows_are_refused(change: dict[str, Any], message: str) -> None:
    row = episode_row(0, 0, 0.5, False) | change
    with pytest.raises(EvaluationError, match=message):
        episodes_from_rows([row])


def test_repeated_episode_is_refused() -> None:
    row = episode_row(0, 0, 0.5, False)
    with pytest.raises(EvaluationError, match="listed twice"):
        episodes_from_rows([row, row])


# --------------------------------------------------------------------- run folders


def test_run_summary_has_score_interval_and_sorted_tasks(make_run: RunFactory) -> None:
    run = load_run(make_run("a", rows_for(BASE)))
    assert run.warnings == []
    s = summarize(run)
    assert s.score is not None
    assert s.score.contains(run.result.score)
    assert s.score.low < s.score.high
    assert [t.score for t in s.tasks] == sorted((t.score for t in s.tasks), reverse=True)
    assert s.tasks[0].task_id == "00000001__pick_up_cube_1"
    assert s.success.estimate == pytest.approx(3 / 12)


def test_result_file_path_is_accepted(make_run: RunFactory) -> None:
    folder = make_run("a", rows_for(BASE))
    assert load_run(folder / "ftbench-result.json").path == folder


def test_missing_rows_leave_a_report_without_intervals(make_run: RunFactory) -> None:
    run = load_run(make_run("a", rows_for(BASE), write_rows=False))
    assert run.episodes is None
    assert "no per-episode file" in run.warnings[0]
    s = summarize(run)
    assert s.score is None
    assert s.tasks == []
    assert "no interval" in html.run_html(s)


def test_rows_that_do_not_reproduce_the_score_are_set_aside(make_run: RunFactory) -> None:
    run = load_run(make_run("a", rows_for(BASE), score=0.9))
    assert run.episodes is None
    assert "the episodes give a score of" in run.warnings[0]


def test_corrupt_rows_are_a_warning_not_an_error(make_run: RunFactory) -> None:
    folder = make_run("a", rows_for(BASE))
    (folder / "out" / "eval" / "results.json").write_text("{not json")
    assert "unreadable" in load_run(folder).warnings[0]


@pytest.mark.parametrize("name", ["missing", "empty"])
def test_a_folder_without_a_result_is_a_usage_error(tmp_path: Path, name: str) -> None:
    target = tmp_path / name
    if name == "empty":
        target.mkdir()
    with pytest.raises(UsageError):
        load_run(target)


def test_an_invalid_result_file_is_a_usage_error(make_run: RunFactory) -> None:
    folder = make_run("a", rows_for(BASE))
    (folder / "ftbench-result.json").write_text('{"schema": "ftbench.result/1"}')
    with pytest.raises(UsageError, match="not a valid FTBench result"):
        load_run(folder)


# --------------------------------------------------------------------- compare


def test_compare_pairs_episodes(make_run: RunFactory) -> None:
    a = load_run(make_run("a", rows_for(BASE), policy="base"))
    b = load_run(make_run("b", rows_for(BETTER), policy="better"))
    c = compare(a, b)
    assert c.delta.estimate == pytest.approx(b.result.score - a.result.score)
    assert c.delta.contains(c.delta.estimate)
    # Successes (score >= 0.9): A on task/episode 1/0, 1/1 and 5/0; B on those and on 2/1, 3/1 and 5/1.
    assert (c.both, c.only_a, c.only_b, c.neither) == (3, 0, 3, 6)
    assert c.p_value == pytest.approx(0.25)  # 2 * 1/8
    assert c.success_delta == pytest.approx(3 / 12)
    assert c.tasks[0].delta >= c.tasks[-1].delta
    assert c.identical_episodes == 6  # episodes with unchanged scores keep their trajectory hash


def test_comparing_a_run_with_itself_shows_no_difference(make_run: RunFactory) -> None:
    a = load_run(make_run("a", rows_for(BASE)))
    c = compare(a, a)
    assert (c.delta.low, c.delta.estimate, c.delta.high) == (0.0, 0.0, 0.0)
    assert c.p_value == 1.0
    assert c.identical_episodes == c.episodes == 12
    assert "No clear score difference" in c.verdict


def test_clear_improvement_gets_a_clear_verdict(make_run: RunFactory) -> None:
    low = [[0.1, 0.1]] * 20
    high = [[0.9, 0.9]] * 20
    c = compare(load_run(make_run("a", rows_for(low))), load_run(make_run("b", rows_for(high))))
    assert c.delta.low > 0
    assert c.verdict.startswith("B scores higher")
    assert c.p_value < 1e-9
    c = compare(load_run(make_run("c", rows_for(high))), load_run(make_run("d", rows_for(low))))
    assert c.verdict.startswith("A scores higher")


def test_a_difference_within_the_suites_tolerance_is_not_clear(make_run: RunFactory) -> None:
    a = load_run(make_run("a", rows_for([[0.10, 0.10]] * 20)))
    b = load_run(make_run("b", rows_for([[0.12, 0.12]] * 20)))
    assert compare(a, b).verdict.startswith("B scores higher")
    assert "±0.03 (provisional)" in compare(a, b, ScoreTolerance(score=0.03)).verdict
    assert compare(a, b, ScoreTolerance(score=0.01)).verdict.startswith("B scores higher")


@pytest.mark.parametrize(
    ("suite", "message"),
    [
        ({"tier": "full"}, "tier differs"),
        ({"bundle_sha256": "1" * 64}, "bundle differs"),
        ({"max_episode_steps": 600}, "episode length differs"),
        ({"suite_sha256": "2" * 64}, "suite file differs"),
    ],
)
def test_compare_refuses_runs_of_different_suites(make_run: RunFactory, suite: dict[str, Any], message: str) -> None:
    a = load_run(make_run("a", rows_for(BASE)))
    b = load_run(make_run("b", rows_for(BASE), suite=suite))
    with pytest.raises(UsageError, match=message):
        compare(a, b)


def test_compare_refuses_different_episode_lists(make_run: RunFactory) -> None:
    a = load_run(make_run("a", rows_for(BASE)))
    b = load_run(make_run("b", rows_for([*BASE[:-1], [0.9]])))
    with pytest.raises(UsageError, match="different episodes"):
        compare(a, b)


def test_compare_needs_episode_rows(make_run: RunFactory) -> None:
    a = load_run(make_run("a", rows_for(BASE)))
    b = load_run(make_run("b", rows_for(BASE), write_rows=False))
    with pytest.raises(UsageError, match="no usable per-episode rows"):
        compare(a, b)


# --------------------------------------------------------------------- rendering


def test_html_is_self_contained_and_escaped(make_run: RunFactory) -> None:
    s = summarize(load_run(make_run("a", rows_for(BASE), policy="<script>alert(1)</script>")))
    page = html.run_html(s)
    assert page.startswith("<!DOCTYPE html>")
    assert "<script" not in page  # escaped, and the report has no scripts of its own
    assert "&lt;script&gt;" in page
    for fetch in ("<link", "src=", "url(", "@import"):
        assert fetch not in page, fetch
    assert page.count("<h1>") == 1
    assert "ftbench run tabletop-v1:smoke" in page


def test_compare_html_and_markdown_show_the_paired_result(make_run: RunFactory) -> None:
    c = compare(load_run(make_run("a", rows_for(BASE))), load_run(make_run("b", rows_for(BETTER))))
    page = html.compare_html(c)
    assert "<script" not in page
    assert "src=" not in page
    assert f"{c.delta.estimate:+.3f}" in page
    assert "p = 0.250" in page
    md = text.compare_markdown(c)
    assert md.startswith("# policy vs policy")
    assert "only B 3" in md
    data = text.compare_json(c)
    assert data["episodes"]["only_b"] == 3
    assert json.loads(json.dumps(data))["schema"] == "ftbench.compare/1"


def test_markdown_and_json_reports(make_run: RunFactory) -> None:
    s = summarize(load_run(make_run("a", rows_for(BASE))))
    md = text.run_markdown(s)
    assert re.search(r"\*\*Score 0\.\d{3}\*\* \(95% CI", md)
    assert md.count("| pick up cube") == 6
    data = text.run_json(s)
    assert data["schema"] == "ftbench.report/1"
    assert data["score"]["low"] <= data["result"]["score"] <= data["score"]["high"]
    assert len(data["tasks"]) == 6


@pytest.mark.parametrize("tokens", [TOKENS, PAPER_TOKENS, PRINT_TOKENS], ids=["screen", "paper", "print"])
def test_palettes_meet_contrast_rules(tokens: dict[str, str]) -> None:
    assert failing_pairs(tokens) == []


def test_contrast_matches_known_ratios() -> None:
    assert contrast("#FFFFFF", "#000000") == pytest.approx(21.0)
    assert contrast("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)
    assert failing_pairs(TOKENS | {"text-3": "#55504A"}) != []


# --------------------------------------------------------------------- CLI


def test_report_command_prints_and_writes_html(make_run: RunFactory) -> None:
    folder = make_run("a", rows_for(BASE))
    result = runner.invoke(cli.app, ["report", str(folder)])
    assert result.exit_code == 0, result.output
    assert "Score" in result.output
    assert "95% CI" in result.output
    assert (folder / "report.html").read_text().startswith("<!DOCTYPE html>")


@pytest.mark.parametrize("fmt", ["json", "md", "html"])
def test_report_formats(make_run: RunFactory, tmp_path: Path, fmt: str) -> None:
    folder = make_run("a", rows_for(BASE))
    out = tmp_path / f"r.{fmt}"
    result = runner.invoke(cli.app, ["report", str(folder), "--format", fmt, "--out", str(out)])
    assert result.exit_code == 0, result.output
    content = out.read_text()
    if fmt == "json":
        assert json.loads(content)["schema"] == "ftbench.report/1"
    else:
        assert content.startswith("#" if fmt == "md" else "<!DOCTYPE html>")


def test_report_json_goes_to_stdout(make_run: RunFactory) -> None:
    result = runner.invoke(cli.app, ["report", str(make_run("a", rows_for(BASE))), "--format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["schema"] == "ftbench.report/1"


def test_compare_command(make_run: RunFactory) -> None:
    a, b = make_run("a", rows_for(BASE)), make_run("b", rows_for(BETTER))
    result = runner.invoke(cli.app, ["compare", str(a), str(b)])
    assert result.exit_code == 0, result.output
    assert "Δ score (B - A)" in result.output
    result = runner.invoke(cli.app, ["compare", str(a), str(b), "--format", "html"])
    assert result.exit_code == 0, result.output
    assert (b / "compare-vs-a.html").is_file()


def test_compare_command_refuses_mismatched_suites(make_run: RunFactory) -> None:
    a, b = make_run("a", rows_for(BASE)), make_run("b", rows_for(BASE), suite={"tier": "full"})
    result = runner.invoke(cli.app, ["compare", str(a), str(b)])
    assert result.exit_code == ExitCode.USAGE
    assert isinstance(result.exception, UsageError)


def test_unknown_format_is_refused(make_run: RunFactory) -> None:
    result = runner.invoke(cli.app, ["report", str(make_run("a", rows_for(BASE))), "--format", "pdf"])
    assert isinstance(result.exception, UsageError)
