#!/usr/bin/env python3
"""Local server for token-view with live /api/refresh endpoint."""

from __future__ import annotations

import http.server
import json
import os
from pathlib import Path

import collect_tokens

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("TOKEN_VIEW_PORT", "4799"))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        if self.path == "/api/refresh":
            collect_tokens.main()
            data = (ROOT / "data" / "usage.json").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()


if __name__ == "__main__":
    collect_tokens.main()
    print(f"token-view running at http://localhost:{PORT}")
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
