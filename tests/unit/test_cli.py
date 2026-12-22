# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

import json

import pytest
from typer.testing import CliRunner

from ftbench import RESULT_SCHEMA, SUITE_SCHEMA, __version__
from ftbench.cli import app as cli
from ftbench.core.errors import ExitCode, PolicyError, SetupError, UsageError

pytestmark = pytest.mark.unit
runner = CliRunner()


def test_version_json_reports_package_and_schemas() -> None:
    result = runner.invoke(cli.app, ["version", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "ftbench": __version__,
        "result_schema": RESULT_SCHEMA,
        "suite_schema": SUITE_SCHEMA,
    }


def test_no_arguments_shows_help() -> None:
    result = runner.invoke(cli.app, [])
    assert "version" in result.stdout


@pytest.mark.parametrize(
    ("error", "code"),
    [(SetupError("no GPU", hint="install a driver"), ExitCode.SETUP), (PolicyError("crashed"), ExitCode.POLICY)],
)
def test_main_maps_errors_to_exit_codes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], error: Exception, code: ExitCode
) -> None:
    def fail() -> None:
        raise error

    monkeypatch.setattr(cli, "app", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == int(code)
    assert str(error) in capsys.readouterr().err


def test_suites_list_json_names_the_builtin_suite() -> None:
    result = runner.invoke(cli.app, ["suites", "list", "--json"])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.stdout)
    assert rows[0]["id"] == "tabletop-v1"
    assert rows[0]["tiers"] == {"smoke": 1, "full": 3}


def test_suites_show_json_includes_the_digest_and_cache_state() -> None:
    result = runner.invoke(cli.app, ["suites", "show", "tabletop-v1", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert len(data["suite_sha256"]) == 64
    assert data["bundle_cached"] is False


@pytest.mark.parametrize(("status", "code"), [("ok", 0), ("warn", 0), ("fail", int(ExitCode.SETUP))])
def test_doctor_exits_2_only_on_failures(monkeypatch: pytest.MonkeyPatch, status: str, code: int) -> None:
    from ftbench.cli import doctor as doctor_cli
    from ftbench.doctor import Finding

    monkeypatch.setattr(doctor_cli, "run_checks", lambda suite: [Finding("gpu", status, "detail", "hint")])  # type: ignore[arg-type]
    result = runner.invoke(cli.app, ["doctor"])
    assert result.exit_code == code
    assert "gpu" in result.stdout


def test_login_rejects_a_key_with_the_wrong_prefix() -> None:
    result = runner.invoke(cli.app, ["login", "--api-key", "sk-nope"])
    assert isinstance(result.exception, UsageError)


def test_login_saves_a_valid_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from ftbench.catalog import udcli

    monkeypatch.setattr(udcli.BenchHub, "whoami", lambda self, key: {"email": "dev@example.test"})
    result = runner.invoke(cli.app, ["login", "--api-key", "unidroid_abc"])
    assert result.exit_code == 0, result.output
    assert "dev@example.test" in result.stdout
    assert "unidroid_abc" not in result.stdout
    assert udcli.api_key() == "unidroid_abc"


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([], {}),
        (["MALLOC_TRIM_THRESHOLD_=1", "A=b=c", "EMPTY="], {"MALLOC_TRIM_THRESHOLD_": "1", "A": "b=c", "EMPTY": ""}),
    ],
)
def test_sandbox_env_parses_pairs(items: list[str], expected: dict[str, str]) -> None:
    from ftbench.cli.run import parse_sandbox_env

    assert parse_sandbox_env(items) == expected


@pytest.mark.parametrize(
    ("item", "message"), [("NOVALUE", "KEY=VALUE"), ("1X=2", "KEY=VALUE"), ("ACCEPT_EULA=N", "FTBench sets it")]
)
def test_sandbox_env_refuses_bad_or_own_names(item: str, message: str) -> None:
    from ftbench.cli.run import parse_sandbox_env

    with pytest.raises(UsageError, match=message):
        parse_sandbox_env([item])
