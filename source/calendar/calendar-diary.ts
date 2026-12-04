interface DiarySpan {
  start: number;
  end: number;
}

interface CalendarDiaryText {
  content: string;
  highlights: DiarySpan[];
}

interface DiarySurface {
  cell: HTMLElement;
  text: HTMLElement;
  toolbar: HTMLElement;
  status: HTMLElement;
}

interface DiaryState {
  key: string;
  saved: CalendarDiaryText;
  draft: CalendarDiaryText;
  surface: DiarySurface | null;
  saving: boolean;
}

function diaryElement<K extends keyof HTMLElementTagNameMap>(
  tag: K, className: string, text = "",
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

function renderDiaryText(target: HTMLElement, record: CalendarDiaryText): void {
  const ranges = record.highlights;
  const boundaries = [...new Set([0, record.content.length, ...ranges.flatMap(({ start, end }) => [start, end])])]
    .sort((left, right) => left - right);
  const fragment = document.createDocumentFragment();
  for (let index = 1; index < boundaries.length; index++) {
    const start = boundaries[index - 1];
    const end = boundaries[index];
    const text = record.content.slice(start, end);
    const highlight = ranges.some((range) => range.start <= start && range.end >= end);
    fragment.append(highlight ? diaryElement("span", "diary-highlight", text) : text);
  }
  target.replaceChildren(fragment);
}

function diaryTextChange(before: string, after: string): [number, number, number] {
  let start = 0;
  while (start < before.length && start < after.length && before[start] === after[start]) start++;
  let oldEnd = before.length;
  let newEnd = after.length;
  while (oldEnd > start && newEnd > start && before[oldEnd - 1] === after[newEnd - 1]) {
    oldEnd--;
    newEnd--;
  }
  return [start, oldEnd, newEnd];
}

function remapDiarySpan(span: DiarySpan, change: [number, number, number]): DiarySpan {
  const [start, oldEnd, newEnd] = change;
  const shift = newEnd - oldEnd;
  if (span.end <= start) return span;
  if (span.start >= oldEnd) return { start: span.start + shift, end: span.end + shift };
  return { start: Math.min(span.start, start), end: span.end > oldEnd ? span.end + shift : newEnd };
}

class CalendarDiaryEditor {
  private readonly states = new Map<string, DiaryState>();
  private active: DiaryState | null = null;

  constructor(
    private readonly onSaved: (key: string, text: CalendarDiaryText) => void,
    private readonly onLayoutChange: () => void,
  ) {
    document.addEventListener("selectionchange", () => this.updateToolbar());
  }

  mount(cell: HTMLElement, body: HTMLElement, key: string, title: string,
    record: CalendarDiaryText, placeholder: string): void {
    let state = this.states.get(key);
    if (!state) {
      const { content, highlights } = record;
      const text = { content, highlights };
      state = { key, saved: text, draft: text, surface: null, saving: false };
      this.states.set(key, state);
    }
    const entry = state;
    const text = diaryElement("div", "excerpt diary-content");
    text.contentEditable = "plaintext-only";
    text.dataset.placeholder = placeholder;
    text.setAttribute("role", "textbox");
    text.setAttribute("aria-label", `${title}文字提炼`);
    text.setAttribute("aria-multiline", "true");
    const toolbar = diaryElement("div", "diary-toolbar");
    toolbar.hidden = true;
    toolbar.setAttribute("role", "group");
    toolbar.setAttribute("aria-label", "选中文字");
    const status = diaryElement("p", "diary-save-status");
    status.hidden = true;
    status.setAttribute("role", "status");
    body.append(text);
    cell.append(toolbar, status);
    entry.surface = { cell, text, toolbar, status };
    this.draw(entry);

    const highlight = this.button("红色加粗");
    // Preserve the text selection while toggling its formatting.
    highlight.addEventListener("pointerdown", (event) => event.preventDefault());
    highlight.addEventListener("click", () => {
      const selection = this.selection(entry);
      if (selection) this.toggleHighlight(entry, selection);
    });
    toolbar.append(highlight);

    text.addEventListener("focus", () => {
      this.active = entry;
      cell.classList.add("editing");
      text.style.removeProperty("-webkit-line-clamp");
      this.onLayoutChange();
    });
    text.addEventListener("input", (event) => {
      if (!(event as InputEvent).isComposing) this.capture(entry);
    });
    text.addEventListener("compositionend", () => this.capture(entry));
    text.addEventListener("blur", () => {
      this.capture(entry);
      cell.classList.remove("editing");
      toolbar.hidden = true;
      if (this.active === entry) this.active = null;
      this.draw(entry);
      this.onLayoutChange();
      void this.save(entry);
    });
  }

  finishEditing(): void {
    if (this.active) {
      this.capture(this.active);
      void this.save(this.active);
      this.active = null;
    }
  }

  private button(label: string): HTMLButtonElement {
    const button = diaryElement("button", "", label);
    button.type = "button";
    return button;
  }

  private capture(state: DiaryState): void {
    const content = state.surface?.text.innerText ?? state.draft.content;
    if (content === state.draft.content) return;
    const change = diaryTextChange(state.draft.content, content);
    state.draft = {
      ...state.draft,
      content,
      highlights: state.draft.highlights.map((span) => remapDiarySpan(span, change)).filter(
        ({ start, end }) => start < end,
      ),
    };
  }

  private draw(state: DiaryState): void {
    const surface = state.surface;
    if (!surface) return;
    renderDiaryText(surface.text, state.draft);
  }

  private offsetAt(editor: HTMLElement, node: Node, offset: number): number {
    const prefix = document.createRange();
    prefix.setStart(editor, 0);
    prefix.setEnd(node, offset);
    // innerText gives the same newline count for native paragraphs as the editable field does.
    const measurement = document.createElement("div");
    measurement.style.cssText = "position:fixed;left:-10000px;top:0;white-space:pre-wrap;opacity:0";
    measurement.append(prefix.cloneContents());
    document.body.append(measurement);
    const length = measurement.innerText.length;
    measurement.remove();
    return length;
  }

  private selection(state: DiaryState): DiarySpan | null {
    const editor = state.surface?.text;
    const selection = window.getSelection();
    if (!editor || !selection || selection.isCollapsed || selection.rangeCount !== 1) return null;
    const range = selection.getRangeAt(0);
    if (!editor.contains(range.startContainer) || !editor.contains(range.endContainer)) return null;
    const start = this.offsetAt(editor, range.startContainer, range.startOffset);
    const end = this.offsetAt(editor, range.endContainer, range.endOffset);
    return start < end && end <= state.draft.content.length ? { start, end } : null;
  }

  private updateToolbar(): void {
    const active = this.active;
    if (active?.surface) active.surface.toolbar.hidden = this.selection(active) === null;
  }

  private restoreSelection(editor: HTMLElement, span: DiarySpan): void {
    const range = document.createRange();
    const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
    let current = 0;
    let startFound = false;
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const end = current + (node.textContent?.length ?? 0);
      if (!startFound && span.start <= end) {
        range.setStart(node, span.start - current);
        startFound = true;
      }
      if (span.end <= end) {
        range.setEnd(node, span.end - current);
        const selection = window.getSelection()!;
        selection.removeAllRanges();
        selection.addRange(range);
        return;
      }
      current = end;
    }
  }

  private toggleHighlight(state: DiaryState, selection: DiarySpan): void {
    const spans = state.draft.highlights;
    if (spans.some(({ start, end }) => start <= selection.start && end >= selection.end)) {
      const highlights = spans.flatMap(({ start, end }) => {
        if (end <= selection.start || start >= selection.end) return [{ start, end }];
        const remainder = [];
        if (start < selection.start) remainder.push({ start, end: selection.start });
        if (end > selection.end) remainder.push({ start: selection.end, end });
        return remainder;
      });
      state.draft = { ...state.draft, highlights };
    } else {
      const merged: DiarySpan[] = [];
      for (const span of [...spans, selection].sort((first, second) => first.start - second.start)) {
        const last = merged.at(-1);
        if (last && span.start <= last.end) last.end = Math.max(last.end, span.end);
        else merged.push({ ...span });
      }
      state.draft = { ...state.draft, highlights: merged };
    }
    this.draw(state);
    this.restoreSelection(state.surface!.text, selection);
    void this.save(state);
  }

  private async save(state: DiaryState): Promise<void> {
    if (state.saving) return;
    state.saving = true;
    try {
      while (JSON.stringify(state.draft) !== JSON.stringify(state.saved)) {
        const { content, highlights } = state.draft;
        const text = { content, highlights };
        const status = state.surface?.status;
        if (status) status.hidden = true;
        const response = await fetch("/api/diary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ date: state.key, original: state.saved, ...text }),
        });
        const result = await response.json() as CalendarDiaryText & { error?: string };
        if (!response.ok) throw new Error(result.error ?? "保存失败。");
        state.saved = { content: result.content, highlights: result.highlights };
        if (JSON.stringify(state.draft) === JSON.stringify(text)) state.draft = state.saved;
        this.onSaved(state.key, state.saved);
      }
    } catch (error) {
      const status = state.surface?.status;
      if (status) {
        status.textContent = error instanceof Error ? error.message : "保存失败。";
        status.hidden = false;
      }
    } finally {
      state.saving = false;
    }
  }
}
