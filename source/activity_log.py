import collections
import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from .activity_stats import ACTIVITY_DAILY_DICT, ACTIVITY_NAME, TimeStat, beautify_name
from .project_paths import DATA_DIR

CURRENT_YEAR = 2026
ALL_YEARS = [2025, 2026]
DATA_PER_DAY = dict[str, ACTIVITY_DAILY_DICT]


def get_log_file(year: int = CURRENT_YEAR):
    return DATA_DIR / f"activity_log-{year}.csv"


def get_weekly_agg_file(year: int = CURRENT_YEAR):
    return DATA_DIR / f"weekly_aggregation_{year}.csv"


def append_activity(day: date, activity: str, duration: TimeStat) -> None:
    with open(get_log_file(day.year), "a", newline="") as file:
        csv.writer(file).writerow(["incremental", day.strftime("%Y.%m.%d"), activity, str(duration)])


# 临时用来聚焦显示某些项目的filter
def skip_activity(activity: ACTIVITY_NAME) -> bool:
    # if not activity.lower().startswith("readpodcast"):
    #     return True
    return False


def read_all_data(
    year: int = CURRENT_YEAR,
    only_incremental=True,
    *,
    log_file: Path | None = None,
    apply_activity_filter: bool = True,
):
    yearly_data = collections.defaultdict(lambda: TimeStat())
    weekly_data = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))
    monthly_data = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))
    daily_data: DATA_PER_DAY = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))

    with open(
        log_file if log_file is not None else get_log_file(year), newline="", encoding="utf-8"
    ) as file:
        for row in csv.reader(file):
            if not row:
                continue
            incremental_or_ytd, date_str, activity, added_time = row
            is_incremental = incremental_or_ytd == "incremental"
            if only_incremental and not is_incremental:
                continue
            date_obj = datetime.strptime(date_str, "%Y.%m.%d").date()
            _, iso_week, _ = date_obj.isocalendar()

            # 在源头处就美化名字
            activity = beautify_name(activity)
            if apply_activity_filter and skip_activity(activity):
                continue

            yearly_data[activity].process(added_time)
            daily_data[str(date_obj)][activity].process(added_time)
            weekly_data[iso_week][activity].process(added_time)
            monthly_data[date_obj.month][activity].process(added_time)

    return yearly_data, daily_data, weekly_data, monthly_data


def read_week(iso_year: int, iso_week: int) -> tuple[DATA_PER_DAY, ACTIVITY_DAILY_DICT]:
    monday = date.fromisocalendar(iso_year, iso_week, 1)
    sunday = date.fromisocalendar(iso_year, iso_week, 7)
    logs = {}
    for year in sorted({monday.year, sunday.year}):
        try:
            _, logs[year], _, _ = read_all_data(year=year)
        except FileNotFoundError:
            logs[year] = {}

    daily_data: DATA_PER_DAY = {}
    week_total: ACTIVITY_DAILY_DICT = collections.defaultdict(TimeStat)
    for offset in range(7):
        day = monday + timedelta(days=offset)
        day_key = day.isoformat()
        activities = logs[day.year].get(day_key)
        # Year-boundary entries may be duplicated in both CSVs.
        if activities is None and monday.year != sunday.year:
            other_year = sunday.year if day.year == monday.year else monday.year
            activities = logs[other_year].get(day_key)
        if activities is not None:
            daily_data[day_key] = activities
            for name, duration in activities.items():
                week_total[name] += duration
    return daily_data, week_total


def read_month(month: date) -> ACTIVITY_DAILY_DICT:
    try:
        _, daily, _, _ = read_all_data(year=month.year)
    except FileNotFoundError:
        return {}
    month_prefix = month.isoformat()[:7]
    total: ACTIVITY_DAILY_DICT = collections.defaultdict(TimeStat)
    for day, activities in daily.items():
        if day[:7] == month_prefix:
            for name, duration in activities.items():
                total[name] += duration
    return total


# 2025 年上半年的周合计是从日记本手工录入的。
def read_2025_weekly_aggregate():
    all_weekly_data = {}
    weekly_agg_file = get_weekly_agg_file(2025)
    with open(weekly_agg_file, newline="") as file:
        for row in csv.reader(file):
            if not row:
                continue
            iso_week, _, _, study_time, total_time = row
            study_time_stat = TimeStat()
            study_time_stat.process(study_time)
            total_time_stat = TimeStat()
            total_time_stat.process(total_time)
            all_weekly_data[int(iso_week)] = (study_time_stat, total_time_stat)
    return all_weekly_data
