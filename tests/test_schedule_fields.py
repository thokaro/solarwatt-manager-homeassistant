from __future__ import annotations

import pytest

from .module_loader import load_component_module

schedule_fields = load_component_module("schedule_fields")


def test_parse_and_format_schedule_notation():
    entries = schedule_fields.parse_day_schedule("On09-10;off18:30-22")

    assert entries == [
        {
            "start": "09:00",
            "end": "10:00",
            "mode": "BATTERY_CHARGE",
            "isUserSchedule": True,
        },
        {
            "start": "18:30",
            "end": "22:00",
            "mode": "BATTERY_HOLD_CURRENT_SOC",
            "isUserSchedule": True,
        },
    ]
    assert schedule_fields.format_day_schedule(entries) == "on09:00-10:00;off18:30-22:00"


def test_day_schedule_conversion_includes_all_weekdays():
    inputs = {day: "" for day in schedule_fields.WEEKDAYS}
    inputs["monday"] = "on09-10"

    schedule = schedule_fields.day_inputs_to_schedule(inputs)

    assert schedule["monday"][0]["start"] == "09:00"
    assert all(schedule[day] == [] for day in schedule_fields.WEEKDAYS[1:])
    assert schedule_fields.schedule_to_day_inputs(schedule)["monday"] == "on09:00-10:00"


@pytest.mark.parametrize(
    "value",
    [
        "09-10",
        "on10-09",
        "on09-10;off09:30-11",
        "on24-25",
        "on09:60-10",
        "on09-10;",
        "on09-10off11-12",
    ],
)
def test_parse_rejects_invalid_schedules(value):
    with pytest.raises(ValueError):
        schedule_fields.parse_day_schedule(value)