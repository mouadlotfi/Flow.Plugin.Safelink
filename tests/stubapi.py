"""Local stand-in for https://safelink.mouadlotfi.com used by the tests."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List


class _Handler(BaseHTTPRequestHandler):
    payload: Dict[str, Any] = {}
    status: int = 200
    delay: float = 0.0
    seen: List[str] = []

    def do_GET(self):  # noqa: N802
        _Handler.seen.append(self.path)
        if _Handler.delay:
            time.sleep(_Handler.delay)
        body = json.dumps(_Handler.payload).encode("utf-8")
        self.send_response(_Handler.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class StubAPI:
    def __init__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> "StubAPI":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return "http://%s:%d" % (host, port)

    @staticmethod
    def reset(payload=None, status=200, delay=0.0) -> None:
        _Handler.payload = payload if payload is not None else {}
        _Handler.status = status
        _Handler.delay = delay
        _Handler.seen = []

    @staticmethod
    def seen() -> List[str]:
        return list(_Handler.seen)
