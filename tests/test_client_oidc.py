"""Tests for URL normalization and OIDC token acquisition."""

from __future__ import annotations

import httpx
import pytest

from forseti_report.client import (
    OidcRequest,
    ReportError,
    fetch_oidc_token,
    normalize_ingest_url,
)


def test_normalize_ingest_url() -> None:
    """URL normalization appends /api/v1/reports and rejects invalid schemes."""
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
    """OIDC fetch preserves existing query params and emits ::add-mask::."""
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
    """OIDC fetch raises ReportError on HTTP 500, missing value, or connect error."""
    req = OidcRequest(request_url="https://token.example/oidc", request_token="t", audience="a")

    def net_err(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    cases = [
        (lambda _r: httpx.Response(500, text="boom"), "HTTP 500"),
        (lambda _r: httpx.Response(200, json={"nope": True}), "missing 'value'"),
        (net_err, "ConnectError"),
    ]
    for handler, match in cases:
        with (
            httpx.Client(transport=httpx.MockTransport(handler)) as client,
            pytest.raises(ReportError, match=match),
        ):
            fetch_oidc_token(req, timeout_seconds=5.0, client=client, mask_writer=lambda _s: None)
