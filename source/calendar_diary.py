import json
import re
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict

DIARY_NAME = re.compile(r"calendar-(\d{4}-\d{2})\.json")


class DiaryText(TypedDict):
    content: str
    highlights: list["DiaryRange"]


class DiaryRange(TypedDict):
    start: int
    end: int


class DiaryConflict(ValueError):
    pass


def diary_text(record: object) -> DiaryText:
    if not isinstance(record, dict) or not isinstance(record.get("content"), str):
        raise ValueError("文字提炼必须是文本。")
    content = record["content"]
    highlights = record.get("highlights", [])
    if not isinstance(highlights, list):
        raise ValueError("红色标记必须是列表。")

    # Browser selection positions count UTF-16 code units, including both halves of an emoji.
    offsets = {0}
    position = 0
    for character in content:
        position += 2 if ord(character) > 0xFFFF else 1
        offsets.add(position)
    for span in highlights:
        if not valid_range(span, offsets) or span["start"] == span["end"]:
            raise ValueError("红色标记超出文字范围。")
    return {
        "content": content,
        "highlights": highlights,
    }


def valid_range(span: object, offsets: set[int]) -> bool:
    return (
        isinstance(span, dict)
        and type(span.get("start")) is int
        and type(span.get("end")) is int
        and span["start"] in offsets
        and span["end"] in offsets
        and span["start"] <= span["end"]
    )


def read_diary_rows(path: Path, month: str) -> dict[str, dict]:
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(records, list):
        raise ValueError(f"{path.name} must contain an array of diary entries")

    rows = {}
    for index, record in enumerate(records, 1):
        if not isinstance(record, dict) or not isinstance(record.get("date"), str):
            raise ValueError(f"{path.name}, entry {index}: expected a date string")
        diary_text(record)
        raw_date = record["date"]
        day = date.fromisoformat(f"{month[:4]}-{raw_date}" if len(raw_date) == 5 else raw_date).isoformat()
        if day[:7] != month or day in rows:
            raise ValueError(f"{path.name}, entry {index}: {day} is outside the month or duplicated")
        rows[day] = record
    return rows


def read_diary(data_dir: Path) -> dict[str, DiaryText]:
    notes = {}
    for path in sorted(data_dir.glob("calendar-*.json")):
        match = DIARY_NAME.fullmatch(path.name)
        if match is None:
            continue
        for day, record in read_diary_rows(path, match[1]).items():
            text = diary_text(record)
            if text["content"]:
                notes[day] = text
    return notes


def save_diary(data_dir: Path, day: date, text: DiaryText, original: DiaryText) -> None:
    day_key = day.isoformat()
    month = day_key[:7]
    path = data_dir / f"calendar-{month}.json"
    rows = read_diary_rows(path, month)
    existing = rows.get(day_key, {"date": day_key[5:], "content": ""})
    text = diary_text(text)
    original = diary_text(original)
    if diary_text(existing) != original:
        raise DiaryConflict("当天记录有新改动。请先复制当前草稿，再刷新查看最新版本。")
    if text == original:
        return
    record = {**existing, "content": text["content"]}
    if text["highlights"]:
        record["highlights"] = text["highlights"]
    else:
        record.pop("highlights", None)
    rows[day_key] = record

    entries = ",\n".join("  " + json.dumps(rows[key], ensure_ascii=False) for key in sorted(rows))
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=data_dir, delete=False)
    staged = Path(temporary.name)
    try:
        with temporary:
            temporary.write(f"[\n{entries}\n]\n")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
