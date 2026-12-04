import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.request import urlopen

from source.calendar_server import make_server
from source.calendar_view import load_calendar, render_calendar, write_calendar


class CalendarViewTests(TestCase):
    def test_http_refresh_uses_cached_page_until_csv_changes(self):
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            log = data_dir / "activity_log-2026.csv"
            log.write_text("incremental,2026.11.04,攀岩,15分\n", encoding="utf-8")
            build_dir = data_dir / ".calendar-build"
            build_dir.mkdir()
            for filename in ("calendar-resize.js", "calendar-diary.js", "calendar.js"):
                (build_dir / filename).write_text("void 0;", encoding="utf-8")

            with make_server(data_dir, port=0) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}/"
                    with patch("source.calendar_server.render_calendar", wraps=render_calendar) as render:
                        with urlopen(url, timeout=3) as response:
                            initial = response.read().decode("utf-8")
                            self.assertEqual(response.headers["Cache-Control"], "no-store")
                        self.assertIn('"total":"15分"', initial)
                        with urlopen(url, timeout=3) as response:
                            self.assertEqual(response.read().decode("utf-8"), initial)
                        render.assert_called_once()

                        log.write_text("incremental,2026.11.04,攀岩,45分\n", encoding="utf-8")
                        with urlopen(url, timeout=3) as response:
                            self.assertIn('"total":"45分"', response.read().decode("utf-8"))
                        self.assertEqual(render.call_count, 2)
                finally:
                    server.shutdown()
                    thread.join()

    def test_joins_both_sources_with_canonical_year_and_without_the_report_filter(self):
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "calendar-2026-01.json").write_text(
                json.dumps(
                    [
                        {"date": "01-01", "content": "搬家。"},
                        {"date": "2026-01-02", "content": "文字记录。"},
                        {"date": "01-04", "content": ""},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (data_dir / "activity_log-2025.csv").write_text(
                "incremental,2025.12.31,Engineering,13分\nincremental,2026.01.01,搬家,8小时\n",
                encoding="utf-8",
            )
            (data_dir / "activity_log-2026.csv").write_text(
                "incremental,2025.12.31,Engineering,7小时\n"
                "incremental,2026.01.01,搬家,1小时\n"
                "incremental,2026.01.01,搬家,10分\n"
                "incremental,2026.01.01,人际,50分\n"
                "incremental,2026.01.01,综合合计,6小时\n"
                "ytd,2026.01.01,Engineering,5小时\n"
                "incremental,2026.01.03,攀岩,40分\n"
                "incremental,2026.01.03,Engineering,20分\n"
                "incremental,2026.01.03,写作,10分\n"
                "incremental,2026.01.03,《测试书》,30分\n",
                encoding="utf-8",
            )
            with patch("source.activity_log.skip_activity", return_value=True):
                calendar = load_calendar(data_dir)
            days = calendar["days"]

        self.assertEqual(list(days), ["2025-12-31", "2026-01-01", "2026-01-02", "2026-01-03"])
        self.assertEqual(
            days["2025-12-31"],
            {
                "content": "",
                "highlights": [],
                "activities": [{"name": "Engineering", "duration": "13分"}],
                "total": "13分",
            },
        )
        self.assertEqual(
            days["2026-01-01"],
            {
                "content": "搬家。",
                "highlights": [],
                "activities": [
                    {"name": "搬家", "duration": "1小时10分"},
                    {"name": "人际", "duration": "50分"},
                ],
                "total": "2小时",
            },
        )
        self.assertEqual(
            days["2026-01-02"],
            {
                "content": "文字记录。",
                "highlights": [],
                "activities": [],
                "total": "",
            },
        )
        self.assertEqual(
            days["2026-01-03"],
            {
                "content": "",
                "highlights": [],
                "activities": [
                    {"name": "攀岩", "duration": "40分"},
                    {"name": "《测试书》", "duration": "30分"},
                    {"name": "Engineering", "duration": "20分"},
                    {"name": "写作", "duration": "10分"},
                ],
                "total": "1小时40分",
            },
        )
        self.assertEqual(
            calendar["months"]["2026-01"],
            {
                "study": {"total": "20分", "activities": [{"name": "Engineering", "duration": "20分"}]},
                "reading": {"total": "30分", "activities": [{"name": "《测试书》", "duration": "30分"}]},
                "total": "1小时40分",
                "other": {
                    "total": "50分",
                    "activities": [
                        {"name": "攀岩", "duration": "40分"},
                        {"name": "写作", "duration": "10分"},
                    ],
                },
                "skip": {
                    "total": "2小时",
                    "activities": [
                        {"name": "搬家", "duration": "1小时10分"},
                        {"name": "人际", "duration": "50分"},
                    ],
                },
            },
        )

    def test_unclassified_activity_keeps_daily_statistics_available(self):
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "activity_log-2026.csv").write_text(
                "incremental,2026.01.01,未归类活动,15分\n", encoding="utf-8"
            )
            calendar = load_calendar(data_dir)
        self.assertEqual(calendar["days"]["2026-01-01"]["total"], "15分")
        self.assertIsNone(calendar["months"]["2026-01"])

    def test_embedded_diary_is_round_trippable_as_data(self):
        content = "测试 </script> <示例>\n下一行。"
        with TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "calendar-2026-01.json").write_text(
                json.dumps([{"date": "01-01", "content": content}]), encoding="utf-8"
            )
            build_dir = data_dir / ".calendar-build"
            build_dir.mkdir()
            (build_dir / "calendar-resize.js").write_text("void 0;", encoding="utf-8")
            (build_dir / "calendar-diary.js").write_text("void 0;", encoding="utf-8")
            (build_dir / "calendar.js").write_text("void 0;", encoding="utf-8")
            page = write_calendar(data_dir).read_text(encoding="utf-8")

        payload = re.search(r'<script type="application/json" id="calendar-data">(.*?)</script>', page)
        self.assertIsNotNone(payload)
        self.assertEqual(json.loads(payload[1])["days"]["2026-01-01"]["content"], content)
        self.assertNotIn(content, page)
