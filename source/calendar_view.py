import json
import re
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict

from .activity_log import DATA_PER_DAY, read_all_data
from .activity_stats import (
    ACTIVITY_DAILY_DICT,
    SUMMARY_ACTIVITIES,
    ActivityBreakdown,
    TimeStat,
    aggregate_data,
)
from .calendar_diary import DiaryText, read_diary
from .project_paths import DATA_DIR

CALENDAR_SOURCE = Path(__file__).with_name("calendar")
LOG_NAME = re.compile(r"activity_log-(\d{4})\.csv")


class Activity(TypedDict):
    name: str
    duration: str


class ActivityStatistics(TypedDict):
    activities: list[Activity]
    total: str


class CalendarDay(ActivityStatistics, DiaryText):
    pass


class PeriodAverages(TypedDict):
    study: str
    reading: str
    total: str
    skip: str
    recorded_days: int


class WeekAverages(PeriodAverages):
    start: str
    end: str


class MonthStatistics(TypedDict):
    study: ActivityStatistics
    reading: ActivityStatistics
    total: str
    other: ActivityStatistics
    skip: ActivityStatistics
    averages: PeriodAverages


class CalendarData(TypedDict):
    days: dict[str, CalendarDay]
    months: dict[str, MonthStatistics | None]
    weeks: dict[str, dict[str, WeekAverages]]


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


def period_activities(daily: DATA_PER_DAY, start: date, end: date) -> tuple[ACTIVITY_DAILY_DICT, int]:
    activities: ACTIVITY_DAILY_DICT = defaultdict(TimeStat)
    recorded_days = 0
    for offset in range((end - start).days + 1):
        day_data = daily.get((start + timedelta(days=offset)).isoformat())
        if day_data:
            recorded_days += 1
            for name, duration in day_data.items():
                activities[name] += duration
    return activities, recorded_days


def average_duration(duration: TimeStat, recorded_days: int) -> str:
    minutes = duration.hours * 60 + duration.minutes
    average_minutes = (minutes + recorded_days // 2) // recorded_days
    if average_minutes == 0:
        return "0分"
    hours, remaining = divmod(average_minutes, 60)
    return str(TimeStat(hours, remaining))


def period_averages(stats: ActivityBreakdown, recorded_days: int) -> PeriodAverages:
    return {
        "study": average_duration(stats.study["学习合计"], recorded_days),
        "reading": average_duration(stats.reading["读书合计"], recorded_days),
        "total": average_duration(stats.general["综合合计"], recorded_days),
        "skip": average_duration(stats.skip_total, recorded_days),
        "recorded_days": recorded_days,
    }


def month_bounds(month: str) -> tuple[date, date]:
    start = date.fromisoformat(f"{month}-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])


def monthly_statistics(daily: DATA_PER_DAY) -> dict[str, MonthStatistics | None]:
    totals: dict[str, MonthStatistics | None] = {}
    for month in sorted({day[:7] for day in daily}):
        start, end = month_bounds(month)
        activities, recorded_days = period_activities(daily, start, end)
        if not recorded_days:
            continue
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
                "averages": period_averages(result, recorded_days),
            }
    return totals


def weekly_averages(daily: DATA_PER_DAY) -> dict[str, dict[str, WeekAverages]]:
    months: dict[str, dict[str, WeekAverages]] = {}
    for month in sorted({day[:7] for day in daily}):
        start, end = month_bounds(month)
        first_monday = start - timedelta(days=start.weekday())
        weeks: dict[str, WeekAverages] = {}
        for offset in range(0, (end - first_monday).days + 1, 7):
            monday = first_monday + timedelta(days=offset)
            week_start = max(monday, start)
            week_end = min(monday + timedelta(days=6), end)
            activities, recorded_days = period_activities(daily, week_start, week_end)
            if not recorded_days:
                continue
            try:
                result = aggregate_data(activities)
            except ValueError:
                continue
            weeks[monday.isoformat()] = {
                **period_averages(result, recorded_days),
                "start": week_start.isoformat(),
                "end": week_end.isoformat(),
            }
        if weeks:
            months[month] = weeks
    return months


def load_calendar(data_dir: Path) -> CalendarData:
    notes = read_diary(data_dir)
    daily = read_calendar_activities(data_dir)
    days: dict[str, CalendarDay] = {
        day: {
            **notes.get(day, {"content": "", "highlights": []}),
            **(activity_statistics(daily[day]) if day in daily else {"activities": [], "total": ""}),
        }
        for day in sorted(notes.keys() | daily.keys())
    }
    return {
        "days": days,
        "months": monthly_statistics(daily),
        "weeks": weekly_averages(daily),
    }


def calendar_assets(data_dir: Path) -> tuple[Path, ...]:
    build_dir = data_dir / ".calendar-build"
    return (
        CALENDAR_SOURCE / "calendar.html",
        CALENDAR_SOURCE / "calendar.css",
        build_dir / "calendar-resize.js",
        build_dir / "calendar-diary.js",
        build_dir / "calendar.js",
    )


def render_calendar(data_dir: Path = DATA_DIR, *, editable: bool = False) -> str:
    payload = json.dumps(load_calendar(data_dir), ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    template, stylesheet, *scripts = (
        path.read_text(encoding="utf-8") for path in calendar_assets(data_dir)
    )
    return (
        template.replace("/* CALENDAR_STYLES */", stylesheet)
        .replace("/* CALENDAR_SCRIPT */", "\n".join(scripts))
        .replace("/* CALENDAR_EDITABLE */", "true" if editable else "false")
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
