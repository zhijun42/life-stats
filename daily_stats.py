import argparse
import collections
import csv
import re
from datetime import date, datetime, timedelta
from typing import Dict, NamedTuple, Tuple

import pandas as pd

from notion_weekly import NotionError, NotionWeekly, weekly_table_rows

CURRENT_YEAR = 2026
ALL_YEARS = [2025, 2026]
DONES = ["", "done", "q", "exit", "quit"]

# 我想要记录，但是不想放到综合合计的总时长里
SKIP_LIST = [
    "世界杯直播", "看病", "博物馆", "脱口秀", "社群活动", "观影活动", "播客活动",
    "人际", "小红书聊天", "微信聊天", "爸妈",
    "旅行", "日本攻略",
    "漫画", "美剧", "韩剧", "国产剧", "日漫",
    "日签", "宝宝视频", "挑房", "搬家",
]  # fmt: skip
# 备注：漫画指的是任何漫画原画，包括《鬼灭之刃》《间谍过家家》原画，以及《蓝溪镇》这样的国漫
# 而「日漫」特指日本动漫动画影视作品

# 健康：研究并讨论睡眠、营养、运动等课题，优化个人生活体系，过得更舒畅轻盈。
# AI Builder: 包括了解其他开发者/创业者的反思/技术栈/生活状态，以及反思自己开发AI产品过程中不对的地方，了解模型。
# AI Creator: 了解AI图片和视频创作者，看他们的作品，欣赏学习
# AI教学：教我的朋友们学会用agent来开发
# 读长文： 和intell有一部分交集，但是读长文的intellectual的成分相对没这么高，目的主要是让自己保持浸泡在阅读文章里
# Human Sample: 了解一下优质人类，看他们的思考和生活状态，这一项和AI Builder/Creator有部分重合，但这里的人类不属于
#               AI领域，例如Sifan Hassan和史蒂夫说；这一项还和intell有部分交集，但intell智识挑战和启发还没有达到
#               专属于intell这个项目的强度。
# 创业合作：例如为活动撰写反馈和优化建议
EXTRA_ACTIVITIES = [
    "帮助朋友", "公益", "证券",
    "制作视频", "寻找活动", "寻找伙伴", "读长文", "Human Sample",
    "需求观察", "商业观察", "创业合作", "创业思考", "创业活动", "展会", "峰会活动",
    "AI活动", "AI游戏", "AI基建", "AI产品", "AI Creator", "AI Builder", "AI线上分享", "AI教学",
    "日语", "自媒体", "护眼", "肠胃", "打字", "黑客松准备",
    "运动", "饮食", "健康", "人体", "运动康复",
    "话剧", "电影", "总结", "写作", "发音", "表达能力", "英语表达",
    "Intellectual", "Intell", "找工", "BQ",
    "象棋", "面签", "返美", "驾考",
] + SKIP_LIST  # fmt: skip
SUMMARY_ACTIVITIES = ["合计", "学习合计", "读书合计", "综合合计"]
# "运动合计" 排除在外，我希望直接合计运动，而不需要总是从羽毛球、攀岩等单个运动上加总起来

# 尚未想明白的问题：在闲暇的时候研究羽毛球系统训练课程和技术要点，这种动脑思考算作运动么？
WORKOUT_ACTIVITIES = [
    "普拉提", "普拉提思考", "匹克球", "滑雪", "滑雪思考", "羽毛球", "羽毛球思考",
    "攀岩", "攀岩思考", "冲浪", "冲浪思考",
    "跑步", "篮球", "游泳", "游泳思考", "网球", "骑行", "卡丁车", "轮滑",
    "气排球", "瑜伽", "拳击", "徒步",
    "运动", "健身", "运动思考",
]  # fmt: skip

STUDY_ITEM_CHINESE_NAMES = ["企业税", "黑客松", "业务逻辑", "学校水课", "硬件"]

ENGLISH_TITLE_MIDDLE_WORDS = ["to", "of", "and"]

BEAUTIFIED_NAME_MAPPING = {"ios": "iOS"}

# SOP: 在年末年初的交界那周，我决定duplicate这些重叠内容，在上一年csv文件的末尾和新一年csv
# 文件的开端有相同的记录。


def get_log_file(year: int = CURRENT_YEAR):
    return f"activity_log-{year}.csv"


def get_weekly_agg_file(year: int = CURRENT_YEAR):
    return f"weekly_aggregation_{year}.csv"


CURRENT_LOG_FILE = get_log_file()
WEEKLY_AGG_FILE = get_weekly_agg_file()

ACTIVITY_NAME = str
ACTIVITY_DAILY_DICT = Dict[ACTIVITY_NAME, "TimeStat"]
DATE_STR = str
DATA_PER_DAY = Dict[DATE_STR, ACTIVITY_DAILY_DICT]


# 临时用来聚焦显示某些项目的filter
def skip_activity(activity: ACTIVITY_NAME) -> bool:
    # if not activity.lower().startswith("readpodcast"):
    #     return True
    return False


class TimeStat:
    def __init__(self, hours=0, minutes=0):
        self.hours = hours
        self.minutes = minutes

    def __str__(self):
        if self.minutes == 0:
            return f"{self.hours}小时"
        else:
            if self.hours == 0:
                return f"{self.minutes}分"
            else:
                return f"{self.hours}小时{self.minutes}分"

    def __add__(self, other: "TimeStat"):
        new_stat = TimeStat(self.hours + other.hours, self.minutes + other.minutes)
        new_stat._round_up()
        return new_stat

    def __lt__(self, other: "TimeStat"):
        if self.hours < other.hours:
            return True
        if self.hours > other.hours:
            return False
        if self.minutes < other.minutes:
            return True
        return None

    def __ge__(self, other: "TimeStat"):
        if not self.__lt__(other):
            return True
        else:
            return False

    def _round_up(self):
        if self.minutes >= 60:
            self.hours += self.minutes // 60
            self.minutes = self.minutes % 60

    def process(self, added_time: str):
        if pd.isna(added_time) or not added_time:
            return

        # 4 cases: 15小时10分 | 30分 | 2小时 | 零
        if "零" in added_time:
            return

        if ("小时" not in added_time) and ("分" not in added_time):
            if "." not in added_time:
                self.hours += int(added_time)
            else:
                split_by_hours = added_time.split(".")
                self.hours += int(split_by_hours[0])
                if split_by_hours[1]:
                    self.minutes += int(split_by_hours[1])
        else:
            hours = re.search(r"(\d+)小时", added_time)
            minutes = re.search(r"(\d+)分", added_time)
            if hours:
                self.hours += int(hours.groups()[0])
            if minutes:
                self.minutes += int(minutes.groups()[0])
        self._round_up()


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

        # 在源头处就美化名字
        activity_name = beautify_name(activity_name)
        added_time = input("How much time?").strip()
        if not added_time:
            continue
        time_stat = TimeStat()
        time_stat.process(added_time)

        # 懒得每次都打书名号，前提条件是所有的学习项目都是纯英语命名的
        if not activity_name.startswith("《"):
            if (
                activity_name
                not in EXTRA_ACTIVITIES + SUMMARY_ACTIVITIES + WORKOUT_ACTIVITIES + STUDY_ITEM_CHINESE_NAMES
            ):
                if not activity_name.isascii():
                    activity_name = "《" + activity_name + "》"

        with open(get_log_file(log_date.year), "a", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["incremental", log_date.strftime("%Y.%m.%d"), activity_name, str(time_stat)])

    has_week_data = show_weekly_aggregate_and_breakdown(iso_year, iso_week)
    if iso_weekday == 7 and log_date <= today and activity_name in ("", "done") and has_week_data:
        while True:
            response = input(f"Sync {iso_year}-W{iso_week:02d} to Notion? [Y/n] ").strip().lower()
            if response in ("", "y", "yes"):
                sync_week(iso_year, iso_week)
                break
            if response in ("n", "no"):
                break
            print("Enter Y to sync or N to skip.")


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


def sync_week(iso_year: int, iso_week: int) -> bool:
    monday = date.fromisocalendar(iso_year, iso_week, 1)
    week_key = f"{iso_year}-W{iso_week:02d}"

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
        print(f"Notion sync failed for {week_key}: {error}. Retry with --sync-week {week_key}.")
        return False
    print(f"Notion week {week_key}: {action} ({len(rows)} rows).")
    return True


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


def read_all_data(year: int = CURRENT_YEAR, only_incremental=True):
    yearly_data = collections.defaultdict(lambda: TimeStat())
    weekly_data = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))
    monthly_data = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))
    daily_data: DATA_PER_DAY = collections.defaultdict(lambda: collections.defaultdict(lambda: TimeStat()))

    log_file = get_log_file(year)
    with open(log_file, newline="") as file:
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
            if skip_activity(activity):
                continue

            yearly_data[activity].process(added_time)
            daily_data[str(date_obj)][activity].process(added_time)
            weekly_data[iso_week][activity].process(added_time)
            monthly_data[date_obj.month][activity].process(added_time)

    return yearly_data, daily_data, weekly_data, monthly_data


"""
2025年的前26周是通过日记本统计来手动登记的
2025年7月1日之后的数据才是全自动的
"""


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


class ActivityBreakdown(NamedTuple):
    study: ACTIVITY_DAILY_DICT
    reading: ACTIVITY_DAILY_DICT
    general: ACTIVITY_DAILY_DICT
    workout: ACTIVITY_DAILY_DICT


def aggregate_data(data: ACTIVITY_DAILY_DICT, agg_program=False) -> ActivityBreakdown:
    stat_total_study = TimeStat()
    stat_total_reading = TimeStat()
    stat_total_workout = TimeStat()
    stat_syn = TimeStat()

    dict_study = collections.defaultdict(lambda: TimeStat())
    dict_reading = collections.defaultdict(lambda: TimeStat())
    dict_workout = collections.defaultdict(lambda: TimeStat())
    dict_syn = collections.defaultdict(lambda: TimeStat())
    for activity, activity_stat in data.items():
        # if activity == "运动合计":
        #     dict_workout["运动合计"] += activity_stat
        #     dict_syn["运动合计"] += activity_stat

        # 不用现成的已有统计，自己再从零计算一遍，不然两级累加逻辑太混乱了
        if activity in SUMMARY_ACTIVITIES:
            continue
        elif activity in WORKOUT_ACTIVITIES:
            stat_total_workout += activity_stat
            dict_workout[activity] += activity_stat
        elif activity in EXTRA_ACTIVITIES:
            if activity not in SKIP_LIST:
                stat_syn += activity_stat
            dict_syn[activity] += activity_stat
        elif activity.startswith("《") or activity.startswith("<"):
            stat_total_reading += activity_stat
            dict_reading[activity] += activity_stat
        else:
            if activity.isascii() or activity in STUDY_ITEM_CHINESE_NAMES:
                if agg_program:
                    if activity.lower().startswith("valkey") or activity.lower().startswith("redis"):
                        activity = "Valkey"
                    if activity.lower().startswith("xhs"):
                        activity = "XHS"
                # if not activity.lower().startswith("xhs"):
                #     continue
                stat_total_study += activity_stat
                dict_study[activity] += activity_stat
            else:
                raise ValueError(f"Study item {activity} needs to be in English!")

    dict_reading["读书合计"] = stat_total_reading
    dict_workout["运动"] += stat_total_workout
    dict_syn["运动"] += stat_total_workout
    dict_syn["综合合计"] = stat_total_study + stat_total_reading + stat_total_workout + stat_syn
    # Rename intell
    if "Intell" in dict_syn:
        dict_syn["Intellectual"] += dict_syn.pop("Intell")

    def sort_by_value(x):
        return {k: v for k, v in sorted(x.items(), key=lambda item: item[1], reverse=True)}

    # 我希望先显示「学习合计」
    dict_study = sort_by_value(dict_study)
    dict_study["学习合计"] = stat_total_study
    dict_study["合计"] = stat_total_study + stat_total_reading

    dict_reading = sort_by_value(dict_reading)
    dict_workout = sort_by_value(dict_workout)
    dict_syn = sort_by_value(dict_syn)

    return ActivityBreakdown(dict_study, dict_reading, dict_syn, dict_workout)


def aggregate_and_show_data(
    data: ACTIVITY_DAILY_DICT, silent=False, agg_program=False
) -> Tuple[Dict[str, TimeStat], Dict[str, TimeStat]]:
    stats = aggregate_data(data, agg_program=agg_program)
    if not silent:
        print("*" * 70)
        for category in stats:
            print_dict(category)
    return stats.general, stats.study


def beautify_name(activity: ACTIVITY_NAME) -> str:
    activity = activity.strip()
    activity = activity.replace("<", "《").replace(">", "》")
    segments = activity.split(" ")
    for i, segment in enumerate(segments):
        if i > 0 and segment.lower() in ENGLISH_TITLE_MIDDLE_WORDS:
            segments[i] = segments[i].lower()
            continue

        for j in range(len(segment)):
            if segment[j].isalpha():
                segments[i] = segment[:j] + segment[j].upper() + segment[j + 1 :]
                break
    name = " ".join(segments)
    if name.lower() in BEAUTIFIED_NAME_MAPPING:
        name = BEAUTIFIED_NAME_MAPPING[name.lower()]
    return name


PROJECT_PREFIXES = ["xhs", "readpodcast"]


def print_dict(data_dict: ACTIVITY_DAILY_DICT):
    # 2026.4.16 想要展示出 xhs, 128小时24分 (Xhs Dashboard,32小时54分; Xhs Engine,29小时58分;
    # Xhs Chrome,15小时31分; Xhs Workflow,15小时24分) 的效果
    # project_activities = collections.defaultdict(list)
    # for activity, activity_time in data_dict.items():
    #     activity_prefix = activity.lower().split()[0]
    #     if activity in PROJECT_PREFIXES:
    #         project_activities[activity_prefix].append([activity, activity_time])
    #         data_dict.pop(activity)
    #
    # for project_prefix, activities in project_activities.items():
    #     project_sum = sum(activity_time for _, activity_time in activities)
    #     data_dict[project_prefix] = project_sum

    print("")
    temp_summary_dict = {}
    for activity, activity_time in data_dict.items():
        if "合计" in activity:
            temp_summary_dict[activity] = activity_time
            continue
        print(f"{activity},{activity_time}")

    for activity, activity_time in temp_summary_dict.items():
        print(f"{activity},{activity_time}")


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
        with open(WEEKLY_AGG_FILE, "a", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(
                [iso_week, week_monday, week_sunday, study_time.__str__(), total_time.__str__()]
            )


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
