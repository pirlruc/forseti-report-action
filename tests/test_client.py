"""Tests for OIDC token acquisition, URL normalization, and retry policy."""

from __future__ import annotations

import httpx
import pytest

from forseti_report.client import (
    OidcRequest,
    PostOptions,
    ReportError,
    fetch_oidc_token,
    normalize_ingest_url,
    post_report,
)


def test_normalize_ingest_url() -> None:
    assert (
        normalize_ingest_url("https://forseti.example") == "https://forseti.example/api/v1/reports"
    )
    assert (
        normalize_ingest_url("https://forseti.example/") == "https://forseti.example/api/v1/reports"
    )
    assert (
        normalize_ingest_url("https://forseti.example/api/v1/reports/")
        == "https://forseti.example/api/v1/reports"
    )
    with pytest.raises(ReportError, match="invalid Forseti URL"):
        normalize_ingest_url("ftp://forseti.example")
    with pytest.raises(ReportError, match="invalid Forseti URL"):
        normalize_ingest_url("/relative/only")


def test_fetch_oidc_token_masks_and_handles_query_separator() -> None:
    captured_urls: list[str] = []
    masks: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        assert request.headers["Authorization"] == "bearer req-tok"
        return httpx.Response(200, json={"value": "super-secret-jwt"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        tok = fetch_oidc_token(
            OidcRequest(
                request_url="https://token.example/oidc?api-version=2.0",
                request_token="req-tok",
                audience="https://forseti.example",
            ),
            timeout_seconds=5.0,
            client=client,
            mask_writer=masks.append,
        )

    assert tok == "super-secret-jwt"
    assert masks == ["::add-mask::super-secret-jwt"]
    assert "api-version=2.0&audience=" in captured_urls[0]


def test_fetch_oidc_token_error_cases() -> None:
    req = OidcRequest(request_url="https://token.example/oidc", request_token="t", audience="a")

    def fail_500(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with (
        httpx.Client(transport=httpx.MockTransport(fail_500)) as client,
        pytest.raises(ReportError, match="HTTP 500"),
    ):
        fetch_oidc_token(req, timeout_seconds=5.0, client=client, mask_writer=lambda _s: None)

    def bad_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"nope": True})

    with (
        httpx.Client(transport=httpx.MockTransport(bad_json)) as client,
        pytest.raises(ReportError, match="missing 'value'"),
    ):
        fetch_oidc_token(req, timeout_seconds=5.0, client=client, mask_writer=lambda _s: None)

    def net_err(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    with (
        httpx.Client(transport=httpx.MockTransport(net_err)) as client,
        pytest.raises(ReportError, match="ConnectError"),
    ):
        fetch_oidc_token(req, timeout_seconds=5.0, client=client, mask_writer=lambda _s: None)


def test_post_report_retries_5xx_and_network_then_succeeds() -> None:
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
            oidc_token="tok",
            payload={"schema_version": 1},
            client=client,
            options=PostOptions(timeout_seconds=5.0, sleeper=delays.append),
        )

    assert attempts == 3
    assert delays == [1.0, 2.0]
    assert resp.status_code == 201
    assert resp.report_id == "rep-1"
    assert resp.findings_summary == {"unknown_id": 1}


def test_post_report_no_retry_on_4xx_and_exhausts_5xx_or_network() -> None:
    calls = 0
    no_sleep = PostOptions(timeout_seconds=5.0, sleeper=lambda _d: None)

    def handler_400(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"detail": "claim_mismatch"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler_400)) as client,
        pytest.raises(ReportError, match="HTTP 400"),
    ):
        post_report(
            url="https://forseti.example/api/v1/reports",
            oidc_token="tok",
            payload={},
            client=client,
            options=no_sleep,
        )
    assert calls == 1

    def always_502(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    with (
        httpx.Client(transport=httpx.MockTransport(always_502)) as client,
        pytest.raises(ReportError, match="4 attempts: HTTP 502"),
    ):
        post_report(
            url="https://forseti.example/api/v1/reports",
            oidc_token="tok",
            payload={},
            client=client,
            options=no_sleep,
        )

    def always_net(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with (
        httpx.Client(transport=httpx.MockTransport(always_net)) as client,
        pytest.raises(ReportError, match="ConnectError"),
    ):
        post_report(
            url="https://forseti.example/api/v1/reports",
            oidc_token="tok",
            payload={},
            client=client,
            options=no_sleep,
        )


def test_post_report_handles_empty_or_non_dict_body() -> None:
    def empty_202(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=b"")

    with httpx.Client(transport=httpx.MockTransport(empty_202)) as client:
        resp = post_report(
            url="https://forseti.example/api/v1/reports",
            oidc_token="tok",
            payload={},
            client=client,
        )
    assert resp.status_code == 202
    assert resp.findings_summary == {}

    def list_200(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["unexpected"])

    with httpx.Client(transport=httpx.MockTransport(list_200)) as client:
        resp2 = post_report(
            url="https://forseti.example/api/v1/reports",
            oidc_token="tok",
            payload={},
            client=client,
        )
    assert resp2.status_code == 200
    assert resp2.report_id == ""
