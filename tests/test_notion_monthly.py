from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from source import daily_stats, notion_monthly
from source.activity_stats import TimeStat
from source.notion_weekly import NotionError, NotionTablePage, table_row, weekly_table_rows

INDEX_URL = "https://app.notion.com/p/2024-0123456789abcdef0123456789abcdef?source=copy_link"
AUGUST_ID = "0f0f0f0f-0000-0000-0000-000000000008"
JANUARY_ID = "0f0f0f0f-0000-0000-0000-000000000001"


def child_page(title, page_id):
    return {"type": "child_page", "id": page_id, "child_page": {"title": title}}


class MonthDirectoryTests(TestCase):
    def test_reads_child_page_titles_and_preserves_missing_months(self):
        page = Mock(page_id="index")
        page.iter_children.return_value = iter(
            [
                child_page("2026年8月 [笔记]", AUGUST_ID),
                child_page("2027年1月", JANUARY_ID),
                child_page("2025年8月", AUGUST_ID),
                {"type": "paragraph"},
            ]
        )
        mapping = notion_monthly.discover_month_pages(page)
        self.assertEqual(len(mapping), 24)
        self.assertEqual(mapping["2026-08"], f"https://app.notion.com/p/{AUGUST_ID.replace('-', '')}")
        self.assertEqual(mapping["2027-01"], f"https://app.notion.com/p/{JANUARY_ID.replace('-', '')}")
        self.assertIsNone(mapping["2027-02"])
        page.iter_children.assert_called_once_with("index")

    def test_duplicate_month_titles_are_rejected(self):
        page = Mock(page_id="index")
        page.iter_children.return_value = iter(
            [child_page("2026年8月", AUGUST_ID), child_page("2026年8月 [重复]", JANUARY_ID)]
        )
        with self.assertRaisesRegex(NotionError, "Multiple child pages match 2026-08"):
            notion_monthly.discover_month_pages(page)

    def test_month_with_missing_page_rechecks_the_same_index(self):
        with TemporaryDirectory() as directory:
            mapping_file = Path(directory) / "months.json"
            month = "2027-02"
            notion_monthly.save_month_pages({"index_url": INDEX_URL, "months": {month: None}}, mapping_file)
            fresh = {"index_url": INDEX_URL, "months": {month: JANUARY_ID}}
            with patch.object(notion_monthly, "refresh_month_pages", return_value=fresh) as refresh:
                self.assertEqual(notion_monthly.month_page_url(month, mapping_file), JANUARY_ID)
                refresh.assert_called_once_with(INDEX_URL, mapping_file)

            absent = {"index_url": INDEX_URL, "months": {month: None}}
            with patch.object(notion_monthly, "refresh_month_pages", return_value=absent):
                with self.assertRaisesRegex(NotionError, "no child page for 2027-02"):
                    notion_monthly.month_page_url(month, mapping_file)

    def test_notion_url_with_numeric_page_slug(self):
        notion = NotionTablePage("test-token", INDEX_URL)
        self.assertEqual(notion.page_id, "01234567-89ab-cdef-0123-456789abcdef")


class MonthlyPublishTests(TestCase):
    def setUp(self):
        self.notion = notion_monthly.NotionMonthly("test-token", AUGUST_ID)
        self.rows = weekly_table_rows({}, {}, {"综合合计": "15分"})

    def test_inserts_at_start_of_page_below_the_page_title(self):
        with (
            patch.object(self.notion, "iter_children", return_value=iter([{"type": "paragraph"}])),
            patch.object(self.notion, "create_table", return_value="inserted") as create,
        ):
            self.assertEqual(self.notion.publish(self.rows), "inserted")
        create.assert_called_once_with(self.rows, {"type": "start"})

    def test_updates_existing_top_statistics_table(self):
        table = {"type": "table", "id": "existing", "table": {"table_width": 8}}
        current = [table_row(row) for row in self.rows]
        with (
            patch.object(self.notion, "iter_children", return_value=iter([table])),
            patch.object(self.notion, "children", return_value=current),
            patch.object(self.notion, "create_table") as create,
            patch.object(self.notion, "update_table", return_value="updated") as update,
        ):
            self.assertEqual(self.notion.publish(self.rows), "updated")
        create.assert_not_called()
        update.assert_called_once_with("existing", current, self.rows)


class MonthEndEntryTests(TestCase):
    def test_month_end_accepts_enter_after_showing_monthly_statistics(self):
        march = date(2026, 3, 1)
        data = {"Engineering": TimeStat(minutes=18)}
        with (
            patch("builtins.input", side_effect=["2026.3.31", "", ""]) as prompt,
            patch("builtins.print"),
            patch.object(daily_stats, "show_weekly_aggregate_and_breakdown", return_value=True),
            patch.object(daily_stats, "read_month", return_value=data),
            patch.object(daily_stats, "aggregate_and_show_data") as show,
            patch.object(daily_stats, "sync_month") as sync,
        ):
            daily_stats.run_daily()
        show.assert_called_once_with(data, agg_program=True)
        sync.assert_called_once_with(march)
        self.assertEqual(prompt.call_args.args, ("Sync 2026-03 to Notion? [Y/n] ",))

    def test_sunday_month_end_asks_both_and_honors_separate_choices(self):
        with (
            patch("builtins.input", side_effect=["2026.5.31", "", "N", "Y"]) as prompt,
            patch("builtins.print"),
            patch.object(daily_stats, "show_weekly_aggregate_and_breakdown", return_value=True),
            patch.object(daily_stats, "read_month", return_value={"Engineering": TimeStat(minutes=18)}),
            patch.object(daily_stats, "aggregate_and_show_data"),
            patch.object(daily_stats, "sync_week") as weekly,
            patch.object(daily_stats, "sync_month") as monthly,
        ):
            daily_stats.run_daily()
        weekly.assert_not_called()
        monthly.assert_called_once_with(date(2026, 5, 1))
        self.assertEqual(
            [call.args[0] for call in prompt.call_args_list[-2:]],
            ["Sync 2026 Week 22 to Notion? [Y/n] ", "Sync 2026-05 to Notion? [Y/n] "],
        )

    def test_ordinary_sunday_only_asks_for_weekly_sync(self):
        with (
            patch("builtins.input", side_effect=["2026.5.24", "", "Y"]) as prompt,
            patch.object(daily_stats, "show_weekly_aggregate_and_breakdown", return_value=True),
            patch.object(daily_stats, "read_month") as monthly_data,
            patch.object(daily_stats, "sync_week") as weekly,
            patch.object(daily_stats, "sync_month") as monthly,
        ):
            daily_stats.run_daily()
        weekly.assert_called_once_with(2026, 21)
        monthly_data.assert_not_called()
        monthly.assert_not_called()
        self.assertEqual(prompt.call_count, 3)
