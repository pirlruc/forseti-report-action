"""Minimal mock OIDC + Forseti ingest HTTP server for CI selftest and local parity."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import yaml


class MockForsetiState:
    """In-memory state shared across requests to the mock server."""

    def __init__(self, expected_request_token: str = "fake-request-token") -> None:
        self.expected_request_token = expected_request_token
        self.minted = 0
        self.unused_tokens: set[str] = set()
        self.faults: list[str] = []
        self.seen_hashes: set[str] = set()
        self.received_payloads: list[dict[str, object]] = []


class _MockHandler(BaseHTTPRequestHandler):
    state: MockForsetiState

    def log_message(self, format: str, *args: object) -> None:
        """Silence default stderr access logs during tests."""
        del format, args

    def _send_json(self, code: int, body: dict[str, object]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle_oidc(self, query: str) -> None:
        auth = self.headers.get("Authorization", "")
        if auth.lower() != f"bearer {self.state.expected_request_token}".lower():
            self._send_json(401, {"error": "unauthorized"})
            return
        if not parse_qs(query).get("audience"):
            self._send_json(400, {"error": "missing audience"})
            return
        self.state.minted += 1
        token = f"mock.oidc.jwt-{self.state.minted}"
        self.state.unused_tokens.add(token)
        self._send_json(200, {"value": token})

    def do_GET(self) -> None:
        """Handle GET requests for healthz, OIDC token minting, and recorded requests."""
        parsed = urlparse(self.path)
        if parsed.path == "/healthz":
            self._send_json(200, {"status": "ok"})
            return
        if parsed.path == "/oidc":
            self._handle_oidc(parsed.query)
            return
        if parsed.path == "/requests":
            self._send_json(
                200,
                {
                    "count": len(self.state.received_payloads),
                    "payloads": self.state.received_payloads,
                },
            )
            return
        self._send_json(404, {"error": "not found"})

    def _read_payload(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0"))
        decoded: object = yaml.safe_load(self.rfile.read(length).decode("utf-8"))
        return {str(k): v for k, v in decoded.items()} if isinstance(decoded, dict) else {}

    def do_POST(self) -> None:
        """Handle POST requests to the mock Forseti report ingest endpoint."""
        parsed = urlparse(self.path)
        if parsed.path != "/api/v1/reports":
            self._send_json(404, {"error": "not found"})
            return
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if token not in self.state.unused_tokens:
            self._send_json(401, {"error": "invalid or replayed bearer token"})
            return
        self.state.unused_tokens.remove(token)
        payload = self._read_payload()
        fault = self.state.faults.pop(0) if self.state.faults else ""
        if fault == "rate-limit":
            self._send_json(429, {"error": "rate_limited"})
            return
        self.state.received_payloads.append(payload)
        digest = str(payload.get("deviations_file_sha256", ""))
        code = 200 if digest in self.state.seen_hashes else 201
        self.state.seen_hashes.add(digest)
        if fault == "drop":
            self.close_connection = True
            return
        self._send_json(
            code,
            {
                "report_id": "rep-selftest-001",
                "status": "accepted",
                "findings_summary": {},
            },
        )


def make_handler(state: MockForsetiState) -> type[BaseHTTPRequestHandler]:
    """Create a request handler class bound to ``state``.

    Args:
        state (MockForsetiState): Shared in-memory mock server state.

    Returns:
        type[BaseHTTPRequestHandler]: Subclass of ``BaseHTTPRequestHandler``.
    """
    return type("BoundMockHandler", (_MockHandler,), {"state": state})


def _parse_server_args(argv: list[str] | None) -> tuple[int, str]:
    items = list(sys.argv[1:] if argv is None else argv)
    port = 18080
    token = "fake-request-token"
    index = 0
    while index < len(items):
        item = items[index]
        nxt = items[index + 1] if index + 1 < len(items) else ""
        if item == "--port" and nxt:
            port, index = int(nxt), index + 2
        elif item == "--request-token" and nxt:
            token, index = nxt, index + 2
        else:
            index += 1
    return port, token


def main(argv: list[str] | None = None) -> int:
    """Start the mock server on ``127.0.0.1``.

    Args:
        argv (list[str] | None): Optional CLI argument list.

    Returns:
        int: Process exit code.
    """
    port, token = _parse_server_args(argv)
    state = MockForsetiState(expected_request_token=token)
    server = HTTPServer(("127.0.0.1", port), make_handler(state))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("mock server stopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
