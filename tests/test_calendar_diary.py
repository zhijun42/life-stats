import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from source.calendar_diary import DiaryConflict, read_diary, save_diary
from source.calendar_server import make_server


class DiaryStorageTests(TestCase):
    def test_preserves_other_rows_and_updates_an_existing_record(self):
        with TemporaryDirectory() as directory:
            data = Path(directory)
            diary = data / "calendar-2026-11.json"
            existing = [
                {"date": "11-01", "content": "第一天", "source": "handwritten"},
                {
                    "date": "2026-11-04",
                    "content": "原始长文字",
                    "another_field": True,
                    "annotation": "旧整日批注",
                    "comments": [{"start": 2, "end": 5, "text": "旧片段批注", "quote": "长文字"}],
                },
            ]
            diary.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")

            day = date(2026, 11, 4)
            original = {"content": "原始长文字", "highlights": []}
            update = {"content": "新字", "highlights": [{"start": 0, "end": 1}]}
            save_diary(data, day, update, original)
            rows = json.loads(diary.read_text(encoding="utf-8"))
            self.assertEqual(rows[0], existing[0])
            self.assertEqual(rows[1], {**existing[1], **update})
            self.assertEqual(read_diary(data)["2026-11-04"], update)

            before_conflict = diary.read_bytes()
            with self.assertRaises(DiaryConflict):
                save_diary(data, day, original, original)
            self.assertEqual(diary.read_bytes(), before_conflict)

    def test_new_month_and_highlights_are_loaded(self):
        with TemporaryDirectory() as directory:
            data = Path(directory)
            before = {"content": "", "highlights": []}
            after = {"content": "记住今天", "highlights": [{"start": 0, "end": 2}]}
            save_diary(data, date(2026, 12, 4), after, before)
            calendar = data / "calendar-2026-12.json"
            self.assertEqual(
                json.loads(calendar.read_text(encoding="utf-8")),
                [{"date": "12-04", **after}],
            )
            self.assertEqual(read_diary(data), {"2026-12-04": after})

    def test_selected_highlight_is_saved_without_changing_the_source_text(self):
        with TemporaryDirectory() as directory:
            data = Path(directory)
            day = date(2026, 11, 4)
            prompt = "开头。🙂末尾。"
            before = {"content": "", "highlights": []}
            marked = {
                "content": prompt,
                "highlights": [{"start": 3, "end": 5}],
            }
            save_diary(data, day, marked, before)
            self.assertEqual(read_diary(data), {"2026-11-04": marked})
            malformed = {**marked, "highlights": [{"start": 4, "end": 5}]}
            with self.assertRaises(ValueError):
                save_diary(data, day, malformed, marked)
            self.assertEqual(read_diary(data), {"2026-11-04": marked})

    def test_local_api_rejects_cross_origin_and_refresh_reloads_the_saved_text(self):
        with TemporaryDirectory() as directory:
            data = Path(directory)
            build = data / ".calendar-build"
            build.mkdir()
            for filename in ("calendar-resize.js", "calendar-diary.js", "calendar.js"):
                (build / filename).write_text("void 0;", encoding="utf-8")
            diary = data / "calendar-2026-11.json"
            diary.write_text('[{"date":"11-04","content":"原文字"}]\n', encoding="utf-8")
            body = json.dumps(
                {
                    "date": "2026-11-04",
                    "content": "改完后的文字",
                    "highlights": [{"start": 0, "end": 2}],
                    "original": {"content": "原文字", "highlights": []},
                }
            ).encode("utf-8")

            with make_server(data, port=0) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    origin = f"http://127.0.0.1:{server.server_port}"

                    def request(source: str):
                        return Request(
                            origin + "/api/diary",
                            data=body,
                            headers={"Content-Type": "application/json", "Origin": source},
                        )

                    with urlopen(origin, timeout=3) as initial:
                        self.assertIn("原文字", initial.read().decode("utf-8"))
                    before = diary.read_bytes()
                    with self.assertRaises(HTTPError) as wrong_origin:
                        urlopen(request("https://example.com"), timeout=3)
                    self.assertEqual(wrong_origin.exception.code, 403)
                    wrong_origin.exception.close()
                    self.assertEqual(diary.read_bytes(), before)

                    with urlopen(request(origin), timeout=3) as response:
                        self.assertEqual(json.load(response)["highlights"], [{"start": 0, "end": 2}])
                    with urlopen(origin, timeout=3) as refreshed:
                        self.assertIn("改完后的文字", refreshed.read().decode("utf-8"))
                    with self.assertRaises(HTTPError) as stale:
                        urlopen(request(origin), timeout=3)
                    self.assertEqual(stale.exception.code, 409)
                    stale.exception.close()
                finally:
                    server.shutdown()
                    thread.join()
