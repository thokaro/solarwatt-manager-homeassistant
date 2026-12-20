"""Exercise the schedule boundary without contacting the portal."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml

from .module_loader import load_component_module
from .test_coordinator import _coordinator, coordinator_module

schedule = load_component_module("schedule")
ON = {"start": "02:00", "end": "03:00", "mode": "ON"}
USER = {**ON, "isUserSchedule": True}
HOLD = {**ON, "mode": "BATTERY_HOLD_CURRENT_SOC"}


def test_schedule_actions_select_one_manager_device():
    path = Path(__file__).parents[1] / "custom_components" / "solarwatt_manager" / "services.yaml"
    actions = yaml.safe_load(path.read_text())
    for name in ("get_schedule", "set_schedule", "set_schedule_text"):
        action = actions[name]
        assert "target" not in action
        field = action["fields"]["device_id"]
        assert field["required"] is True
        selector = field["selector"]["device"]
        assert selector["filter"]["integration"] == "solarwatt_manager"
        assert not selector.get("multiple")


@pytest.mark.parametrize("profile", ["plug", "wallbox"])
def test_sparse_week_and_safe_replacement(profile):
    raw = {"monday": [USER], "wednesday": [USER]}
    plan = schedule.snapshot(raw, profile, "registry", "portal")
    assert plan["editable"] and plan["days"]["tuesday"] == []
    assert plan["days"]["monday"] == [ON]
    assert len(plan["days"]) == 7
    assert schedule.snapshot(raw, profile, "other", "portal")["revision"] != plan["revision"]
    assert schedule.snapshot(raw, profile, "registry", "other")["revision"] != plan["revision"]
    assert schedule.merge_week(raw, profile, {"wednesday": [], "saturday": [ON]}) == {
        "monday": [USER], "saturday": [USER]
    }
    assert schedule.merge_week(raw, profile, {"monday": [], "wednesday": []}) == {}
    assert raw["wednesday"] == [USER]


@pytest.mark.parametrize("profile", ["plug", "wallbox"])
def test_portal_on_slots_can_omit_user_flag(profile):
    raw = {"monday": [ON], "tuesday": [USER]}
    plan = schedule.snapshot(raw, profile, "registry", "portal")
    assert plan["editable"]
    assert plan["days"]["monday"] == plan["days"]["tuesday"] == [ON]
    assert schedule.merge_week(raw, profile, {"wednesday": [ON]}) == {
        **raw, "wednesday": [USER],
    }
    assert schedule.merge_week(raw, profile, {"monday": []}) == {"tuesday": [USER]}


@pytest.mark.parametrize("profile", ["plug", "wallbox"])
@pytest.mark.parametrize("slot", [
    {**ON, "metadata": 1}, {**USER, "metadata": 1}, {**USER, "isUserSchedule": False},
    {**ON, "isUserSchedule": None}, {**ON, "isUserSchedule": 1},
])
def test_unowned_or_extended_slots_are_read_only(profile, slot):
    assert not schedule.snapshot({"monday": [slot]}, profile, "a", "b")["editable"]


def test_battery_still_requires_explicit_user_schedule():
    assert not schedule.snapshot({"monday": [HOLD]}, "battery", "a", "b")["editable"]


@pytest.mark.parametrize("changes", [
    {}, {"Monday": []}, {"monday": None}, {"monday": [HOLD]}, {"monday": [USER]},
    {"monday": [ON, ON]}, {"monday": [{**ON, "start": "10:00"}]},
    {"monday": [{**ON, "end": "24:01"}]}, {"monday": [{**ON, "mode": "OFF"}]},
])
def test_invalid_edits_are_rejected(changes):
    with pytest.raises(schedule.ScheduleError):
        schedule.merge_week({}, "plug", changes)


def test_week_text_handles_day_groups_multiple_intervals_and_explicit_clear():
    changes = schedule.parse_schedule_text(
        "Mo – Fr: 02:00 – 03:00 Laden\nMo, Mi, Fr 18:00-24:00 Halten\n\nSo löschen", "battery",
    )
    assert set(changes) == set(schedule.DAYS) - {"saturday"}
    assert changes["monday"] == [
        {**ON, "mode": "BATTERY_CHARGE"},
        {"start": "18:00", "end": "24:00", "mode": "BATTERY_HOLD_CURRENT_SOC"},
    ]
    assert len(changes["tuesday"]) == 1
    assert changes["sunday"] == []
    assert schedule.parse_schedule_text("Mon 02:00-03:00 hold", "battery") == {"monday": [HOLD]}


@pytest.mark.parametrize("profile", ["plug", "wallbox"])
def test_text_allows_time_only_for_switchable_devices(profile):
    assert schedule.parse_schedule_text(
        "Sat,Sun 02:00-03:00\nMo 02:00-03:00 Ein\nTue clear", profile,
    ) == {"saturday": [ON], "sunday": [ON], "monday": [ON], "tuesday": []}


@pytest.mark.parametrize(("text", "profile", "line"), [
    ("  ", "plug", 1), ("Mo 02:00-03:00", "battery", 1),
    ("Mo 02:00-03:00 Laden", "plug", 1), ("Mo 02:00-03:00 OFF", "wallbox", 1),
    ("Fr-Mo 02:00-03:00", "plug", 1), ("Mo,Mo 02:00-03:00", "plug", 1),
    ("Mo 22:00-01:00", "plug", 1), ("Mo 22:00-24:01", "plug", 1),
    ("Mo 02:00-03:00\nMi löschen\nMi 04:00-05:00", "plug", 3),
    ("Mo 02:00-03:00\nMo löschen", "plug", 2),
    ("Mo-Fr 01:00-03:00 Laden\n\nMi 02:00-04:00 Halten", "battery", 3),
    ("Mo 02:00-03:00\nfoo 05:00-06:00", "plug", 2),
])
def test_bad_text_is_rejected_with_line_number(text, profile, line):
    with pytest.raises(schedule.ScheduleError, match="schedule_text_invalid") as error:
        schedule.parse_schedule_text(text, profile)
    assert error.value.line == line


@pytest.mark.parametrize(("language", "text"), [
    ("de", "Mo–Fr 02:00–03:00 Halten\nMo–Fr 18:00–24:00 Laden\nSo 02:00–03:00 Halten"),
    ("en", "Mon–Fri 02:00–03:00 hold\nMon–Fri 18:00–24:00 charge\nSun 02:00–03:00 hold"),
])
def test_schedule_diagnostic_round_trip(language, text):
    changes = schedule.parse_schedule_text(text, "battery")
    week = schedule.snapshot(changes, "battery", "registry", "portal")
    assert schedule.format_schedule_text(week["days"], language) == text
    assert schedule.format_schedule_text(dict.fromkeys(schedule.DAYS, []), language) == ""


def test_schedule_diagnostic_follows_portal_changes_and_unsubscribes():
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    flags = {"portal": False}
    client.cached_schedule_flags = lambda: flags
    client.async_get_hems_device_schedule = AsyncMock(side_effect=[
        dict.fromkeys(schedule.DAYS[:5], [ON]), {"sunday": [ON]}, {},
    ])
    displayed = []
    tasks = []

    async def poll():
        coordinator._hems_last_attempt = None
        await coordinator._async_get_hems_items_for_update(username="user", password="pass")
        await asyncio.gather(*tasks)
        tasks.clear()

    async def run():
        entry.async_create_background_task = lambda hass, coro, name: tasks.append(asyncio.create_task(coro))
        remove = coordinator.async_track_schedule("portal", "plug", "registry", "de", displayed.append)
        assert displayed == [""]
        await poll()
        client.async_get_hems_device_schedule.assert_not_awaited()
        flags["portal"] = True
        await poll()
        await poll()
        assert displayed[-1] == "Mo–Fr 02:00–03:00"
        assert client.async_get_hems_device_schedule.await_count == 1
        coordinator._schedule_diagnostics["portal"].last_read = -coordinator._hems_profile_cache_interval
        await poll()
        assert displayed[-1] == "So 02:00–03:00"
        flags["portal"] = False
        await poll()
        assert displayed[-1] == ""
        remove()
        flags["portal"] = True
        await poll()
        assert client.async_get_hems_device_schedule.await_count == 3

    asyncio.run(run())


def test_duplicate_battery_slots_are_normalized_per_day_without_changing_raw_data():
    charge = {"mode": "BATTERY_CHARGE", "start": "00:00", "end": "01:00", "isUserSchedule": True}
    later = {**HOLD, "isUserSchedule": True}
    raw = {"tuesday": [charge, later, dict(reversed(charge.items()))], "wednesday": [charge]}
    original = {"tuesday": [charge, later], "wednesday": [charge]}
    plan = schedule.snapshot(raw, "battery", "registry", "portal")
    assert plan == schedule.snapshot(original, "battery", "registry", "portal")
    assert plan["editable"]
    assert schedule.merge_week(raw, "battery", {"wednesday": []}) == {
        "tuesday": [charge, later], "wednesday": [],
    }
    assert schedule.merge_week(raw, "battery", {"tuesday": []}) == {
        "tuesday": [], "wednesday": [charge],
    }
    assert len(raw["tuesday"]) == 3


@pytest.mark.parametrize("difference", [
    {"start": "02:30"}, {"end": "03:30"}, {"mode": "BATTERY_CHARGE"},
    {"isUserSchedule": False}, {"isUserSchedule": 1}, {"metadata": "other"},
])
def test_overlapping_or_conflicting_portal_slots_still_rejected(difference):
    slot = {**HOLD, "isUserSchedule": True}
    with pytest.raises(schedule.ScheduleError, match="schedule_invalid"):
        schedule.snapshot({"tuesday": [slot, {**slot, **difference}]}, "battery", "registry", "portal")


def test_duplicate_portal_windows_preserve_read_only_metadata_and_reject_duplicate_edits():
    protected = {**HOLD, "isUserSchedule": False, "metadata": {"source": "automatic"}}
    plan = schedule.snapshot({"tuesday": [protected, dict(protected)]}, "battery", "registry", "portal")
    assert not plan["editable"] and plan["days"]["tuesday"] == [HOLD]
    with pytest.raises(schedule.ScheduleError, match="schedule_invalid"):
        schedule.merge_week({}, "battery", {"tuesday": [HOLD, HOLD]})


def test_battery_clear_explicitly_empties_only_populated_days_selected_for_removal():
    tuesday = [{"start": "03:00", "end": "05:00", "mode": HOLD["mode"], "isUserSchedule": True}]
    raw = {"monday": [], "tuesday": tuesday}
    assert schedule.merge_week(raw, "battery", {"tuesday": []}) == {"tuesday": []}
    assert schedule.merge_week(raw, "battery", dict.fromkeys(schedule.DAYS, [])) == {"tuesday": []}
    assert schedule.merge_week({**raw, "friday": tuesday}, "battery", {"tuesday": []}) == {
        "tuesday": [], "friday": tuesday,
    }
    assert raw["tuesday"] == tuesday and len(tuesday) == 1


@pytest.mark.parametrize(("visible_after", "clearing", "expected_status", "seconds"), [
    (0, False, "updated", 0.25),
    (17, True, "cleared", 20.25),
    (74, False, "updated", 80.25),
    (800, True, "cleared", 840.25),
    (3675, False, "updated", 3900.25),
    (7 * 3600, True, "cleared", 7 * 3600 + 0.25),
    (24 * 3600, False, "updated", 24 * 3600),
    (25 * 3600, True, "timeout", 24 * 3600),
])
def test_battery_sensor_measures_first_visible_week(monkeypatch, visible_after, clearing, expected_status, seconds):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.cached_schedule_flags = lambda: {"portal": False}
    tasks = []
    entry.async_create_background_task = lambda hass, coro, name: tasks.append(coro)
    start = 100.0
    now = start
    active = {"tuesday": [{**HOLD, "isUserSchedule": True}]}
    old, new = (active, {}) if clearing else ({}, active)

    async def wait(seconds):
        nonlocal now
        now += seconds

    async def read(device, **kwargs):
        return new if client.async_set_hems_device_schedule.await_count and now - start >= visible_after else old

    async def write(*args, **kwargs):
        await wait(0.25)

    monkeypatch.setattr(coordinator_module, "time", MagicMock(monotonic=lambda: now))
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", wait)
    client.async_get_hems_device_schedule = AsyncMock(side_effect=read)
    client.async_set_hems_device_schedule = AsyncMock(side_effect=write)
    coordinator.async_track_schedule("portal", "battery", "registry", "de", lambda text: None)
    command = "Di löschen" if clearing else "Di 02:00-03:00 Halten"

    async def run():
        action = coordinator.async_device_schedule
        await action("portal", "battery", "registry", schedule_text=command, preview=True)
        assert not coordinator.schedule_timing("portal")
        if visible_after > 10:
            with pytest.raises(coordinator_module.ScheduleError, match="schedule_unconfirmed"):
                await action("portal", "battery", "registry", schedule_text=command)
            assert not coordinator._schedule_locks["portal"].locked()
            assert len(tasks) == 1
            await tasks[0]
        else:
            assert (await action("portal", "battery", "registry", schedule_text=command))["confirmed"]
            assert not tasks

    asyncio.run(run())
    result = coordinator.schedule_timing("portal")
    assert result["measurement"] == expected_status
    if expected_status == "timeout":
        assert "clear_seconds" not in result and result["last_mismatch_seconds"] == seconds
    else:
        assert result["clear_seconds" if clearing else "update_seconds"] == seconds
        assert result.get("last_mismatch_seconds", 0) < seconds
    assert now - start == seconds
    assert client.async_get_hems_device_schedule.await_count <= 220
    assert coordinator._schedule_diagnostics["portal"].measurement is None
    client.async_set_hems_device_schedule.assert_awaited_once()


@pytest.mark.parametrize("outcome", ["transient", "failed", "conflict", "removed", "manual"])
def test_battery_measurement_does_not_confuse_a_failed_read_with_deletion(monkeypatch, outcome):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.cached_schedule_flags = lambda: {"portal": False}
    tasks = []
    entry.async_create_background_task = lambda hass, coro, name: tasks.append(coro)
    old = {"monday": [{**HOLD, "isUserSchedule": True}]}
    other = {"tuesday": [{**HOLD, "isUserSchedule": True}]}
    error = coordinator_module.SolarwattError("temporary")
    client.async_get_hems_device_schedule = AsyncMock(side_effect=[
        old, error, coordinator_module.SolarwattAuthError("expired") if outcome == "failed"
        else other if outcome == "conflict" else {},
    ])
    client.async_set_hems_device_schedule = AsyncMock()
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", AsyncMock())
    remove = coordinator.async_track_schedule("portal", "battery", "registry", "de", lambda text: None)

    async def run():
        action = coordinator.async_device_schedule
        with pytest.raises(coordinator_module.SolarwattError):
            await action("portal", "battery", "registry", schedule_text="Mo löschen")
        assert coordinator.schedule_timing("portal")["measurement"] == "clearing"
        if outcome == "removed":
            remove()
        if outcome == "manual":
            await action("portal", "battery", "registry")
        await tasks[0]

    asyncio.run(run())
    result = coordinator.schedule_timing("portal")
    if outcome == "removed":
        assert not result and client.async_get_hems_device_schedule.await_count == 2
    elif outcome in ("failed", "conflict"):
        assert result["measurement"] == outcome and "clear_seconds" not in result
    else:
        assert result["measurement"] == "cleared"
        assert client.async_get_hems_device_schedule.await_count == 3
    client.async_set_hems_device_schedule.assert_awaited_once()


@pytest.mark.parametrize("recovers", [True, False])
def test_battery_clear_survives_repeated_read_errors(monkeypatch, recovers):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.cached_schedule_flags = lambda: {"portal": False}
    tasks = []
    entry.async_create_background_task = lambda hass, coro, name: tasks.append(coro)
    now = 0
    reads = []

    async def wait(seconds):
        nonlocal now
        now += seconds

    async def read(device, **kwargs):
        if not client.async_set_hems_device_schedule.await_count:
            return {"monday": [{**HOLD, "isUserSchedule": True}]}
        reads.append(now)
        if recovers and now == 70:
            return {"monday": None}
        if recovers and now >= 900:
            return {}
        raise coordinator_module.SolarwattError("temporary")

    monkeypatch.setattr(coordinator_module, "time", MagicMock(monotonic=lambda: now))
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", wait)
    client.async_get_hems_device_schedule = AsyncMock(side_effect=read)
    client.async_set_hems_device_schedule = AsyncMock()
    coordinator.async_track_schedule("portal", "battery", "registry", "de", lambda text: None)

    async def run():
        with pytest.raises(coordinator_module.SolarwattError):
            await coordinator.async_device_schedule("portal", "battery", "registry", schedule_text="Mo löschen")
        await tasks[0]

    asyncio.run(run())
    result = coordinator.schedule_timing("portal")
    assert reads[:7] == [0, 5, 10, 70, 130, 190, 490]
    if recovers:
        assert result["measurement"] == "cleared"
        assert result["last_read_error_seconds"] == 790
        assert result["clear_seconds"] == 1090
    else:
        assert result["measurement"] == "timeout"
        assert result["last_read_error_seconds"] == 24 * 3600
        assert "clear_seconds" not in result
        assert len(reads) < 160
    client.async_set_hems_device_schedule.assert_awaited_once()


@pytest.mark.parametrize("outcome", ["cleared", "reappeared", "changed", "protected"])
def test_clear_only_accepts_progressively_smaller_battery_weeks(monkeypatch, outcome):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.cached_schedule_flags = lambda: {"portal": False}
    hold = {**HOLD, "isUserSchedule": True}
    charge = {**hold, "start": "00:00", "end": "01:00", "mode": "BATTERY_CHARGE"}
    old = {"wednesday": [charge, hold], "thursday": [charge, hold]}
    partial = {"wednesday": [hold], "thursday": [charge, hold]}
    last = {
        "cleared": {}, "reappeared": old, "changed": {"wednesday": [{**hold, "end": "03:30"}]},
        "protected": {"wednesday": [HOLD]},
    }[outcome]
    client.async_get_hems_device_schedule = AsyncMock(side_effect=[
        old, partial, partial, {"wednesday": [hold]}, last,
    ])
    client.async_set_hems_device_schedule = AsyncMock()
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", AsyncMock())
    coordinator.async_track_schedule("portal", "battery", "registry", "de", lambda text: None)
    action = coordinator.async_device_schedule("portal", "battery", "registry", schedule_text="Mi-Do löschen")
    if outcome == "cleared":
        assert asyncio.run(action)["confirmed"]
    else:
        with pytest.raises(coordinator_module.ScheduleError, match="schedule_conflict"):
            asyncio.run(action)
    result = coordinator.schedule_timing("portal")
    assert result["measurement"] == ("cleared" if outcome == "cleared" else "conflict")
    assert ("clear_seconds" in result) == (outcome == "cleared")
    assert "first_partial_seconds" in result
    client.async_set_hems_device_schedule.assert_awaited_once()


def test_device_flag_triggers_early_read_but_does_not_confirm_a_pending_deletion():
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.cached_schedule_flags = lambda: {"portal": False}
    tasks = []
    entry.async_create_background_task = lambda hass, coro, name: tasks.append(coro)
    old = {"monday": [{**HOLD, "isUserSchedule": True}]}
    client.async_get_hems_device_schedule = AsyncMock(side_effect=[old, old, {}])
    coordinator.async_track_schedule("portal", "battery", "registry", "de", lambda text: None)
    diagnostic = coordinator._schedule_diagnostics["portal"]

    async def run():
        current = await coordinator.async_device_schedule("portal", "battery", "registry")
        diagnostic.last_flag = True
        diagnostic.measurement = coordinator_module.ScheduleMeasurement(
            coordinator_module.time.monotonic() - 7200, current["revision"], dict.fromkeys(schedule.DAYS, []),
        )
        refresh = coordinator._refresh_schedule_diagnostic
        refresh("portal", diagnostic, True)
        refresh("portal", diagnostic, None)
        assert not tasks
        refresh("portal", diagnostic, False)
        assert len(tasks) == 1
        await tasks.pop()
        assert diagnostic.measurement is not None
        assert "clear_seconds" not in diagnostic.timing
        refresh("portal", diagnostic, False)
        assert not tasks
        await coordinator.async_device_schedule("portal", "battery", "registry")
        assert diagnostic.measurement is None and diagnostic.timing["clear_seconds"] >= 7200

    asyncio.run(run())


def test_unconfirmed_battery_clear_never_repeats_write(monkeypatch):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.async_get_hems_device_schedule = AsyncMock(return_value={
        "tuesday": [{**HOLD, "isUserSchedule": True}],
    })
    client.async_set_hems_device_schedule = AsyncMock()
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", AsyncMock())
    with pytest.raises(coordinator_module.ScheduleError, match="schedule_unconfirmed"):
        asyncio.run(coordinator.async_device_schedule(
            "portal", "battery", "registry", schedule_text="Di löschen",
        ))
    client.async_set_hems_device_schedule.assert_awaited_once()
    assert client.async_set_hems_device_schedule.await_args.args == ("portal", {"tuesday": []})
    assert client.async_get_hems_device_schedule.await_count == 6


def test_api_path_and_empty_put():
    module = load_component_module("hems_client")
    api = module.KiwiGridHEMSClient(session=None)
    api._async_get_json = AsyncMock(return_value={})
    api._async_send_json = AsyncMock()
    assert asyncio.run(api.async_get_device_schedule("a/b")) == {}
    api._async_get_json.assert_awaited_once_with(
        "/device/a%2Fb/schedule", where="GET /v13/device/{id}/schedule"
    )
    asyncio.run(api.async_set_device_schedule("a/b", {}))
    api._async_send_json.assert_awaited_once_with(
        "PUT", "/device/a%2Fb/schedule", payload={}, where="PUT /v13/device/{id}/schedule"
    )
    api._async_get_json.return_value = []
    for value in ("a/b", " ", ".."):
        with pytest.raises(module.KiwiGridHEMSProtocolError):
            asyncio.run(api.async_get_device_schedule(value))


@pytest.mark.parametrize("status", [204, 404])
def test_missing_schedule_requires_independent_confirmation(status):
    module = load_component_module("hems_client")
    session = MagicMock()
    session.get.return_value.__aenter__.return_value.status = status
    api = module.KiwiGridHEMSClient(session=session, access_token="test")
    assert asyncio.run(api.async_get_device_schedule("battery")) is None
    with pytest.raises(module.KiwiGridHEMSProtocolError):
        asyncio.run(api.async_get_device_optimizations())


@pytest.mark.parametrize("payload", [None, [], "", False])
def test_malformed_schedule_is_not_a_missing_resource(payload):
    module = load_component_module("hems_client")
    api = module.KiwiGridHEMSClient(session=None)
    api._async_get_json = AsyncMock(return_value=payload)
    with pytest.raises(module.KiwiGridHEMSProtocolError):
        asyncio.run(api.async_get_device_schedule("battery"))


def test_coordinator_serializes_edits_and_rechecks_full_week():
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    raw = {"monday": [USER]}

    async def get(device, **kwargs):
        await asyncio.sleep(0)
        return dict(raw)

    async def put(device, week, **kwargs):
        raw.clear()
        raw.update(week)

    client.async_get_hems_device_schedule = AsyncMock(side_effect=get)
    client.async_set_hems_device_schedule = AsyncMock(side_effect=put)

    async def run():
        action = coordinator.async_device_schedule
        target = ("portal", "plug", "registry")
        a, b = await asyncio.gather(action(*target), action(*target))
        assert a == b and client.async_get_hems_device_schedule.await_count == 1
        replies = await asyncio.gather(*(
            action(*target, revision=a["revision"], changes={day: [ON]})
            for day in ("tuesday", "friday")
        ), return_exceptions=True)
        assert replies[0]["confirmed"]
        assert str(replies[1]) == "schedule_conflict"
        assert raw == {"monday": [USER], "tuesday": [USER]}
        assert client.async_set_hems_device_schedule.await_count == 1
        assert coordinator._schedule_cache["portal"] == raw
        raw["monday"] = [{**USER, "isUserSchedule": False}]
        snapshot = await action(*target)
        with pytest.raises(coordinator_module.ScheduleError, match="schedule_invalid"):
            await action(*target, revision=snapshot["revision"], changes={"monday": []})
        assert client.async_set_hems_device_schedule.await_count == 1

    asyncio.run(run())


def test_revision_ignores_slot_order_and_explicit_empty_days_but_keeps_metadata():
    later = {**USER, "start": "12:00", "end": "13:00"}

    def revision(raw):
        return schedule.snapshot(raw, "plug", "registry", "portal")["revision"]

    original = revision({"monday": [USER, later]})
    assert revision({"monday": [later, USER], "sunday": []}) == original
    assert revision({"monday": [{**USER, "metadata": 1}, later]}) != original
    assert revision({"monday": [{**USER, "isUserSchedule": False}, later]}) != original


@pytest.mark.parametrize("extra", [{"metadata": 1}, {"isUserSchedule": False}])
def test_matching_read_only_plug_is_unconfirmed_instead_of_a_conflict(monkeypatch, extra):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    readback = {"monday": [{**USER, **extra}]}
    client.async_get_hems_device_schedule = AsyncMock(side_effect=[{}, {}, *([readback] * 5)])
    client.async_set_hems_device_schedule = AsyncMock()
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", AsyncMock())
    action = coordinator.async_device_schedule
    target = ("portal", "plug", "registry")
    revision = asyncio.run(action(*target))["revision"]
    with pytest.raises(coordinator_module.ScheduleError, match="schedule_unconfirmed"):
        asyncio.run(action(*target, revision=revision, changes={"monday": [ON]}))
    client.async_set_hems_device_schedule.assert_awaited_once()


@pytest.mark.parametrize("visible_after", [0, 5, 10])
def test_battery_clear_waits_only_until_confirmed(monkeypatch, visible_after):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    elapsed = 0.0

    async def wait(seconds):
        nonlocal elapsed
        elapsed += seconds

    async def read(device, **kwargs):
        if client.async_set_hems_device_schedule.await_count and elapsed >= visible_after:
            return {}
        return {"tuesday": [{**HOLD, "isUserSchedule": True}]}

    monkeypatch.setattr(coordinator_module.asyncio, "sleep", wait)
    client.async_get_hems_device_schedule = AsyncMock(side_effect=read)
    client.async_set_hems_device_schedule = AsyncMock()
    result = asyncio.run(coordinator.async_device_schedule(
        "portal", "battery", "registry", schedule_text="Di löschen",
    ))
    assert result["confirmed"] and not any(result["days"].values())
    assert elapsed == visible_after
    client.async_set_hems_device_schedule.assert_awaited_once()


def test_no_false_success_or_second_put_after_stale_readback(monkeypatch):
    coordinator, entry, client = _coordinator()
    entry.runtime_data = coordinator
    client.async_get_hems_device_schedule = AsyncMock(return_value={})
    client.async_set_hems_device_schedule = AsyncMock()
    monkeypatch.setattr(coordinator_module.asyncio, "sleep", AsyncMock())
    action = coordinator.async_device_schedule
    target = ("portal", "battery", "registry")
    revision = asyncio.run(action(*target))["revision"]
    with pytest.raises(coordinator_module.ScheduleError, match="schedule_unconfirmed"):
        asyncio.run(action(*target, revision=revision, changes={"sunday": [HOLD]}))
    assert client.async_set_hems_device_schedule.await_count == 1
    assert client.async_get_hems_device_schedule.await_count == 7
