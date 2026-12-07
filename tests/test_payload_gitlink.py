"""Tests for date normalization and guardrails gitlink resolution."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from forseti_report.payload import normalize_dates, parse_git_ls_tree, resolve_gitlink


def test_normalize_dates_handles_nested_datetime() -> None:
    """Nested date and datetime objects serialize to ISO-8601 strings."""
    sample = {
        "d": dt.date(2027, 1, 2),
        "dt": dt.datetime(2027, 1, 2, 3, 4, 5, tzinfo=dt.UTC),
        "items": [dt.date(2027, 3, 4), "plain"],
    }
    assert normalize_dates(sample) == {
        "d": "2027-01-02",
        "dt": "2027-01-02T03:04:05+00:00",
        "items": ["2027-03-04", "plain"],
    }


def test_parse_and_resolve_gitlink(tmp_path: Path) -> None:
    """Gitlink resolution supports preset commits, custom runners, and .git/modules HEAD."""
    sha = "8dc0fe022d8a87232ed30ecd394295bd99d2864b"
    assert parse_git_ls_tree(f"160000 commit {sha}\tdocs/guardrails\n") == sha
    assert parse_git_ls_tree(f"100644 blob {sha}\tREADME.md\n") is None
    assert parse_git_ls_tree("") is None
    assert resolve_gitlink(tmp_path, "docs/guardrails", preset_commit=sha.upper()) == sha

    resolved = resolve_gitlink(
        tmp_path,
        "docs/guardrails",
        runner=lambda _root, _path: f"160000 commit {sha}\tdocs/guardrails\n",
    )
    assert resolved == sha
    assert resolve_gitlink(tmp_path, "docs/guardrails") is None

    head_file = tmp_path / ".git/modules/docs/guardrails/HEAD"
    head_file.parent.mkdir(parents=True)
    head_file.write_text(f"{sha}\n", encoding="utf-8")
    assert resolve_gitlink(tmp_path, "docs/guardrails") == sha
