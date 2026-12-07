"""Tests for GitHub Actions step summary rendering."""

from __future__ import annotations

from pathlib import Path

from forseti_report.client import ReportResponse
from forseti_report.summary import (
    format_failure_summary,
    format_success_summary,
    write_step_summary,
)


def test_summary_rendering_and_writing(tmp_path: Path) -> None:
    """Summary markdown formats clean, findings, and failure outcomes and writes to disk."""
    resp_clean = ReportResponse(
        status_code=201, report_id="rep-1", status="accepted", findings_summary={}
    )
    md_clean = format_success_summary(resp_clean, deviation_count=0)
    assert "| Findings | none |" in md_clean
    assert "`rep-1`" in md_clean

    resp_findings = ReportResponse(
        status_code=202,
        report_id="",
        status="pending_version",
        findings_summary={"review_expired": 2, "unknown_id": 1},
    )
    md_findings = format_success_summary(resp_findings, deviation_count=3)
    assert "`review_expired`: 2, `unknown_id`: 1" in md_findings
    assert "`n/a`" in md_findings

    md_fail = format_failure_summary("HTTP 503")
    assert "Warning: deviation report did not complete (HTTP 503)." in md_fail

    write_step_summary(None, md_clean)
    summary_file = tmp_path / "nested/summary.md"
    write_step_summary(summary_file, md_clean)
    assert summary_file.read_text(encoding="utf-8") == md_clean
