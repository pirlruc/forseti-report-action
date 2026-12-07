"""Tests for payload loading, gitlink parsing, and JSON schema conformance."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import jsonschema
import pytest

from forseti_report.payload import (
    EMPTY_SHA256,
    build_payload,
    load_deviations,
    normalize_dates,
    parse_git_ls_tree,
    resolve_gitlink,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "schema/report-v1.schema.json"


def test_missing_and_empty_deviations_file(tmp_path: Path) -> None:
    entries, digest = load_deviations(tmp_path / "missing.yml")
    assert entries == []
    assert digest == EMPTY_SHA256

    empty_file = tmp_path / "empty.yml"
    empty_file.write_text("# comment only\n", encoding="utf-8")
    entries2, digest2 = load_deviations(empty_file)
    assert entries2 == []
    assert len(digest2) == 64

    none_list = tmp_path / "none-list.yml"
    none_list.write_text("deviations:\n", encoding="utf-8")
    entries3, _ = load_deviations(none_list)
    assert entries3 == []


def test_valid_deviations_normalize_dates_and_match_schema(tmp_path: Path) -> None:
    dev_file = tmp_path / "guardrail-deviations.yml"
    dev_file.write_text(
        """deviations:
  - id: PY-TEST-002
    key: branch_coverage
    org_default: 95
    repo_value: 90
    why: Synthetic test deviation
    epic: TEST-001
    owner: pirlruc
    approved_by: Engineering Lead
    review: 2027-06-04
""",
        encoding="utf-8",
    )
    entries, digest = load_deviations(dev_file)
    assert len(entries) == 1
    assert entries[0]["review"] == "2027-06-04"

    payload = build_payload(
        deviations=entries,
        deviations_sha256=digest,
        guardrails_commit="8dc0fe022d8a87232ed30ecd394295bd99d2864b",
        guardrails_path="docs/guardrails",
    )
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    validator.validate(payload)


def test_invalid_deviations_yaml_shapes(tmp_path: Path) -> None:
    bad_root = tmp_path / "bad-root.yml"
    bad_root.write_text("- item\n", encoding="utf-8")
    with pytest.raises(ValueError, match="expected a YAML mapping"):
        load_deviations(bad_root)

    bad_list = tmp_path / "bad-list.yml"
    bad_list.write_text("deviations: not-a-list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="expected 'deviations' to be a list"):
        load_deviations(bad_list)

    bad_entry = tmp_path / "bad-entry.yml"
    bad_entry.write_text("deviations:\n  - not-a-mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must be a mapping"):
        load_deviations(bad_entry)


def test_normalize_dates_handles_nested_datetime() -> None:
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
    # Real subprocess call on an empty non-git tmp_path returns None cleanly
    assert resolve_gitlink(tmp_path, "docs/guardrails") is None
