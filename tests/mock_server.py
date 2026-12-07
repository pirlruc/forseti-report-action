"""Minimal mock OIDC + Forseti ingest HTTP server for CI selftest and local parity."""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse


class MockForsetiState:
    """In-memory state shared across requests to the mock server."""

    def __init__(self, expected_request_token: str = "fake-request-token") -> None:
        self.expected_request_token = expected_request_token
        self.minted_token = "mock.oidc.jwt"
        self.seen_hashes: set[str] = set()
        self.received_payloads: list[dict[str, Any]] = []


class _MockHandler(BaseHTTPRequestHandler):
    state: MockForsetiState

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, body: dict[str, Any]) -> None:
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
        self._send_json(200, {"value": self.state.minted_token})

    def do_GET(self) -> None:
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

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/v1/reports":
            self._send_json(404, {"error": "not found"})
            return
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {self.state.minted_token}":
            self._send_json(401, {"error": "invalid bearer token"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        self.state.received_payloads.append(payload)
        digest = str(payload.get("deviations_file_sha256", ""))
        code = 200 if digest in self.state.seen_hashes else 201
        self.state.seen_hashes.add(digest)
        self._send_json(
            code,
            {
                "report_id": "rep-selftest-001",
                "status": "accepted",
                "findings_summary": {},
            },
        )


def make_handler(state: MockForsetiState) -> type[BaseHTTPRequestHandler]:
    """Create a request handler class bound to ``state``."""
    return type("BoundMockHandler", (_MockHandler,), {"state": state})


def main(argv: list[str] | None = None) -> int:
    """Start the mock server on ``127.0.0.1``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--request-token", default="fake-request-token")
    args = parser.parse_args(argv)

    state = MockForsetiState(expected_request_token=args.request_token)
    server = HTTPServer(("127.0.0.1", args.port), make_handler(state))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("mock server stopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
