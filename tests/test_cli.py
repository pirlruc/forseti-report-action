"""End-to-end and CLI tests for forseti_report.__main__ and tests.mock_server."""

from __future__ import annotations

import threading
from http.server import HTTPServer
from pathlib import Path

import httpx
import pytest

from forseti_report.__main__ import RuntimeDeps, config_from_env, run_report
from forseti_report.client import ReportError
from tests.mock_server import MockForsetiState, make_handler


def test_config_from_env_validation(tmp_path: Path) -> None:
    with pytest.raises(ReportError, match="FORSETI_INPUT_URL is required"):
        config_from_env({}, repo_root=tmp_path)

    with pytest.raises(ReportError, match="invalid timeout-seconds"):
        config_from_env(
            {
                "FORSETI_INPUT_URL": "https://forseti.example",
                "FORSETI_INPUT_TIMEOUT_SECONDS": "abc",
            },
            repo_root=tmp_path,
        )

    with pytest.raises(ReportError, match="must be positive"):
        config_from_env(
            {"FORSETI_INPUT_URL": "https://forseti.example", "FORSETI_INPUT_TIMEOUT_SECONDS": "0"},
            repo_root=tmp_path,
        )

    abs_dev = tmp_path / "custom.yml"
    cfg = config_from_env(
        {
            "FORSETI_INPUT_URL": "https://forseti.example",
            "FORSETI_INPUT_DEVIATIONS_FILE": str(abs_dev),
        },
        repo_root=tmp_path,
    )
    assert cfg.target.deviations_file == abs_dev
    assert cfg.oidc.audience == "https://forseti.example"


def test_run_report_non_blocking_vs_fail_on_error(tmp_path: Path) -> None:
    summary = tmp_path / "summary.md"
    lines: list[str] = []

    rc = run_report(
        {
            "FORSETI_INPUT_URL": "https://forseti.example",
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        repo_root=tmp_path,
        deps=RuntimeDeps(stdout=lines.append),
    )
    assert rc == 0
    assert any(line.startswith("::warning::") for line in lines)
    assert "Warning:" in summary.read_text(encoding="utf-8")

    lines_fail: list[str] = []
    rc_fail = run_report(
        {
            "FORSETI_INPUT_URL": "https://forseti.example",
            "FORSETI_INPUT_FAIL_ON_ERROR": "true",
        },
        repo_root=tmp_path,
        deps=RuntimeDeps(stdout=lines_fail.append),
    )
    assert rc_fail == 1
    assert any(line.startswith("::error::") for line in lines_fail)


def test_run_report_masks_token_and_never_leaks_it(tmp_path: Path) -> None:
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


def test_run_report_against_live_mock_server(tmp_path: Path) -> None:
    state = MockForsetiState(expected_request_token="live-req-tok")
    server = HTTPServer(("127.0.0.1", 0), make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        summary = tmp_path / "summary.md"
        env = {
            "FORSETI_INPUT_URL": f"http://127.0.0.1:{port}",
            "ACTIONS_ID_TOKEN_REQUEST_URL": f"http://127.0.0.1:{port}/oidc",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "live-req-tok",
            "FORSETI_INPUT_FAIL_ON_ERROR": "true",
            "FORSETI_GUARDRAILS_COMMIT": "8dc0fe022d8a87232ed30ecd394295bd99d2864b",
            "GITHUB_STEP_SUMMARY": str(summary),
        }
        lines_1: list[str] = []
        assert run_report(env, repo_root=tmp_path, deps=RuntimeDeps(stdout=lines_1.append)) == 0
        assert any("http=201" in line for line in lines_1)

        lines_2: list[str] = []
        assert run_report(env, repo_root=tmp_path, deps=RuntimeDeps(stdout=lines_2.append)) == 0
        assert any("http=200" in line for line in lines_2)
        assert len(state.received_payloads) == 2

        resp = httpx.get(f"http://127.0.0.1:{port}/requests", timeout=5.0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 2
        assert body["payloads"][0]["schema_version"] == 1
    finally:
        server.shutdown()
        server.server_close()
