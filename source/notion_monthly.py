import argparse
import json
import re
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict
from uuid import UUID

from .activity_log import read_month
from .activity_stats import aggregate_data
from .notion_weekly import NotionError, NotionTablePage, weekly_table_rows
from .project_paths import DATA_DIR

MONTHLY_PAGES_FILE = DATA_DIR / "monthly-notion-pages.json"
MONTH_PAGE_TITLE = re.compile(r"^\s*(2026|2027)\s*年\s*(\d{1,2})\s*月")


class MonthPageMap(TypedDict):
    index_url: str
    months: dict[str, str | None]


class NotionMonthly(NotionTablePage):
    def publish(self, rows: list[tuple[str, ...]]) -> str:
        # The Notion page title sits outside the page's block list.
        first = next(self.iter_children(self.page_id), None)
        if first is not None:
            existing = self.statistics_rows(first, rows)
            if existing is not None:
                return self.update_table(first["id"], existing, rows)
        return self.create_table(rows, {"type": "start"})


def discover_month_pages(index: NotionTablePage) -> dict[str, str | None]:
    months: dict[str, str | None] = {
        f"{year}-{month:02d}": None for year in (2026, 2027) for month in range(1, 13)
    }
    for block in index.iter_children(index.page_id):
        if block["type"] != "child_page":
            continue
        title = block["child_page"]["title"]
        match = MONTH_PAGE_TITLE.match(title)
        if not match:
            continue
        month = f"{match[1]}-{int(match[2]):02d}"
        if month not in months:
            continue
        url = f"https://app.notion.com/p/{UUID(block['id']).hex}"
        if months[month] is not None and months[month] != url:
            raise NotionError(f"Multiple child pages match {month}")
        months[month] = url
    return months


def save_month_pages(mapping: MonthPageMap, mapping_file: Path) -> None:
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=mapping_file.parent, delete=False)
    staged = Path(temporary.name)
    try:
        with temporary:
            json.dump(mapping, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        staged.replace(mapping_file)
    finally:
        staged.unlink(missing_ok=True)


def read_month_pages(mapping_file: Path = MONTHLY_PAGES_FILE) -> MonthPageMap:
    try:
        mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise NotionError(
            "Missing monthly page map. Run python -m source.notion_monthly --index URL"
        ) from error
    except (OSError, ValueError) as error:
        raise NotionError(f"Could not read {mapping_file.name}") from error
    if (
        not isinstance(mapping, dict)
        or not isinstance(mapping.get("index_url"), str)
        or not mapping["index_url"].strip()
        or not isinstance(mapping.get("months"), dict)
        or any(
            value is not None and (not isinstance(value, str) or not value.strip())
            for value in mapping["months"].values()
        )
    ):
        raise NotionError(f"Invalid month page map in {mapping_file.name}")
    return mapping


def refresh_month_pages(index_url: str, mapping_file: Path = MONTHLY_PAGES_FILE) -> MonthPageMap:
    index = NotionTablePage.from_local_settings(index_url)
    mapping = {"index_url": index_url, "months": discover_month_pages(index)}
    save_month_pages(mapping, mapping_file)
    return mapping


def month_page_url(month: str, mapping_file: Path) -> str:
    mapping = read_month_pages(mapping_file)
    if month not in mapping["months"]:
        raise NotionError(f"{month} is outside the 2026–2027 month page map")
    url = mapping["months"][month]
    if url is None:
        mapping = refresh_month_pages(mapping["index_url"], mapping_file)
        url = mapping["months"][month]
    if url is None:
        raise NotionError(f"The Notion monthly index has no child page for {month}")
    return url


def sync_month(month: date, *, mapping_file: Path = MONTHLY_PAGES_FILE) -> bool:
    period = month.isoformat()[:7]
    try:
        activities = read_month(month)
        if not activities:
            print(f"No activity data for {period}.")
            return False
        stats = aggregate_data(activities, agg_program=True)
        rows = weekly_table_rows(stats.study, stats.reading, stats.general)
        notion = NotionMonthly.from_local_settings(month_page_url(period, mapping_file))
        action = notion.publish(rows)
    except (NotionError, OSError, ValueError) as error:
        print(f"Notion sync failed for {period}: {error}. Retry with --sync-month {period}.")
        return False
    print(f"Notion month {period}: {action} ({len(rows)} rows).")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the local map of Notion monthly review pages.")
    parser.add_argument("--index", help="URL of the Notion monthly review index")
    args = parser.parse_args()
    try:
        index_url = args.index or read_month_pages()["index_url"]
        mapping = refresh_month_pages(index_url)
    except (NotionError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    found = sum(url is not None for url in mapping["months"].values())
    print(f"Saved {found}/{len(mapping['months'])} month page links to {MONTHLY_PAGES_FILE}")


if __name__ == "__main__":
    main()
