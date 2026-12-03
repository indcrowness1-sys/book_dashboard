#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
로컬 미리보기 서버
==================

index.html 을 http://localhost:8000 에서 열어 줍니다.
(파일을 더블클릭해도 data/books.js 덕분에 열리지만, 서버로 열면 항상 최신 books.json 을 읽습니다.)

실행:
    python3 scripts/serve.py          # 8000 포트
    python3 scripts/serve.py 9000     # 포트 지정
"""

import http.server
import socketserver
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass  # 조용히


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", port), Handler) as httpd:
        print(f"📚 인기도서 대시보드: http://localhost:{port}/")
        print("   종료: Ctrl+C")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n종료했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
