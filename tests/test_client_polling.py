from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import pytest

from .module_loader import (
    load_component_module,
    load_component_module_with_stubs,
    make_module,
)


class FakeKiwiGridHEMSError(Exception):
    pass


class FakeKiwiGridHEMSAuthError(FakeKiwiGridHEMSError):
    pass


class FakeKiwiGridHEMSConnectionError(FakeKiwiGridHEMSError):
    pass


class FakeKiwiGridHEMSProtocolError(FakeKiwiGridHEMSError):
    pass


class FakeKiwiGridHEMSClient:
    instances: list["FakeKiwiGridHEMSClient"] = []

    def __init__(self, session, *, username="", password="", **kwargs):
        self.enabled = bool(username and password)
        self.calls: dict[str, int] = {}
        self.active_requests = 0
        self.max_active_requests = 0
        self.fail_all = False
        self.persistent_battery_failure = False
        self.instances.append(self)

    async def async_ensure_authenticated(self):
        self.calls["authenticate"] = self.calls.get("authenticate", 0) + 1

    def __getattr__(self, name):
        if not name.startswith("async_"):
            raise AttributeError(name)

        async def _endpoint(**kwargs):
            call_count = self.calls.get(name, 0) + 1
            self.calls[name] = call_count
            self.active_requests += 1
            self.max_active_requests = max(
                self.max_active_requests,
                self.active_requests,
            )
            try:
                await asyncio.sleep(0)
                if self.fail_all:
                    raise FakeKiwiGridHEMSConnectionError(
                        f"{name} temporarily unavailable"
                    )
                if name == "async_get_battery" and (
                    call_count == 2 or self.persistent_battery_failure
                ):
                    raise FakeKiwiGridHEMSConnectionError(
                        "battery temporarily unavailable"
                    )
                if name.startswith("async_get_analytics"):
                    return {
                        "timeseries": [
                            {"id": "cost", "aggregated": float(call_count)},
                        ]
                    }
                return [{"endpoint": name, "call": call_count}]
            finally:
                self.active_requests -= 1

        return _endpoint


captured_payloads: list[dict] = []
captured_name_payloads: list[dict] = []


def _hems_payloads_to_items(**payloads):
    captured_payloads.append(payloads)
    return []


def _hems_device_names_by_id(**payloads):
    captured_name_payloads.append(payloads)
    return {}


hems_client = load_component_module("hems_client")

PACKAGE_NAME = "solarwatt_manager_client_polling_test"
client_module = load_component_module_with_stubs(
    "client",
    package_name=PACKAGE_NAME,
    stubs={
        "homeassistant": make_module("homeassistant"),
        "homeassistant.helpers": make_module("homeassistant.helpers"),
        "homeassistant.helpers.update_coordinator": make_module(
            "homeassistant.helpers.update_coordinator",
            UpdateFailed=Exception,
        ),
        f"{PACKAGE_NAME}.hems_client": make_module(
            f"{PACKAGE_NAME}.hems_client",
            KiwiGridHEMSAuthError=FakeKiwiGridHEMSAuthError,
            KiwiGridHEMSClient=FakeKiwiGridHEMSClient,
            KiwiGridHEMSConnectionError=FakeKiwiGridHEMSConnectionError,
            KiwiGridHEMSError=FakeKiwiGridHEMSError,
            KiwiGridHEMSProtocolError=FakeKiwiGridHEMSProtocolError,
            consumers_endpoint_to_items=lambda payload: [],
            consumption_composition_to_items=lambda payload: [],
            selfsupply_endpoint_to_items=hems_client.selfsupply_endpoint_to_items,
            energy_flow_endpoint_to_items=lambda payload, **kwargs: [],
            hems_device_names_by_id=_hems_device_names_by_id,
            hems_payloads_to_items=_hems_payloads_to_items,
            hems_payloads_to_things=lambda **payloads: [],
            is_analytics_payload=hems_client.is_analytics_payload,
            merge_analytics_aggregates=hems_client.merge_analytics_aggregates,
            optimization_reset_config=hems_client.optimization_reset_config,
            summary_anchor_time_window=hems_client.summary_anchor_time_window,
        ),
        f"{PACKAGE_NAME}.hems_api": make_module(
            f"{PACKAGE_NAME}.hems_api",
            ENERGY_OVERVIEW_PATH="/energy-overview",
            THINGS_PATH="/things",
            GATEWAY_INFO_PATH="/rest/hems-configurator/public/gateway/info",
            energy_overview_to_items=lambda payload: [],
            hems_configurator_to_things=lambda payload: [],
            kiwigrid_flow_thing=lambda: {},
        ),
    },
)


def _client():
    client = object.__new__(client_module.SOLARWATTClient)
    client._session = object()
    client.host = "manager.local"
    client._hems_client = None
    client._hems_client_credentials = None
    client._hems_payload_cache = {}
    client._hems_config_lock = asyncio.Lock()
    client._hems_daily_analytics_cache = {}
    client._hems_daily_analytics_retry_at = {}
    client._hems_daily_analytics_delay = timedelta(0)
    client._hems_profile_updated_at = None
    client._hems_endpoint_errors = {}
    client.hems_partial_errors = ()
    client._log = logging.getLogger(__name__)
    return client


def test_gateway_info_uses_local_endpoint_and_preserves_complete_response():
    client = _client()
    payload = {
        "serialNumber": "TEST-SERIAL",
        "kiwiOsEdgeVersion": "10.26.36.0",
        "emSetupFeatureVersion": "4.72.0.5",
        "futureField": {"value": 1},
    }
    requests = []

    async def get_json(path, **kwargs):
        requests.append(path)
        return payload

    client._async_get_json_endpoint = get_json
    assert asyncio.run(client.async_get_gateway_info()) is payload
    assert requests == ["/rest/hems-configurator/public/gateway/info"]


@pytest.mark.parametrize("payload", [None, [], "invalid"])
def test_gateway_info_rejects_non_object_response(payload):
    client = _client()

    async def get_json(*args, **kwargs):
        return payload

    client._async_get_json_endpoint = get_json
    with pytest.raises(client_module.SolarwattProtocolError):
        asyncio.run(client.async_get_gateway_info())


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_gateway_info_wraps_http_errors(status):
    client = _client()

    async def get_json(*args, **kwargs):
        raise client_module.ClientResponseError(None, (), status=status)

    client._async_get_json_endpoint = get_json
    expected = (
        client_module.SolarwattAuthError if status in (401, 403)
        else client_module.SolarwattConnectionError
    )
    with pytest.raises(expected):
        asyncio.run(client.async_get_gateway_info())


@pytest.mark.parametrize("error", [asyncio.TimeoutError(), ValueError("invalid JSON")])
def test_gateway_info_wraps_transport_and_json_errors(error):
    client = _client()

    async def get_json(*args, **kwargs):
        raise error

    client._async_get_json_endpoint = get_json
    with pytest.raises(client_module.SolarwattError):
        asyncio.run(client.async_get_gateway_info())


def test_hems_poll_retries_one_transient_endpoint_sequentially():
    FakeKiwiGridHEMSClient.instances.clear()
    captured_payloads.clear()
    client = _client()

    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    asyncio.run(client.async_get_hems_items(username="user", password="password"))

    hems = FakeKiwiGridHEMSClient.instances[0]
    assert len(FakeKiwiGridHEMSClient.instances) == 1
    assert 1 < hems.max_active_requests <= 4
    assert hems.calls["async_get_battery"] == 3
    assert hems.calls["async_get_analytics_consumption_work_today"] == 2
    assert captured_payloads[-1]["batteries"] == [
        {"endpoint": "async_get_battery", "call": 3}
    ]
    assert client.hems_partial_errors == ()


def test_hems_poll_reuses_cache_after_sequential_retry_fails():
    FakeKiwiGridHEMSClient.instances.clear()
    captured_payloads.clear()
    client = _client()

    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    first_battery_payload = captured_payloads[-1]["batteries"]
    hems = FakeKiwiGridHEMSClient.instances[0]
    hems.persistent_battery_failure = True

    asyncio.run(client.async_get_hems_items(username="user", password="password"))

    assert hems.calls["async_get_battery"] == 3
    assert captured_payloads[-1]["batteries"] == first_battery_payload
    assert client.hems_partial_errors == (
        "batteries: battery temporarily unavailable",
    )


def test_hems_poll_skips_retries_and_fails_when_all_endpoints_are_unavailable():
    FakeKiwiGridHEMSClient.instances.clear()
    client = _client()
    hems = client._get_hems_client("user", "password")
    hems.fail_all = True

    with pytest.raises(
        client_module.SolarwattConnectionError,
        match="All requested KiwiGrid HEMS endpoints failed",
    ):
        asyncio.run(client.async_get_hems_items(username="user", password="password"))

    assert hems.calls["async_get_battery"] == 1


def test_flow_poll_reuses_cached_device_metadata():
    FakeKiwiGridHEMSClient.instances.clear()
    captured_name_payloads.clear()
    client = _client()

    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    hems = FakeKiwiGridHEMSClient.instances[0]
    device_calls_before = hems.calls["async_get_devices"]

    asyncio.run(
        client.async_get_hems_energy_flow_items(
            username="user",
            password="password",
        )
    )

    assert hems.calls["async_get_devices"] == device_calls_before
    assert captured_name_payloads[-1]["devices"] == client._hems_payload_cache[
        "devices"
    ]


def test_initial_thing_discovery_can_reuse_poll_payloads():
    FakeKiwiGridHEMSClient.instances.clear()
    client = _client()

    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    hems = FakeKiwiGridHEMSClient.instances[0]
    endpoint_calls_before = dict(hems.calls)

    asyncio.run(
        client.async_get_hems_things(
            username="user",
            password="password",
            include_energy_flow=True,
            use_cached=True,
        )
    )

    assert hems.calls == endpoint_calls_before


def test_energy_overview_returns_only_canonical_items(monkeypatch):
    client = _client()
    requested_paths = []

    async def _get_json(path, *, where):
        requested_paths.append(path)
        return {"production": 123}

    monkeypatch.setattr(
        client_module,
        "energy_overview_to_items",
        lambda payload: [{"name": "production"}],
    )
    client._async_get_json_endpoint = _get_json

    assert asyncio.run(client.async_get_energy_overview_items()) == [
        {"name": "production"}
    ]
    assert requested_paths == [client_module.ENERGY_OVERVIEW_PATH]


def test_local_things_use_only_hems_configurator_endpoint():
    client = _client()
    calls = 0

    async def _get_hems_configurator_things():
        nonlocal calls
        calls += 1
        return [{"UID": "current-thing"}]

    client.async_get_hems_configurator_things = _get_hems_configurator_things

    assert asyncio.run(client.async_get_things()) == [{"UID": "current-thing"}]
    assert calls == 1


def test_device_only_poll_reuses_all_statistics_payloads(monkeypatch):
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 3600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    previous = captured_payloads[-1]
    before = dict(hems.calls)

    asyncio.run(client.async_get_hems_items(**kwargs, refresh_statistics=False))

    for name, calls in before.items():
        if name.startswith("async_get_analytics") or name == "async_get_user_profile":
            assert hems.calls[name] == calls
    for key, payload in previous.items():
        if key.startswith("analytics_"):
            assert captured_payloads[-1][key] is payload
    assert hems.calls["async_get_devices"] == before["async_get_devices"] + 1


def test_statistics_only_poll_reuses_device_payloads():
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 3600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    previous = captured_payloads[-1]
    before = dict(hems.calls)

    asyncio.run(client.async_get_hems_items(**kwargs, refresh_devices=False))

    assert hems.calls["async_get_devices"] == before["async_get_devices"]
    assert hems.calls["async_get_battery"] == before["async_get_battery"]
    assert hems.calls["async_get_user_profile"] == 1
    assert hems.calls["async_get_analytics_consumption_work_today"] == 2
    assert captured_payloads[-1]["devices"] is previous["devices"]
    assert captured_payloads[-1]["batteries"] is previous["batteries"]


def test_profile_cache_expires_at_configured_duration(monkeypatch):
    now = 0.0
    monkeypatch.setattr(client_module.time, "monotonic", lambda: now)
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    profile = captured_payloads[-1]["user_profile"]

    now = 599.0
    asyncio.run(client.async_get_hems_items(**kwargs))
    assert hems.calls["async_get_user_profile"] == 1
    assert captured_payloads[-1]["user_profile"] is profile

    now = 600.0
    asyncio.run(client.async_get_hems_items(**kwargs))
    assert hems.calls["async_get_user_profile"] == 2
    assert captured_payloads[-1]["user_profile"] != profile


def test_expired_profile_failure_keeps_cache_and_retries_later(monkeypatch):
    now = 0.0
    monkeypatch.setattr(client_module.time, "monotonic", lambda: now)
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    profile = captured_payloads[-1]["user_profile"]
    original_getter = hems.async_get_user_profile

    async def failed_profile():
        raise FakeKiwiGridHEMSConnectionError("profile unavailable")

    monkeypatch.setattr(hems, "async_get_user_profile", failed_profile)
    now = 600.0
    asyncio.run(client.async_get_hems_items(**kwargs))
    assert captured_payloads[-1]["user_profile"] is profile
    assert client._hems_profile_updated_at == 0.0
    assert "user_profile: profile unavailable" in client.hems_partial_errors

    monkeypatch.setattr(hems, "async_get_user_profile", original_getter)
    now = 720.0
    asyncio.run(client.async_get_hems_items(**kwargs))
    assert client._hems_profile_updated_at == 720.0
    assert not client.hems_partial_errors
    assert captured_payloads[-1]["user_profile"] != profile


def test_cached_profile_does_not_mask_portal_outage():
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 3600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    hems.fail_all = True

    with pytest.raises(client_module.SolarwattConnectionError):
        asyncio.run(client.async_get_hems_items(**kwargs))
    assert hems.calls["async_get_user_profile"] == 1


def test_credentials_change_clears_profile_cache_and_endpoint_errors():
    client = _client()
    asyncio.run(client.async_get_hems_items(
        username="first", password="password", profile_cache_interval=3600,
    ))
    old_hems = client._hems_client
    client._hems_endpoint_errors["devices"] = "devices: unavailable"

    asyncio.run(client.async_get_hems_items(
        username="second", password="password", profile_cache_interval=3600,
    ))

    assert client._hems_client is not old_hems
    assert client._hems_client.calls["async_get_user_profile"] == 1
    assert not client.hems_partial_errors


def test_unpolled_statistics_keep_partial_errors_until_recovery(monkeypatch):
    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 3600}
    hems = client._get_hems_client("user", "password")
    original_getter = hems.async_get_analytics_finance

    async def malformed_finance():
        return {"unexpected": True}

    monkeypatch.setattr(hems, "async_get_analytics_finance", malformed_finance)
    asyncio.run(client.async_get_hems_items(**kwargs))
    errors = client.hems_partial_errors
    assert any("analytics_finance:" in error for error in errors)

    asyncio.run(client.async_get_hems_items(**kwargs, refresh_statistics=False))
    assert client.hems_partial_errors == errors

    monkeypatch.setattr(hems, "async_get_analytics_finance", original_getter)
    asyncio.run(client.async_get_hems_items(**kwargs, refresh_devices=False))
    assert not client.hems_partial_errors
    assert captured_payloads[-1]["analytics_finance_year"]


def test_flow_recovery_clears_errors_from_discovery(monkeypatch):
    client = _client()
    hems = client._get_hems_client("user", "password")
    original_getter = hems.async_get_energy_flow

    async def failed_flow():
        raise FakeKiwiGridHEMSConnectionError("flow unavailable")

    monkeypatch.setattr(hems, "async_get_energy_flow", failed_flow)
    asyncio.run(client.async_get_hems_items(
        username="user", password="password", include_energy_flow=True,
    ))
    assert "energy_flow: flow unavailable" in client.hems_partial_errors

    monkeypatch.setattr(hems, "async_get_energy_flow", original_getter)
    asyncio.run(client.async_get_hems_energy_flow_items(username="user", password="password"))
    asyncio.run(client.async_get_hems_items(username="user", password="password"))

    assert not client.hems_partial_errors


def test_selfsupply_flow_cache_failure_and_recovery(monkeypatch):
    client = _client()
    hems = client._get_hems_client("user", "password")
    payload = {"self_sufficiency": 0.75, "extra": {"retained": True}}
    calls = 0

    async def get_selfsupply():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise FakeKiwiGridHEMSConnectionError("temporarily unavailable")
        return payload

    monkeypatch.setattr(hems, "async_get_home_selfsupply", get_selfsupply)
    for _ in range(3):
        items = asyncio.run(client.async_get_hems_energy_flow_items(
            username="user", password="password",
        ))
        assert items[0]["state"] == "75 %"
        assert client._hems_payload_cache["home_selfsupply"] is payload
    assert calls == 3
    assert "home_selfsupply" not in client._hems_endpoint_errors

    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    assert calls == 3
    assert "home_selfsupply" not in captured_payloads[-1]


def test_selfsupply_auth_failure_propagates(monkeypatch):
    client = _client()
    hems = client._get_hems_client("user", "password")

    async def fail():
        raise FakeKiwiGridHEMSAuthError("expired")

    monkeypatch.setattr(hems, "async_get_home_selfsupply", fail)
    with pytest.raises(client_module.SolarwattAuthError):
        asyncio.run(client.async_get_hems_energy_flow_items(
            username="user", password="password",
        ))



def test_composition_cache_survives_failure(monkeypatch):
    client = _client()
    hems = client._get_hems_client("user", "password")
    payload = {"battery": 1.0, "grid": 0.0, "pv": 0.0}
    calls = 0

    async def get_composition():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise FakeKiwiGridHEMSConnectionError("offline")
        return payload

    monkeypatch.setattr(hems, "async_get_home_consumption_composition", get_composition)
    monkeypatch.setattr(client_module, "consumption_composition_to_items", hems_client.consumption_composition_to_items)
    for _ in range(3):
        items = asyncio.run(client.async_get_hems_energy_flow_items(username="user", password="password"))
        assert items[0]["state"] == "100 %"
        assert client._hems_payload_cache["home_consumption_composition"] is payload
    assert "home_consumption_composition" not in client._hems_endpoint_errors
    asyncio.run(client.async_get_hems_items(username="user", password="password"))
    assert calls == 3
    assert "home_consumption_composition" not in captured_payloads[-1]



def test_config_updates_preserve_other_fields_and_serialize(monkeypatch):
    from copy import deepcopy

    client = _client()
    hems = client._get_hems_client("user", "password")
    remote = [{"id": "device", "supported_configs": ["TARGET_TIME.CAPACITY", "TARGET_TIME.TARGET_TIME"],
               "config": {"optimization_mode": "DEPARTURE_TIME", "lowest_power": 3500,
                          "target_time": {"capacity": 30000, "target_time": 50400000}}}]
    sent = []

    async def get():
        result = deepcopy(remote)
        await asyncio.sleep(0)
        return result

    async def update(device_id, config):
        assert device_id == "device"
        sent.append(deepcopy(config))
        remote[0]["config"] = deepcopy(config)

    monkeypatch.setattr(hems, "async_get_device_optimizations", get)
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)

    async def run():
        await asyncio.gather(
            client.async_update_hems_device_optimization_config("device", "target_time.capacity", 35000, username="user", password="password"),
            client.async_update_hems_device_optimization_config("device", "target_time.target_time", 54000000, username="user", password="password"),
        )

    asyncio.run(run())
    assert len(sent) == 2
    assert sent[-1] == {"optimization_mode": "DEPARTURE_TIME", "lowest_power": 3500,
                        "target_time": {"capacity": 35000, "target_time": 54000000}}
    assert client._hems_payload_cache["device_optimizations"][0]["config"] == sent[-1]


def test_config_update_sends_only_portal_fields(monkeypatch):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    current = {"optimization_mode": "DEPARTURE_TIME", "min_runtime": 0, "min_resttime": 0,
               "lowest_power": 4200, "max_power": 11000, "must_runtime": None, "user_importance": "HIGH",
               "target_time": {"capacity": 30000, "target_time": 28800000, "extra": 1}}
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=[{
        "id": "device", "supported_configs": ["TARGET_TIME.TARGET_TIME"], "config": current,
    }]))
    update = AsyncMock()
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)

    asyncio.run(client.async_update_hems_device_optimization_config(
        "device", "target_time.target_time", 39600000, username="user", password="password",
    ))
    update.assert_awaited_once_with("device", {
        "optimization_mode": "DEPARTURE_TIME", "lowest_power": 4200, "max_power": 11000,
        "min_runtime": 0, "min_resttime": 0, "target_time": {"capacity": 30000, "target_time": 39600000},
    })
    cached = client._hems_payload_cache["device_optimizations"][0]["config"]
    assert cached["user_importance"] == "HIGH"
    assert cached["target_time"]["target_time"] == 39600000


def test_config_update_outside_departure_mode_omits_target_time(monkeypatch):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=[{
        "id": "device", "supported_configs": ["LOWEST_POWER", "TARGET_TIME.TARGET_TIME"],
        "config": {"optimization_mode": "PV_EXCESS", "lowest_power": 3500,
                   "target_time": {"capacity": 30000, "target_time": 50400000}},
    }]))
    update = AsyncMock()
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)

    asyncio.run(client.async_update_hems_device_optimization_config(
        "device", "lowest_power", 4200, username="user", password="password",
    ))
    update.assert_awaited_once_with("device", {"optimization_mode": "PV_EXCESS", "lowest_power": 4200})

    update.reset_mock()
    with pytest.raises(client_module.SolarwattError, match="departure time optimization mode"):
        asyncio.run(client.async_update_hems_device_optimization_config(
            "device", "target_time.target_time", 54000000, username="user", password="password",
        ))
    update.assert_not_awaited()


@pytest.mark.parametrize("supported,config", [([], {}), (["MIN_RUNTIME"], {}),
    (["TARGET_TIME.CAPACITY"], {"optimization_mode": "DEPARTURE_TIME", "target_time": {"capacity": 1}})])
def test_config_write_rejects_missing_or_unsupported_metadata(monkeypatch, supported, config):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=[{
        "id": "device", "supported_configs": supported, "config": config,
    }]))
    update = AsyncMock()
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)
    with pytest.raises(client_module.SolarwattError):
        asyncio.run(client.async_update_hems_device_optimization_config(
            "device", supported[0].lower() if supported else "min_runtime", 1,
            username="user", password="password",
        ))
    update.assert_not_awaited()


@pytest.mark.parametrize("error_type,expected", [
    (FakeKiwiGridHEMSAuthError, client_module.SolarwattAuthError),
    (FakeKiwiGridHEMSConnectionError, client_module.SolarwattConnectionError),
])
def test_config_write_errors_preserve_cached_values(monkeypatch, error_type, expected):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    payload = [{"id": "device", "supported_configs": ["MIN_RUNTIME"],
                "config": {"optimization_mode": "PV_EXCESS", "min_runtime": 5}}]
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=payload))
    monkeypatch.setattr(hems, "async_update_device_optimization_config", AsyncMock(side_effect=error_type("failed")))
    with pytest.raises(expected):
        asyncio.run(client.async_update_hems_device_optimization_config(
            "device", "min_runtime", 3, username="user", password="password",
        ))
    assert payload[0]["config"]["min_runtime"] == 5



@pytest.mark.parametrize("fail", [False, True])
def test_config_reset_reads_fresh_defaults_and_only_updates_after_success(monkeypatch, fail):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    payload = [{"id": "device", "config": {"optimization_mode": "PV_EXCESS", "min_runtime": 5},
                "config_defaults": {"optimization_mode": "NOT_OPTIMIZED", "min_runtime": 0},
                "supported_configs": ["MIN_RUNTIME"]}]
    getter = AsyncMock(return_value=payload)
    setter = AsyncMock(side_effect=FakeKiwiGridHEMSConnectionError("offline") if fail else None)
    monkeypatch.setattr(hems, "async_get_device_optimizations", getter)
    monkeypatch.setattr(hems, "async_update_device_optimization_config", setter)
    request = client.async_reset_hems_device_optimization_config("device", username="user", password="password")
    if fail:
        with pytest.raises(client_module.SolarwattConnectionError):
            asyncio.run(request)
    else:
        asyncio.run(request)
    getter.assert_awaited_once()
    setter.assert_awaited_once_with("device", {"optimization_mode": "PV_EXCESS", "min_runtime": 0})
    assert payload[0]["config"]["min_runtime"] == (5 if fail else 0)


@pytest.mark.parametrize("mode", ["PV_EXCESS", "DEPARTURE_TIME", "DYNAMIC_TARIFF"])
def test_tariff_write_preserves_siblings_and_uses_active_mode(monkeypatch, mode):
    from unittest.mock import AsyncMock
    from copy import deepcopy

    client = _client()
    hems = client._get_hems_client("user", "password")
    current = {"optimization_mode": mode, "lowest_power": 15,
               "dynamic_tariff": {"capacity": 12000, "target_state_of_charge": 80},
               "target_time": {"capacity": 30000, "target_time": 28800000},
               "user_importance": {"value": 1}}
    original = deepcopy(current)
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=[{
        "id": "device", "supported_configs": ["LOWEST_POWER", "DYNAMIC_TARIFF.CAPACITY"],
        "config": current,
    }]))
    update = AsyncMock()
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)
    asyncio.run(client.async_update_hems_device_optimization_config(
        "device", "lowest_power", 1600, username="user", password="password",
    ))
    sent = update.call_args.args[1]
    assert ("dynamic_tariff" in sent) == (mode == "DYNAMIC_TARIFF")
    assert ("target_time" in sent) == (mode == "DEPARTURE_TIME")
    assert "user_importance" not in sent
    update.reset_mock()
    if mode == "DYNAMIC_TARIFF":
        asyncio.run(client.async_update_hems_device_optimization_config(
            "device", "dynamic_tariff.capacity", 9000, username="user", password="password",
        ))
        assert update.call_args.args[1]["dynamic_tariff"] == {"capacity": 9000, "target_state_of_charge": 80}
        assert "dynamic_tariff.capacity" not in update.call_args.args[1]
    else:
        with pytest.raises(client_module.SolarwattError, match="dynamic tariff optimization mode"):
            asyncio.run(client.async_update_hems_device_optimization_config(
                "device", "dynamic_tariff.capacity", 9000, username="user", password="password",
            ))
        update.assert_not_awaited()
    assert current == original


def test_concurrent_tariff_updates_preserve_other_settings(monkeypatch):
    from copy import deepcopy

    client = _client()
    hems = client._get_hems_client("user", "password")
    remote = [{"id": "device", "supported_configs": ["DYNAMIC_TARIFF.CAPACITY", "DYNAMIC_TARIFF.TARGET_STATE_OF_CHARGE"],
               "config": {"optimization_mode": "DYNAMIC_TARIFF",
                          "dynamic_tariff": {"capacity": 12000, "target_state_of_charge": 80}}}]

    async def get():
        result = deepcopy(remote)
        await asyncio.sleep(0)
        return result

    async def update(device_id, config):
        remote[0]["config"] = deepcopy(config)

    monkeypatch.setattr(hems, "async_get_device_optimizations", get)
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)

    async def run():
        await asyncio.gather(
            client.async_update_hems_device_optimization_config("device", "dynamic_tariff.capacity", 9000, username="user", password="password"),
            client.async_update_hems_device_optimization_config("device", "dynamic_tariff.target_state_of_charge", 90, username="user", password="password"),
        )

    asyncio.run(run())
    assert remote[0]["config"]["dynamic_tariff"] == {"capacity": 9000, "target_state_of_charge": 90}


@pytest.mark.parametrize("tariff", [None, {}, {"capacity": 12000}, {"capacity": 12000, "target_state_of_charge": None}])
@pytest.mark.parametrize("field", ["lowest_power", "dynamic_tariff.capacity"])
def test_incomplete_tariff_prevents_any_config_write(monkeypatch, tariff, field):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    payload = [{"id": "device", "supported_configs": ["LOWEST_POWER", "DYNAMIC_TARIFF.CAPACITY", "DYNAMIC_TARIFF.TARGET_STATE_OF_CHARGE"],
                "config": {"optimization_mode": "DYNAMIC_TARIFF", "dynamic_tariff": tariff}}]
    monkeypatch.setattr(hems, "async_get_device_optimizations", AsyncMock(return_value=payload))
    update = AsyncMock()
    monkeypatch.setattr(hems, "async_update_device_optimization_config", update)
    with pytest.raises(client_module.SolarwattError, match="incomplete"):
        asyncio.run(client.async_update_hems_device_optimization_config(
            "device", field, 9000, username="user", password="password",
        ))
    update.assert_not_awaited()
    assert payload[0]["config"]["dynamic_tariff"] is tariff


@pytest.mark.parametrize("error", [None, FakeKiwiGridHEMSError("write failed"), TimeoutError()])
def test_backup_reserve_invalidates_battery_cache_only_after_success(monkeypatch, error):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    update = AsyncMock(side_effect=error)
    monkeypatch.setattr(hems, "async_set_battery_backup_state_of_charge", update, raising=False)
    cached = [{"backup_state_of_charge": 0.15}]
    client._hems_payload_cache["batteries"] = cached
    async def run():
        operation = client.async_set_hems_battery_backup_state_of_charge(
            "battery", 0.25, username="user", password="password",
        )
        if error:
            with pytest.raises(client_module.SolarwattConnectionError):
                await operation
        else:
            await operation
    asyncio.run(run())
    update.assert_awaited_once_with("battery", 0.25)
    if error:
        assert client._hems_payload_cache["batteries"] is cached
    else:
        assert "batteries" not in client._hems_payload_cache


def test_pending_reserve_poll_fetches_battery_once_and_reuses_other_payloads():
    from unittest.mock import AsyncMock

    client = _client()
    kwargs = {"username": "user", "password": "password", "profile_cache_interval": 3600}
    asyncio.run(client.async_get_hems_items(**kwargs))
    hems = client._hems_client
    battery = AsyncMock(return_value=[{"backup_state_of_charge": 0.1}])
    hems.async_get_battery = battery
    before = dict(hems.calls)
    previous = captured_payloads[-1]
    asyncio.run(client.async_get_hems_battery_items(username="user", password="password"))
    for name, count in before.items():
        if name.startswith("async_get_"):
            assert hems.calls[name] == count
    battery.assert_awaited_once()
    assert captured_payloads[-1]["batteries"] == [{"backup_state_of_charge": 0.1}]
    assert client._hems_payload_cache["devices"] is previous["devices"]
    assert client._hems_payload_cache["analytics_consumption"] is previous["analytics_consumption"]


@pytest.mark.parametrize("error", [FakeKiwiGridHEMSError("offline"), FakeKiwiGridHEMSAuthError("expired"), TimeoutError()])
def test_targeted_battery_readback_preserves_cache_on_error(error):
    from unittest.mock import AsyncMock

    client = _client()
    hems = client._get_hems_client("user", "password")
    hems.async_get_battery = AsyncMock(side_effect=error)
    previous = [{"backup_state_of_charge": 0.3}]
    client._hems_payload_cache["batteries"] = previous
    expected = client_module.SolarwattAuthError if isinstance(error, FakeKiwiGridHEMSAuthError) else client_module.SolarwattConnectionError
    with pytest.raises(expected):
        asyncio.run(client.async_get_hems_battery_items(username="user", password="password"))
    assert client._hems_payload_cache["batteries"] is previous
    hems.async_get_battery.assert_awaited_once()
