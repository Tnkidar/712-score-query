#!/usr/bin/env python3
"""712 班英文段考成績查詢本機／後端伺服器（含 IP 頻率限制）。"""

from __future__ import annotations

import argparse
import hmac
import json
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build import (
    DEFAULT_INFO_XLSX,
    DEFAULT_SCORES_XLSX,
    load_merged_students,
    normalize_phone,
    normalize_seat,
)

BASE_DIR = Path(__file__).resolve().parent
INDEX_HTML = BASE_DIR / "index.html"

# 簡易滑動視窗 Rate Limit：同一 IP 60 秒內最多失敗 10 次
WINDOW_SECONDS = 60
MAX_FAILURES_PER_WINDOW = 10


def make_handler(students_by_seat: dict[str, dict]):
    failures_by_ip: dict[str, deque[float]] = defaultdict(deque)

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                if not INDEX_HTML.exists():
                    self.send_error(500, "index.html not built. Run python3 build.py first.")
                    return
                body = INDEX_HTML.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404, "Not Found")

        def do_POST(self) -> None:
            if self.path != "/api/query":
                self.send_error(404, "Not Found")
                return

            client_ip = self.client_address[0]
            now = time.monotonic()
            q = failures_by_ip[client_ip]
            while q and now - q[0] > WINDOW_SECONDS:
                q.popleft()
            if len(q) >= MAX_FAILURES_PER_WINDOW:
                self._send_json(
                    429, {"error": "查詢嘗試過於頻繁，請 1 分鐘後再試。"}
                )
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(length, 4096))
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "請求格式錯誤。"})
                return

            seat = normalize_seat(payload.get("seat"))
            phone = normalize_phone(payload.get("phone"))
            record = students_by_seat.get(seat)

            if not record or not hmac.compare_digest(record["phone"], phone):
                q.append(now)
                self._send_json(
                    401, {"error": "座號或家長聯絡電話不正確，請確認後再試。"}
                )
                return

            self._send_json(
                200,
                {
                    "student": {
                        "seat": record["seat"],
                        "name": record["name"],
                        "english": record["english"],
                        "listening": record["listening"],
                        "combined": record["combined"],
                    }
                },
            )

        def log_message(self, fmt: str, *args) -> None:
            # 僅印出路徑與狀態碼，不記錄任何查詢個資
            print(f"[{self.log_date_time_string()}] {self.client_address[0]} {fmt % args}")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="啟動 712 班英文成績查詢伺服器")
    parser.add_argument("--host", default="127.0.0.1", help="監聽位址（預設 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8080, help="監聽埠號（預設 8080）")
    parser.add_argument("--scores", default=DEFAULT_SCORES_XLSX)
    parser.add_argument("--info", default=DEFAULT_INFO_XLSX)
    args = parser.parse_args()

    students = load_merged_students(args.scores, args.info)
    students_by_seat = {s["seat"]: s for s in students}

    server = ThreadingHTTPServer((args.host, args.port), make_handler(students_by_seat))
    print(f"伺服器已啟動：http://{args.host}:{args.port}")
    print(f"已載入 {len(students_by_seat)} 筆學生資料（後端驗證模式 + IP 頻率限制）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n伺服器已停止")


if __name__ == "__main__":
    main()
