type CalendarAxis = "column" | "row" | "weekAverage";

interface CalendarSize {
  column: number | null;
  row: number;
  weekAverage: number;
}

interface CalendarSizeHistory {
  entries: CalendarSize[];
  index: number;
}

interface CalendarDrag {
  axis: CalendarAxis;
  index: number;
  handle: HTMLElement;
  pointerId: number;
  startPosition: number;
  startScroll: number;
  startSize: number;
  draft: CalendarSize;
}

class CalendarResizer {
  private static readonly bounds = { column: [40, 300], row: [80, 280], weekAverage: [80, 240] } as const;
  private static readonly defaultWeekAverageWidth = 104;
  private static readonly weekdays = ["一", "二", "三", "四", "五", "六", "日"];
  private static readonly storageKey = "life-stats:calendar-size-history";

  private readonly page: HTMLElement;
  private readonly sheet: HTMLElement;
  private readonly columnHandles: HTMLElement[];
  private readonly weekAverageHandle: HTMLElement;
  private readonly rowsLayer: HTMLElement;
  private history: CalendarSizeHistory;
  private weekCount = 0;
  private active: CalendarDrag | null = null;

  constructor(
    private readonly calendar: HTMLElement,
    private readonly onLayoutChange: () => void,
  ) {
    this.page = calendar.closest<HTMLElement>(".page")!;
    this.sheet = calendar.querySelector<HTMLElement>(".calendar-sheet")!;
    this.rowsLayer = document.getElementById("row-resizers")!;
    this.history = this.loadHistory() ?? {
      entries: [{
        column: this.readPreviousSize("column-width", "column"),
        row: this.readPreviousSize("row-height", "row") ?? 133,
        weekAverage: CalendarResizer.defaultWeekAverageWidth,
      }],
      index: 0,
    };
    this.columnHandles = CalendarResizer.weekdays.map((_, index) => this.createHandle("column", index));
    this.weekAverageHandle = this.createHandle("weekAverage", 0);
    document.getElementById("column-resizers")!.replaceChildren(...this.columnHandles, this.weekAverageHandle);
    window.addEventListener("resize", () => {
      if (!this.active) this.applyLayout();
    });
    document.addEventListener("keydown", (event) => this.handleHistoryShortcut(event));
  }

  get dragging(): boolean {
    return this.active !== null;
  }

  setWeeks(weekCount: number): void {
    this.cancel();
    if (this.weekCount !== weekCount) {
      this.weekCount = weekCount;
      this.rowsLayer.replaceChildren(
        ...Array.from({ length: weekCount }, (_, index) => this.createHandle("row", index)),
      );
    }
    this.applyLayout();
  }

  cancel(): boolean {
    if (!this.active) return false;
    this.finish(true);
    return true;
  }

  private get size(): CalendarSize {
    return this.active?.draft ?? this.history.entries[this.history.index];
  }

  private trackSize(axis: CalendarAxis): number {
    const fixed = this.size[axis];
    if (fixed !== null) return fixed;
    const reservedWidth = getComputedStyle(this.weekAverageHandle).display === "none"
      ? 0 : CalendarResizer.defaultWeekAverageWidth;
    const fitted = Math.floor((this.calendar.parentElement!.clientWidth - reservedWidth - 8) / 7);
    return Math.max(40, Math.min(210, fitted));
  }

  private validSize(value: unknown, axis: CalendarAxis): value is number {
    const [minimum, maximum] = CalendarResizer.bounds[axis];
    return typeof value === "number" && Number.isInteger(value) && value >= minimum && value <= maximum;
  }

  private readPreviousSize(key: string, axis: CalendarAxis): number | null {
    try {
      const raw = localStorage.getItem(`life-stats:${key}`);
      const value = raw === null ? null : Number(raw);
      return this.validSize(value, axis) ? value : null;
    } catch {
      return null;
    }
  }

  private loadHistory(): CalendarSizeHistory | null {
    try {
      const saved: CalendarSizeHistory | null = JSON.parse(
        localStorage.getItem(CalendarResizer.storageKey) ?? "null",
      );
      if (!saved || !Array.isArray(saved.entries) || !Number.isInteger(saved.index)
        || saved.index < 0 || saved.index >= saved.entries.length) return null;
      const valid = saved.entries.every((size) => size
        && this.validSize(size.row, "row")
        && (size.column === null || this.validSize(size.column, "column"))
        && (size.weekAverage === undefined || this.validSize(size.weekAverage, "weekAverage")));
      if (!valid) return null;
      return {
        entries: saved.entries.map((size) => ({
          ...size, weekAverage: size.weekAverage ?? CalendarResizer.defaultWeekAverageWidth,
        })),
        index: saved.index,
      };
    } catch {
      return null;
    }
  }

  private saveHistory(): void {
    try {
      localStorage.setItem(CalendarResizer.storageKey, JSON.stringify(this.history));
    } catch {
      // Local files may have browser storage disabled.
    }
  }

  private commit(size: CalendarSize): void {
    const entries = [...this.history.entries.slice(0, this.history.index + 1), size].slice(-50);
    this.history = { entries, index: entries.length - 1 };
    this.saveHistory();
    this.applyLayout();
  }

  private handleHistoryShortcut(event: KeyboardEvent): void {
    if (!event.metaKey || event.altKey || event.key.toLowerCase() !== "z") return;
    const target = event.target;
    if (target instanceof HTMLElement && target.closest("input, textarea, [contenteditable='true']")) return;

    if (this.cancel()) {
      event.preventDefault();
      return;
    }
    const next = this.history.index + (event.shiftKey ? 1 : -1);
    if (next < 0 || next >= this.history.entries.length) return;
    event.preventDefault();
    this.history.index = next;
    this.saveHistory();
    this.applyLayout();
  }

  private applyLayout(): void {
    const column = this.trackSize("column");
    const row = this.trackSize("row");
    const weekAverage = this.trackSize("weekAverage");
    const calendarWidth = 7 * column + 8;
    this.page.style.setProperty("--calendar-width", `${calendarWidth}px`);
    this.page.style.setProperty("--week-average-width-setting", `${weekAverage}px`);
    this.sheet.style.setProperty("--calendar-columns", `repeat(7, ${column}px)`);
    this.sheet.style.setProperty("--calendar-row-height", `${row}px`);
    for (const [index, handle] of this.columnHandles.entries()) {
      const offset = index === 6 ? 1.5 : 0.5;
      this.placeHandle(handle, "left", (index + 1) * (column + 1) - offset, column);
    }
    this.placeHandle(this.weekAverageHandle, "left", calendarWidth + weekAverage - 3, weekAverage);
    this.placeRowHandles();
    this.onLayoutChange();
  }

  private placeRowHandles(): void {
    const origin = this.rowsLayer.getBoundingClientRect().top;
    const weeks = this.calendar.querySelectorAll<HTMLElement>(".calendar-week");
    for (const [index, child] of Array.from(this.rowsLayer.children).entries()) {
      const week = weeks[index];
      if (!week) continue;
      const end = week.firstElementChild!.getBoundingClientRect().bottom;
      this.placeHandle(child as HTMLElement, "top", end - origin - 0.5, this.trackSize("row"));
    }
  }

  private placeHandle(handle: HTMLElement, property: "left" | "top", position: number, size: number): void {
    handle.style[property] = `${position}px`;
    handle.setAttribute("aria-valuenow", String(size));
    handle.setAttribute("aria-valuetext", `${size} 像素`);
  }

  private createHandle(axis: CalendarAxis, index: number): HTMLElement {
    const handle = document.createElement("div");
    const horizontal = axis !== "row";
    const [minimum, maximum] = CalendarResizer.bounds[axis];
    handle.className = horizontal ? "resize-handle column-resizer" : "resize-handle row-resizer";
    if (axis === "weekAverage") handle.classList.add("week-average-resizer");
    handle.dataset.index = String(index);
    handle.tabIndex = 0;
    handle.setAttribute("role", "separator");
    handle.setAttribute("aria-orientation", horizontal ? "vertical" : "horizontal");
    handle.setAttribute("aria-controls", "month-grid");
    const labels = {
      column: `统一列宽，星期${CalendarResizer.weekdays[index]}右侧`,
      row: `统一行高，第 ${index + 1} 周下方`,
      weekAverage: "调整周内日均栏宽度",
    };
    handle.setAttribute("aria-label", labels[axis]);
    handle.setAttribute("aria-valuemin", String(minimum));
    handle.setAttribute("aria-valuemax", String(maximum));

    handle.addEventListener("pointerdown", (event) => this.start(event, axis, index, handle));
    handle.addEventListener("pointermove", (event) => this.move(event));
    handle.addEventListener("pointerup", (event) => {
      if (this.active?.pointerId === event.pointerId) this.finish(false);
    });
    const cancelPointer = (event: PointerEvent) => {
      if (this.active?.pointerId === event.pointerId) this.finish(true);
    };
    handle.addEventListener("pointercancel", cancelPointer);
    handle.addEventListener("lostpointercapture", cancelPointer);
    handle.addEventListener("keydown", (event) => {
      if (this.active || event.metaKey || event.altKey || event.ctrlKey) return;
      const increase = horizontal ? "ArrowRight" : "ArrowDown";
      const decrease = horizontal ? "ArrowLeft" : "ArrowUp";
      if (event.key !== increase && event.key !== decrease) return;
      event.preventDefault();
      const start = this.trackSize(axis);
      const step = event.shiftKey ? 10 : 1;
      const size = this.clamp(axis, start + (event.key === increase ? step : -step));
      if (size !== start) this.commit({ ...this.size, [axis]: size });
    });
    return handle;
  }

  private scrollPosition(axis: CalendarAxis): number {
    return axis === "row" ? window.scrollY : this.calendar.scrollLeft;
  }

  private clamp(axis: CalendarAxis, size: number): number {
    const [minimum, maximum] = CalendarResizer.bounds[axis];
    return Math.max(minimum, Math.min(maximum, Math.round(size)));
  }

  private start(event: PointerEvent, axis: CalendarAxis, index: number, handle: HTMLElement): void {
    if (!event.isPrimary || event.button !== 0 || this.active) return;
    const horizontal = axis !== "row";
    this.active = {
      axis, index, handle, pointerId: event.pointerId,
      startPosition: horizontal ? event.clientX : event.clientY,
      startScroll: this.scrollPosition(axis),
      startSize: this.trackSize(axis),
      draft: { ...this.size },
    };
    if (horizontal) {
      // Keep the calendar's left edge fixed until the drag ends and centering resumes.
      const origin = this.calendar.getBoundingClientRect().left
        - this.calendar.parentElement!.getBoundingClientRect().left;
      this.calendar.style.setProperty("--resize-origin", `${origin}px`);
    }
    this.calendar.dataset.resizing = horizontal ? "column" : "row";
    handle.setAttribute("data-dragging", "");
    handle.setPointerCapture(event.pointerId);
    handle.focus({ preventScroll: true });
    event.preventDefault();
    this.onLayoutChange();
  }

  private move(event: PointerEvent): void {
    const drag = this.active;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const position = drag.axis === "row" ? event.clientY : event.clientX;
    const scroll = this.scrollPosition(drag.axis) - drag.startScroll;
    // The divider moves by the sum of the size changes in all preceding tracks.
    const difference = (position - drag.startPosition + scroll) / (drag.index + 1);
    const size = this.clamp(drag.axis, drag.startSize + difference);
    if (this.trackSize(drag.axis) === size) return;
    drag.draft[drag.axis] = size;
    this.applyLayout();
  }

  private finish(cancelled: boolean): void {
    const drag = this.active!;
    this.active = null;
    const { axis, handle, pointerId, startSize, draft } = drag;
    handle.removeAttribute("data-dragging");
    delete this.calendar.dataset.resizing;
    this.calendar.style.removeProperty("--resize-origin");
    if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
    if (!cancelled && draft[axis] !== null && draft[axis] !== startSize) {
      this.commit(draft);
    } else {
      this.applyLayout();
    }
  }
}
