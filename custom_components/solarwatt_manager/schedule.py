"""Translate a complete HEMS schedule into the dashboard's seven-day format."""

from hashlib import sha256
import json
import re
from typing import Any

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PROFILES = {"battery": "battery", "evstation": "wallbox", "plug": "plug"}
_MODES = {
    "battery": ("BATTERY_CHARGE", "BATTERY_HOLD_CURRENT_SOC"),
    "wallbox": ("ON",),
    "plug": ("ON",),
}
_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_FIELDS = {"start", "end", "mode"}


class ScheduleError(ValueError):
    """Validation or readback failure with a translation key."""

    def __init__(self, key: str, *, line: int | None = None) -> None:
        super().__init__(key)
        self.line = line


_DE_DAYS = ("mo", "di", "mi", "do", "fr", "sa", "so")
_DAY_NAMES = {
    alias: day for day, short in zip(DAYS, _DE_DAYS, strict=True)
    for alias in (short, day[:3], day)
}
_BATTERY_ACTIONS = {
    "laden": "BATTERY_CHARGE", "charge": "BATTERY_CHARGE",
    "halten": "BATTERY_HOLD_CURRENT_SOC", "hold": "BATTERY_HOLD_CURRENT_SOC",
}


def format_schedule_text(days: dict[str, list[dict[str, str]]], language: str) -> str:
    """Format validated windows using the text action's German or English grammar."""
    labels = _DE_DAYS if language == "de" else tuple(day[:3] for day in DAYS)
    actions = {
        "ON": "",
        "BATTERY_CHARGE": " Laden" if language == "de" else " charge",
        "BATTERY_HOLD_CURRENT_SOC": " Halten" if language == "de" else " hold",
    }
    lines = []
    first = 0
    while first < len(DAYS):
        slots = days[DAYS[first]]
        last = first
        while last + 1 < len(DAYS) and days[DAYS[last + 1]] == slots:
            last += 1
        target = labels[first].title()
        if first != last:
            target += f"–{labels[last].title()}"
        for slot in slots:
            lines.append(f"{target} {slot['start']}–{slot['end']}{actions[slot['mode']]}")
        first = last + 1
    return "\n".join(lines)


def parse_schedule_text(text: str, profile: str) -> dict[str, list[dict[str, str]]]:
    """Parse one time window or explicit clear per line, preserving omitted days."""
    changes: dict[str, list[dict[str, str]]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        parts = re.sub(r"\s*([,-])\s*", r"\1", line.lower().replace("–", "-")).split()
        try:
            target, interval, *actions = parts
            days: list[str] = []
            for group in target.removesuffix(":").split(","):
                first, _, last = group.partition("-")
                start = DAYS.index(_DAY_NAMES[first])
                end = DAYS.index(_DAY_NAMES[last]) if "-" in group else start
                if end < start:
                    raise ValueError
                days.extend(DAYS[start:end + 1])
            if len(set(days)) != len(days):
                raise ValueError
            if interval in ("löschen", "clear") and not actions:
                for day in days:
                    if day in changes:
                        raise ValueError
                    changes[day] = []
                continue
            begin, finish = interval.split("-")
            if profile == "battery" and len(actions) == 1:
                mode = _BATTERY_ACTIONS[actions[0]]
            elif profile in ("wallbox", "plug") and actions in ([], ["ein"], ["on"]):
                mode = "ON"
            else:
                raise ValueError
            slot = {"start": begin, "end": finish, "mode": mode}
            _slots([slot], profile, portal=False)
            for day in days:
                if day in changes and not changes[day]:
                    raise ValueError
                slots = changes.setdefault(day, [])
                if any(begin < other["end"] and finish > other["start"] for other in slots):
                    raise ValueError
                slots.append(slot)
        except (KeyError, ValueError) as err:
            raise ScheduleError("schedule_text_invalid", line=number) from err
    if not changes:
        raise ScheduleError("schedule_text_invalid", line=1)
    return changes


def _slots(
    slots: Any, profile: str, *, portal: bool,
) -> tuple[list[dict[str, str]], bool, bool]:
    """Validate slots and report editability and overlapping portal entries."""
    if not isinstance(slots, list) or profile not in _MODES:
        raise ScheduleError("schedule_invalid")
    editable = True
    result = []
    for slot in slots:
        if not isinstance(slot, dict) or not _FIELDS.issubset(slot):
            raise ScheduleError("schedule_invalid")
        if portal:
            # The portal can omit the creation flag on existing ON windows.
            plain_on = profile in ("plug", "wallbox") and slot["mode"] == "ON"
            if slot.get("isUserSchedule", plain_on) is not True or slot.keys() - _FIELDS - {"isUserSchedule"}:
                editable = False
        elif slot.keys() != _FIELDS:
            raise ScheduleError("schedule_invalid")
        start, end, mode = slot["start"], slot["end"], slot["mode"]
        if (
            not isinstance(start, str) or not _TIME.fullmatch(start)
            or not isinstance(end, str) or (end != "24:00" and not _TIME.fullmatch(end))
            or start >= end or mode not in _MODES[profile]
        ):
            raise ScheduleError("schedule_invalid")
        result.append({"start": start, "end": end, "mode": mode})
    result.sort(key=lambda slot: (slot["start"], slot["end"]))
    overlap = False
    for a, b in zip(result, result[1:]):
        if a["end"] <= b["start"]:
            continue
        # The battery API can return both the previous and the new end time.
        # Keep both for inspection and explicit repair, never merge or resend them.
        if not (
            portal and profile == "battery" and editable
            and a["start"] == b["start"] and a["mode"] == b["mode"] and a["end"] != b["end"]
        ):
            raise ScheduleError("schedule_invalid")
        overlap = True
    return result, editable, overlap


def _portal_slots(slots: Any) -> list[dict[str, Any]]:
    """Collapse exact repeats from the portal, including the ownership flag and all metadata."""
    if not isinstance(slots, list):
        raise ScheduleError("schedule_invalid")
    if len(slots) < 2:
        return slots
    # Compare JSON types strictly (e.g. true and 1 differ) regardless of key order.
    return list({json.dumps(slot, sort_keys=True): slot for slot in slots}.values())


def _split_slots(entries: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Only explicit false identifies a window owned by the optimization."""
    user, automatic = [], []
    for slot in _portal_slots(entries):
        if isinstance(slot, dict) and slot.get("isUserSchedule") is False:
            automatic.append(slot)
        else:
            user.append(slot)
    return user, automatic


def snapshot(
    raw: dict[str, Any], profile: str, registry_id: str, portal_id: str,
) -> dict[str, Any]:
    """Keep unknown metadata private and prevent lossy round trips."""
    if not isinstance(raw, dict) or raw.keys() - set(DAYS):
        raise ScheduleError("schedule_invalid")
    days = {}
    automatic = {}
    editable = True
    canonical = {}
    overlap_days = []
    for day in DAYS:
        slots, managed = _split_slots(raw.get(day, []))
        automatic[day], _, _ = _slots(managed, profile, portal=True)
        days[day], safe, overlap = _slots(slots, profile, portal=True)
        if overlap:
            overlap_days.append(day)
        editable &= safe
        if slots:
            canonical[day] = sorted(slots, key=lambda slot: (slot["start"], slot["end"]))
    revision = sha256(json.dumps(
        [registry_id, portal_id, profile, canonical], sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    return {
        "device_id": registry_id, "revision": revision, "editable": editable, "days": days,
        **({"overlap_days": overlap_days} if overlap_days else {}),
        **({"automatic_days": automatic} if any(automatic.values()) else {}),
    }


def merge_week(
    raw: dict[str, Any], profile: str, changes: dict[str, Any],
) -> dict[str, Any]:
    """Apply validated edits to a previously checked editable portal week."""
    if not isinstance(changes, dict) or not changes or changes.keys() - set(DAYS):
        raise ScheduleError("schedule_invalid")
    # PUT replaces the user week. Omitted days are cleared, including the last one.
    week = {}
    for day, entries in raw.items():
        if day in changes:
            continue
        user_slots, _ = _split_slots(entries)
        if len(user_slots) > 1 and len({slot["start"] for slot in user_slots}) != len(user_slots):
            raise ScheduleError("schedule_overlap")
        if user_slots:
            week[day] = user_slots
    for day, slots in changes.items():
        normalized, _, _ = _slots(slots, profile, portal=False)
        if normalized:
            week[day] = [{**slot, "isUserSchedule": True} for slot in normalized]
    return week
