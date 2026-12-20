"""Regression tests for annotations, the reported version, and the skip flag."""

from __future__ import annotations

from pathlib import Path

from forseti_report import __version__
from forseti_report.__main__ import RuntimeDeps, run_report
from forseti_report.client import escape_annotation

ROOT = Path(__file__).resolve().parents[1]


def test_annotation_escapes_workflow_command_characters(tmp_path: Path) -> None:
    """A message with a newline cannot start a second workflow command."""
    lines: list[str] = []
    code = run_report(
        {
            "FORSETI_INPUT_URL": "https://forseti.example",
            "FORSETI_INPUT_DEVIATIONS_FILE": "a\n::error::forged 100%.yml",
            "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.example/oidc",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "req",
        },
        repo_root=_write_bad_deviations(tmp_path),
        deps=RuntimeDeps(stdout=lines.append),
    )
    assert code == 0
    assert len(lines) == 1
    assert "\n" not in lines[0]
    assert "%0A::error::forged 100%25.yml" in lines[0]


def _write_bad_deviations(tmp_path: Path) -> Path:
    target = tmp_path / "a\n::error::forged 100%.yml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("- not a mapping\n", encoding="utf-8")
    return tmp_path


def test_escape_annotation_covers_carriage_return() -> None:
    """Percent is escaped first so encoded newlines are not escaped twice."""
    assert escape_annotation("50%\r\n") == "50%25%0D%0A"


def test_version_matches_pyproject() -> None:
    """The reported generator version is the packaged version."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'\nversion = "{__version__}"\n' in text


def test_action_does_not_export_skip_flag_to_later_steps() -> None:
    """The skip decision stays in a step output, not in the job environment."""
    text = (ROOT / "action.yml").read_text(encoding="utf-8")
    assert "GITHUB_ENV" not in text
    assert text.count("steps.oidc.outputs.skip != 'true'") == 2
