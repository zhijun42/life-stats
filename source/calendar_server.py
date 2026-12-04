import argparse
import json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from .calendar_diary import DIARY_NAME, DiaryConflict, DiaryText, diary_text, save_diary
from .calendar_view import LOG_NAME, calendar_assets, render_calendar
from .project_paths import DATA_DIR

DEFAULT_PORT = 8765


class CalendarPage:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.lock = Lock()
        self.signature: tuple[tuple[Path, int, int, int, int], ...] | None = None
        self.page = b""

    def get(self) -> bytes:
        with self.lock:
            inputs = [
                path
                for path in sorted(self.data_dir.iterdir())
                if DIARY_NAME.fullmatch(path.name) or LOG_NAME.fullmatch(path.name)
            ]
            files = []
            for path in (*inputs, *calendar_assets(self.data_dir)):
                stat = path.stat()
                files.append((path, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino))
            signature = tuple(files)
            if signature != self.signature:
                self.page = render_calendar(self.data_dir, editable=True).encode("utf-8")
                self.signature = signature
            return self.page

    def save(self, day: date, text: DiaryText, original: DiaryText) -> None:
        with self.lock:
            save_diary(self.data_dir, day, text, original)


def make_server(data_dir: Path = DATA_DIR, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    page = CalendarPage(data_dir)

    class Handler(BaseHTTPRequestHandler):
        def local_origin(self) -> str | None:
            port = self.server.server_port
            host = self.headers.get("Host")
            if host in {f"localhost:{port}", f"127.0.0.1:{port}"}:
                return f"http://{host}"
            return None

        def respond(self, status: int, media_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", media_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def respond_json(self, status: int, result: dict) -> None:
            self.respond(status, "application/json; charset=utf-8", json.dumps(result).encode("utf-8"))

        def do_GET(self):
            if not self.local_origin():
                self.send_error(400, "Invalid host")
                return
            if urlsplit(self.path).path != "/":
                self.send_error(404)
                return

            try:
                content = page.get()
            except (OSError, ValueError) as error:
                self.log_error("Calendar data: %s", error)
                self.send_error(503, "Could not read calendar data. Check the files and refresh.")
                return
            self.respond(200, "text/html; charset=utf-8", content)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/diary":
                self.send_error(404)
                return
            origin = self.local_origin()
            # A page from another origin must not be able to change local diary files.
            if not origin or self.headers.get("Origin") != origin:
                self.respond_json(403, {"error": "请从本地月历页面保存。"})
                return
            if self.headers.get_content_type() != "application/json":
                self.respond_json(415, {"error": "只接受 JSON 格式的记录。"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("记录大小超出范围。")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict) or not isinstance(payload.get("date"), str):
                    raise ValueError("记录缺少有效日期。")
                day = date.fromisoformat(payload["date"])
                if day.isoformat() != payload["date"]:
                    raise ValueError("日期应使用 YYYY-MM-DD 格式。")
                text = diary_text(payload)
                original = diary_text(payload.get("original"))
                page.save(day, text, original)
            except DiaryConflict as error:
                self.respond_json(409, {"error": str(error)})
                return
            except (OSError, ValueError) as error:
                self.log_error("Calendar diary: %s", error)
                self.respond_json(400, {"error": "未能保存。请检查日期和本地 JSON 文件后重试。"})
                return

            self.respond_json(200, {"date": day.isoformat(), **text})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Serve the local calendar and reload edited data on refresh."
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    with make_server(port=args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
