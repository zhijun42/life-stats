import copy
import csv
import json
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from source import activity_log, daily_stats, notion_weekly
from source.notion_weekly import NotionError, NotionWeekly, cell_text, rich_text, weekly_table_rows


class NotionPage(NotionWeekly):
    def __init__(self):
        self.page_id = "page"
        self.blocks = {self.page_id: []}
        self.next_id = 0
        self.lose_append_response = False
        self.page_size = 100
        self.child_requests = []

    def append(self, parent_id, blocks, position=None):
        created = []
        for block in copy.deepcopy(blocks):
            self.next_id += 1
            block_id = str(self.next_id)
            block["id"] = block_id
            children = block[block["type"]].pop("children", [])
            self.blocks[block_id] = []
            self.append(block_id, children)
            created.append(block)
        siblings = self.blocks[parent_id]
        index = len(siblings)
        if position and position["type"] == "start":
            index = 0
        elif position and position["type"] == "after_block":
            after = position["after_block"]["id"]
            index = next(i for i, block in enumerate(siblings, 1) if block["id"] == after)
        siblings[index:index] = created
        if parent_id == self.page_id and self.lose_append_response:
            self.lose_append_response = False
            raise NotionError("lost response after write")
        return created

    def request(self, method, path, payload=None):
        if method == "GET":
            url = urlsplit(path)
            parent_id = url.path.split("/")[1]
            offset = int(parse_qs(url.query).get("start_cursor", ["0"])[0])
            self.child_requests.append((parent_id, offset))
            last = offset + self.page_size
            blocks = self.blocks[parent_id]
            has_more = last < len(blocks)
            return {
                "results": copy.deepcopy(blocks[offset:last]),
                "has_more": has_more,
                "next_cursor": str(last) if has_more else None,
            }

        block_id = path.split("/")[-1]
        for siblings in self.blocks.values():
            for index, block in enumerate(siblings):
                if block["id"] == block_id:
                    if method == "PATCH":
                        block.update(copy.deepcopy(payload))
                    elif method == "DELETE":
                        siblings.pop(index)
                    else:
                        raise AssertionError(method)
                    return block
        raise AssertionError(path)


def named_block(block_type, name):
    return {"type": block_type, block_type: {"rich_text": rich_text(name)}}


def sample_rows(general_count):
    general = {f"活动 {index}": "1小时" for index in range(general_count)}
    general["综合合计"] = "8小时"
    return weekly_table_rows(
        {"项目": "1小时", "学习合计": "1小时", "合计": "2小时"}, {"《书》": "1小时"}, general
    )


class WeeklyLayoutTests(TestCase):
    def test_compact_balanced_eight_column_layout(self):
        for activity_count in range(18):
            with self.subTest(activity_count=activity_count):
                rows = sample_rows(activity_count)
                self.assertEqual(len(rows), max(2, (activity_count + 2) // 2))
                self.assertTrue(all(len(row) == 8 for row in rows))
                self.assertEqual(rows[0][:4], ("项目", "1小时", "《书》", "1小时"))
                left = [row[4] for row in rows if row[4]]
                right = [row[6] for row in rows if row[6]]
                self.assertLessEqual(abs(len(left) - len(right)), 1)
                self.assertEqual(left + right, [f"活动 {i}" for i in range(activity_count)] + ["综合合计"])

    def test_long_study_group_sets_table_height(self):
        study = {f"项目 {index}": "1小时" for index in range(12)}
        rows = weekly_table_rows(study, {}, {"综合合计": "12小时"})
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[-1], ("项目 11", "1小时", "", "", "", "", "", ""))

    def test_reading_total_follows_the_books_even_when_it_sorts_first(self):
        rows = weekly_table_rows(
            {"项目一": "1小时", "项目二": "45分", "项目三": "15分", "学习合计": "2小时"},
            {"读书合计": "55分", "《长书》": "35分", "《短书》": "20分"},
            {"综合合计": "2小时55分"},
        )
        self.assertEqual(
            [row[2:4] for row in rows],
            [("《长书》", "35分"), ("《短书》", "20分"), ("读书合计", "55分"), ("", "")],
        )


class NotionPublishingTests(TestCase):
    def setUp(self):
        self.notion = NotionPage()
        self.monday = date(2026, 11, 30)

    def test_existing_heading_inserts_immediately_below_and_updates_in_place(self):
        heading, reflection = self.notion.append(
            "page",
            [named_block("heading_2", "第49周 11.30 ～ 12.6"), named_block("paragraph", "我的周回顾")],
        )
        rows = sample_rows(8)
        self.assertEqual(self.notion.publish(self.monday, rows), "inserted")
        self.assertEqual(self.notion.publish(self.monday, rows), "up to date")
        created_heading, table, saved_reflection = self.notion.children("page")
        self.assertEqual((created_heading, saved_reflection), (heading, reflection))
        self.assertEqual(table["type"], "table")
        self.assertEqual(table["table"]["table_width"], 8)
        self.assertEqual(len(self.notion.children(table["id"])), len(rows))

        for size in (15, 1):
            revised_rows = sample_rows(size)
            self.assertEqual(self.notion.publish(self.monday, revised_rows), "updated")
            self.assertEqual(self.notion.children("page"), [heading, table, reflection])
            blocks = self.notion.children(table["id"])
            self.assertEqual(
                [tuple(map(cell_text, block["table_row"]["cells"])) for block in blocks], revised_rows
            )
            total_cells = next(
                block["table_row"]["cells"][6:]
                for block in blocks
                if cell_text(block["table_row"]["cells"][6]) == "综合合计"
            )
            self.assertTrue(
                all(fragment["annotations"]["bold"] for cell in total_cells for fragment in cell)
            )

    def test_missing_heading_creates_one_section_even_after_lost_response(self):
        intro, prior = self.notion.append(
            "page", [named_block("paragraph", "前言"), named_block("heading_2", "第48周 11.23 ~ 11.29")]
        )
        self.notion.lose_append_response = True
        with self.assertRaises(NotionError):
            self.notion.publish(self.monday, sample_rows(8))
        self.assertEqual(self.notion.publish(self.monday, sample_rows(8)), "up to date")
        before, heading, table, after = self.notion.children("page")
        self.assertEqual((before, after), (intro, prior))
        self.assertEqual(cell_text(heading["heading_2"]["rich_text"]), "第49周 11.30 ~ 12.6")
        self.assertEqual(table["type"], "table")

    def test_stops_requesting_page_blocks_at_the_end_of_the_target_week(self):
        self.notion.append(
            "page",
            [
                named_block("paragraph", "前言"),
                named_block("paragraph", "说明"),
                named_block("heading_2", "第49周 11.30 ~ 12.6"),
                named_block("paragraph", "本周反思"),
                named_block("heading_2", "第48周 11.23 ~ 11.29"),
                named_block("paragraph", "上周反思"),
            ],
        )
        rows = sample_rows(8)
        self.assertEqual(self.notion.publish(self.monday, rows), "inserted")

        for page_size, expected in ((3, [0, 3]), (6, [0])):
            with self.subTest(page_size=page_size):
                self.notion.page_size = page_size
                self.notion.child_requests.clear()
                self.assertEqual(self.notion.publish(self.monday, rows), "up to date")
                offsets = [offset for parent, offset in self.notion.child_requests if parent == "page"]
                self.assertEqual(offsets, expected)


class LocalSettingsTests(TestCase):
    def test_reads_saved_notion_link_and_key_without_environment(self):
        with TemporaryDirectory() as directory:
            config = Path(directory) / ".notion.local.json"
            config.write_text(
                json.dumps(
                    {
                        "api_key": "test-configured-key",
                        "page_url": "https://app.notion.com/p/example/0123456789abcdef0123456789abcdef?source=copy_link",
                    }
                ),
                encoding="utf-8",
            )
            with (
                patch.object(notion_weekly, "LOCAL_SETTINGS", config),
                patch.dict(os.environ, {}, clear=True),
            ):
                notion = NotionWeekly.from_local_settings()
        self.assertEqual(notion.page_id, "01234567-89ab-cdef-0123-456789abcdef")
        self.assertEqual(notion.headers["Authorization"], "Bearer test-configured-key")


class DailyEntryTests(TestCase):
    def test_sunday_confirmation_publishes_existing_records_without_daily_confirmation(self):
        monday = date(2025, 12, 29)
        with TemporaryDirectory() as directory:

            def log_file(year):
                return Path(directory) / f"activity_log-{year}.csv"

            with (
                patch.object(activity_log, "get_log_file", log_file),
                patch.object(activity_log, "skip_activity", return_value=False),
                patch.object(daily_stats.NotionWeekly, "from_local_settings") as notion,
                patch("builtins.print"),
            ):
                notion.return_value.publish.return_value = "inserted"
                with patch("builtins.input", side_effect=["2025.12.29", "项目", "15分", ""]) as weekday:
                    daily_stats.run_daily()
                self.assertEqual(weekday.call_count, 4)
                notion.assert_not_called()

                with log_file(2026).open("a", newline="") as file:
                    csv.writer(file).writerow(["incremental", "2025.12.29", "《项目》", "15分"])
                with patch("builtins.input", side_effect=["2026.1.4", "项目", "30分", "", "N"]):
                    daily_stats.run_daily()
                notion.assert_not_called()

                for answers in (["Y"], [""], ["?", "y"]):
                    with self.subTest(answers=answers):
                        notion.return_value.publish.reset_mock()
                        with patch("builtins.input", side_effect=["2026.1.4", "", *answers]) as sunday:
                            daily_stats.run_daily()

                        self.assertEqual(sunday.call_args.args[0], "Sync 2026 Week 01 to Notion? [Y/n] ")
                        self.assertEqual(sunday.call_count, 2 + len(answers))
                        notion.return_value.publish.assert_called_once()
                        published_monday, rows = notion.return_value.publish.call_args.args
                        self.assertEqual(published_monday, monday)
                        self.assertIn(("读书合计", "45分"), [row[2:4] for row in rows])
