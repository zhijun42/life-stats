from datetime import date
from typing import Dict, Tuple

from .activity_log import ALL_YEARS, CURRENT_YEAR, read_2025_weekly_aggregate, read_all_data, read_week
from .activity_stats import ACTIVITY_DAILY_DICT, TimeStat, aggregate_data


def aggregate_and_show_data(
    data: ACTIVITY_DAILY_DICT, silent=False, agg_program=False
) -> Tuple[Dict[str, TimeStat], Dict[str, TimeStat]]:
    stats = aggregate_data(data, agg_program=agg_program)
    if not silent:
        print("*" * 70)
        for category in (stats.study, stats.reading, stats.general, stats.workout):
            print_dict(category)
    return stats.general, stats.study


def print_dict(data_dict: ACTIVITY_DAILY_DICT):
    print("")
    temp_summary_dict = {}
    for activity, activity_time in data_dict.items():
        if "合计" in activity:
            temp_summary_dict[activity] = activity_time
            continue
        print(f"{activity},{activity_time}")

    for activity, activity_time in temp_summary_dict.items():
        print(f"{activity},{activity_time}")


def show_weekly_aggregate_and_breakdown(iso_year: int, iso_week: int) -> bool:
    week_monday = date.fromisocalendar(iso_year, iso_week, 1)
    week_sunday = date.fromisocalendar(iso_year, iso_week, 7)
    daily_data, data_this_week = read_week(iso_year, iso_week)
    if not daily_data:
        print("No data for this week!")
        return False

    print(f"This is your progress so far on [week {iso_week}]: {week_monday} - {week_sunday} !")
    aggregate_and_show_data(data_this_week, agg_program=False)
    for i in range(1, 8):
        date_obj = date.fromisocalendar(iso_year, iso_week, i)
        if str(date_obj) not in daily_data:
            continue

        aggregate_daily_data, daily_study = aggregate_and_show_data(daily_data[str(date_obj)], silent=True)
        today_total = aggregate_daily_data["综合合计"]
        study_total = daily_study["学习合计"]
        print(f"{i} {str(date_obj)}: {study_total} | {today_total}")
    return True


def rank_daily(limit: int = 20):
    raw_daily_total: Dict[str, TimeStat] = {}
    raw_daily_study: Dict[str, TimeStat] = {}

    for year in ALL_YEARS:
        _, all_daily_data, _, _ = read_all_data(year=year)
        for date_str, daily_data in all_daily_data.items():
            aggregate_daily_data, daily_study_items = aggregate_and_show_data(daily_data, silent=True)
            raw_daily_total[date_str] = aggregate_daily_data["综合合计"]
            raw_daily_study[date_str] = daily_study_items["学习合计"]

    sorted_daily_total = sorted(raw_daily_total.items(), key=lambda x: x[1], reverse=True)
    # 不需要再特地按照学习时长排序，因为综合时长优秀的单日通常也是学习时长优秀的
    # sorted_daily_study = sorted(raw_daily_study.items(), key=lambda x: x[1], reverse=True)
    count = 1
    for date_str, total in sorted_daily_total:
        study = raw_daily_study[date_str]
        print(f"[{count:02}] {date_str}: {study} | {total}")
        count += 1
        if count > limit:
            break


def show_weeks(sort_result: bool = False):
    study_time = input("At least how much study time?").strip()
    if not study_time:
        study_time = "0"
    study_time_stat = TimeStat()
    study_time_stat.process(study_time)

    total_time = input("At least how much total time?").strip()
    total_time_stat = TimeStat()
    total_time_stat.process(total_time)

    total_such_weeks = 0

    iso_year = input("Which year?").strip()
    if not iso_year:
        iso_year = CURRENT_YEAR
    iso_year = int(iso_year)

    def found_such_week(iso_week: int):
        week_monday = date.fromisocalendar(iso_year, iso_week, 1)
        week_sunday = date.fromisocalendar(iso_year, iso_week, 7)
        return f"[Week {iso_week:02} {week_monday} - {week_sunday}]: {study} | {syn}"

    messages = []
    if iso_year == 2025:
        first_26_weeks_data_in_2025 = read_2025_weekly_aggregate()
        for iso_week, (study, syn) in first_26_weeks_data_in_2025.items():
            if study >= study_time_stat and syn >= total_time_stat:
                total_such_weeks += 1
                message = found_such_week(iso_week)
                messages.append((message, syn))

    _, daily_data, all_weekly_data, _ = read_all_data(year=iso_year)
    for iso_week, data_this_week in all_weekly_data.items():
        dict_syn, dict_study = aggregate_and_show_data(data_this_week, silent=True)
        study = dict_study["学习合计"]
        syn = dict_syn["综合合计"]
        if study >= study_time_stat and syn >= total_time_stat:
            total_such_weeks += 1
            message = found_such_week(iso_week)
            messages.append((message, syn))

    i = 1
    if sort_result:
        for message, syn in sorted(messages, key=lambda message: message[1], reverse=True):
            print(f"{i:02} {message}")
            i += 1
    else:
        for message, syn in messages:
            print(f"{i:02} {message}")
            i += 1

    print()
    if not total_such_weeks:
        print("No week ever satisfied such threshold!")
    else:
        print(f"You have {total_such_weeks} weeks satisfied!")


def show_ytd():
    print(f"This is your progress so far on year {CURRENT_YEAR} !")
    all_data, _, _, _ = read_all_data(only_incremental=False)
    aggregate_and_show_data(all_data)


def show_month(month: int):
    print(f"This is your progress so far on month {month} !")
    _, _, _, monthly_data = read_all_data()
    aggregate_and_show_data(monthly_data[month], agg_program=True)
