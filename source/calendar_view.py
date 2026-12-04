import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict

from .activity_log import DATA_PER_DAY, read_all_data
from .activity_stats import ACTIVITY_DAILY_DICT, SUMMARY_ACTIVITIES, TimeStat, aggregate_data
from .project_paths import DATA_DIR

CALENDAR_SOURCE = Path(__file__).with_name("calendar")
DIARY_NAME = re.compile(r"calendar-(\d{4}-\d{2})\.json")
LOG_NAME = re.compile(r"activity_log-(\d{4})\.csv")


class Activity(TypedDict):
    name: str
    duration: str


class ActivityStatistics(TypedDict):
    activities: list[Activity]
    total: str


class CalendarDay(ActivityStatistics):
    content: str


class MonthStatistics(TypedDict):
    study: ActivityStatistics
    reading: ActivityStatistics
    total: str
    other: ActivityStatistics
    skip: ActivityStatistics


class CalendarData(TypedDict):
    days: dict[str, CalendarDay]
    months: dict[str, MonthStatistics | None]


def read_diary(data_dir: Path) -> dict[str, str]:
    notes: dict[str, str] = {}
    for path in sorted(data_dir.glob("calendar-*.json")):
        match = DIARY_NAME.fullmatch(path.name)
        if match is None:
            continue
        month = match[1]
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise ValueError(f"{path.name} must contain an array of diary entries")
        seen: set[str] = set()
        for index, record in enumerate(records, 1):
            if (
                not isinstance(record, dict)
                or not isinstance(record.get("date"), str)
                or not isinstance(record.get("content"), str)
            ):
                raise ValueError(f"{path.name}, entry {index}: expected date and content strings")
            raw_date = record["date"]
            day = date.fromisoformat(
                f"{month[:4]}-{raw_date}" if len(raw_date) == 5 else raw_date
            ).isoformat()
            if day[:7] != month or day in seen:
                raise ValueError(f"{path.name}, entry {index}: {day} is outside the month or duplicated")
            seen.add(day)
            if record["content"].strip():
                notes[day] = record["content"]
    return notes


def read_calendar_activities(data_dir: Path) -> DATA_PER_DAY:
    by_date: DATA_PER_DAY = {}
    for path in sorted(data_dir.glob("activity_log-*.csv")):
        match = LOG_NAME.fullmatch(path.name)
        if match is None:
            continue
        year = match[1]
        _, daily, _, _ = read_all_data(int(year), log_file=path, apply_activity_filter=False)
        for day, activities in daily.items():
            # Overlapping year-end rows can occur in both logs. Prefer the date's own year.
            if day in by_date and day[:4] != year:
                continue
            by_date[day] = {
                name: duration for name, duration in activities.items() if name not in SUMMARY_ACTIVITIES
            }
    return {day: activities for day, activities in by_date.items() if activities}


def activity_statistics(
    activities: ACTIVITY_DAILY_DICT, total: TimeStat | None = None
) -> ActivityStatistics:
    items = [(name, duration) for name, duration in activities.items() if name not in SUMMARY_ACTIVITIES]
    items.sort(key=lambda item: item[1], reverse=True)
    if total is None:
        total = sum((duration for _, duration in items), TimeStat())
    return {
        "activities": [{"name": name, "duration": str(duration)} for name, duration in items],
        "total": str(total),
    }


def monthly_statistics(daily: DATA_PER_DAY) -> dict[str, MonthStatistics | None]:
    by_month: dict[str, ACTIVITY_DAILY_DICT] = defaultdict(lambda: defaultdict(TimeStat))
    for day, activities in daily.items():
        month = by_month[day[:7]]
        for name, duration in activities.items():
            month[name] += duration

    totals: dict[str, MonthStatistics | None] = {}
    for month, activities in by_month.items():
        try:
            result = aggregate_data(activities, agg_program=True)
        except ValueError:
            # An activity with no category should not prevent access to daily records.
            totals[month] = None
        else:
            totals[month] = {
                "study": activity_statistics(result.study, result.study["学习合计"]),
                "reading": activity_statistics(result.reading, result.reading["读书合计"]),
                "total": str(result.general["综合合计"]),
                "other": activity_statistics(result.other),
                "skip": activity_statistics(result.skip, result.skip_total),
            }
    return totals


def load_calendar(data_dir: Path) -> CalendarData:
    notes = read_diary(data_dir)
    daily = read_calendar_activities(data_dir)
    days: dict[str, CalendarDay] = {
        day: {
            "content": notes.get(day, ""),
            **(activity_statistics(daily[day]) if day in daily else {"activities": [], "total": ""}),
        }
        for day in sorted(notes.keys() | daily.keys())
    }
    return {"days": days, "months": monthly_statistics(daily)}


def calendar_assets(data_dir: Path) -> tuple[Path, ...]:
    build_dir = data_dir / ".calendar-build"
    return (
        CALENDAR_SOURCE / "calendar.html",
        CALENDAR_SOURCE / "calendar.css",
        build_dir / "calendar-resize.js",
        build_dir / "calendar.js",
    )


def render_calendar(data_dir: Path = DATA_DIR) -> str:
    payload = json.dumps(load_calendar(data_dir), ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    template, stylesheet, *scripts = (
        path.read_text(encoding="utf-8") for path in calendar_assets(data_dir)
    )
    return (
        template.replace("/* CALENDAR_STYLES */", stylesheet)
        .replace("/* CALENDAR_SCRIPT */", "\n".join(scripts))
        .replace("/* CALENDAR_DATA */", payload)
    )


def write_calendar(data_dir: Path = DATA_DIR) -> Path:
    page = render_calendar(data_dir)
    output = data_dir / "calendar-view.html"
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=data_dir, delete=False)
    staged = Path(temporary.name)
    try:
        with temporary as stream:
            stream.write(page)
        staged.replace(output)
    finally:
        staged.unlink(missing_ok=True)
    return output


if __name__ == "__main__":
    print(write_calendar())
