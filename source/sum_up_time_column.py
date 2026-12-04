import os
from pathlib import Path

import pandas as pd

from .activity_stats import TimeStat

FILE_PATH = Path.home() / "Desktop" / "temp.csv"

"""
SOP: 将Notion月统计表格的复制到Excel中，只保留日期和时间这两列即可。其实甚至日期这一列可能
都不需要，但是时间这一列有时连续多行为空，而我不确定我的程序能不能在没有日期列的帮助下正确扫描空行
"""


def read_data(file_path=FILE_PATH):
    if os.path.exists(file_path):
        raw_data = pd.read_csv(file_path, header=None)

    total_time = TimeStat()
    for _, row in raw_data.iterrows():
        data_entry = row[1]
        if pd.isna(data_entry):
            continue

        print(row)
        total_time.process(data_entry)
    return total_time


if __name__ == "__main__":
    total_time = read_data()
    print(total_time)
