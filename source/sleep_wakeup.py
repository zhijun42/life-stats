import collections
import csv
from datetime import datetime, timedelta
from typing import List

from .project_paths import DATA_DIR

CURRENT_YEAR = 2025
LOG_FILE = DATA_DIR / f"sleep-wakeup-{CURRENT_YEAR}.csv"


class WakeupSleepTime:
    hour: int
    minute: int

    def __init__(self):
        pass

    def __add__(self, other: "WakeupSleepTime"):
        self.hour += other.hour
        self.minute += other.minute
        return self

    def average(self, days: int) -> str:
        total_time = self.hour * 60 + self.minute
        avg_mins = round(total_time / days)
        hour = str(avg_mins // 60)
        minute = str(avg_mins % 60)
        if len(hour) == 1:
            hour = "0" + hour
        if len(minute) == 1:
            minute = "0" + minute
        return f"{hour}:{minute}"


class Wakeup(WakeupSleepTime):
    def __init__(self, time_str: str):
        super().__init__()
        hour, minute = time_str.split(":")
        self.hour = int(hour)
        self.minute = int(minute)


class Sleep(WakeupSleepTime):
    @classmethod
    def empty(cls) -> "Sleep":
        sleep = cls("00:00")
        sleep.hour = 0
        sleep.minute = 0
        return sleep

    def __init__(self, time_str: str):
        super().__init__()
        hour, minute = time_str.split(":")
        hour = int(hour)
        if 0 <= hour < 7:
            hour += 24
        self.hour = hour
        self.minute = int(minute)


def run():
    date_str = input("What day is today?").strip()
    if not date_str:
        return

    date_str = f"{CURRENT_YEAR}.{date_str}"
    date_obj = datetime.strptime(date_str, "%Y.%m.%d").date()

    while True:
        print(date_obj)
        wakeup = input("Wakeup when?").strip()
        if wakeup == "":
            return
        sleep = input("Sleep when?").strip()

        with open(LOG_FILE, "a", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([date_obj.strftime("%Y.%m.%d"), wakeup, sleep])
        date_obj = date_obj.__add__(timedelta(days=1))


def read_all_data():
    yearly_data = collections.defaultdict(list)
    monthly_data = collections.defaultdict(list)
    weekly_data = collections.defaultdict(list)

    with open(LOG_FILE, newline="") as file:
        for row in csv.reader(file):
            if not row:
                continue
            date_str, wakeup, sleep = row
            date_obj = datetime.strptime(date_str, "%Y.%m.%d").date()
            iso_year, iso_week, iso_weekday = date_obj.isocalendar()

            yearly_data[iso_year].append((wakeup, sleep))
            monthly_data[date_obj.month].append((wakeup, sleep))
            weekly_data[iso_week].append((wakeup, sleep))
    return yearly_data, monthly_data, weekly_data


def show_data(data: List):
    days = len(data)
    print(f"total days: {days}")

    total_wakeup = Wakeup("00:00")
    total_sleep = Sleep.empty()
    for wakeup, sleep in data:
        total_wakeup += Wakeup(wakeup)
        total_sleep += Sleep(sleep)

    avg_wakeup = total_wakeup.average(days)
    avg_sleep = total_sleep.average(days)
    print(f"上床时间 {avg_sleep}, 起床时间 {avg_wakeup}")


def show_ytd():
    yearly_data, monthly_data, weekly_data = read_all_data()
    show_data(yearly_data[CURRENT_YEAR])


def show_month(month: int):
    yearly_data, monthly_data, weekly_data = read_all_data()
    print(f"Month {month}")
    show_data(monthly_data[month])


if __name__ == "__main__":
    run()
    while True:
        command = input("What's next > ")
        if command == "":
            break
        elif command in ["y", "year", "ytd"]:
            show_ytd()
        elif command in ["m", "month"]:
            month = input("Which month > ")
            show_month(int(month))
    print("Just keep going, buddy")
