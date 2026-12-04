import argparse
import re
from datetime import date, datetime, timedelta

from activity_log import CURRENT_YEAR, append_activity, append_weekly_aggregate, read_week
from activity_stats import TimeStat, activity_name_for_entry, aggregate_data
from notion_weekly import NotionError, NotionWeekly, weekly_table_rows
from stats_reports import rank_daily, show_month, show_weekly_aggregate_and_breakdown, show_weeks, show_ytd

DONES = ["", "done", "q", "exit", "quit"]


def run_daily():
    today = date.today()
    yesterday = today - timedelta(days=1)
    user_input = input(f"Which day? [Enter for {yesterday}] ").strip()
    if not user_input:
        log_date = yesterday
    else:
        date_str = f"{today.year}.{user_input}" if user_input.count(".") == 1 else user_input
        log_date = datetime.strptime(date_str, "%Y.%m.%d").date()
    iso_year, iso_week, iso_weekday = log_date.isocalendar()

    while True:
        activity_name = input("Which activity? [Enter to finish] ").strip()
        if activity_name in DONES:
            break

        added_time = input("How much time?").strip()
        if not added_time:
            continue
        time_stat = TimeStat()
        time_stat.process(added_time)
        append_activity(log_date, activity_name_for_entry(activity_name), time_stat)

    has_week_data = show_weekly_aggregate_and_breakdown(iso_year, iso_week)
    if iso_weekday == 7 and log_date <= today and activity_name in ("", "done") and has_week_data:
        while True:
            response = input(f"Sync {iso_year} Week {iso_week:02d} to Notion? [Y/n] ").strip().lower()
            if response in ("", "y", "yes"):
                sync_week(iso_year, iso_week)
                break
            if response in ("n", "no"):
                break
            print("Enter Y to sync or N to skip.")


def sync_week(iso_year: int, iso_week: int) -> bool:
    monday = date.fromisocalendar(iso_year, iso_week, 1)
    week_key = f"{iso_year} Week {iso_week:02d}"

    try:
        daily_data, activities = read_week(iso_year, iso_week)
        if not daily_data:
            print(f"No activity data for {week_key}.")
            return False
        stats = aggregate_data(activities)
        rows = weekly_table_rows(stats.study, stats.reading, stats.general)
        notion = NotionWeekly.from_local_settings()
        action = notion.publish(monday, rows)
    except (NotionError, ValueError) as error:
        print(
            f"Notion sync failed for {week_key}: {error}. Retry with --sync-week {iso_year}-W{iso_week:02d}."
        )
        return False
    print(f"Notion week {week_key}: {action} ({len(rows)} rows).")
    return True


# 一次性函数，这个只是用来登记今年6月30日之前的每周的综合合计，把Word文档搬运过来。
# 在这个操作过程中，我发现之前的Word都没有统计「电影」项目，于是顺带修正了。
def save_weekly_aggregate():
    while True:
        iso_week = input("Which week?").strip()
        if not iso_week:
            break
        iso_week = int(iso_week)
        iso_year = input("Which year?").strip()
        if not iso_year:
            iso_year = CURRENT_YEAR

        added_time = input("How much study time?").strip()
        if not added_time:
            continue
        study_time = TimeStat()
        study_time.process(added_time)

        added_time = input("How much total time?").strip()
        total_time = TimeStat()
        total_time.process(added_time)
        week_monday = date.fromisocalendar(iso_year, iso_week, 1)
        week_sunday = date.fromisocalendar(iso_year, iso_week, 7)
        append_weekly_aggregate(iso_week, week_monday, week_sunday, study_time, total_time)


def main() -> int:
    parser = argparse.ArgumentParser(description="Record and summarize daily activity.")
    parser.add_argument(
        "--sync-week", metavar="YYYY-Www", help="Publish an ISO week's recorded activities to Notion."
    )
    args = parser.parse_args()
    if args.sync_week:
        week_match = re.fullmatch(r"(\d{4})-W(\d{2})", args.sync_week)
        if not week_match:
            parser.error("use YYYY-Www, for example 2026-W49")
        iso_year, iso_week = map(int, week_match.groups())
        try:
            date.fromisocalendar(iso_year, iso_week, 1)
        except ValueError as error:
            parser.error(str(error))
        return 0 if sync_week(iso_year, iso_week) else 1

    run_daily()
    while True:
        command = input("What's next > ")
        if command in DONES:
            break
        elif command in ["d", "day", "daily"]:
            run_daily()
        elif command in ["r", "rank"]:
            rank_daily()
        elif command in ["w", "week", "weekly"]:
            sort_result = input("Sort by weekly total time?").strip() != ""
            show_weeks(sort_result)
        elif command in ["m", "month"]:
            month = input("Which month > ")
            show_month(int(month))
        elif command in ["y", "year", "ytd"]:
            show_ytd()
        # 我们几乎不会用到这个功能
        elif command in ["save_week"]:
            save_weekly_aggregate()
    print("Just keep going, buddy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
