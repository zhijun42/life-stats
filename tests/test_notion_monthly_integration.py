import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from source import notion_monthly
from source.activity_log import read_month
from source.activity_stats import TimeStat, aggregate_data
from source.notion_weekly import NotionTablePage, cell_text, rich_text, row_matches, weekly_table_rows


@skipUnless(
    os.environ.get("LIFE_STATS_NOTION_INTEGRATION") == "1", "requires opt-in live Notion API access"
)
class MonthlyNotionIntegrationTests(TestCase):
    def test_real_august_sync_in_a_disposable_child_page(self):
        month = date(2026, 8, 1)
        mapping = notion_monthly.read_month_pages()
        august_url = mapping["months"]["2026-08"]
        self.assertIsNotNone(august_url)
        august = NotionTablePage.from_local_settings(august_url)
        title = f"临时月统计集成测试 {uuid4().hex}"
        temporary_page = None
        activities = read_month(month)
        self.assertTrue(activities)

        try:
            page = august.request(
                "POST",
                "pages",
                {
                    "parent": {"type": "page_id", "page_id": august.page_id},
                    "properties": {"title": {"type": "title", "title": rich_text(title)}},
                },
            )
            temporary_page = page["id"]
            reflection = august.append(
                temporary_page,
                [{"type": "paragraph", "paragraph": {"rich_text": rich_text("正文定位验证")}}],
            )[0]
            with TemporaryDirectory() as directory:
                mapping_file = Path(directory) / "pages.json"
                notion_monthly.save_month_pages(
                    {"index_url": mapping["index_url"], "months": {"2026-08": page["url"]}},
                    mapping_file,
                )
                self.assertTrue(notion_monthly.sync_month(month, mapping_file=mapping_file))
                table, body = august.children(temporary_page)
                self.assertEqual(body["id"], reflection["id"])
                self.assertEqual(table["type"], "table")
                self.assertEqual(table["table"]["table_width"], 8)

                stats = aggregate_data(activities, agg_program=True)
                expected = weekly_table_rows(stats.study, stats.reading, stats.general)
                actual = august.children(table["id"])
                self.assertEqual(len(expected), len(actual))
                self.assertTrue(all(row_matches(block, row) for block, row in zip(actual, expected)))

                self.assertTrue(notion_monthly.sync_month(month, mapping_file=mapping_file))
                self.assertEqual(
                    [block["id"] for block in august.children(temporary_page)],
                    [table["id"], reflection["id"]],
                )

                revised = {**activities, "总结": activities.get("总结", TimeStat()) + TimeStat(minutes=2)}
                with patch.object(notion_monthly, "read_month", return_value=revised):
                    self.assertTrue(notion_monthly.sync_month(month, mapping_file=mapping_file))
                new_stats = aggregate_data(revised, agg_program=True)
                final_rows = august.children(table["id"])
                published_total = next(
                    cell_text(row["table_row"]["cells"][7])
                    for row in final_rows
                    if cell_text(row["table_row"]["cells"][6]) == "综合合计"
                )
                self.assertEqual(published_total, str(new_stats.general["综合合计"]))
                self.assertEqual(
                    [block["id"] for block in august.children(temporary_page)],
                    [table["id"], reflection["id"]],
                )
        finally:
            if temporary_page is None:
                temporary_page = next(
                    (
                        block["id"]
                        for block in august.iter_children(august.page_id)
                        if block["type"] == "child_page" and block["child_page"]["title"] == title
                    ),
                    None,
                )
            if temporary_page is not None:
                trashed = august.request("PATCH", f"pages/{temporary_page}", {"in_trash": True})
                self.assertTrue(trashed["in_trash"])
                self.assertNotIn(temporary_page, [block["id"] for block in august.children(august.page_id)])
