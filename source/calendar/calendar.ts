(() => {
  type View = "text" | "time";
  type MonthCategory = "study" | "reading" | "total" | "skip";

  interface Activity {
    name: string;
    duration: string;
  }

  interface ActivityStatistics {
    activities: Activity[];
    total: string;
  }

  interface CalendarDay extends ActivityStatistics, CalendarDiaryText {}

  interface PeriodAverages {
    study: string;
    reading: string;
    total: string;
    skip: string;
    recorded_days: number;
  }

  interface WeekAverages extends PeriodAverages {
    start: string;
    end: string;
  }

  interface MonthStatistics {
    study: ActivityStatistics;
    reading: ActivityStatistics;
    total: string;
    other: ActivityStatistics;
    skip: ActivityStatistics;
    averages: PeriodAverages;
  }

  interface CalendarData {
    days: Record<string, CalendarDay>;
    months: Record<string, MonthStatistics | null>;
    weeks: Record<string, Record<string, WeekAverages>>;
  }

  const monthTitle = document.getElementById("month-title")!;
  const monthButtons = Array.from(document.querySelectorAll<HTMLButtonElement>(".month-stat"), (button) => ({
    button,
    category: button.dataset.category as MonthCategory,
    label: button.querySelector(".month-stat-label")!.textContent!,
    value: button.querySelector(".month-value")!,
    average: button.querySelector<HTMLElement>(".month-average")!,
  }));
  const monthStatsMessage = document.getElementById("month-stats-message")!;
  const grid = document.getElementById("month-grid")!;
  const calendar = grid.closest<HTMLElement>(".calendar")!;
  const page = calendar.closest<HTMLElement>(".page")!;
  const weekAverageHeading = document.getElementById("week-average-heading")!;
  const popover = document.getElementById("day-popover")!;
  const detailsTitle = document.getElementById("day-title")!;
  const details = document.getElementById("day-content")!;
  const textButton = document.getElementById("show-text")!;
  const timeButton = document.getElementById("show-time")!;
  const { days: records, months, weeks }: CalendarData = JSON.parse(
    document.getElementById("calendar-data")!.textContent!,
  );
  const emptyDay: CalendarDay = {
    content: "", highlights: [], activities: [], total: "",
  };
  const recordedDates = Object.keys(records).sort();
  const monthFormatter = new Intl.DateTimeFormat("en-US", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  const dayFormatter = new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "long",
    day: "numeric",
    weekday: "long",
    timeZone: "UTC",
  });
  const today = new Date();
  const latestRecord = recordedDates.at(-1);
  const locationState = new URLSearchParams(window.location.hash.slice(1));
  const requestedMonth = locationState.get("month") ?? "";
  const initialMonth = /^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(requestedMonth)
    ? requestedMonth
    : latestRecord?.slice(0, 7);
  let month = initialMonth
    ? new Date(`${initialMonth}-01T00:00:00Z`)
    : new Date(Date.UTC(today.getFullYear(), today.getMonth(), 1));
  let view: View = locationState.get("view") === "time" ? "time" : "text";
  let popoverOwner: HTMLElement | null = null;
  let closeTimer: number | undefined;
  let fitFrame: number | undefined;
  const editor = document.body.dataset.editable === "true"
    ? new CalendarDiaryEditor(updateDiary, () => {
      hidePopover();
      scheduleFit();
    })
    : null;
  const resizer = new CalendarResizer(calendar, () => {
    hidePopover();
    scheduleFit();
  });

  function dateKey(day: Date): string {
    return day.toISOString().slice(0, 10);
  }

  function textElement<K extends keyof HTMLElementTagNameMap>(
    tag: K,
    text: string,
    className: string,
  ): HTMLElementTagNameMap[K] {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
  }

  function appendActivity(parent: HTMLElement, activity: Activity): void {
    parent.append(
      textElement("span", activity.name, "activity-name"),
      textElement("span", activity.duration, "activity-time"),
    );
  }

  function activityDetails(record: ActivityStatistics, totalLabel: string): HTMLElement[] {
    if (!record.activities.length) return [textElement("p", "本月没有此类记录。", "empty-message")];
    const list = document.createElement("ul");
    list.className = "activity-list";
    for (const activity of record.activities) {
      const row = document.createElement("li");
      appendActivity(row, activity);
      list.append(row);
    }
    const total = document.createElement("p");
    total.className = "day-total";
    appendActivity(total, { name: totalLabel, duration: record.total });
    return [list, total];
  }

  function positionPopover(button: HTMLElement, preferBelow: boolean): void {
    const gap = 8;
    const margin = 12;
    const anchor = button.getBoundingClientRect();
    const { width, height } = popover.getBoundingClientRect();
    const right = window.innerWidth - margin;
    const bottom = window.innerHeight - margin;
    const below = anchor.bottom + gap;
    const above = anchor.top - gap - height;
    let left = anchor.left;
    let top = below;

    if (!preferBelow) {
      const fitsOnRight = anchor.right + gap + width <= right;
      const fitsOnLeft = anchor.left - gap - width >= margin;
      if (fitsOnRight || fitsOnLeft) {
        left = fitsOnRight ? anchor.right + gap : anchor.left - gap - width;
        top = height <= bottom - margin ? Math.min(anchor.top, bottom - height) : anchor.top;
      } else if (below + height > bottom && above >= margin) {
        top = above;
      }
    }
    popover.style.left = `${window.scrollX + Math.max(margin, Math.min(left, right - width))}px`;
    popover.style.top = `${window.scrollY + Math.max(margin, top)}px`;
  }

  function cancelClose(): void {
    window.clearTimeout(closeTimer);
    closeTimer = undefined;
  }

  function hidePopover(): void {
    cancelClose();
    popoverOwner?.removeAttribute("aria-describedby");
    popoverOwner = null;
    popover.hidden = true;
  }

  function closeSoon(): void {
    if (closeTimer === undefined) closeTimer = window.setTimeout(hidePopover, 160);
  }

  function showPopover(
    button: HTMLElement,
    title: string,
    content: () => HTMLElement[],
    preferBelow = false,
  ): void {
    if (resizer.dragging || document.activeElement?.classList.contains("diary-content")) return;
    cancelClose();
    if (popoverOwner === button) return;
    hidePopover();
    popoverOwner = button;
    detailsTitle.textContent = title;
    details.replaceChildren(...content());
    popover.hidden = false;
    button.setAttribute("aria-describedby", popover.id);
    positionPopover(button, preferBelow);
  }

  function bindPopover(button: HTMLButtonElement, show: () => void): void {
    button.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "touch" && fitFrame === undefined) show();
    });
    button.addEventListener("focus", () => {
      if (button.matches(":focus-visible")) show();
    });
    button.addEventListener("blur", () => {
      if (popoverOwner === button) closeSoon();
    });
    button.addEventListener("click", show);
  }

  function diaryExcerpt(record: CalendarDiaryText): HTMLElement {
    const excerpt = textElement("span", "", "excerpt");
    renderDiaryText(excerpt, record);
    return excerpt;
  }

  function updateDiary(key: string, text: CalendarDiaryText): void {
    records[key] = { ...(records[key] ?? emptyDay), ...text };
    scheduleFit();
  }

  function fitExcerpt(excerpt: HTMLElement, availableHeight: number): boolean {
    excerpt.style.removeProperty("-webkit-line-clamp");
    const lineHeight = Number.parseFloat(getComputedStyle(excerpt).lineHeight);
    const lines = Math.max(1, Math.floor((availableHeight + 0.25) / lineHeight));
    const truncated = excerpt.getBoundingClientRect().height > lines * lineHeight + 0.5;
    if (truncated) excerpt.style.setProperty("-webkit-line-clamp", String(lines));
    return truncated;
  }

  function fitActivities(body: HTMLElement, preview: HTMLElement): boolean {
    const rows = Array.from(preview.querySelectorAll<HTMLElement>(".activity-preview-row"));
    const gap = Number.parseFloat(getComputedStyle(preview).rowGap);
    const availableHeight = preview.getBoundingClientRect().height;
    let requiredHeight = -gap;
    let truncated = false;
    for (const row of rows) {
      row.hidden = false;
      requiredHeight += row.getBoundingClientRect().height + gap;
      row.hidden = requiredHeight > availableHeight + 0.5;
      truncated ||= row.hidden;
    }
    for (const text of body.querySelectorAll<HTMLElement>(".activity-name, .activity-time")) {
      truncated ||= text.scrollWidth > text.clientWidth;
    }
    return truncated;
  }

  function fitDays(): void {
    for (const day of grid.querySelectorAll<HTMLElement>(".day")) {
      const body = day.querySelector<HTMLElement>(".day-body")!;
      const excerpt = body.querySelector<HTMLElement>(".excerpt");
      const activities = body.querySelector<HTMLElement>(".activity-preview");
      const indicator = day.querySelector<HTMLElement>(".day-overflow");
      const truncated = excerpt && !day.classList.contains("editing")
        ? fitExcerpt(excerpt, body.getBoundingClientRect().height)
        : activities !== null && fitActivities(body, activities);
      day.dataset.truncated = String(truncated);
      if (day instanceof HTMLButtonElement) day.tabIndex = truncated ? 0 : -1;
      if (indicator) indicator.hidden = !activities || !truncated;
    }
    if (popoverOwner?.dataset.truncated === "false") hidePopover();
  }

  function scheduleFit(): void {
    if (fitFrame !== undefined) return;
    fitFrame = window.requestAnimationFrame(() => {
      fitFrame = undefined;
      fitDays();
    });
  }

  function editableDay(
    day: Date, key: string, title: string, record: CalendarDay, inlineEditor: CalendarDiaryEditor,
  ): HTMLElement {
    const cell = textElement("div", "", "day editable-day");
    cell.dataset.date = key;
    const heading = textElement("div", "", "day-heading");
    heading.append(textElement("span", String(day.getUTCDate()), "day-number"));
    const body = textElement("div", "", "day-body");
    cell.append(heading, body);
    inlineEditor.mount(cell, body, key, title, record, record.activities.length ? "有时间统计" : "");
    return cell;
  }

  function dayCell(day: Date): HTMLElement {
    const key = dateKey(day);
    const record = records[key] ?? emptyDay;
    const hasDiary = Boolean(record.content);
    const title = dayFormatter.format(day);
    if (view === "text" && editor) return editableDay(day, key, title, record, editor);
    const button = document.createElement("button");
    button.type = "button";
    button.className = view === "text" ? "day readonly-text" : "day";
    button.dataset.date = key;
    button.dataset.empty = String(!hasDiary && !record.activities.length);
    if (view === "time") {
      bindPopover(button, () => {
        if (button.dataset.truncated !== "true") {
          hidePopover();
          return;
        }
        showPopover(button, title, () => activityDetails(record, "当日合计"));
      });
    }

    const heading = document.createElement("span");
    heading.className = "day-heading";
    const indicator = textElement("span", "…", "day-overflow");
    indicator.hidden = true;
    indicator.setAttribute("aria-hidden", "true");
    heading.append(textElement("span", String(day.getUTCDate()), "day-number"), indicator);
    const body = document.createElement("span");
    body.className = "day-body";
    button.append(heading, body);

    if (view === "text") {
      if (hasDiary) {
        body.append(diaryExcerpt(record));
      } else if (record.activities.length) {
        body.append(textElement("span", "有时间统计", "availability"));
      }
    } else if (record.activities.length) {
      const preview = document.createElement("span");
      preview.className = "activity-preview";
      for (const activity of record.activities) {
        const row = document.createElement("span");
        row.className = "activity-preview-row";
        appendActivity(row, activity);
        preview.append(row);
      }
      const total = document.createElement("span");
      total.className = "cell-total";
      appendActivity(total, { name: "合计", duration: record.total });
      body.classList.add("timed");
      body.append(preview, total);
    } else if (hasDiary) {
      body.append(textElement("span", "有文字记录", "availability"));
    }
    button.setAttribute("aria-label", title);
    return button;
  }

  function averageCoverage(averages: PeriodAverages): string {
    return `按 ${averages.recorded_days} 个有记录的日期计算`;
  }

  function weekAverage(averages: WeekAverages | undefined): HTMLElement {
    const line = textElement("div", "", "week-averages");
    line.setAttribute("role", "group");
    if (!averages) {
      line.title = "暂无周统计";
      line.setAttribute("aria-label", line.title);
      line.append(textElement("span", "—", ""));
      return line;
    }
    const period = averages.start === averages.end ? averages.start : `${averages.start} 至 ${averages.end}`;
    line.title = `${period}，${averageCoverage(averages)}`;
    const spoken = monthButtons.map(({ category, label }) => `${label} ${averages[category]}`);
    line.setAttribute("aria-label", ["周内日均", line.title, ...spoken].join("，"));
    for (const { category } of monthButtons) {
      const value = textElement("span", averages[category], "");
      value.dataset.category = category;
      line.append(value);
    }
    return line;
  }

  function renderMonth(): void {
    editor?.finishEditing();
    const year = month.getUTCFullYear();
    const monthIndex = month.getUTCMonth();
    const monthKey = dateKey(month).slice(0, 7);
    const fragment = `#month=${monthKey}&view=${view}`;
    if (window.location.hash !== fragment) history.replaceState(null, "", fragment);
    textButton.setAttribute("aria-pressed", String(view === "text"));
    timeButton.setAttribute("aria-pressed", String(view === "time"));
    monthTitle.textContent = monthFormatter.format(month).toUpperCase();
    const totals = months[monthKey];
    for (const { button, category, value, average } of monthButtons) {
      const statistic = totals?.[category];
      value.textContent = typeof statistic === "string" ? statistic : (statistic?.total ?? "—");
      const averageValue = totals?.averages[category];
      average.textContent = averageValue ? `日均 ${averageValue}` : "日均 —";
      average.title = totals?.averages ? averageCoverage(totals.averages) : "暂无日均";
      button.disabled = statistic === undefined;
    }
    monthStatsMessage.hidden = totals !== null;
    const leading = (month.getUTCDay() + 6) % 7;
    const days = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
    const totalCells = Math.ceil((leading + days) / 7) * 7;
    const weekStarts = Array.from({ length: totalCells / 7 }, (_, week) =>
      new Date(Date.UTC(year, monthIndex, 1 - leading + 7 * week)),
    );
    const monthWeeks = weeks[monthKey];
    const showWeeklyAverages = view === "time" && monthWeeks !== undefined;
    page.toggleAttribute("data-week-averages", showWeeklyAverages);
    weekAverageHeading.hidden = !showWeeklyAverages;
    const cells = document.createDocumentFragment();
    let week: HTMLElement;
    for (let index = 0; index < totalCells; index++) {
      if (index % 7 === 0) {
        week = textElement("div", "", "calendar-week");
        cells.append(week);
      }
      const day = index - leading + 1;
      if (day >= 1 && day <= days) {
        week!.append(dayCell(new Date(Date.UTC(year, monthIndex, day))));
      } else {
        const padding = document.createElement("span");
        padding.className = "day-padding";
        padding.setAttribute("aria-hidden", "true");
        week!.append(padding);
      }
      if (showWeeklyAverages && index % 7 === 6) {
        week!.append(weekAverage(monthWeeks[dateKey(weekStarts[Math.floor(index / 7)])]));
      }
    }
    hidePopover();
    grid.replaceChildren(cells);
    resizer.setWeeks(totalCells / 7);
  }

  function moveMonth(offset: number): void {
    month = new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + offset, 1));
    renderMonth();
  }

  function setView(next: View): void {
    if (view === next) return;
    view = next;
    renderMonth();
  }

  document.getElementById("previous-month")!.addEventListener("click", () => moveMonth(-1));
  document.getElementById("next-month")!.addEventListener("click", () => moveMonth(1));
  textButton.addEventListener("click", () => setView("text"));
  timeButton.addEventListener("click", () => setView("time"));
  for (const { button, category, label } of monthButtons) {
    bindPopover(button, () => {
      const totals = months[dateKey(month).slice(0, 7)];
      const statistic = category === "total" ? totals?.other : totals?.[category];
      if (statistic) {
        const subtotalLabel = category === "total" ? "其他项目小计" : "本月合计";
        showPopover(button, `${monthTitle.textContent} · ${label}`,
          () => activityDetails(statistic, subtotalLabel), true);
      }
    });
  }
  document.addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch" || !popoverOwner || !(event.target instanceof Node)) return;
    if (popoverOwner.contains(event.target) || popover.contains(event.target)) cancelClose();
    else closeSoon();
  });
  calendar.addEventListener("scroll", hidePopover);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !resizer.cancel()) hidePopover();
  });
  document.addEventListener("pointerdown", (event) => {
    const target = event.target;
    if (target instanceof Node && !popover.contains(target) && !popoverOwner?.contains(target)) hidePopover();
  });
  renderMonth();
})();
