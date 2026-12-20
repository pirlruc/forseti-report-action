"""OIDC token acquisition and retrying HTTP ingest client."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlencode, urlparse, urlunparse

import httpx

# Longest wait accepted from a Retry-After header, so a job cannot stall on it.
MAX_RETRY_AFTER_SECONDS = 60.0

_load_json: Callable[[str], object] = json.loads


class ReportError(RuntimeError):
    """Raised when OIDC token acquisition or report submission fails."""


@dataclass(frozen=True)
class OidcRequest:
    """Parameters for requesting a GitHub Actions OIDC JWT.

    Attributes:
        request_url (str): ``ACTIONS_ID_TOKEN_REQUEST_URL`` endpoint.
        request_token (str): ``ACTIONS_ID_TOKEN_REQUEST_TOKEN`` bearer token.
        audience (str): Target ``aud`` claim for the OIDC token.
    """

    request_url: str
    request_token: str
    audience: str


@dataclass(frozen=True)
class PostOptions:
    """Timeout and retry policy for report submission.

    Attributes:
        timeout_seconds (float): HTTP request timeout in seconds.
        max_retries (int): Retry attempts after an initial failure.
        base_delay_seconds (float): Base exponential backoff delay in seconds.
        sleeper (Callable[[float], None]): Injectable sleep callable for hermetic testing.
    """

    timeout_seconds: float = 20.0
    max_retries: int = 3
    base_delay_seconds: float = 1.0
    sleeper: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class ReportResponse:
    """Parsed response returned by the Forseti ingest endpoint.

    Attributes:
        status_code (int): HTTP status code (200, 201, or 202).
        report_id (str): Server-assigned report identifier.
        status (str): Ingest status (e.g. ``accepted`` or ``pending_version``).
        findings_summary (dict[str, int]): Mapping of finding code to count.
    """

    status_code: int
    report_id: str
    status: str
    findings_summary: dict[str, int]


def escape_annotation(message: str) -> str:
    """Escape a message for a GitHub Actions workflow command.

    Args:
        message (str): Raw message text.

    Returns:
        str: Text in which ``%``, CR, and LF cannot end or start a command.
    """
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _decode_json_object(raw: bytes) -> dict[str, object]:
    if not raw:
        return {}
    try:
        decoded = _load_json(raw.decode("utf-8"))
    except ValueError:
        return {}
    if not isinstance(decoded, dict):
        return {}
    return {str(k): v for k, v in decoded.items()}


def normalize_ingest_url(url: str) -> str:
    """Normalize a base or endpoint URL to the Forseti ingest route.

    Args:
        url (str): Base Forseti URL or full ``/api/v1/reports`` URL.

    Returns:
        str: Normalized ingest endpoint URL.

    Raises:
        ReportError: If the URL lacks an http/https scheme or host.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        msg = f"invalid Forseti URL: {url!r}"
        raise ReportError(msg)
    path = parsed.path.rstrip("/")
    if not path.endswith("/api/v1/reports"):
        path = f"{path}/api/v1/reports"
    return urlunparse(parsed._replace(path=path))


def fetch_oidc_token(
    request: OidcRequest,
    *,
    timeout_seconds: float,
    client: httpx.Client,
    mask_writer: Callable[[str], None],
) -> str:
    """Request a GitHub Actions OIDC JWT and immediately emit ``::add-mask::``.

    Args:
        request (OidcRequest): OIDC endpoint, request bearer token, and target audience.
        timeout_seconds (float): HTTP request timeout in seconds.
        client (httpx.Client): Configured ``httpx.Client`` instance.
        mask_writer (Callable[[str], None]): Callback that writes workflow commands to stdout.

    Returns:
        str: Signed OIDC JWT string.

    Raises:
        ReportError: If the token request fails or returns no token value.
    """
    sep = "&" if "?" in request.request_url else "?"
    token_url = f"{request.request_url}{sep}{urlencode({'audience': request.audience})}"
    try:
        resp = client.get(
            token_url,
            headers={
                "Authorization": f"bearer {request.request_token}",
                "Accept": "application/json",
            },
            timeout=timeout_seconds,
        )
    except httpx.HTTPError as exc:
        msg = f"OIDC token request failed: {exc.__class__.__name__}"
        raise ReportError(msg) from exc

    if resp.status_code != 200:
        msg = f"OIDC token endpoint returned HTTP {resp.status_code}"
        raise ReportError(msg)

    body = _decode_json_object(resp.content)
    token = body.get("value")
    if not isinstance(token, str) or not token:
        msg = "OIDC token endpoint response missing 'value'"
        raise ReportError(msg)

    mask_writer(f"::add-mask::{token}")
    return token


def _parse_report_response(resp: httpx.Response) -> ReportResponse:
    body = _decode_json_object(resp.content)
    raw_summary = body.get("findings_summary")
    summary: dict[str, int] = {}
    if isinstance(raw_summary, dict):
        for key, value in raw_summary.items():
            if isinstance(value, (int, float, str)):
                summary[str(key)] = int(value)
    return ReportResponse(
        status_code=resp.status_code,
        report_id=str(body.get("report_id", "")),
        status=str(body.get("status", "accepted")),
        findings_summary=summary,
    )


def _retry_delay(attempt: int, options: PostOptions, response: httpx.Response | None) -> float:
    """Return the backoff delay, or a capped ``Retry-After`` value in seconds."""
    backoff = options.base_delay_seconds * float(1 << attempt)
    if response is None or "Retry-After" not in response.headers:
        return backoff
    header = response.headers["Retry-After"].strip()
    if not header.isascii() or not header.isdigit():
        return backoff
    return min(float(header), MAX_RETRY_AFTER_SECONDS)


def _send_once(
    endpoint: str,
    content: bytes,
    token: str,
    client: httpx.Client,
    timeout_seconds: float,
) -> tuple[httpx.Response | None, str]:
    """Send one attempt and return ``(response, retryable_error)``."""
    try:
        resp = client.post(
            endpoint,
            content=content,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=timeout_seconds,
        )
    except httpx.HTTPError as exc:
        return None, f"network error ({exc.__class__.__name__})"
    if 200 <= resp.status_code < 300:
        return resp, ""
    if 400 <= resp.status_code < 500 and resp.status_code != 429:
        msg = f"Forseti ingest rejected report with HTTP {resp.status_code}"
        raise ReportError(msg)
    return resp, f"HTTP {resp.status_code}"


def post_report(
    *,
    url: str,
    token_provider: Callable[[], str],
    payload: dict[str, object],
    client: httpx.Client,
    options: PostOptions | None = None,
) -> ReportResponse:
    """POST a v1 report payload to Forseti, retrying 429, 5xx, and network errors.

    The tracker accepts each OIDC token once. A lost response can hide a report
    that was stored, so every attempt asks ``token_provider`` for a new token.
    Other client errors (4xx) fail immediately without retry.

    Args:
        url (str): Forseti ingest URL (normalized via :func:`normalize_ingest_url`).
        token_provider (Callable[[], str]): Returns a new OIDC bearer token per call.
        payload (dict[str, object]): Report payload v1 dictionary.
        client (httpx.Client): Configured ``httpx.Client`` instance.
        options (PostOptions | None): Optional timeout and retry configuration.

    Returns:
        ReportResponse: Parsed response from the Forseti ingest endpoint.

    Raises:
        ReportError: On a non-retryable 4xx error or after exhausting retries.
    """
    opts = options or PostOptions()
    endpoint = normalize_ingest_url(url)
    content = json.dumps(payload).encode("utf-8")

    last_error = "unknown error"
    for attempt in range(opts.max_retries + 1):
        resp, last_error = _send_once(
            endpoint, content, token_provider(), client, opts.timeout_seconds
        )
        if resp is not None and not last_error:
            return _parse_report_response(resp)
        if attempt < opts.max_retries:
            opts.sleeper(_retry_delay(attempt, opts, resp))

    msg = f"Forseti ingest failed after {opts.max_retries + 1} attempts: {last_error}"
    raise ReportError(msg)
