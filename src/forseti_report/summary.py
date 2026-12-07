"""GitHub Actions job summary renderer for Forseti reports."""

from __future__ import annotations

from pathlib import Path

from forseti_report.client import ReportResponse


def format_success_summary(response: ReportResponse, deviation_count: int) -> str:
    """Render a Markdown summary table for an accepted Forseti report.

    Args:
        response (ReportResponse): Parsed server response.
        deviation_count (int): Number of deviations submitted in the payload.

    Returns:
        str: Markdown string suitable for appending to ``$GITHUB_STEP_SUMMARY``.
    """
    findings_text = (
        ", ".join(f"`{k}`: {v}" for k, v in sorted(response.findings_summary.items()))
        if response.findings_summary
        else "none"
    )
    lines = [
        "### Forseti Guardrails Report",
        "",
        "| Field | Value |",
        "|-------|-------|",
        f"| HTTP status | `{response.status_code}` |",
        f"| Status | `{response.status}` |",
        f"| Report ID | `{response.report_id or 'n/a'}` |",
        f"| Deviations reported | `{deviation_count}` |",
        f"| Findings | {findings_text} |",
        "",
    ]
    return "\n".join(lines)


def format_failure_summary(message: str) -> str:
    """Render a Markdown warning block when reporting fails.

    Args:
        message (str): Redacted error message (must never contain token material).

    Returns:
        str: Markdown string suitable for appending to ``$GITHUB_STEP_SUMMARY``.
    """
    lines = [
        "### Forseti Guardrails Report",
        "",
        f"> Warning: deviation report did not complete ({message}).",
        "",
    ]
    return "\n".join(lines)


def write_step_summary(summary_path: Path | None, markdown: str) -> None:
    """Append rendered Markdown to ``summary_path`` when provided.

    Args:
        summary_path (Path | None): Path to ``$GITHUB_STEP_SUMMARY``, or ``None`` to skip writing.
        markdown (str): Markdown content to append.
    """
    if summary_path is None:
        return
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(markdown)
