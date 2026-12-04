import argparse
import re
from datetime import date, datetime, timedelta
from importlib import import_module

from .activity_log import append_activity, read_month, read_week
from .activity_stats import TimeStat, activity_name_for_entry, aggregate_data
from .notion_monthly import sync_month
from .notion_weekly import NotionError, NotionWeekly, weekly_table_rows
from .stats_reports import (
    aggregate_and_show_data,
    rank_daily,
    show_month,
    show_weekly_aggregate_and_breakdown,
    show_weeks,
    show_ytd,
)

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

        added_time = input("How much time? ").strip()
        if not added_time:
            continue
        time_stat = TimeStat()
        time_stat.process(added_time)
        append_activity(log_date, activity_name_for_entry(activity_name), time_stat)

    has_week_data = show_weekly_aggregate_and_breakdown(iso_year, iso_week)
    if log_date > today or activity_name not in ("", "done"):
        return
    if iso_weekday == 7 and has_week_data and confirm_sync(f"{iso_year} Week {iso_week:02d}"):
        sync_week(iso_year, iso_week)
    if (log_date + timedelta(days=1)).month != log_date.month:
        month = log_date.replace(day=1)
        activities = read_month(month)
        if activities:
            period = month.isoformat()[:7]
            print(f"This is your progress for {period}:")
            aggregate_and_show_data(activities, agg_program=True)
            if confirm_sync(period):
                sync_month(month)


def confirm_sync(period: str) -> bool:
    while True:
        response = input(f"Sync {period} to Notion? [Y/n] ").strip().lower()
        if response in ("", "y", "yes"):
            return True
        if response in ("n", "no"):
            return False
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Record and summarize daily activity.")
    sync_arguments = parser.add_mutually_exclusive_group()
    sync_arguments.add_argument(
        "--sync-week", metavar="YYYY-Www", help="Publish an ISO week's recorded activities to Notion."
    )
    sync_arguments.add_argument(
        "--sync-month", metavar="YYYY-MM", help="Publish a calendar month's recorded activities to Notion."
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
    if args.sync_month:
        if not re.fullmatch(r"\d{4}-\d{2}", args.sync_month):
            parser.error("use YYYY-MM, for example 2026-08")
        try:
            month = date.fromisoformat(f"{args.sync_month}-01")
        except ValueError as error:
            parser.error(str(error))
        return 0 if sync_month(month) else 1

    try:
        # Loading readline lets CPython edit input lines independently of the terminal erase character.
        import_module("readline")
    except ImportError:
        pass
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
    print("Just keep going, buddy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
