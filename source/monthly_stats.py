import collections
import csv
import os
from pathlib import Path

import pandas as pd

from .activity_stats import ACTIVITY_DAILY_DICT, TimeStat, beautify_name
from .project_paths import DATA_DIR
from .stats_reports import aggregate_and_show_data

MONTH = input("What's the month??")
FILE_PATH = str(Path.home() / "Desktop" / MONTH)


def read_data(file_path=FILE_PATH):
    if os.path.exists(file_path + ".csv"):
        print(f"Reading data from file {file_path}.csv")
        raw_data = pd.read_csv(file_path + ".csv", header=None)
    elif os.path.exists(file_path + ".xlsx"):
        print(f"Reading data from file {file_path}.xlsx")
        raw_data = pd.read_excel(file_path + ".xlsx", sheet_name=0, header=None)
    else:
        raise FileNotFoundError(f"File {file_path}.csv or {file_path}.xlsx is not found.")

    processed_data: ACTIVITY_DAILY_DICT = collections.defaultdict(lambda: TimeStat())
    for _, row in raw_data.iterrows():
        if not (pd.isna(row[0]) or pd.isna(row[1])):
            processed_data[beautify_name(row[0])].process(row[1])
        # 有的时候我复制粘贴的表格只有两列，不是按照Word里那样的标准四列排布
        if len(row) == 2:
            continue
        if not (pd.isna(row[2]) or pd.isna(row[3])):
            processed_data[beautify_name(row[2])].process(row[3])
    return processed_data


def write_data_dict_to_csv(all_data: ACTIVITY_DAILY_DICT):
    with open(DATA_DIR / "temp.csv", "a", newline="") as file:
        writer = csv.writer(file)
        for activity_name, activity_stat in all_data.items():
            writer.writerow(["ytd", "2025-06-30", activity_name, activity_stat.__str__()])


def merge_data_dicts(this: ACTIVITY_DAILY_DICT, that: ACTIVITY_DAILY_DICT):
    assert isinstance(this, collections.defaultdict)
    assert isinstance(that, collections.defaultdict)
    merged_data = this.copy()
    for activity_name, activity_stat in that.items():
        merged_data[activity_name] += activity_stat
    return merged_data


def merge_all_years_data():
    desktop = Path.home() / "Desktop"
    file_path = str(desktop / "2020")
    merged_data = read_data(file_path)

    for year in range(2021, 2024 + 1):
        file_path = str(desktop / str(year))
        merged_data = merge_data_dicts(merged_data, read_data(file_path))
    return merged_data


"""
SOP: 统计每周 每月 年度至今
在Pycharm里跑程序（在terminal里得到的结果复制粘贴到Excel里会有绿色背景，不干净！）
复制全体结果到Excel文档《粘贴专用》里
在Word主文档（不是新建！）里创建一个足够大的表格
把Excel内容逐个segment地粘贴过去——注意千万不要把整个很长很长的长条给粘贴过去，这样排版很低效，如果你看到学习项目有20个，那就先复制10个左右
过去，再复制剩下10个到第三第四列，这样一来后续整理就轻松多了。
学习 阅读 其他 三大板块上下分布

排版 重新调整item顺序

--------
更新：下面这个太麻烦了，我把迄今为止的Word文档直接导入了activity_log-2025.csv里面，不再做任何特殊处理
SOP: 统计年度至今
把Word里的年度至今表格（例如至今年六月）搬运到新的word文档里，把Pycharm里运行当前新增月份（例如七月份）的结果贴在
年度至今的下面，把整个文档复制到Excel里保存为csv文件，按照以往的monthly_stats文件运行模式来得到总结果
复制到Excel粘贴专用文档里，再搬运到Word的主页面中。 
最好是在七月份过后立刻跑ytd命令进行这样的统计，不然的话就要hack一下把额外的八月份的前几天的
数据给暂时挪到其他地方先。核心原因在于我在activity_log-2025.csv里面时不时地补充穿插了新的统计项目，
例如新增了电影统计，把今年每天的看电影时间都补充了，所以我在daily_stats文件里必须运行ytd命令才能得到完整数据

--------
SOP关于表格大小：
每周总结就复制上周总结时的表格（第一列没那么宽）
每月/每年总结就复制上一份月总结的表格（第一列也很宽，因为用来放置书名了）
这样一来尺寸总是合适的！

2025.7.1 今天犯的一个错误是直接在新建的Word文件夹里进行排版了，结果把它粘贴回到主文档很困难很折腾，需要先粘贴到Excel再从那儿转到Word淦了
"""
if __name__ == "__main__":
    # all_data = read_data()
    all_data = merge_all_years_data()
    aggregate_and_show_data(all_data)
    # write_data_dict_to_csv(all_data)
