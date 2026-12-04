import collections
import re
from pathlib import Path
from typing import Dict, NamedTuple

import pandas as pd
import yaml

ACTIVITY_NAME = str
ACTIVITY_DAILY_DICT = Dict[ACTIVITY_NAME, "TimeStat"]

_CONFIG = yaml.safe_load(Path(__file__).with_name("activity_config.yaml").read_text(encoding="utf-8"))
SKIP_LIST = _CONFIG["skip_list"]
EXTRA_ACTIVITIES = _CONFIG["extra_activities"] + SKIP_LIST
SUMMARY_ACTIVITIES = _CONFIG["summary_activities"]
WORKOUT_ACTIVITIES = _CONFIG["workout_activities"]
STUDY_ITEM_CHINESE_NAMES = _CONFIG["study_item_chinese_names"]
ENGLISH_TITLE_MIDDLE_WORDS = _CONFIG["english_title_middle_words"]
BEAUTIFIED_NAME_MAPPING = _CONFIG["beautified_name_mapping"]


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


def activity_name_for_entry(activity: str) -> str:
    name = beautify_name(activity)
    known_names = EXTRA_ACTIVITIES + SUMMARY_ACTIVITIES + WORKOUT_ACTIVITIES + STUDY_ITEM_CHINESE_NAMES
    # Book titles can be entered without brackets because other Chinese names are configured explicitly.
    if not name.startswith("《") and not name.isascii() and name not in known_names:
        return f"《{name}》"
    return name


class ActivityBreakdown(NamedTuple):
    study: ACTIVITY_DAILY_DICT
    reading: ACTIVITY_DAILY_DICT
    general: ACTIVITY_DAILY_DICT
    workout: ACTIVITY_DAILY_DICT
    other: ACTIVITY_DAILY_DICT
    skip: ACTIVITY_DAILY_DICT

    @property
    def skip_total(self) -> TimeStat:
        return sum(self.skip.values(), TimeStat())


def aggregate_data(data: ACTIVITY_DAILY_DICT, agg_program=False) -> ActivityBreakdown:
    stat_total_study = TimeStat()
    stat_total_reading = TimeStat()
    stat_total_workout = TimeStat()
    stat_syn = TimeStat()

    dict_study = collections.defaultdict(lambda: TimeStat())
    dict_reading = collections.defaultdict(lambda: TimeStat())
    dict_workout = collections.defaultdict(lambda: TimeStat())
    dict_syn = collections.defaultdict(lambda: TimeStat())
    other = collections.defaultdict(TimeStat)
    skipped = collections.defaultdict(TimeStat)
    for activity, activity_stat in data.items():
        # 不用现成的已有统计，自己再从零计算一遍，不然两级累加逻辑太混乱了
        if activity in SUMMARY_ACTIVITIES:
            continue
        if activity in SKIP_LIST:
            skipped[activity] += activity_stat
            dict_syn[activity] += activity_stat
            continue
        if activity in WORKOUT_ACTIVITIES:
            stat_total_workout += activity_stat
            dict_workout[activity] += activity_stat
            other[activity] += activity_stat
        elif activity in EXTRA_ACTIVITIES:
            stat_syn += activity_stat
            dict_syn[activity] += activity_stat
            other[activity] += activity_stat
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
        for category in (dict_syn, other, skipped):
            if "Intell" in category:
                category["Intellectual"] += category.pop("Intell")

    def sort_by_value(x):
        return {k: v for k, v in sorted(x.items(), key=lambda item: item[1], reverse=True)}

    # 我希望先显示「学习合计」
    dict_study = sort_by_value(dict_study)
    dict_study["学习合计"] = stat_total_study
    dict_study["合计"] = stat_total_study + stat_total_reading

    dict_reading = sort_by_value(dict_reading)
    dict_workout = sort_by_value(dict_workout)
    dict_syn = sort_by_value(dict_syn)

    return ActivityBreakdown(dict_study, dict_reading, dict_syn, dict_workout, other, skipped)
