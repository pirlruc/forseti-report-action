"""Tests for token masking and live mock server CLI integration."""

from __future__ import annotations

import threading
from http.server import HTTPServer
from pathlib import Path

import httpx
import yaml

from forseti_report.__main__ import RuntimeDeps, run_report
from tests.mock_server import MockForsetiState, make_handler


def test_run_report_masks_token_and_never_leaks_it(tmp_path: Path) -> None:
    """OIDC token is masked before submission and absent from logs and summary."""
    secret_jwt = "eyJhbGciOiJSUzI1NiJ9.secretpayload.sig"
    summary = tmp_path / "summary.md"
    lines: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oidc":
            return httpx.Response(200, json={"value": secret_jwt})
        assert request.headers["Authorization"] == f"Bearer {secret_jwt}"
        return httpx.Response(
            201,
            json={"report_id": "rep-99", "status": "accepted", "findings_summary": {}},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rc = run_report(
            {
                "FORSETI_INPUT_URL": "https://forseti.example",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.example/oidc",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "req-secret",
                "GITHUB_STEP_SUMMARY": str(summary),
            },
            repo_root=tmp_path,
            deps=RuntimeDeps(
                client=client,
                stdout=lines.append,
                git_runner=lambda _r, _p: "",
                sleeper=lambda _d: None,
            ),
        )

    assert rc == 0
    assert lines[0] == f"::add-mask::{secret_jwt}"
    assert all(secret_jwt not in line for line in lines[1:])
    assert secret_jwt not in summary.read_text(encoding="utf-8")


def _assert_mock_requests_endpoint(port: int) -> None:
    resp = httpx.get(f"http://127.0.0.1:{port}/requests", timeout=5.0)
    assert resp.status_code == 200
    raw: object = yaml.safe_load(resp.content.decode("utf-8"))
    assert isinstance(raw, dict)
    assert raw.get("count") == 2
    payloads = raw.get("payloads")
    assert isinstance(payloads, list)
    first = payloads[0]
    assert isinstance(first, dict)
    assert first.get("schema_version") == 1


def test_run_report_against_live_mock_server(tmp_path: Path) -> None:
    """Live mock server returns 201 on first report and 200 on idempotent replay."""
    state = MockForsetiState(expected_request_token="live-req-tok")
    server = HTTPServer(("127.0.0.1", 0), make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env = {
            "FORSETI_INPUT_URL": f"http://127.0.0.1:{port}",
            "ACTIONS_ID_TOKEN_REQUEST_URL": f"http://127.0.0.1:{port}/oidc",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "live-req-tok",
            "FORSETI_INPUT_FAIL_ON_ERROR": "true",
            "FORSETI_GUARDRAILS_COMMIT": "8dc0fe022d8a87232ed30ecd394295bd99d2864b",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        }
        lines_1: list[str] = []
        assert run_report(env, repo_root=tmp_path, deps=RuntimeDeps(stdout=lines_1.append)) == 0
        assert any("http=201" in line for line in lines_1)

        lines_2: list[str] = []
        assert run_report(env, repo_root=tmp_path, deps=RuntimeDeps(stdout=lines_2.append)) == 0
        assert any("http=200" in line for line in lines_2)
        _assert_mock_requests_endpoint(port)
    finally:
        server.shutdown()
        server.server_close()
