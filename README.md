# 时间统计

从项目根目录运行下方命令。程序放在 `source/`，活动、睡眠和历史周统计 CSV 放在 `data/`，由 Git 忽略。脚本使用 Python 3.10 或更高版本。依赖写在 `requirements.txt`，已有的虚拟环境可以用 `python -m pip install -r requirements.txt` 安装。

```sh
uv run --no-project --with-requirements requirements.txt python -m source.daily_stats
```

## 活动分类

在 `source/activity_config.yaml` 修改活动分类、计入合计的规则和名称格式。方括号里的条目用逗号隔开，每行可以放多个条目。以 `#` 开头的说明可以写在各组旁边。

## 生活月历

从项目根目录安装 TypeScript 开发依赖，再启动本地月历。

```sh
npm ci
npm run calendar:serve
```

在浏览器打开 `http://127.0.0.1:8765/`。文字来自 `data/calendar-YYYY-MM.json`，时长来自 `data/activity_log-YYYY.csv` 的日记录。编辑文件后刷新网页即可检查并加载最新数据。拖动格子的竖向或横向边界，可统一调整所有格子的列宽或行高。用 `Command+Z` 撤回尺寸改动，`Command+Shift+Z` 重做。悬浮在有省略号的日期上可查看完整记录。月累计使用统计脚本的分类规则，格内「合计」是当天已录各项目时长的总和。

悬浮在月累计上可查看按时长排序的项目明细。SKIP 汇总 `skip_list` 中的活动。综合明细显示学习、阅读、SKIP 之外的项目及其小计，页眉的综合累计包括学习和阅读。

月累计下方显示日均，时间统计视图还会按周显示四项日均，顺序与页眉一致。月和周的日均都按有时间记录的天数计算。跨月周只算当前月份的日期，悬浮可查看录入天数。拖动周内日均栏的最右边缘可以单独调整栏宽。

在本地服务打开的月历里，切到「文字提炼」可直接在日期格内编辑，离开该格时保存。选中文字可切换红色加粗。选区和文字保存在对应月份的 JSON。

要生成离线快照，可运行 `npm run calendar`，然后打开 `data/calendar-view.html`。

## 同步周表到 Notion

在目标页面的「Connections」中添加一个有读取、新增和更新内容权限的 [Notion 内部集成](https://developers.notion.com/docs/authorization)。脚本自动读取项目目录的 `.notion.local.json`，其中 `api_key` 是集成密钥，`page_url` 是周总结文档的链接。Git 会忽略该文件。

输完活动后按回车，脚本会显示本周进度。录入的日期是周日时，进度后会询问是否同步到 Notion。按回车或输入 `Y` 确认，输入 `N` 跳过。要同步以前的一周，可以打开该周的周日，直接按回车查看进度，再确认同步。脚本会在周标题下插入八列统计表，或更新已有的表格。

如果同步失败，可以在配置好连接后重试指定的一周。

```sh
uv run --no-project --with-requirements requirements.txt python -m source.daily_stats --sync-week 2026-W49
```

## 同步月表到 Notion

在月末当天录完活动后，终端显示本月统计和同步提示。按回车或输入 `Y`，脚本会在对应月总结页面的标题下插入八列表格。再次同步会更新同一位置的统计表。

首次配置时，运行 `python -m source.notion_monthly --index '<月总结目录链接>'`。目录映射保存在 Git 忽略的 `data/monthly-notion-pages.json`。映射里缺页时，脚本会重新查目录。也可以手动刷新映射或重试某个月：

```sh
python -m source.notion_monthly
python -m source.daily_stats --sync-month 2026-08
```

真实 Notion 集成测试使用八月文档下的临时子页，并在测试结束后移入废纸篓。运行方式：

```sh
LIFE_STATS_NOTION_INTEGRATION=1 python -m unittest discover -s tests -p test_notion_monthly_integration.py -v
```
