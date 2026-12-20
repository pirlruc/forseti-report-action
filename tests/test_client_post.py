"""Tests for retrying report submission and response parsing."""

from __future__ import annotations

import httpx
import pytest

from forseti_report.client import PostOptions, ReportError, normalize_ingest_url, post_report


def _no_sleep() -> PostOptions:
    return PostOptions(timeout_seconds=5.0, sleeper=lambda _d: None)


def test_post_report_retries_5xx_and_network_then_succeeds() -> None:
    """Transient network and 5xx errors retry with exponential backoff."""
    attempts = 0
    delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("slow", request=request)
        if attempts == 2:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(
            201,
            json={
                "report_id": "rep-1",
                "status": "accepted",
                "findings_summary": {"unknown_id": 1},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        resp = post_report(
            url="https://forseti.example",
            token_provider=lambda: "tok",
            payload={"schema_version": 1},
            client=client,
            options=PostOptions(timeout_seconds=5.0, sleeper=delays.append),
        )

    assert attempts == 3
    assert delays == [1.0, 2.0]
    assert resp.status_code == 201
    assert resp.report_id == "rep-1"
    assert resp.findings_summary == {"unknown_id": 1}


def test_post_report_no_retry_on_4xx_and_exhausts_retries() -> None:
    """Client 4xx fails immediately; repeated 5xx or network errors exhaust retries."""
    calls = 0

    def handler_400(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"detail": "claim_mismatch"})

    def always_net(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    url = "https://forseti.example/api/v1/reports"
    for handler, match in [
        (handler_400, "HTTP 400"),
        (lambda _r: httpx.Response(502), "4 attempts: HTTP 502"),
        (always_net, "ConnectError"),
    ]:
        with (
            httpx.Client(transport=httpx.MockTransport(handler)) as client,
            pytest.raises(ReportError, match=match),
        ):
            post_report(
                url=url,
                token_provider=lambda: "tok",
                payload={},
                client=client,
                options=_no_sleep(),
            )
    assert calls == 1


def test_post_report_handles_empty_or_non_dict_body() -> None:
    """Empty and non-object JSON success responses return safe defaults."""
    url = "https://forseti.example/api/v1/reports"
    with httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(202, content=b""))
    ) as client:
        resp = post_report(url=url, token_provider=lambda: "tok", payload={}, client=client)
    assert resp.status_code == 202
    assert not resp.findings_summary

    with httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=["unexpected"]))
    ) as client:
        resp2 = post_report(url=url, token_provider=lambda: "tok", payload={}, client=client)
    assert resp2.status_code == 200
    assert resp2.report_id == ""


def test_normalize_ingest_url_and_invalid_json() -> None:
    """Path-prefixed URLs append /api/v1/reports and malformed JSON returns defaults."""
    assert normalize_ingest_url("https://host/forseti") == "https://host/forseti/api/v1/reports"
    assert (
        normalize_ingest_url("https://host/forseti/api/v1/reports/")
        == "https://host/forseti/api/v1/reports"
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"{bad"))
    ) as client:
        resp = post_report(
            url="https://forseti.example/forseti",
            token_provider=lambda: "tok",
            payload={},
            client=client,
        )
    assert resp.status_code == 200
    assert resp.report_id == ""
