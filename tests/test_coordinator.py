from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any

import pytest

from .module_loader import load_component_module_with_stubs, make_module


def _load_coordinator_module():
    package_name = "solarwatt_manager_coordinator_test"

    class ConfigEntryAuthFailed(Exception):
        pass

    class SolarwattError(Exception):
        pass

    class SolarwattAuthError(SolarwattError):
        pass

    class DataUpdateCoordinator:
        @classmethod
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, *, logger, name, update_interval):
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data = {}

        def async_update_listeners(self):
            return None

    @dataclass
    class SOLARWATTItem:
        name: str
        raw: dict[str, Any]
        parsed: Any
        oh_type: str | None
        editable: bool
        label: str | None
        category: str | None

    constants = {
        "OPTIMIZATION_CONFIG_FIELDS": ("lowest_power", "max_power", "min_runtime", "min_resttime", "must_runtime", "target_time.capacity", "target_time.target_time", "dynamic_tariff.capacity", "dynamic_tariff.operation_time", "dynamic_tariff.target_state_of_charge"),
        "CONF_KIWIGRID_OVERRIDE_DURATION": "kiwigrid_override_duration",
        "CONF_KIWIGRID_HEMS_SCAN_INTERVAL": "kiwigrid_hems_scan_interval",
        "CONF_KIWIGRID_FLOW_SCAN_INTERVAL": "kiwigrid_flow_scan_interval",
        "CONF_KIWIGRID_STATS_SCAN_INTERVAL": "kiwigrid_stats_scan_interval",
        "CONF_KIWIGRID_PROFILE_CACHE_INTERVAL": "kiwigrid_profile_cache_interval",
        "CONF_SCAN_INTERVAL": "scan_interval",
        "DEFAULT_KIWIGRID_HEMS_SCAN_INTERVAL": 120,
        "DEFAULT_KIWIGRID_PROFILE_CACHE_INTERVAL": 3600,
        "DEFAULT_SCAN_INTERVAL": 15,
        "MAX_SCAN_INTERVAL": 3600,
        "MIN_SCAN_INTERVAL": 10,
        "get_kiwigrid_hems_credentials": lambda options: (
            str(options.get("kiwigrid_hems_username") or "").strip(),
            str(options.get("kiwigrid_hems_password") or "").strip(),
        ),
    }

    module = load_component_module_with_stubs(
        "coordinator",
        package_name=package_name,
        stubs={
            "homeassistant": make_module("homeassistant"),
            "homeassistant.core": make_module(
                "homeassistant.core",
                HomeAssistant=object,
                callback=lambda func: func,
            ),
            "homeassistant.exceptions": make_module(
                "homeassistant.exceptions",
                ConfigEntryAuthFailed=ConfigEntryAuthFailed,
            ),
            "homeassistant.helpers": make_module("homeassistant.helpers"),
            "homeassistant.helpers.event": make_module(
                "homeassistant.helpers.event", async_call_later=lambda *args: lambda: None,
            ),
            "homeassistant.helpers.update_coordinator": make_module(
                "homeassistant.helpers.update_coordinator",
                DataUpdateCoordinator=DataUpdateCoordinator,
            ),
            f"{package_name}.client": make_module(
                f"{package_name}.client",
                SOLARWATTClient=object,
                SolarwattError=SolarwattError,
                SolarwattAuthError=SolarwattAuthError,
            ),
            f"{package_name}.const": make_module(
                f"{package_name}.const",
                **constants,
            ),
            f"{package_name}.entity_helpers": make_module(
                f"{package_name}.entity_helpers",
                detach_entityless_thing_devices=lambda *args: None,
                ensure_parent_devices_registered=lambda *args: None,
                get_hems_device_id=lambda thing, uid: thing.get("properties", {}).get("identifier", uid),
                update_manager_device_info=lambda *args: None,
            ),
            f"{package_name}.hems_api": make_module(
                f"{package_name}.hems_api",
                item_names_to_thing_uids=lambda *args: {},
            ),
            f"{package_name}.state_parser": make_module(
                f"{package_name}.state_parser",
                SOLARWATTItem=SOLARWATTItem,
                parse_state=lambda state, pattern, item_type: state,
            ),
            f"{package_name}.thing_matching": make_module(
                f"{package_name}.thing_matching",
                canonicalize_thing_key=lambda value: str(value or ""),
                merge_thing_records=lambda current, incoming: {
                    **current,
                    **incoming,
                },
                resolve_thing_uid=lambda current, thing, uid: uid,
            ),
        },
    )
    return module, SolarwattError, SolarwattAuthError, ConfigEntryAuthFailed


coordinator_module, SolarwattError, SolarwattAuthError, ConfigEntryAuthFailed = (
    _load_coordinator_module()
)


class FakeEntry:
    def __init__(self, *, hems_enabled: bool):
        self.options = {
            "scan_interval": 15,
            "kiwigrid_hems_username": "cloud-user" if hems_enabled else "",
            "kiwigrid_hems_password": "cloud-password" if hems_enabled else "",
            "kiwigrid_hems_scan_interval": 60,
        }
        self.reauth_calls = 0

    def async_start_reauth(self, hass):
        self.reauth_calls += 1


class FakeClient:
    def __init__(self, *, local_enabled: bool = True):
        self.host = "manager.local" if local_enabled else ""
        self.username = "installer" if local_enabled else ""
        self.password = "password" if local_enabled else ""
        self.local_result: Any = [_item("local_power", "100 W")]
        self.hems_result: Any = [_item("hems_stats", "2 kWh")]
        self.flow_result: Any = [_item("hems_flow", "50 W")]
        self.hems_partial_errors: tuple[str, ...] = ()
        self.local_calls = 0
        self.hems_calls = 0
        self.flow_calls = 0
        self.hems_requests: list[dict[str, Any]] = []

    async def async_get_energy_overview_items(self):
        self.local_calls += 1
        return _result_or_raise(self.local_result)

    async def async_get_hems_items(self, **kwargs):
        self.hems_calls += 1
        self.hems_requests.append(kwargs)
        return _result_or_raise(self.hems_result)

    async def async_get_hems_energy_flow_items(self, **kwargs):
        self.flow_calls += 1
        return _result_or_raise(self.flow_result)

def _item(name: str, state: str) -> dict[str, Any]:
    return {
        "name": name,
        "state": state,
        "type": "Number",
        "editable": False,
    }


def _result_or_raise(result):
    if isinstance(result, Exception):
        raise result
    return list(result)


def _coordinator(*, local_enabled: bool = True, hems_enabled: bool = True):
    entry = FakeEntry(hems_enabled=hems_enabled)
    client = FakeClient(local_enabled=local_enabled)
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)
    return coordinator, entry, client


def test_gateway_metadata_is_cached_outside_regular_energy_polling(monkeypatch):
    coordinator, _, client = _coordinator()
    payload = {"kiwiOsEdgeVersion": "10.26.36.0", "futureField": 1}
    calls = []
    registered = []

    async def get_gateway_info():
        calls.append(True)
        return payload

    client.async_get_gateway_info = get_gateway_info
    monkeypatch.setattr(
        coordinator_module, "update_manager_device_info",
        lambda hass, entry, info: registered.append(info),
    )
    asyncio.run(coordinator.async_refresh_gateway_info())
    asyncio.run(coordinator._async_update_data())
    assert coordinator.gateway_info is payload
    assert registered == [payload]
    assert calls == [True]

    payload = {"kiwiOsEdgeVersion": "10.27.0.0"}
    asyncio.run(coordinator.async_refresh_gateway_info())
    assert coordinator.gateway_info is payload
    assert registered[-1] is payload


@pytest.mark.parametrize("error", [SolarwattError("missing endpoint"), SolarwattAuthError("denied")])
def test_optional_gateway_failure_preserves_cache_and_energy_updates(error, caplog):
    coordinator, entry, client = _coordinator()
    cached = {"kiwiOsEdgeVersion": "10.26.36.0"}
    coordinator.gateway_info = cached

    async def get_gateway_info():
        raise error

    client.async_get_gateway_info = get_gateway_info
    asyncio.run(coordinator.async_refresh_gateway_info())
    assert coordinator.gateway_info is cached
    assert asyncio.run(coordinator._async_update_data())["local_power"]
    assert entry.reauth_calls == 0
    assert "optional gateway info" in caplog.text


def test_cloud_only_does_not_request_gateway_info():
    coordinator, _, _ = _coordinator(local_enabled=False)
    asyncio.run(coordinator.async_refresh_gateway_info())
    assert coordinator.gateway_info == {}


@pytest.mark.parametrize("fail", [False, True])
def test_gateway_refresh_runs_once_per_day_including_failed_attempts(monkeypatch, fail):
    coordinator, _, client = _coordinator()
    now = 100.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    calls = []

    async def get_gateway_info():
        calls.append(now)
        if fail:
            raise SolarwattError("unavailable")
        return {"kiwiOsEdgeVersion": str(len(calls))}

    client.async_get_gateway_info = get_gateway_info
    asyncio.run(coordinator.async_refresh_gateway_info())
    now += 86399
    asyncio.run(coordinator._async_update_data())
    assert len(calls) == 1
    now += 1
    asyncio.run(coordinator._async_update_data())
    asyncio.run(coordinator._async_update_data())
    assert len(calls) == 2
    if not fail:
        assert coordinator.gateway_info["kiwiOsEdgeVersion"] == "2"

    # Manual refresh bypasses the daily limit and restarts the interval.
    now += 60
    asyncio.run(coordinator.async_refresh_gateway_info())
    assert len(calls) == 3
    now += 86400
    asyncio.run(coordinator._async_update_data())
    assert len(calls) == 4


def test_local_failure_keeps_hems_source_available():
    coordinator, _, client = _coordinator()
    client.local_result = SolarwattError("local unavailable")

    result = asyncio.run(coordinator._async_update_data())

    assert set(result) == {"hems_stats", "hems_flow"}
    assert coordinator.local_last_error == "local unavailable"
    assert coordinator.hems_last_error is None


def test_hems_credentials_enable_cloud_polling_without_legacy_checkbox():
    coordinator, entry, client = _coordinator(local_enabled=False)
    entry.options["kiwigrid_hems_enabled"] = False

    result = asyncio.run(coordinator._async_update_data())

    assert set(result) == {"hems_stats", "hems_flow"}
    assert client.hems_calls == 1
    assert client.flow_calls == 1


def test_cached_local_data_survives_later_failure(monkeypatch):
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: 0.0)
    coordinator, _, client = _coordinator()
    first_result = asyncio.run(coordinator._async_update_data())
    client.local_result = SolarwattError("local unavailable")
    client.flow_result = [_item("hems_flow", "60 W")]
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: 15.0)

    second_result = asyncio.run(coordinator._async_update_data())

    assert "local_power" in first_result
    assert "local_power" in second_result
    assert second_result["hems_flow"].raw["state"] == "60 W"


def test_partial_auth_failure_starts_reauth_without_hiding_cloud_data():
    coordinator, entry, client = _coordinator()
    client.local_result = SolarwattAuthError("invalid local credentials")

    result = asyncio.run(coordinator._async_update_data())

    assert set(result) == {"hems_stats", "hems_flow"}
    assert entry.reauth_calls == 1


def test_hems_endpoint_partial_failure_keeps_source_available(caplog):
    coordinator, _, client = _coordinator(local_enabled=False)
    client.hems_partial_errors = (
        "analytics_finance_year: Timeout while requesting GET /v13/analytics/finance year",
    )

    with caplog.at_level(logging.WARNING):
        result = asyncio.run(coordinator._async_update_data())

    assert set(result) == {"hems_stats", "hems_flow"}
    assert coordinator.hems_last_error is None
    assert coordinator.hems_partial_errors == client.hems_partial_errors
    assert not any("became unavailable" in message for message in caplog.messages)


def test_one_hems_subsource_failure_keeps_source_available():
    coordinator, _, client = _coordinator(local_enabled=False)
    client.hems_result = SolarwattError("stats unavailable")

    result = asyncio.run(coordinator._async_update_data())

    assert set(result) == {"hems_flow"}
    assert coordinator.hems_last_error is None
    assert coordinator.hems_partial_errors == (
        "Unable to fetch KiwiGrid HEMS data: stats unavailable",
    )


def test_single_source_auth_failure_raises_config_entry_auth_failed():
    coordinator, entry, client = _coordinator(hems_enabled=False)
    client.local_result = SolarwattAuthError("invalid local credentials")

    with pytest.raises(ConfigEntryAuthFailed):
        asyncio.run(coordinator._async_update_data())

    assert entry.reauth_calls == 0


def test_hems_failures_are_retried_only_after_backoff(caplog):
    coordinator, _, client = _coordinator(local_enabled=False)
    client.hems_result = SolarwattError("stats unavailable")
    client.flow_result = SolarwattError("flow unavailable")

    with caplog.at_level(logging.WARNING):
        with pytest.raises(SolarwattError):
            asyncio.run(coordinator._async_update_data())
        with pytest.raises(SolarwattError):
            asyncio.run(coordinator._async_update_data())

    assert client.hems_calls == 1
    assert client.flow_calls == 1
    assert caplog.messages.count(
        "KiwiGrid HEMS became unavailable: Unable to fetch KiwiGrid HEMS data: "
        "stats unavailable; Unable to fetch KiwiGrid HEMS energy flow: flow unavailable"
    ) == 1


def test_separate_cloud_intervals_keep_local_updates_fast(monkeypatch):
    now = 0.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    entry = FakeEntry(hems_enabled=True)
    entry.options.update({
        "kiwigrid_hems_scan_interval": 120,
        "kiwigrid_flow_scan_interval": 30,
        "kiwigrid_stats_scan_interval": 300,
        "kiwigrid_profile_cache_interval": 1800,
    })
    client = FakeClient()
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)

    for tick in range(0, 301, 15):
        now = float(tick)
        result = asyncio.run(coordinator._async_update_data())
        assert set(result) == {"local_power", "hems_stats", "hems_flow"}

    assert client.local_calls == 21
    assert client.flow_calls == 11
    assert [(request["refresh_devices"], request["refresh_statistics"])
            for request in client.hems_requests] == [
        (True, True), (True, False), (True, False), (False, True),
    ]
    assert all(request["profile_cache_interval"] == 1800 for request in client.hems_requests)


def test_cloud_can_poll_faster_than_local_devices(monkeypatch):
    now = 0.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    entry = FakeEntry(hems_enabled=True)
    entry.options.update({
        "scan_interval": 60,
        "kiwigrid_hems_scan_interval": 120,
        "kiwigrid_flow_scan_interval": 15,
        "kiwigrid_stats_scan_interval": 30,
    })
    client = FakeClient()
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)

    for tick in (0, 15, 30):
        now = float(tick)
        asyncio.run(coordinator._async_update_data())

    assert coordinator.update_interval.total_seconds() == 15
    assert client.local_calls == 1
    assert client.flow_calls == 3
    assert [(request["refresh_devices"], request["refresh_statistics"])
            for request in client.hems_requests] == [(True, True), (False, True)]


def test_legacy_options_keep_custom_flow_and_statistics_intervals(monkeypatch):
    now = 0.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    entry = FakeEntry(hems_enabled=True)
    entry.options.update({"scan_interval": 30, "kiwigrid_hems_scan_interval": 90})
    client = FakeClient()
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)

    for tick in (0, 30, 60, 90):
        now = float(tick)
        asyncio.run(coordinator._async_update_data())

    assert client.local_calls == 4
    assert client.flow_calls == 4
    assert client.hems_calls == 2
    assert all(request["refresh_statistics"] for request in client.hems_requests)
    assert all(request["profile_cache_interval"] == 3600 for request in client.hems_requests)


def test_flow_failure_respects_backoff_and_invalidation(monkeypatch):
    now = 0.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    entry = FakeEntry(hems_enabled=True)
    entry.options.update({
        "kiwigrid_flow_scan_interval": 30,
        "kiwigrid_stats_scan_interval": 300,
    })
    client = FakeClient()
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)
    asyncio.run(coordinator._async_update_data())
    client.flow_result = SolarwattError("flow unavailable")

    for tick in (30, 45, 60, 75):
        now = float(tick)
        asyncio.run(coordinator._async_update_data())
    assert client.flow_calls == 2

    now = 90.0
    asyncio.run(coordinator._async_update_data())
    assert client.flow_calls == 3
    coordinator.invalidate_hems_cache()
    client.flow_result = [_item("hems_flow", "70 W")]
    result = asyncio.run(coordinator._async_update_data())

    assert result["hems_flow"].raw["state"] == "70 W"
    assert client.flow_calls == 4
    assert client.hems_requests[-1]["refresh_devices"]
    assert client.hems_requests[-1]["refresh_statistics"]


def test_failed_statistics_do_not_retry_on_device_only_polls(monkeypatch):
    now = 0.0
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    entry = FakeEntry(hems_enabled=True)
    entry.options["kiwigrid_stats_scan_interval"] = 300
    client = FakeClient()
    coordinator = coordinator_module.SOLARWATTCoordinator(object(), entry, client)
    client.hems_result = SolarwattError("endpoints unavailable")

    for tick in (0, 15, 60, 120, 300):
        now = float(tick)
        asyncio.run(coordinator._async_update_data())

    assert [(request["refresh_devices"], request["refresh_statistics"])
            for request in client.hems_requests] == [
        (True, True), (True, False), (True, False), (True, True),
    ]



@pytest.mark.parametrize("duration", [0, 15])
def test_switch_duration_and_override_reset_refresh(duration):
    from unittest.mock import AsyncMock

    coordinator, entry, client = _coordinator()
    entry.options["kiwigrid_override_duration"] = duration
    client.async_set_hems_device_optimization_state = AsyncMock()
    client.async_clear_hems_device_optimization_state = AsyncMock()
    coordinator.async_refresh_things = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_set_hems_device_optimization_state("device", "ON"))
    client.async_set_hems_device_optimization_state.assert_awaited_once_with(
        "device", "ON", duration_of_override=duration or None,
        username="cloud-user", password="cloud-password",
    )
    asyncio.run(coordinator.async_clear_hems_device_optimization_state("device"))
    client.async_clear_hems_device_optimization_state.assert_awaited_once_with(
        "device", username="cloud-user", password="cloud-password",
    )
    assert coordinator.async_refresh_things.await_count == 2
    assert coordinator.async_request_refresh.await_count == 2


@pytest.mark.parametrize("field,value", [
    ("unknown", 1), ("min_runtime", -1), ("min_runtime", True), ("min_runtime", 1.5),
    ("max_power", 2_147_483_648), ("target_time.target_time", 86_400_000),
    ("target_time.target_time", 60001),
    ("dynamic_tariff.operation_time", 25), ("dynamic_tariff.target_state_of_charge", 101),
])
def test_config_values_rejected_before_api(field, value):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_update_hems_device_optimization_config = AsyncMock()
    with pytest.raises(coordinator_module.SolarwattError):
        asyncio.run(coordinator.async_update_hems_device_optimization_config("device", field, value))
    client.async_update_hems_device_optimization_config.assert_not_awaited()


@pytest.mark.parametrize("field,value", [("min_runtime", 5), ("dynamic_tariff.capacity", 9000), ("dynamic_tariff.operation_time", 2), ("dynamic_tariff.target_state_of_charge", 80)])
def test_config_update_refreshes_device_metadata(field, value):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_update_hems_device_optimization_config = AsyncMock()
    coordinator.async_refresh_things = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_update_hems_device_optimization_config("device", field, value))
    client.async_update_hems_device_optimization_config.assert_awaited_once_with(
        "device", field, value, username="cloud-user", password="cloud-password",
    )
    coordinator.async_refresh_things.assert_awaited_once()
    coordinator.async_request_refresh.assert_awaited_once()



def test_config_reset_refreshes_metadata_without_assuming_state():
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_reset_hems_device_optimization_config = AsyncMock()
    coordinator.async_refresh_things = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_reset_hems_device_optimization_config("device"))
    client.async_reset_hems_device_optimization_config.assert_awaited_once_with(
        "device", username="cloud-user", password="cloud-password",
    )
    coordinator.async_refresh_things.assert_awaited_once()
    coordinator.async_request_refresh.assert_awaited_once()


def test_dynamic_tariff_mode_refreshes_metadata():
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_set_hems_device_optimization_mode = AsyncMock()
    coordinator.async_refresh_things = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_set_hems_device_optimization_mode("device", "DYNAMIC_TARIFF"))
    client.async_set_hems_device_optimization_mode.assert_awaited_once_with(
        "device", "DYNAMIC_TARIFF", username="cloud-user", password="cloud-password",
    )
    coordinator.async_refresh_things.assert_awaited_once()
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.parametrize("error", [None, SolarwattError("write failed")])
def test_backup_reserve_awaits_write_and_only_schedules_on_success(error):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_set_hems_battery_backup_state_of_charge = AsyncMock(side_effect=error)
    coordinator.async_request_refresh = AsyncMock()
    coordinator._hems_last_attempt = 123
    async def run():
        operation = coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25)
        if error:
            with pytest.raises(SolarwattError, match="write failed"):
                await operation
        else:
            await operation
    asyncio.run(run())
    client.async_set_hems_battery_backup_state_of_charge.assert_awaited_once_with(
        "battery", 0.25, username="cloud-user", password="cloud-password",
    )
    if error:
        coordinator.async_request_refresh.assert_not_awaited()
        assert coordinator._hems_last_attempt == 123
    else:
        assert coordinator._cancel_backup_poll is not None
        coordinator.async_request_refresh.assert_not_awaited()
        assert coordinator._hems_last_attempt == 123


@pytest.mark.parametrize("value", [-1, -0.01, 101, True, float("nan"), float("inf"), "25"])
def test_backup_reserve_rejects_invalid_percentage(value):
    coordinator, _, _ = _coordinator()
    with pytest.raises(SolarwattError):
        asyncio.run(coordinator.async_update_hems_battery_backup_state_of_charge("battery", value))


def test_backup_reserve_cancellation_stops_write_without_background_refresh():
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    coordinator.async_request_refresh = AsyncMock()
    async def run():
        started = asyncio.Event()
        stopped = asyncio.Event()
        async def write(*args, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        client.async_set_hems_battery_backup_state_of_charge = write
        task = asyncio.create_task(coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert stopped.is_set()
        coordinator.async_request_refresh.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize("value", [10, 100])
def test_backup_reserve_accepts_bounds(value):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    client.async_set_hems_battery_backup_state_of_charge = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_update_hems_battery_backup_state_of_charge("battery", value))
    client.async_set_hems_battery_backup_state_of_charge.assert_awaited_once_with(
        "battery", value / 100, username="cloud-user", password="cloud-password",
    )


@pytest.mark.parametrize("result", ["confirmed", "timeout", "unload"])
def test_backup_reserve_pending_readback_and_cleanup(monkeypatch, result):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    coordinator, _, client = _coordinator()
    timers = []
    cancel_timer = Mock()
    def schedule(hass, delay, callback):
        timers.append((delay, callback))
        return cancel_timer if delay == 60 else Mock()
    monkeypatch.setattr(coordinator_module, "async_call_later", schedule)
    async def write(*args, **kwargs):
        assert coordinator.pending_backup_reserves["battery"].value == 25
    client.async_set_hems_battery_backup_state_of_charge = AsyncMock(side_effect=write)
    coordinator.async_request_refresh = AsyncMock()
    asyncio.run(coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25))
    assert timers[0][0] == 60
    assert timers[1][0] == 5
    coordinator.item_to_thing_uid = {"battery_backup_state_of_charge": "thing"}
    coordinator.things = {"thing": {"properties": {"identifier": "battery"}}}
    coordinator._confirm_backup_reserves({
        "battery_backup_state_of_charge": SimpleNamespace(parsed=SimpleNamespace(value=15)),
    })
    assert coordinator.pending_backup_reserves["battery"].value == 25
    if result == "confirmed":
        coordinator._confirm_backup_reserves({
            "battery_backup_state_of_charge": SimpleNamespace(parsed=SimpleNamespace(value=25)),
        })
        cancel_timer.assert_called_once()
    elif result == "timeout":
        timers[0][1](None)
    else:
        coordinator.clear_pending_backup_reserves()
        cancel_timer.assert_called_once()
    assert not coordinator.pending_backup_reserves


def test_failed_backup_write_restores_readback_immediately():
    coordinator, _, client = _coordinator()
    async def fail(*args, **kwargs):
        assert coordinator.pending_backup_reserves["battery"].value == 25
        raise SolarwattError("write failed")
    client.async_set_hems_battery_backup_state_of_charge = fail
    with pytest.raises(SolarwattError):
        asyncio.run(coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25))
    assert not coordinator.pending_backup_reserves


def test_old_backup_write_failure_does_not_remove_newer_target():
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    coordinator.async_request_refresh = AsyncMock()
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()
        async def write(device_id, value, **kwargs):
            if value == 0.25:
                started.set()
                await release.wait()
                raise SolarwattError("old write failed")
        client.async_set_hems_battery_backup_state_of_charge = write
        old = asyncio.create_task(coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25))
        await started.wait()
        await coordinator.async_update_hems_battery_backup_state_of_charge("battery", 30)
        release.set()
        with pytest.raises(SolarwattError):
            await old
        assert coordinator.pending_backup_reserves["battery"].value == 30
    asyncio.run(run())


def test_unload_during_backup_write_does_not_schedule_timer(monkeypatch):
    from unittest.mock import AsyncMock, Mock

    coordinator, _, client = _coordinator()
    schedule = Mock()
    monkeypatch.setattr(coordinator_module, "async_call_later", schedule)
    coordinator.async_request_refresh = AsyncMock()
    async def write(*args, **kwargs):
        coordinator.clear_pending_backup_reserves()
    client.async_set_hems_battery_backup_state_of_charge = write
    asyncio.run(coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25))
    schedule.assert_not_called()
    coordinator.async_request_refresh.assert_not_awaited()
    assert not coordinator.pending_backup_reserves


def test_targeted_reserve_readback_updates_sensor_without_other_requests(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    monkeypatch.setattr(coordinator_module, "parse_state", lambda state, *args: SimpleNamespace(value=float(state.split()[0])))
    coordinator, _, client = _coordinator()
    coordinator.item_to_thing_uid = {"battery_backup_state_of_charge": "battery"}
    old = _item("battery_backup_state_of_charge", "30 %")
    coordinator._hems_items_cache = [old, _item("other", "99")]
    coordinator.data = {"battery_backup_state_of_charge": coordinator._to_item(old["name"], old), "other": object()}
    preserved = coordinator.data["other"]
    coordinator.pending_backup_reserves["battery"] = coordinator_module.PendingBackupReserve(10, lambda: None)
    client.async_get_hems_battery_items = AsyncMock(return_value=[_item("battery_backup_state_of_charge", "10 %")])
    asyncio.run(coordinator._async_readback_backup_reserves())
    assert coordinator.data["battery_backup_state_of_charge"].parsed.value == 10
    assert coordinator.data["other"] is preserved
    assert coordinator._hems_items_cache[0]["state"] == "10 %"
    assert not coordinator.pending_backup_reserves
    assert coordinator._cancel_backup_poll is None
    assert client.local_calls == client.flow_calls == client.hems_calls == 0
    client.async_get_hems_battery_items.assert_awaited_once()


def test_failed_reserve_readback_stops_instead_of_retrying():
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    coordinator.pending_backup_reserves["battery"] = coordinator_module.PendingBackupReserve(10, lambda: None)
    client.async_get_hems_battery_items = AsyncMock(side_effect=SolarwattError("unavailable"))
    asyncio.run(coordinator._async_readback_backup_reserves())
    assert not coordinator.pending_backup_reserves
    assert coordinator._cancel_backup_poll is None
    client.async_get_hems_battery_items.assert_awaited_once()


def test_backup_readback_five_second_schedule_is_bounded_and_shared(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    now = 0.0
    timers = []
    def schedule(hass, delay, callback):
        timer = {"at": now + delay, "callback": callback, "cancelled": False}
        timers.append(timer)
        def cancel():
            timer["cancelled"] = True
        return cancel
    monkeypatch.setattr(coordinator_module, "async_call_later", schedule)
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now)
    coordinator, _, client = _coordinator()
    coordinator.hass = SimpleNamespace(async_create_task=asyncio.create_task)
    coordinator._hems_flow_scan_interval = 30
    interval = coordinator.update_interval
    client.async_set_hems_battery_backup_state_of_charge = AsyncMock()
    client.async_get_hems_battery_items = AsyncMock(return_value=[])
    async def run():
        nonlocal now
        await coordinator.async_update_hems_battery_backup_state_of_charge("battery-a", 25)
        await coordinator.async_update_hems_battery_backup_state_of_charge("battery-b", 30)
        assert len([t for t in timers if t["at"] == 5]) == 1
        for tick in range(5, 66, 5):
            now = float(tick)
            for timer in list(timers):
                if not timer["cancelled"] and timer["at"] <= now:
                    timer["cancelled"] = True
                    timer["callback"](None)
            task = coordinator._backup_readback_task
            if task is not None:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        assert client.async_get_hems_battery_items.await_count == 11
        assert not coordinator.pending_backup_reserves
        assert coordinator._cancel_backup_poll is None
        assert coordinator.update_interval == interval
        assert coordinator._hems_flow_scan_interval == 30
        assert client.hems_calls == client.flow_calls == client.local_calls == 0
    asyncio.run(run())


@pytest.mark.parametrize("stop", ["unload", "timeout"])
def test_backup_readback_cancels_inflight_request_without_late_publish(monkeypatch, stop):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    timers = []
    monkeypatch.setattr(coordinator_module, "async_call_later", lambda hass, delay, callback: (timers.append((delay, callback)) or (lambda: None)))
    coordinator, _, client = _coordinator()
    coordinator.hass = SimpleNamespace(async_create_task=asyncio.create_task)
    client.async_set_hems_battery_backup_state_of_charge = AsyncMock()
    async def run():
        entered = asyncio.Event()
        exited = asyncio.Event()
        async def read(**kwargs):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                exited.set()
        client.async_get_hems_battery_items = read
        await coordinator.async_update_hems_battery_backup_state_of_charge("battery", 25)
        coordinator.async_update_listeners = Mock()
        next(callback for delay, callback in timers if delay == 5)(None)
        task = coordinator._backup_readback_task
        await entered.wait()
        if stop == "unload":
            await coordinator.async_stop_backup_readback()
            coordinator.async_update_listeners.assert_not_called()
        else:
            next(callback for delay, callback in timers if delay == 60)(None)
            with pytest.raises(asyncio.CancelledError):
                await task
            coordinator.async_update_listeners.assert_called_once()
        assert exited.is_set()
        assert not coordinator.pending_backup_reserves
        assert coordinator._backup_readback_task is None
        assert coordinator._cancel_backup_poll is None
        assert coordinator.data == {}
    asyncio.run(run())


def test_recent_normal_battery_poll_is_reused_by_fast_readback(monkeypatch):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    coordinator.pending_backup_reserves["battery"] = coordinator_module.PendingBackupReserve(10, lambda: None)
    coordinator._hems_battery_last_attempt = 100
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: 103)
    client.async_get_hems_battery_items = AsyncMock()
    asyncio.run(coordinator._async_readback_backup_reserves())
    client.async_get_hems_battery_items.assert_not_awaited()
    assert coordinator._cancel_backup_poll is not None


def test_schedule_fetch_and_update_are_read_back(monkeypatch):
    from unittest.mock import AsyncMock

    coordinator, _, client = _coordinator()
    original = {
        "monday": [
            {
                "start": "09:00",
                "end": "10:00",
                "mode": "BATTERY_CHARGE",
                "isUserSchedule": True,
            }
        ]
    }
    client.async_get_hems_device_schedule = AsyncMock(return_value=original)
    client.async_set_hems_device_schedule = AsyncMock()

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(coordinator_module.asyncio, "sleep", no_wait)
    assert asyncio.run(coordinator.async_get_hems_device_schedule("battery-id")) == original
    assert coordinator.hems_schedule_day_inputs["battery-id"]["monday"] == "on09:00-10:00"

    edited = {"monday": [], "tuesday": []}
    result = asyncio.run(coordinator.async_set_hems_device_schedule("battery-id", edited))

    client.async_set_hems_device_schedule.assert_awaited_once_with(
        "battery-id", edited, username="cloud-user", password="cloud-password",
    )
    assert client.async_get_hems_device_schedule.await_count == 2
    assert result == {"readback_matches": False}
    assert coordinator.hems_schedules["battery-id"] == original
    assert "battery-id" not in coordinator.hems_schedule_day_inputs
    assert coordinator.hems_schedule_put_results["battery-id"] == result
