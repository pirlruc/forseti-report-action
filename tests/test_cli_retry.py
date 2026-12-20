"""Regression tests for retries through the CLI."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from forseti_report.__main__ import RuntimeDeps, run_report


class SingleUseForseti:
    """Fake OIDC issuer and tracker that accepts each token only once."""

    def __init__(self, first_reply: Callable[[httpx.Request], httpx.Response]) -> None:
        self.first_reply = first_reply
        self.minted = 0
        self.used: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Mint a token, or accept a report whose token was not used before."""
        if request.url.path == "/oidc":
            self.minted += 1
            return httpx.Response(200, json={"value": f"jwt-{self.minted}"})
        token = request.headers["Authorization"]
        if token in self.used:
            return httpx.Response(401, json={"title": "token_replayed"})
        self.used.add(token)
        if len(self.used) == 1:
            return self.first_reply(request)
        return httpx.Response(200, json={"report_id": "rep-1", "status": "accepted"})


def _run(
    tmp_path: Path, handler: Callable[[httpx.Request], httpx.Response]
) -> tuple[int, list[str], list[float]]:
    lines: list[str] = []
    delays: list[float] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        code = run_report(
            {
                "FORSETI_INPUT_URL": "https://forseti.example",
                "FORSETI_INPUT_FAIL_ON_ERROR": "true",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.example/oidc",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "req",
            },
            repo_root=tmp_path,
            deps=RuntimeDeps(client=client, stdout=lines.append, sleeper=delays.append),
        )
    return code, lines, delays


def _lost_response(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("response lost", request=request)


def test_retry_after_lost_response_uses_a_fresh_token(tmp_path: Path) -> None:
    """The tracker consumed the first token, so a retry must present a new one."""
    server = SingleUseForseti(_lost_response)
    code, lines, _ = _run(tmp_path, server)
    assert code == 0, lines
    assert server.minted == 2
    assert "::add-mask::jwt-2" in lines


@pytest.mark.parametrize(
    ("header", "expected"),
    [("7", 7.0), ("99999", 60.0), ("-5", 1.0), ("soon", 1.0), ("nan", 1.0), (None, 1.0)],
)
def test_rate_limit_is_retried_with_bounded_retry_after(
    tmp_path: Path, header: str | None, expected: float
) -> None:
    """HTTP 429 waits for Retry-After, capped, or falls back to the backoff delay."""
    headers = {} if header is None else {"Retry-After": header}
    server = SingleUseForseti(lambda _r: httpx.Response(429, headers=headers))
    code, lines, delays = _run(tmp_path, server)
    assert code == 0, lines
    assert delays == [expected]
