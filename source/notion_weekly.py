import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import date, timedelta
from itertools import zip_longest
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from .project_paths import PROJECT_ROOT

NOTION_VERSION = "2026-12-01"
LOCAL_SETTINGS = PROJECT_ROOT / ".notion.local.json"
TOTAL = "综合合计"
WEEK_HEADING = re.compile(r"^第\s*(\d+)\s*周\s+(\d+)\.(\d+)\s*[~～〜–—-]\s*(\d+)\.(\d+)(?!\d)")


class NotionError(RuntimeError):
    pass


def weekly_table_rows(
    study: Mapping[str, object], reading: Mapping[str, object], general: Mapping[str, object]
) -> list[tuple[str, ...]]:
    study_items = [(name, str(duration)) for name, duration in study.items() if name != "合计"]
    reading_items = [(name, str(duration)) for name, duration in reading.items() if name != "读书合计"]
    if "读书合计" in reading:
        reading_items.append(("读书合计", str(reading["读书合计"])))
    general_items = [(name, str(duration)) for name, duration in general.items() if name != TOTAL]
    split = (len(general_items) + 1) // 2
    left = general_items[:split]
    right = [*general_items[split:], (TOTAL, str(general[TOTAL]))]
    return [
        study_pair + reading_pair + left_pair + right_pair
        for study_pair, reading_pair, left_pair, right_pair in zip_longest(
            study_items, reading_items, left, right, fillvalue=("", "")
        )
    ]


def rich_text(content: str, bold: bool = False) -> list[dict]:
    return [
        {"type": "text", "text": {"content": content[start : start + 2000]}, "annotations": {"bold": bold}}
        for start in range(0, len(content), 2000)
    ]


def cell_text(fragments: list[dict]) -> str:
    return "".join(
        fragment.get("plain_text", fragment.get("text", {}).get("content", "")) for fragment in fragments
    )


def table_row(row: tuple[str, ...]) -> dict:
    cells = [rich_text(value, bold=(row[6] == TOTAL and index >= 6)) for index, value in enumerate(row)]
    return {"type": "table_row", "table_row": {"cells": cells}}


def row_matches(block: dict, row: tuple[str, ...]) -> bool:
    cells = block["table_row"]["cells"]
    if tuple(map(cell_text, cells)) != row:
        return False
    return row[6] != TOTAL or all(
        fragment.get("annotations", {}).get("bold") for cell in cells[6:] for fragment in cell
    )


def week_dates(monday: date) -> tuple[int, int, int, int, int]:
    sunday = monday + timedelta(days=6)
    return monday.isocalendar().week, monday.month, monday.day, sunday.month, sunday.day


def week_heading_dates(block: dict) -> tuple[int, ...] | None:
    if block["type"] not in ("heading_1", "heading_2", "heading_3"):
        return None
    match = WEEK_HEADING.match(cell_text(block[block["type"]]["rich_text"]).strip())
    return tuple(map(int, match.groups())) if match else None


def is_older_week(heading_dates: tuple[int, ...], monday: date) -> bool:
    iso_year = monday.isocalendar().year
    for year in (iso_year, iso_year - 1):
        try:
            other_monday = date.fromisocalendar(year, heading_dates[0], 1)
        except ValueError:
            continue
        if other_monday < monday and week_dates(other_monday) == heading_dates:
            return True
    return False


def insert_after(block: dict) -> dict:
    return {"type": "after_block", "after_block": {"id": block["id"]}}


class NotionTablePage:
    def __init__(self, token: str, page_id: str):
        if "://" in page_id:
            page_path = urlsplit(page_id).path.rstrip("/")
            match = re.search(
                r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32})$",
                page_path,
                re.IGNORECASE,
            )
            if not match:
                raise ValueError("The Notion page URL must end with a page ID")
            page_id = match[1]
        self.page_id = str(UUID(page_id))
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }

    @classmethod
    def from_local_settings(cls, page_reference: str | None = None):
        token = (os.environ.get("NOTION_TOKEN") or os.environ.get("NOTION_API_KEY") or "").strip()
        page = page_reference or os.environ.get("NOTION_WEEKLY_PAGE_ID", "").strip()
        if not (token and page):
            try:
                settings = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8"))
            except FileNotFoundError:
                settings = {}
            except (OSError, ValueError) as error:
                raise NotionError("Could not read .notion.local.json") from error
            if not isinstance(settings, dict) or any(
                not isinstance(settings.get(key, ""), str) for key in ("api_key", "page_url")
            ):
                raise NotionError("Expected api_key and page_url strings in .notion.local.json")
            token = token or settings.get("api_key", "").strip()
            page = page or settings.get("page_url", "").strip()
        if not (token and page):
            raise NotionError("Add api_key and page_url to .notion.local.json")
        return cls(token, page)

    def request(self, method: str, path: str, payload: dict | None = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(f"https://api.notion.com/v1/{path}", data, self.headers, method=method)
        for attempt in range(3):
            try:
                with urlopen(request, timeout=15) as response:
                    return json.load(response)
            except HTTPError as error:
                if error.code != 429 or attempt == 2:
                    raise NotionError(f"Notion returned HTTP {error.code} for {method}") from error
                sleep(min(int(error.headers.get("Retry-After", "1")), 15))
            except (URLError, TimeoutError, json.JSONDecodeError) as error:
                raise NotionError(f"Notion {method} did not return a usable response") from error
        raise AssertionError("Unreachable")

    def iter_children(self, parent_id: str) -> Iterator[dict]:
        query = {"page_size": 100}
        while True:
            result = self.request("GET", f"blocks/{parent_id}/children?{urlencode(query)}")
            yield from result["results"]
            if not result["has_more"]:
                return
            query["start_cursor"] = result["next_cursor"]

    def children(self, parent_id: str) -> list[dict]:
        return list(self.iter_children(parent_id))

    def append(self, parent_id: str, blocks: list[dict], position: dict | None = None) -> list[dict]:
        payload = {"children": blocks}
        if position is not None:
            payload["position"] = position
        return self.request("PATCH", f"blocks/{parent_id}/children", payload)["results"]

    def append_rows(self, table_id: str, rows: Sequence[tuple[str, ...]]) -> None:
        for start in range(0, len(rows), 100):
            self.append(table_id, [table_row(row) for row in rows[start : start + 100]])

    def create_table(self, rows: list[tuple[str, ...]], position: dict, heading: str | None = None) -> str:
        children = []
        if heading:
            children.append({"type": "heading_2", "heading_2": {"rich_text": rich_text(heading)}})
        children.append(
            {
                "type": "table",
                "table": {
                    "table_width": 8,
                    "has_column_header": False,
                    "has_row_header": False,
                    "children": [table_row(row) for row in rows[:100]],
                },
            }
        )
        created = self.append(self.page_id, children, position)
        if len(rows) > 100:
            self.append_rows(created[-1]["id"], rows[100:])
        return "inserted"

    def update_table(self, table_id: str, existing: list[dict], rows: list[tuple[str, ...]]) -> str:
        changed = len(existing) != len(rows)
        self.append_rows(table_id, rows[len(existing) :])
        # Keep the total recognizable through retries while the table changes size.
        pairs = sorted(zip(existing, rows), key=lambda pair: pair[1][6] != TOTAL)
        for block, expected in pairs:
            if not row_matches(block, expected):
                self.request("PATCH", f"blocks/{block['id']}", table_row(expected))
                changed = True
        for block in existing[len(rows) :]:
            self.request("DELETE", f"blocks/{block['id']}")
        return "updated" if changed else "up to date"

    def statistics_rows(self, block: dict, rows: list[tuple[str, ...]]) -> list[dict] | None:
        if block["type"] != "table" or block["table"]["table_width"] != 8:
            return None
        existing = self.children(block["id"])
        if any(cell_text(row["table_row"]["cells"][6]) == TOTAL for row in existing):
            return existing
        # A large table can be left with just its first batch after a failed write.
        if len(rows) > len(existing) >= 100 and all(
            row_matches(actual, expected) for actual, expected in zip(existing, rows)
        ):
            return existing
        return None


class NotionWeekly(NotionTablePage):
    def publish(self, monday: date, rows: list[tuple[str, ...]]) -> str:
        keys = week_dates(monday)
        blocks = self.iter_children(self.page_id)
        previous_block = None
        position = None
        for block in blocks:
            heading_dates = week_heading_dates(block)
            if heading_dates == keys:
                return self.publish_existing_week(block, blocks, rows)
            if position is None and heading_dates and is_older_week(heading_dates, monday):
                position = insert_after(previous_block) if previous_block else {"type": "start"}
            previous_block = block

        week, month, day, end_month, end_day = keys
        heading = f"第{week}周 {month}.{day} ~ {end_month}.{end_day}"
        return self.create_table(rows, position or {"type": "end"}, heading)

    def publish_existing_week(
        self, heading: dict, blocks: Iterator[dict], rows: list[tuple[str, ...]]
    ) -> str:
        keys = week_heading_dates(heading)
        tables = []
        for block in blocks:
            heading_dates = week_heading_dates(block)
            if heading_dates == keys:
                raise NotionError("Multiple headings match the week")
            if block["type"] in ("heading_1", "heading_2") or heading_dates is not None:
                break
            table_rows = self.statistics_rows(block, rows)
            if table_rows is not None:
                tables.append((block, table_rows))

        if len(tables) > 1:
            raise NotionError("Multiple statistics tables match the week")
        if not tables:
            return self.create_table(rows, insert_after(heading))

        table, existing_rows = tables[0]
        return self.update_table(table["id"], existing_rows, rows)
