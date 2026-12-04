# 时间统计

从项目根目录运行下方命令。程序放在 `source/`，活动、睡眠和历史周统计 CSV 放在 `data/`，由 Git 忽略。脚本使用 Python 3.10 或更高版本。依赖写在 `requirements.txt`，已有的虚拟环境可以用 `python -m pip install -r requirements.txt` 安装。

```sh
uv run --no-project --with-requirements requirements.txt python -m source.daily_stats
```

## 活动分类

在 `source/activity_config.yaml` 修改活动分类、计入合计的规则和名称格式。方括号里的条目用逗号隔开，每行可以放多个条目。以 `#` 开头的说明可以写在各组旁边。

## 同步周表到 Notion

在目标页面的「Connections」中添加一个有读取、新增和更新内容权限的 [Notion 内部集成](https://developers.notion.com/docs/authorization)。脚本自动读取项目目录的 `.notion.local.json`，其中 `api_key` 是集成密钥，`page_url` 是周总结文档的链接。Git 会忽略该文件。

输完活动后按回车，脚本会显示本周进度。录入的日期是周日时，进度后会询问是否同步到 Notion。按回车或输入 `Y` 确认，输入 `N` 跳过。要同步以前的一周，可以打开该周的周日，直接按回车查看进度，再确认同步。脚本会在周标题下插入八列统计表，或更新已有的表格。

如果同步失败，可以在配置好连接后重试指定的一周。

```sh
uv run --no-project --with-requirements requirements.txt python -m source.daily_stats --sync-week 2026-W49
```
