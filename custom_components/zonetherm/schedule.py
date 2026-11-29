"""30-minute weekly Comfort/Eco schedule parsing, formatting, and evaluation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
import re
from typing import Any

SLOTS_PER_DAY = 48
WEEKDAY_KEYS: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

DEFAULT_WEEKLY_SCHEDULE: dict[str, list[str]] = {
    "mon": ["06:00-08:30", "16:00-22:00"],
    "tue": ["06:00-08:30", "16:00-22:00"],
    "wed": ["06:00-08:30", "16:00-22:00"],
    "thu": ["06:00-08:30", "16:00-22:00"],
    "fri": ["06:00-08:30", "16:00-22:00"],
    "sat": ["07:30-22:30"],
    "sun": ["07:30-22:00"],
}

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def _time_to_slot(raw: str, *, allow_end_of_day: bool = False) -> int:
    """Convert HH:MM (on 30-min boundary) to slot index 0..48."""
    match = _TIME_RE.match(raw.strip())
    if match is None:
        raise ValueError(f"Invalid time '{raw}' (expected HH:MM)")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if minute not in (0, 30):
        raise ValueError(f"Time '{raw}' must align to 30-minute boundaries (:00 or :30)")
    if hour == 24 and minute == 0 and allow_end_of_day:
        return SLOTS_PER_DAY
    if not (0 <= hour <= 23):
        raise ValueError(f"Hour out of range in '{raw}'")
    return hour * 2 + (1 if minute == 30 else 0)


def _slot_to_time(slot: int) -> str:
    """Format slot index 0..48 as HH:MM."""
    if slot == SLOTS_PER_DAY:
        return "24:00"
    hour, half = divmod(max(0, min(SLOTS_PER_DAY, slot)), 2)
    return f"{hour:02d}:{30 if half else 0:02d}"


def slots_to_ranges(slots: Sequence[bool] | Sequence[int]) -> list[str]:
    """Merge a 48-slot Comfort bitmap into sorted HH:MM-HH:MM range strings."""
    ranges: list[str] = []
    start: int | None = None
    for idx in range(SLOTS_PER_DAY):
        active = bool(slots[idx]) if idx < len(slots) else False
        if active and start is None:
            start = idx
        elif not active and start is not None:
            ranges.append(f"{_slot_to_time(start)}-{_slot_to_time(idx)}")
            start = None
    if start is not None:
        ranges.append(f"{_slot_to_time(start)}-{_slot_to_time(SLOTS_PER_DAY)}")
    return ranges


def ranges_to_slots(ranges: Sequence[str] | None) -> list[bool]:
    """Expand normalized HH:MM-HH:MM ranges into a 48-element Comfort boolean list."""
    slots = [False] * SLOTS_PER_DAY
    if not ranges:
        return slots
    for item in ranges:
        text = str(item).replace("–", "-").replace("—", "-").strip()
        if not text or "-" not in text:
            raise ValueError(f"Invalid range '{item}' (expected HH:MM-HH:MM)")
        start_raw, end_raw = text.split("-", 1)
        start_slot = _time_to_slot(start_raw, allow_end_of_day=False)
        end_slot = _time_to_slot(end_raw, allow_end_of_day=True)
        if end_slot <= start_slot:
            raise ValueError(f"End time must be after start time in '{item}'")
        for idx in range(start_slot, end_slot):
            slots[idx] = True
    return slots


def parse_day_ranges(raw: str | Sequence[str] | None) -> list[str]:
    """Parse and canonicalize one day's Comfort ranges from text or list."""
    if raw is None:
        return []
    if isinstance(raw, str):
        tokens = [t.strip() for t in re.split(r"[,;\n]+", raw) if t.strip()]
    else:
        tokens = [str(t).strip() for t in raw if str(t).strip()]
    if not tokens:
        return []
    return slots_to_ranges(ranges_to_slots(tokens))


def format_day_ranges(ranges: Sequence[str] | None) -> str:
    """Format canonical ranges for text form inputs."""
    if not ranges:
        return ""
    return ", ".join(ranges)


def default_weekly_schedule() -> dict[str, list[str]]:
    """Return a deep copy of the default weekly schedule."""
    return {day: list(DEFAULT_WEEKLY_SCHEDULE[day]) for day in WEEKDAY_KEYS}


def normalize_weekly_schedule(raw: Mapping[str, Any] | None) -> dict[str, list[str]]:
    """Normalize a weekly schedule dictionary across all 7 weekday keys."""
    if raw is None:
        return default_weekly_schedule()
    normalized: dict[str, list[str]] = {}
    for day in WEEKDAY_KEYS:
        day_val = raw.get(day)
        if isinstance(day_val, (list, tuple)) and len(day_val) == SLOTS_PER_DAY and all(
            isinstance(v, (bool, int)) for v in day_val
        ):
            normalized[day] = slots_to_ranges(day_val)
        else:
            normalized[day] = parse_day_ranges(day_val)
    return normalized


def is_comfort_at(
    schedule: Mapping[str, Sequence[str]] | None, local_dt: datetime
) -> bool:
    """Return True if Comfort mode is active at the given local datetime."""
    day_key = WEEKDAY_KEYS[local_dt.weekday()]
    day_ranges = (schedule or DEFAULT_WEEKLY_SCHEDULE).get(day_key, [])
    slot = local_dt.hour * 2 + (1 if local_dt.minute >= 30 else 0)
    return ranges_to_slots(day_ranges)[slot]
