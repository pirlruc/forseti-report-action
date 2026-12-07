"""Tests for CLI configuration parsing and error exit semantics."""

from __future__ import annotations

from pathlib import Path

import pytest

from forseti_report.__main__ import RuntimeDeps, config_from_env, run_report
from forseti_report.client import ReportError


def test_config_from_env_validation(tmp_path: Path) -> None:
    """Missing URL and invalid timeout inputs raise ReportError."""
    with pytest.raises(ReportError, match="FORSETI_INPUT_URL is required"):
        config_from_env({}, repo_root=tmp_path)

    with pytest.raises(ReportError, match="invalid timeout-seconds"):
        config_from_env(
            {
                "FORSETI_INPUT_URL": "https://forseti.example",
                "FORSETI_INPUT_TIMEOUT_SECONDS": "abc",
            },
            repo_root=tmp_path,
        )

    with pytest.raises(ReportError, match="must be positive"):
        config_from_env(
            {"FORSETI_INPUT_URL": "https://forseti.example", "FORSETI_INPUT_TIMEOUT_SECONDS": "0"},
            repo_root=tmp_path,
        )


def test_config_from_env_defaults_and_absolute_path(tmp_path: Path) -> None:
    """Absolute deviations path is preserved and audience defaults to url."""
    abs_dev = tmp_path / "custom.yml"
    cfg = config_from_env(
        {
            "FORSETI_INPUT_URL": "https://forseti.example",
            "FORSETI_INPUT_DEVIATIONS_FILE": str(abs_dev),
        },
        repo_root=tmp_path,
    )
    assert cfg.target.deviations_file == abs_dev
    assert cfg.oidc.audience == "https://forseti.example"


def test_run_report_non_blocking_vs_fail_on_error(tmp_path: Path) -> None:
    """Default mode warns and returns 0; fail-on-error emits ::error:: and returns 1."""
    summary = tmp_path / "summary.md"
    lines: list[str] = []
    rc = run_report(
        {"FORSETI_INPUT_URL": "https://forseti.example", "GITHUB_STEP_SUMMARY": str(summary)},
        repo_root=tmp_path,
        deps=RuntimeDeps(stdout=lines.append),
    )
    assert rc == 0
    assert any(line.startswith("::warning::") for line in lines)
    assert "Warning:" in summary.read_text(encoding="utf-8")

    lines_fail: list[str] = []
    rc_fail = run_report(
        {"FORSETI_INPUT_URL": "https://forseti.example", "FORSETI_INPUT_FAIL_ON_ERROR": "true"},
        repo_root=tmp_path,
        deps=RuntimeDeps(stdout=lines_fail.append),
    )
    assert rc_fail == 1
    assert any(line.startswith("::error::") for line in lines_fail)
