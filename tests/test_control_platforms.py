from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from .module_loader import load_component_module_with_stubs, make_homeassistant_stubs, make_module


class FakeCoordinatorEntity:
    available = True

    def __init__(self, coordinator):
        self.coordinator = coordinator

    def async_write_ha_state(self):
        pass


@pytest.fixture
def platforms():
    package = "solarwatt_manager_control_platform_test"
    class ControlError(RuntimeError):
        def __init__(self, *args, **kwargs):
            super().__init__(*args)
            self.translation_key = kwargs.get("translation_key")
            self.translation_placeholders = kwargs.get("translation_placeholders")

    stubs = {
        f"{package}.client": make_module(f"{package}.client", SolarwattError=OSError),
        "homeassistant.components.number": make_module(
            "homeassistant.components.number", NumberEntity=type("NumberEntity", (), {}),
            NumberEntityDescription=SimpleNamespace,
            NumberDeviceClass=SimpleNamespace(POWER="power", DURATION="duration", ENERGY="energy", BATTERY="battery"),
            NumberMode=SimpleNamespace(BOX="box"),
        ),
        "homeassistant.components.time": make_module(
            "homeassistant.components.time", TimeEntity=type("TimeEntity", (), {}),
            TimeEntityDescription=SimpleNamespace,
        ),
        "homeassistant.components.text": make_module(
            "homeassistant.components.text",
            TextEntity=type("TextEntity", (), {}),
            TextMode=SimpleNamespace(TEXT="text"),
        ),
        "homeassistant.components.button": make_module("homeassistant.components.button", ButtonEntity=type("ButtonEntity", (), {})),
        "homeassistant.helpers.entity": make_module("homeassistant.helpers.entity", EntityCategory=SimpleNamespace(DIAGNOSTIC="diagnostic", CONFIG="config")),
        **make_homeassistant_stubs(),
        "homeassistant.exceptions": make_module(
            "homeassistant.exceptions", HomeAssistantError=ControlError
        ),
        "homeassistant.helpers.entity_platform": make_module(
            "homeassistant.helpers.entity_platform", AddEntitiesCallback=object
        ),
        "homeassistant.helpers.update_coordinator": make_module(
            "homeassistant.helpers.update_coordinator", CoordinatorEntity=FakeCoordinatorEntity
        ),
        "homeassistant.components.select": make_module(
            "homeassistant.components.select", SelectEntity=type("SelectEntity", (), {})
        ),
        "homeassistant.components.switch": make_module(
            "homeassistant.components.switch", SwitchEntity=type("SwitchEntity", (), {})
        ),
    }
    loaded = {}
    for name in ("const", "entity_helpers", "select", "switch", "button", "number", "time", "text"):
        loaded[name] = load_component_module_with_stubs(name, package_name=package, stubs=stubs)
        stubs[f"{package}.{name}"] = loaded[name]
    return SimpleNamespace(**loaded)


def _thing(uid="thing", **properties):
    return {
        "UID": uid,
        "label": "API device name",
        "properties": {
            "optimizationSupportsSwitching": "true",
            "optimizationSupportedModes": "NOT_OPTIMIZED,PV_EXCESS",
            "identifier": "12345678-1234-1234-1234-123456789abc",
            **properties,
        },
    }


def _setup(platform, things, options=None, entry_id="entry"):
    callbacks = []
    unload_callbacks = []

    def register(callback):
        callbacks.append(callback)
        return lambda: callbacks.remove(callback)

    entry = SimpleNamespace(
        entry_id=entry_id, options=options or {}, data={"installation_id": "installation"},
        async_on_unload=unload_callbacks.append,
    )
    coordinator = SimpleNamespace(
        entry=entry, hass=SimpleNamespace(devices=None), things=things,
        client=SimpleNamespace(host="manager.local"),
        register_discovery_callback=register,
        pending_backup_reserves={}, item_to_thing_uid={}, data={},
        async_set_hems_device_optimization_mode=AsyncMock(),
        async_set_hems_device_optimization_state=AsyncMock(),
        async_clear_hems_device_optimization_state=AsyncMock(),
        async_reset_hems_device_optimization_config=AsyncMock(),
        async_update_hems_device_optimization_config=AsyncMock(),
        async_get_hems_device_schedule=AsyncMock(),
        async_set_hems_device_schedule=AsyncMock(),
        hems_schedules={},
        hems_schedule_day_inputs={},
        async_update_listeners=lambda: None,
    )
    entry.runtime_data = coordinator
    batches = []
    asyncio.run(platform.async_setup_entry(coordinator.hass, entry, batches.append))
    return SimpleNamespace(
        entry=entry, coordinator=coordinator, batches=batches,
        callbacks=callbacks, unload_callbacks=unload_callbacks,
    )


@pytest.mark.parametrize("platform", ["select", "switch"])
@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({}, {"select", "switch"}),
        ({"optimizationSupportedModes": "NOT_OPTIMIZED"}, {"switch"}),
        ({"optimizationSupportedModes": "NOT_OPTIMIZED,NOT_OPTIMIZED"}, {"switch"}),
        ({"optimizationSupportedModes": ""}, {"switch"}),
        ({"optimizationSupportsSwitching": "false"}, {"select"}),
        ({"optimizationSupportsSwitching": " TRUE "}, {"select", "switch"}),
    ],
)
def test_discovery_keeps_platform_capability_rules(platforms, platform, properties, expected):
    rig = _setup(getattr(platforms, platform), {"thing": _thing(**properties)})

    assert len(rig.batches) == (1 if platform in expected else 0)
    if rig.batches:
        entity = rig.batches[0][0]
        suffix = "evstation_optimization_mode" if platform == "select" else "optimization_switch"
        assert entity._attr_unique_id == f"entry_thing_thing_{suffix}"
        assert entity._attr_device_info["identifiers"] == {("solarwatt_manager", "installation:thing")}
        assert entity._attr_device_info["name"] == "API device name"


@pytest.mark.parametrize("platform", ["select", "switch"])
def test_discovery_selection_updates_and_unload(platforms, platform):
    rig = _setup(
        getattr(platforms, platform), {"first": _thing("first"), "second": _thing("second")},
        {"enabled_things": ["first"]},
    )
    assert [entity._thing_uid for entity in rig.batches[0]] == ["first"]
    assert len(rig.callbacks) == len(rig.unload_callbacks) == 1
    discover = rig.callbacks[0]

    discover()
    discover({"enabled_things": []})
    assert len(rig.batches) == 1
    discover({"enabled_things": ["second"]})
    assert [entity._thing_uid for entity in rig.batches[1]] == ["second"]
    rig.coordinator.things["third"] = _thing("third")
    discover({})
    assert [entity._thing_uid for entity in rig.batches[2]] == ["third"]
    rig.entry.options = {"enabled_things": ["first", "second", "third"]}
    discover()
    assert len(rig.batches) == 3

    rig.unload_callbacks[0]()
    assert rig.callbacks == []


@pytest.mark.parametrize("platform", ["select", "switch"])
def test_skipped_devices_can_be_discovered_when_metadata_arrives(platforms, platform):
    things = {
        "unsupported": _thing("unsupported", optimizationSupportsSwitching="false", optimizationSupportedModes=""),
        "no-id": _thing("no-id", identifier=" "),
        "no-properties": {"UID": "no-properties", "properties": []},
    }
    rig = _setup(getattr(platforms, platform), things)
    assert rig.batches == []

    things["unsupported"] = _thing("unsupported")
    things["no-id"] = _thing("no-id")
    things["no-properties"] = _thing("no-properties")
    rig.callbacks[0]()
    assert [entity._thing_uid for entity in rig.batches[0]] == list(things)
    rig.callbacks[0]()
    assert len(rig.batches) == 1


@pytest.mark.parametrize("platform", ["select", "switch"])
def test_initially_empty_discovery_uses_latest_coordinator_data(platforms, platform):
    rig = _setup(getattr(platforms, platform), None)
    assert rig.batches == []
    rig.coordinator.things = {"new": _thing("new")}
    rig.callbacks[0]()
    assert [entity._thing_uid for entity in rig.batches[0]] == ["new"]


@pytest.mark.parametrize("platform", ["select", "switch"])
@pytest.mark.parametrize("identifier", ["remote-control-id", None])
def test_discovered_entities_send_commands_to_the_correct_device(platforms, platform, identifier):
    uid = "12345678-1234-1234-1234-123456789abc"
    rig = _setup(getattr(platforms, platform), {uid: _thing(uid, identifier=identifier)})
    entity = rig.batches[0][0]

    if platform == "select":
        asyncio.run(entity.async_select_option("pv_excess"))
        rig.coordinator.async_set_hems_device_optimization_mode.assert_awaited_once_with(
            identifier or uid, "PV_EXCESS"
        )
    else:
        asyncio.run(entity.async_turn_on())
        rig.coordinator.async_set_hems_device_optimization_state.assert_awaited_once_with(
            identifier or uid, "ON"
        )


def test_select_and_switch_discovery_are_independent_for_the_same_entry(platforms):
    rig = _setup(platforms.select, {"thing": _thing()})
    switch_batches = []
    asyncio.run(platforms.switch.async_setup_entry(rig.coordinator.hass, rig.entry, switch_batches.append))
    assert len(rig.batches[0]) == len(switch_batches[0]) == 1
    assert rig.batches[0][0]._attr_unique_id != switch_batches[0][0]._attr_unique_id
    for discover in rig.callbacks:
        discover()
    assert len(rig.batches) == len(switch_batches) == 1



def test_reset_button_discovery_command_and_errors(platforms):
    rig = _setup(platforms.button, {"first": _thing("first"), "other": _thing("other")},
                 {"enabled_things": ["first"]})
    buttons = [entity for batch in rig.batches for entity in batch
               if isinstance(entity, platforms.button.SOLARWATTOverrideResetButton)]
    assert len(buttons) == 1
    button = buttons[0]
    assert button._attr_unique_id == "entry_thing_first_override_reset"
    assert button._attr_translation_key == "override_reset"
    asyncio.run(button.async_press())
    rig.coordinator.async_clear_hems_device_optimization_state.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc"
    )
    rig.coordinator.async_clear_hems_device_optimization_state.side_effect = ValueError("offline")
    with pytest.raises(RuntimeError, match="Unable to reset"):
        asyncio.run(button.async_press())
    for discover in rig.callbacks:
        discover()
    assert len([e for batch in rig.batches for e in batch if isinstance(
        e, platforms.button.SOLARWATTOverrideResetButton
    )]) == 1



@pytest.mark.parametrize("platform,field,raw,expected,new_value,expected_raw", [
    ("number", "lowest_power", "3500", 3500, 4000, 4000),
    ("number", "min_runtime", "5", 5, 3, 3),
    ("number", "must_runtime", "3", 3, 4, 4),
    ("number", "dynamic_tariff.operation_time", "2", 2, 4, 4),
    ("number", "dynamic_tariff.capacity", "12000", 12, 9, 9000),
    ("number", "dynamic_tariff.target_state_of_charge", "80", 80, 90, 90),
    ("number", "target_time.capacity", "30000", 30, 35.5, 35500),
    ("time", "target_time.target_time", "50400000", "14:00", "15:30", 55800000),
])
def test_config_controls_dynamic_discovery_units_and_commands(platforms, platform, field, raw, expected, new_value, expected_raw):
    from datetime import time

    props = {"optimizationSupportedConfigs": field.upper(), f"optimizationConfig_{field}": raw}
    thing = _thing(**props)
    rig = _setup(getattr(platforms, platform), {"thing": thing}, {"enabled_things": ["thing"]})
    entities = [e for batch in rig.batches for e in batch]
    assert len(entities) == 1
    entity = entities[0]
    assert entity._attr_unique_id == f"entry_thing_thing_optimization_{field.replace('.', '_')}"
    assert entity._attr_device_info["identifiers"] == {("solarwatt_manager", "installation:thing")}
    if platform == "time":
        assert entity.native_value == time.fromisoformat(expected)
        asyncio.run(entity.async_set_value(time.fromisoformat(new_value)))
    else:
        assert entity.native_value == expected
        asyncio.run(entity.async_set_native_value(new_value))
    rig.coordinator.async_update_hems_device_optimization_config.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc", field, expected_raw,
    )
    expected_ids = platforms.entity_helpers._selected_entity_unique_ids(
        rig.entry, {}, {}, {"thing"}, rig.coordinator.things,
    )
    assert entity._attr_unique_id in expected_ids
    for discover in rig.callbacks:
        discover()
    assert len([e for batch in rig.batches for e in batch]) == 1


@pytest.mark.parametrize("platform", ["number", "time"])
def test_config_controls_wait_for_capabilities_and_respect_selection(platforms, platform):
    rig = _setup(getattr(platforms, platform), {"thing": _thing()}, {"enabled_things": []})
    assert not rig.batches
    field = "MIN_RUNTIME" if platform == "number" else "TARGET_TIME.TARGET_TIME"
    rig.coordinator.things["thing"] = _thing(optimizationSupportedConfigs=field)
    for callback in rig.callbacks:
        callback()
    assert not rig.batches
    for callback in rig.callbacks:
        callback({"enabled_things": ["thing"]})
    assert len([e for batch in rig.batches for e in batch]) == 1


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, 1.5])
def test_number_rejects_invalid_whole_unit_values(platforms, value):
    rig = _setup(platforms.number, {"thing": _thing(optimizationSupportedConfigs="MIN_RUNTIME")})
    entity = rig.batches[0][0]
    with pytest.raises(RuntimeError):
        asyncio.run(entity.async_set_native_value(value))
    rig.coordinator.async_update_hems_device_optimization_config.assert_not_awaited()


def test_time_rejects_seconds_and_does_not_assume_utc(platforms):
    from datetime import time, timezone

    rig = _setup(platforms.time, {"thing": _thing(optimizationSupportedConfigs="TARGET_TIME.TARGET_TIME")})
    entity = rig.batches[0][0]
    for value in (time(14, 0, 1), time(14, 0, tzinfo=timezone.utc)):
        with pytest.raises(RuntimeError):
            asyncio.run(entity.async_set_value(value))
    rig.coordinator.async_update_hems_device_optimization_config.assert_not_awaited()



def test_config_reset_button_is_distinct_and_respects_selection(platforms):
    thing = _thing(optimizationHasDefaults="true", optimizationSupportedConfigs="MIN_RUNTIME")
    rig = _setup(platforms.button, {"thing": thing}, {"enabled_things": []})
    assert not rig.batches
    for callback in rig.callbacks:
        callback({"enabled_things": ["thing"]})
    buttons = [e for batch in rig.batches for e in batch if isinstance(e, platforms.button.SOLARWATTConfigResetButton)]
    assert len(buttons) == 1
    button = buttons[0]
    assert button._attr_unique_id == "entry_thing_thing_optimization_config_reset"
    assert button._attr_translation_key == "optimization_config_reset"
    asyncio.run(button.async_press())
    rig.coordinator.async_reset_hems_device_optimization_config.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc"
    )
    rig.coordinator.async_clear_hems_device_optimization_state.assert_not_awaited()
    ids = platforms.entity_helpers._selected_entity_unique_ids(rig.entry, {}, {}, {"thing"}, rig.coordinator.things)
    assert button._attr_unique_id in ids


def test_schedule_text_fields_show_and_edit_daily_notation(platforms):
    battery = _thing("battery", kiwigridKind="battery")
    rig = _setup(platforms.text, {"battery": battery})
    fields = [entity for batch in rig.batches for entity in batch]

    assert len(fields) == 7
    monday = next(entity for entity in fields if entity._day == "monday")
    assert monday._attr_unique_id == "entry_thing_battery_schedule_monday"
    assert monday.native_value == ""

    rig.coordinator.hems_schedules["12345678-1234-1234-1234-123456789abc"] = {
        "monday": [
            {
                "start": "09:00",
                "end": "10:00",
                "mode": "BATTERY_CHARGE",
                "isUserSchedule": True,
            }
        ]
    }
    assert monday.native_value == "on09:00-10:00"
    asyncio.run(monday.async_set_value("On09-10"))
    assert monday.native_value == "On09-10"
    assert len(rig.coordinator.hems_schedule_day_inputs[
        "12345678-1234-1234-1234-123456789abc"
    ]) == 7

    with pytest.raises(RuntimeError, match="must contain on or off"):
        asyncio.run(monday.async_set_value("09-10"))


def test_schedule_buttons_fetch_and_save_schedule(platforms):
    battery = _thing("battery", kiwigridKind="battery")
    rig = _setup(platforms.button, {"battery": battery})
    entities = [entity for batch in rig.batches for entity in batch]
    refresh = next(entity for entity in entities if isinstance(
        entity, platforms.button.SOLARWATTScheduleRefreshButton,
    ))
    save = next(entity for entity in entities if isinstance(
        entity, platforms.button.SOLARWATTScheduleSetButton,
    ))

    asyncio.run(refresh.async_press())
    rig.coordinator.async_get_hems_device_schedule.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc",
    )
    rig.coordinator.hems_schedules["12345678-1234-1234-1234-123456789abc"] = {}
    rig.coordinator.hems_schedule_day_inputs["12345678-1234-1234-1234-123456789abc"] = {
        day: "" for day in platforms.text.WEEKDAYS
    }
    rig.coordinator.hems_schedule_day_inputs[
        "12345678-1234-1234-1234-123456789abc"
    ]["monday"] = "on09-10"

    asyncio.run(save.async_press())
    rig.coordinator.async_set_hems_device_schedule.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc",
        {
            "monday": [{
                "start": "09:00",
                "end": "10:00",
                "mode": "BATTERY_CHARGE",
                "isUserSchedule": True,
            }],
            **{day: [] for day in platforms.text.WEEKDAYS[1:]},
        },
    )


def test_tariff_mode_without_switching(platforms):
    thing = _thing(optimizationSupportsSwitching="false",
                   optimizationSupportedModes="NOT_OPTIMIZED,DYNAMIC_TARIFF",
                   optimizationMode="DYNAMIC_TARIFF")
    rig = _setup(platforms.select, {"thing": thing})
    entity = rig.batches[0][0]
    assert entity.options == ["not_optimized", "dynamic_tariff"]
    assert entity.current_option == "dynamic_tariff"
    asyncio.run(entity.async_select_option("dynamic_tariff"))
    rig.coordinator.async_set_hems_device_optimization_mode.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc", "DYNAMIC_TARIFF",
    )
    assert not _setup(platforms.switch, {"thing": thing}).batches
    ids = platforms.entity_helpers._selected_entity_unique_ids(
        rig.entry, {}, {}, {"thing"}, rig.coordinator.things,
    )
    assert entity._attr_unique_id in ids


@pytest.mark.parametrize("field,value", [
    ("dynamic_tariff.operation_time", 25),
    ("dynamic_tariff.target_state_of_charge", 101),
])
def test_tariff_control_limits(platforms, field, value):
    rig = _setup(platforms.number, {"thing": _thing(optimizationSupportedConfigs=field.upper())})
    with pytest.raises(RuntimeError):
        asyncio.run(rig.batches[0][0].async_set_native_value(value))
    rig.coordinator.async_update_hems_device_optimization_config.assert_not_awaited()


@pytest.mark.parametrize("mode,expected", [("DYNAMIC_TARIFF", True), ("PV_EXCESS", False), ("NOT_OPTIMIZED", False), (None, False)])
def test_tariff_control_availability_tracks_mode(platforms, mode, expected):
    rig = _setup(platforms.number, {"thing": _thing(
        optimizationSupportedConfigs="DYNAMIC_TARIFF.CAPACITY",
        **{"optimizationConfig_dynamic_tariff.capacity": "9000"},
    )})
    entity = rig.batches[0][0]
    rig.coordinator.things["thing"]["properties"]["optimizationMode"] = mode
    assert entity.available is expected


def test_select_rejects_mode_no_longer_supported(platforms):
    rig = _setup(platforms.select, {"thing": _thing()})
    entity = rig.batches[0][0]
    rig.coordinator.things["thing"]["properties"]["optimizationSupportedModes"] = "NOT_OPTIMIZED"
    with pytest.raises(RuntimeError):
        asyncio.run(entity.async_select_option("pv_excess"))
    rig.coordinator.async_set_hems_device_optimization_mode.assert_not_awaited()


def test_backup_reserve_discovery_readback_and_failed_write(platforms):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    entity = rig.batches[0][0]
    coordinator = rig.coordinator
    coordinator.item_to_thing_uid = {"battery_backup_state_of_charge": "thing"}
    coordinator.data = {"battery_backup_state_of_charge": SimpleNamespace(parsed=SimpleNamespace(value=15))}
    coordinator.async_update_hems_battery_backup_state_of_charge = AsyncMock()
    assert entity.native_value == 15
    assert entity.available
    asyncio.run(entity.async_set_native_value(25))
    coordinator.async_update_hems_battery_backup_state_of_charge.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc", 25,
    )
    assert entity.native_value == 15  # Only readback changes the displayed state.
    coordinator.async_update_hems_battery_backup_state_of_charge.side_effect = OSError("API failure")
    with pytest.raises(RuntimeError) as err:
        asyncio.run(entity.async_set_native_value(30))
    assert err.value.translation_key == "backup_reserve_failed"
    assert entity.native_value == 15
    coordinator.data = {}
    assert not entity.available


@pytest.mark.parametrize("value", [-1, -0.01, 101, True, float("nan"), float("inf")])
def test_backup_reserve_invalid_input_does_not_write(platforms, value):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    rig.coordinator.async_update_hems_battery_backup_state_of_charge = AsyncMock()
    with pytest.raises(RuntimeError) as err:
        asyncio.run(rig.batches[0][0].async_set_native_value(value))
    assert err.value.translation_key == "invalid_backup_reserve"
    rig.coordinator.async_update_hems_battery_backup_state_of_charge.assert_not_awaited()


@pytest.mark.parametrize("value", [0, 5, 10, 100])
def test_backup_reserve_entity_accepts_bounds(platforms, value):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    entity = rig.batches[0][0]
    assert entity.entity_description.native_min_value == 0
    assert entity.entity_description.native_max_value == 100
    rig.coordinator.async_update_hems_battery_backup_state_of_charge = AsyncMock()
    asyncio.run(entity.async_set_native_value(value))
    rig.coordinator.async_update_hems_battery_backup_state_of_charge.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc", value,
    )


@pytest.mark.parametrize("value", [0.01, 5, 9.99])
def test_backup_reserve_rejects_values_below_battery_minimum(platforms, value):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    entity = rig.batches[0][0]
    rig.coordinator.item_to_thing_uid = {"battery_state_of_charge_minimum": "thing"}
    rig.coordinator.data = {"battery_state_of_charge_minimum": SimpleNamespace(parsed=SimpleNamespace(value=10))}
    rig.coordinator.async_update_hems_battery_backup_state_of_charge = AsyncMock()
    assert entity.native_min_value == 0
    with pytest.raises(RuntimeError) as err:
        asyncio.run(entity.async_set_native_value(value))
    assert err.value.translation_key == "invalid_backup_reserve"
    assert err.value.translation_placeholders == {"min": "10"}
    rig.coordinator.async_update_hems_battery_backup_state_of_charge.assert_not_awaited()
    asyncio.run(entity.async_set_native_value(10))
    rig.coordinator.async_update_hems_battery_backup_state_of_charge.assert_awaited_once()



@pytest.mark.parametrize("minimum", [10, 20, 100])
def test_backup_reserve_accepts_zero_despite_battery_minimum(platforms, minimum):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    entity = rig.batches[0][0]
    rig.coordinator.item_to_thing_uid = {"battery_state_of_charge_minimum": "thing"}
    rig.coordinator.data = {
        "battery_state_of_charge_minimum": SimpleNamespace(parsed=SimpleNamespace(value=minimum)),
    }
    rig.coordinator.async_update_hems_battery_backup_state_of_charge = AsyncMock()
    assert entity.native_min_value == 0
    asyncio.run(entity.async_set_native_value(0))
    rig.coordinator.async_update_hems_battery_backup_state_of_charge.assert_awaited_once_with(
        "12345678-1234-1234-1234-123456789abc", 0,
    )


def test_backup_reserve_displays_pending_target_separately_from_readback(platforms):
    rig = _setup(platforms.number, {"thing": _thing(kiwigridKind="battery")})
    entity = rig.batches[0][0]
    rig.coordinator.item_to_thing_uid = {"battery_backup_state_of_charge": "thing"}
    rig.coordinator.data = {"battery_backup_state_of_charge": SimpleNamespace(parsed=SimpleNamespace(value=15))}
    rig.coordinator.pending_backup_reserves[entity._device_id] = SimpleNamespace(value=25)
    assert entity.native_value == 25
    assert entity.assumed_state
    assert entity.extra_state_attributes == {"pending": True, "confirmed_value": 15}
    rig.coordinator.pending_backup_reserves.clear()
    assert entity.native_value == 15
    assert not entity.assumed_state
