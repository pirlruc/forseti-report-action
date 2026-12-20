"""Live-socket test for a lost response followed by a rate limit."""

from __future__ import annotations

import threading
from http.server import HTTPServer
from pathlib import Path

from forseti_report.__main__ import RuntimeDeps, run_report
from tests.mock_server import MockForsetiState, make_handler


def test_live_server_recovers_from_lost_response_and_rate_limit(tmp_path: Path) -> None:
    """A stored report whose response was lost is confirmed by a retry with a new token."""
    state = MockForsetiState(expected_request_token="live-req-tok")
    state.faults = ["drop", "rate-limit"]
    server = HTTPServer(("127.0.0.1", 0), make_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    lines: list[str] = []
    try:
        code = run_report(
            {
                "FORSETI_INPUT_URL": base,
                "ACTIONS_ID_TOKEN_REQUEST_URL": f"{base}/oidc",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "live-req-tok",
                "FORSETI_INPUT_FAIL_ON_ERROR": "true",
            },
            repo_root=tmp_path,
            deps=RuntimeDeps(stdout=lines.append, sleeper=lambda _d: None),
        )
    finally:
        server.shutdown()
        server.server_close()
    assert code == 0, lines
    assert state.minted == 3
    assert any("http=200" in line for line in lines)
