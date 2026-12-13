"""Volunteer categories, day time slots, and shift assignments for the weekly calendar."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TypedDict


class VolunteerCategory(TypedDict):
    id: int
    name: str


class SlotRequirement(TypedDict):
    category_id: int
    needed: int


class DayTimeSlot(TypedDict, total=False):
    id: int
    week_start: str  # ISO date (Monday)
    day_index: int  # 0=Mon … 6=Sun
    start_time: str  # HH:MM
    end_time: str
    requirements: list[SlotRequirement]
    title: str  # optional display name (event, shift label)
    highlight_event: bool  # special event / holiday styling


class VolunteerShift(TypedDict):
    id: int
    week_start: str
    day_index: int
    slot_id: int
    category_id: int
    name: str
    start_time: str
    end_time: str
    role: str  # legacy; kept for older session data


WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
HOURS_12 = list(range(1, 13))
MINUTES = [0, 15, 30, 45]
PERIOD_CHOICES = ["AM", "PM"]


def parse_12h_time(hour12: int, minute: int, am_pm: str) -> time:
    if hour12 < 1 or hour12 > 12:
        raise ValueError("Hour must be between 1 and 12.")
    period = am_pm.strip().upper()
    if period not in PERIOD_CHOICES:
        raise ValueError("Choose AM or PM.")
    if hour12 == 12:
        hour24 = 0 if period == "AM" else 12
    else:
        hour24 = hour12 if period == "AM" else hour12 + 12
    return time(hour24, minute)


def time_to_minutes(hhmm: str) -> int:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return hour * 60 + minute


def format_time_display(hhmm: str) -> str:
    """Convert stored 24h HH:MM to 12h display."""
    parsed = datetime.strptime(hhmm, "%H:%M")
    text = parsed.strftime("%I:%M %p")
    if text.startswith("0"):
        text = text[1:]
    return text


def format_shift_range(start_hhmm: str, end_hhmm: str) -> str:
    return f"{format_time_display(start_hhmm)} – {format_time_display(end_hhmm)}"


def slot_title(slot: DayTimeSlot) -> str:
    return str(slot.get("title") or "").strip()


def slot_is_highlighted(slot: DayTimeSlot) -> bool:
    return bool(slot.get("highlight_event"))


def slot_when_label(slot: DayTimeSlot) -> str:
    """Label for dropdowns: optional name plus time range."""
    when = format_shift_range(slot["start_time"], slot["end_time"])
    name = slot_title(slot)
    if name:
        return f"{name} · {when}"
    return when


def is_am_block(hhmm: str) -> bool:
    hour = int(hhmm.split(":")[0])
    return hour < 12


def monday_of(value: date) -> date:
    return value - timedelta(days=value.weekday())


def week_label(week_start: date) -> str:
    end = week_start + timedelta(days=6)
    if week_start.year == end.year:
        return f"{week_start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}"
    return f"{week_start.strftime('%b %d, %Y')} – {end.strftime('%b %d, %Y')}"


def next_id(items: list[dict], key: str = "id") -> int:
    if not items:
        return 1
    return max(int(item[key]) for item in items) + 1


def category_by_id(categories: list[VolunteerCategory], category_id: int) -> VolunteerCategory | None:
    for cat in categories:
        if cat["id"] == category_id:
            return cat
    return None


def category_name(categories: list[VolunteerCategory], category_id: int) -> str:
    cat = category_by_id(categories, category_id)
    return cat["name"] if cat else "Unknown"


def add_category(categories: list[VolunteerCategory], name: str) -> list[VolunteerCategory]:
    label = name.strip()
    if not label:
        raise ValueError("Enter a category name.")
    if any(c["name"].casefold() == label.casefold() for c in categories):
        raise ValueError("That category already exists.")
    entry: VolunteerCategory = {"id": next_id(categories), "name": label}
    return [*categories, entry]


def remove_category(categories: list[VolunteerCategory], category_id: int) -> list[VolunteerCategory]:
    return [c for c in categories if c["id"] != category_id]


def category_in_use(category_id: int, slots: list[DayTimeSlot], shifts: list[VolunteerShift]) -> bool:
    for slot in slots:
        if any(req["category_id"] == category_id for req in slot.get("requirements") or []):
            return True
    return any(s.get("category_id") == category_id for s in shifts)


def slots_for_week(slots: list[DayTimeSlot], week_start: date) -> list[DayTimeSlot]:
    key = week_start.isoformat()
    return [s for s in slots if s["week_start"] == key]


def slots_for_day(slots: list[DayTimeSlot], week_start: date, day_index: int) -> list[DayTimeSlot]:
    return sorted(
        [s for s in slots_for_week(slots, week_start) if s["day_index"] == day_index],
        key=lambda s: s["start_time"],
    )


def scheduled_day_names(slots: list[DayTimeSlot], week_start: date) -> list[str]:
    """Weekday names (Mon–Sun) that have at least one time slot this week."""
    indices = sorted({int(s["day_index"]) for s in slots_for_week(slots, week_start)})
    return [WEEKDAY_NAMES[i] for i in indices if 0 <= i < len(WEEKDAY_NAMES)]


def slot_by_id(slots: list[DayTimeSlot], slot_id: int) -> DayTimeSlot | None:
    for slot in slots:
        if slot["id"] == slot_id:
            return slot
    return None


def add_time_slot(
    slots: list[DayTimeSlot],
    *,
    week_start: date,
    day_index: int,
    start_time: time,
    end_time: time,
    requirements: list[SlotRequirement],
    title: str = "",
    highlight_event: bool = False,
) -> list[DayTimeSlot]:
    if end_time <= start_time:
        raise ValueError("End time must be after start time.")
    cleaned: list[SlotRequirement] = []
    for req in requirements:
        needed = int(req["needed"])
        if needed < 1:
            continue
        cleaned.append({"category_id": int(req["category_id"]), "needed": needed})
    if not cleaned:
        raise ValueError("Add at least one category with volunteers needed (1 or more).")
    entry: DayTimeSlot = {
        "id": next_id(slots),
        "week_start": week_start.isoformat(),
        "day_index": day_index,
        "start_time": start_time.strftime("%H:%M"),
        "end_time": end_time.strftime("%H:%M"),
        "requirements": cleaned,
        "title": title.strip(),
        "highlight_event": bool(highlight_event),
    }
    return [*slots, entry]


def update_time_slot_details(
    slots: list[DayTimeSlot],
    slot_id: int,
    *,
    title: str,
    highlight_event: bool,
) -> list[DayTimeSlot]:
    updated: list[DayTimeSlot] = []
    for slot in slots:
        if int(slot["id"]) != int(slot_id):
            updated.append(slot)
            continue
        copy: DayTimeSlot = dict(slot)
        copy["title"] = title.strip()
        copy["highlight_event"] = bool(highlight_event)
        updated.append(copy)
    return updated


def remove_time_slot(slots: list[DayTimeSlot], slot_id: int) -> list[DayTimeSlot]:
    return [s for s in slots if s["id"] != slot_id]


def shifts_for_week(shifts: list[VolunteerShift], week_start: date) -> list[VolunteerShift]:
    key = week_start.isoformat()
    return [s for s in shifts if s["week_start"] == key]


def shifts_for_slot(shifts: list[VolunteerShift], slot_id: int) -> list[VolunteerShift]:
    return [s for s in shifts if s.get("slot_id") == slot_id]


def count_assigned(
    shifts: list[VolunteerShift], *, slot_id: int, category_id: int, week_start: date
) -> int:
    key = week_start.isoformat()
    return sum(
        1
        for s in shifts
        if s["week_start"] == key
        and s.get("slot_id") == slot_id
        and s.get("category_id") == category_id
    )


def requirement_for_slot(slot: DayTimeSlot, category_id: int) -> int:
    for req in slot.get("requirements") or []:
        if req["category_id"] == category_id:
            return int(req["needed"])
    return 0


def add_shift(
    shifts: list[VolunteerShift],
    slots: list[DayTimeSlot],
    categories: list[VolunteerCategory],
    *,
    week_start: date,
    day_index: int,
    slot_id: int,
    category_id: int,
    name: str,
) -> list[VolunteerShift]:
    slot = slot_by_id(slots, slot_id)
    if slot is None:
        raise ValueError("Choose a valid time slot.")
    if slot["week_start"] != week_start.isoformat() or slot["day_index"] != day_index:
        raise ValueError("That slot does not match the selected day.")
    if category_by_id(categories, category_id) is None:
        raise ValueError("Choose a valid category.")
    needed = requirement_for_slot(slot, category_id)
    if needed < 1:
        raise ValueError("That category is not needed for this time slot.")
    filled = count_assigned(
        shifts, slot_id=slot_id, category_id=category_id, week_start=week_start
    )
    if filled >= needed:
        raise ValueError("This slot already has enough volunteers for that category.")
    entry: VolunteerShift = {
        "id": next_id(shifts),
        "week_start": week_start.isoformat(),
        "day_index": day_index,
        "slot_id": slot_id,
        "category_id": category_id,
        "name": name.strip(),
        "start_time": slot["start_time"],
        "end_time": slot["end_time"],
        "role": category_name(categories, category_id),
    }
    return [*shifts, entry]


def remove_shift(shifts: list[VolunteerShift], shift_id: int) -> list[VolunteerShift]:
    return [s for s in shifts if s["id"] != shift_id]


def remove_shifts_for_slot(shifts: list[VolunteerShift], slot_id: int) -> list[VolunteerShift]:
    return [s for s in shifts if s.get("slot_id") != slot_id]
