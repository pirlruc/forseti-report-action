"""Tests for YAML deviation loading and report-v1 JSON schema validation."""

from __future__ import annotations

from pathlib import Path

import jsonschema
import pytest
import yaml

from forseti_report.payload import EMPTY_SHA256, build_payload, load_deviations

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "schema/report-v1.schema.json"


def test_missing_and_empty_deviations_file(tmp_path: Path) -> None:
    """Missing, comment-only, and null-list deviation files return empty entries."""
    entries, digest = load_deviations(tmp_path / "missing.yml")
    assert not entries
    assert digest == EMPTY_SHA256

    empty_file = tmp_path / "empty.yml"
    empty_file.write_text("# comment only\n", encoding="utf-8")
    entries2, digest2 = load_deviations(empty_file)
    assert not entries2
    assert len(digest2) == 64

    none_list = tmp_path / "none-list.yml"
    none_list.write_text("deviations:\n", encoding="utf-8")
    entries3, _ = load_deviations(none_list)
    assert not entries3


def test_valid_deviations_normalize_dates_and_match_schema(tmp_path: Path) -> None:
    """Valid deviations normalize YAML dates and validate against report-v1 schema."""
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
    raw_schema: object = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw_schema, dict)
    schema: dict[str, object] = {str(k): v for k, v in raw_schema.items()}
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    validator.validate(payload)


def test_invalid_deviations_yaml_shapes(tmp_path: Path) -> None:
    """Non-mapping roots, non-list deviations, and scalar entries raise ValueError."""
    bad_cases = [
        ("bad-root.yml", "- item\n", "expected a YAML mapping"),
        ("bad-list.yml", "deviations: not-a-list\n", "expected 'deviations' to be a list"),
        ("bad-entry.yml", "deviations:\n  - not-a-mapping\n", "must be a mapping"),
    ]
    for name, content, match in bad_cases:
        file_path = tmp_path / name
        file_path.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            load_deviations(file_path)
