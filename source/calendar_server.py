import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from .calendar_view import DIARY_NAME, LOG_NAME, calendar_assets, render_calendar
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
                self.page = render_calendar(self.data_dir).encode("utf-8")
                self.signature = signature
            return self.page


def make_server(data_dir: Path = DATA_DIR, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    page = CalendarPage(data_dir)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            port = self.server.server_port
            if self.headers.get("Host") not in {f"localhost:{port}", f"127.0.0.1:{port}"}:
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
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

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
