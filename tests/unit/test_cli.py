# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

import json

import pytest
from typer.testing import CliRunner

from ftbench import RESULT_SCHEMA, SUITE_SCHEMA, __version__
from ftbench.cli import app as cli
from ftbench.core.errors import ExitCode, PolicyError, SetupError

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
