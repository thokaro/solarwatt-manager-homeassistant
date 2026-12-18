from __future__ import annotations

import asyncio
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from .module_loader import load_component_module

hems_client = load_component_module("hems_client")
KiwiGridHEMSClient = hems_client.KiwiGridHEMSClient
KiwiGridHEMSAuthError = hems_client.KiwiGridHEMSAuthError
KiwiGridHEMSConnectionError = hems_client.KiwiGridHEMSConnectionError
consumers_endpoint_to_items = hems_client.consumers_endpoint_to_items
energy_flow_endpoint_to_items = hems_client.energy_flow_endpoint_to_items
hems_payloads_to_items = hems_client.hems_payloads_to_items
hems_payloads_to_things = hems_client.hems_payloads_to_things


BATTERY_ID = "9c319824-bda6-4bbd-ac20-764dc1cfa34c"
EVSTATION_ID = "8695a754-d66c-430c-9fa6-374bac0965b3"
PV_ID = "95c5e9fb-e3d1-42b7-9a03-fd024ca58b9e"
GRID_METER_ID = "e34b5f52-bf2a-43b5-a2fb-caf2ed624624"
SMART_HEATER_ID = "700ff539-7ae2-4802-83f8-afa1949ec7d0"
ANALYTICS_PRODUCTION_PAYLOAD = {
    "timeseries": [
        {
            "name": "PowerProduced",
            "aggregated": 60237,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerProduced",
            "unit": "WATT",
            "values": {
                "2026-07-03T20:05+02:00": 445,
                "2026-07-03T20:10+02:00": 381,
            },
        },
        {
            "name": "PowerOut",
            "aggregated": 61111,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerOut",
            "unit": "WATT",
            "values": {"2026-07-03T20:10+02:00": 6},
        },
        {
            "name": "PowerBuffered",
            "aggregated": 3895,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerBuffered",
            "unit": "WATT",
            "values": {"2026-07-03T20:10+02:00": 0},
        },
        {
            "name": "PowerACOut",
            "aggregated": 60237,
            "guid": PV_ID,
            "id": f"{PV_ID}~PowerACOut",
            "unit": "WATT",
            "values": {"2026-07-03T20:10+02:00": 381},
        },
    ],
    "resolution": "PT5M",
    "time_zone": "Europe/Berlin",
    "devices": [{"id": PV_ID, "name": "PV Anlage", "type": "PV"}],
}
ANALYTICS_STORAGE_PAYLOAD = {
    "timeseries": [
        {
            "name": "PowerACIn",
            "aggregated": 5959,
            "guid": BATTERY_ID,
            "id": f"{BATTERY_ID}~PowerACIn",
            "unit": "WATT",
            "values": {
                "2026-07-03T20:05+02:00": 0,
                "2026-07-03T20:10+02:00": 0,
                "2026-07-03T23:55+02:00": None,
            },
        },
        {
            "name": "PowerACOut",
            "aggregated": 6800,
            "guid": BATTERY_ID,
            "id": f"{BATTERY_ID}~PowerACOut",
            "unit": "WATT",
            "values": {
                "2026-07-03T20:05+02:00": 0,
                "2026-07-03T20:10+02:00": 0,
            },
        },
        {
            "name": "PowerBuffered",
            "aggregated": 3895,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerBuffered",
            "unit": "WATT",
            "values": {
                "2026-07-03T20:05+02:00": 445,
                "2026-07-03T20:10+02:00": 2618,
            },
        },
        {
            "name": "PowerReleased",
            "aggregated": 6761,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerReleased",
            "unit": "WATT",
            "values": {
                "2026-07-03T20:05+02:00": 0,
                "2026-07-03T20:10+02:00": 0,
            },
        },
        {
            "name": "StateOfCharge",
            "guid": BATTERY_ID,
            "id": f"{BATTERY_ID}~StateOfCharge",
            "unit": "PERCENT",
            "values": {
                "2026-07-03T23:50+02:00": 39,
                "2026-07-03T23:55+02:00": 39,
            },
        },
    ],
    "resolution": "PT5M",
    "time_zone": "Europe/Berlin",
    "devices": [
        {
            "id": BATTERY_ID,
            "name": "SOLARWATT Battery vision three",
            "state_device": "OK",
            "type": "BATTERY",
        }
    ],
}
ANALYTICS_INDEPENDENCE_PAYLOAD = {
    "timeseries": [
        {
            "name": "Autarky",
            "aggregated": 100,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~Autarky",
            "unit": "PERCENT",
            "values": {
                "2026-07-04T07:00+02:00": 100,
                "2026-07-04T08:00+02:00": 99,
            },
        },
        {
            "name": "SelfConsumptionRate",
            "aggregated": 100,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~SelfConsumptionRate",
            "unit": "PERCENT",
            "values": {
                "2026-07-04T07:00+02:00": 100,
                "2026-07-04T08:00+02:00": 100,
            },
        },
    ],
    "resolution": "PT1H",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_STORAGE_MONTH_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkACIn",
            "aggregated": 64691,
            "guid": BATTERY_ID,
            "id": f"{BATTERY_ID}~WorkACIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-08T00:00+02:00": 10596},
        },
        {
            "name": "WorkReleased",
            "aggregated": 57093,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkReleased",
            "unit": "WATTHOUR",
            "values": {"2026-07-08T00:00+02:00": 7267},
        },
    ],
    "resolution": "P1D",
    "time_zone": "Europe/Berlin",
    "devices": [
        {"id": BATTERY_ID, "name": "SOLARWATT Battery vision three", "type": "BATTERY"}
    ],
}
ANALYTICS_STORAGE_YEAR_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkACIn",
            "aggregated": 1072447,
            "guid": BATTERY_ID,
            "id": f"{BATTERY_ID}~WorkACIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-01T00:00+02:00": 64691},
        },
        {
            "name": "WorkBuffered",
            "aggregated": 1064067,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkBuffered",
            "unit": "WATTHOUR",
            "values": {"2026-07-01T00:00+02:00": 62551},
        },
    ],
    "resolution": "P1M",
    "time_zone": "Europe/Berlin",
    "devices": [
        {"id": BATTERY_ID, "name": "SOLARWATT Battery vision three", "type": "BATTERY"}
    ],
}
ANALYTICS_INDEPENDENCE_MONTH_PAYLOAD = {
    "timeseries": [
        {
            "name": "Autarky",
            "aggregated": 98,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~Autarky",
            "unit": "PERCENT",
            "values": {"2026-07-08T00:00+02:00": 93},
        },
        {
            "name": "SelfConsumptionRate",
            "aggregated": 49,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~SelfConsumptionRate",
            "unit": "PERCENT",
            "values": {"2026-07-08T00:00+02:00": 65},
        },
    ],
    "resolution": "P1D",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_INDEPENDENCE_YEAR_PAYLOAD = {
    "timeseries": [
        {
            "name": "Autarky",
            "aggregated": 68,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~Autarky",
            "unit": "PERCENT",
            "values": {"2026-07-01T00:00+02:00": 98},
        },
        {
            "name": "SelfConsumptionRate",
            "aggregated": 28,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~SelfConsumptionRate",
            "unit": "PERCENT",
            "values": {"2026-07-01T00:00+02:00": 49},
        },
    ],
    "resolution": "P1M",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_CONSUMPTION_PAYLOAD = {
    "timeseries": [
        {
            "name": "PowerConsumed",
            "aggregated": 12036,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerConsumed",
            "unit": "WATT",
            "values": {
                "2026-07-03T23:05+02:00": 688,
                "2026-07-03T23:10+02:00": 659,
                "2026-07-03T23:15+02:00": None,
            },
        },
        {
            "name": "PowerIn",
            "aggregated": 404,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~PowerIn",
            "unit": "WATT",
            "values": {
                "2026-07-03T23:05+02:00": 13,
                "2026-07-03T23:10+02:00": 3,
                "2026-07-03T23:15+02:00": None,
            },
        },
    ],
    "resolution": "PT5M",
    "time_zone": "Europe/Berlin",
    "devices": [
        {
            "id": "8695a754-d66c-430c-9fa6-374bac0965b3",
            "name": "Keba P30 PV-Edition",
            "state_device": "OK",
            "type": "EV_STATION",
        }
    ],
}
ANALYTICS_FINANCE_PAYLOAD = {
    "timeseries": [
        {
            "name": "Revenue",
            "aggregated": 1234,
            "unit": "CENT",
            "values": {
                "2026-07-04T10:00+02:00": 11,
                "2026-07-04T11:00+02:00": 12,
            },
        }
    ],
    "resolution": "PT1H",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_FINANCE_MONTH_PAYLOAD = {
    "timeseries": [
        {
            "name": "cost",
            "aggregated": 0.44,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~cost",
            "unit": "CURRENCY",
            "values": {"2026-07-01T00:00+02:00": 0.44},
        },
        {
            "name": "profit",
            "aggregated": 23.31,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~profit",
            "unit": "CURRENCY",
            "values": {"2026-07-01T00:00+02:00": 23.31},
        },
    ],
    "resolution": "P1D",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_FINANCE_YEAR_PAYLOAD = {
    "timeseries": [
        {
            "name": "cost",
            "aggregated": 11.23,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~cost",
            "unit": "CURRENCY",
            "values": {"2026-07-01T00:00+02:00": 0.44},
        },
        {
            "name": "balance",
            "aggregated": 684.87,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~balance",
            "unit": "CURRENCY",
            "values": {"2026-07-01T00:00+02:00": 22.87},
        },
    ],
    "resolution": "P1M",
    "time_zone": "Europe/Berlin",
}
ANALYTICS_CONSUMPTION_YEAR_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkConsumed",
            "aggregated": 4477421,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkConsumed",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 817066},
        },
        {
            "name": "WorkACIn",
            "aggregated": 2680271,
            "guid": EVSTATION_ID,
            "id": f"{EVSTATION_ID}~WorkACIn",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 533884},
        },
    ],
    "resolution": "P1M",
    "time_zone": "Europe/Berlin",
    "devices": [{"id": EVSTATION_ID, "name": "Keba P30 PV-Edition", "type": "EV_STATION"}],
}
ANALYTICS_CONSUMPTION_MONTH_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkConsumed",
            "aggregated": 83058,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkConsumed",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 18975},
        },
        {
            "name": "WorkACIn",
            "aggregated": 46874,
            "guid": EVSTATION_ID,
            "id": f"{EVSTATION_ID}~WorkACIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 5468},
        },
    ],
    "resolution": "P1D",
    "time_zone": "Europe/Berlin",
    "devices": [{"id": EVSTATION_ID, "name": "Keba P30 PV-Edition", "type": "EV_STATION"}],
}
ANALYTICS_CONSUMPTION_WORK_TODAY_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkConsumed",
            "aggregated": 37510,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkConsumed",
            "unit": "WATTHOUR",
            "values": {"2026-07-05T17:00+02:00": 647},
        },
        {
            "name": "WorkACIn",
            "aggregated": 25643,
            "guid": EVSTATION_ID,
            "id": f"{EVSTATION_ID}~WorkACIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-05T17:00+02:00": 0},
        },
        {
            "name": "WorkIn",
            "aggregated": 123,
            "guid": "15922327-c7d9-4fb9-ba65-9073bb627993",
            "id": "15922327-c7d9-4fb9-ba65-9073bb627993~WorkIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-05T17:00+02:00": 0},
        },
        {
            "name": "WorkIn",
            "aggregated": 456,
            "guid": "6b008e41-5453-416f-a842-a391bb7f106a",
            "id": "6b008e41-5453-416f-a842-a391bb7f106a~WorkIn",
            "unit": "WATTHOUR",
            "values": {"2026-07-05T17:00+02:00": 0},
        },
    ],
    "resolution": "PT1H",
    "time_zone": "Europe/Berlin",
    "devices": [
        {
            "id": EVSTATION_ID,
            "name": "Keba P30 PV-Edition",
            "state_device": "OK",
            "type": "EV_STATION",
        },
        {
            "id": "15922327-c7d9-4fb9-ba65-9073bb627993",
            "name": "myStrom (Waschmaschine)",
            "state_device": "OK",
            "type": "PLUG",
        },
        {
            "id": "6b008e41-5453-416f-a842-a391bb7f106a",
            "name": "myStrom (Wasserpumpe)",
            "state_device": "OK",
            "type": "PLUG",
        },
    ],
}
ANALYTICS_PRODUCTION_YEAR_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkProduced",
            "aggregated": 11338531,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkProduced",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 458532},
        },
        {
            "name": "WorkOut",
            "aggregated": 8405903,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkOut",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 228644},
        },
        {
            "name": "WorkBuffered",
            "aggregated": 1046393,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkBuffered",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 102237},
        },
        {
            "name": "WorkACOut",
            "aggregated": 11338531,
            "guid": PV_ID,
            "id": f"{PV_ID}~WorkACOut",
            "unit": "WATTHOUR",
            "values": {"2026-01-01T00:00+01:00": 458532},
        },
    ],
    "resolution": "P1M",
    "time_zone": "Europe/Berlin",
    "devices": [{"id": PV_ID, "name": "PV Anlage", "type": "PV"}],
}
ANALYTICS_PRODUCTION_MONTH_PAYLOAD = {
    "timeseries": [
        {
            "name": "WorkProduced",
            "aggregated": 203998,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkProduced",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 37728},
        },
        {
            "name": "WorkOut",
            "aggregated": 211607,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkOut",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 14798},
        },
        {
            "name": "WorkBuffered",
            "aggregated": 44878,
            "guid": GRID_METER_ID,
            "id": f"{GRID_METER_ID}~WorkBuffered",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 11163},
        },
        {
            "name": "WorkACOut",
            "aggregated": 203998,
            "guid": PV_ID,
            "id": f"{PV_ID}~WorkACOut",
            "unit": "WATTHOUR",
            "values": {"2026-07-04T00:00+02:00": 37728},
        },
    ],
    "resolution": "P1D",
    "time_zone": "Europe/Berlin",
    "devices": [{"id": PV_ID, "name": "PV Anlage", "type": "PV"}],
}


class _FakeContextResponse:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def raise_for_status(self):
        return None

    async def text(self):
        return ""


class _FakeContextSession:
    def get(self, *args, **kwargs):
        return _FakeContextResponse()


class _FakeLoginStartResponse(_FakeContextResponse):
    def __init__(self, status):
        self.status = status
        self.url = hems_client.KIWIGRID_AUTH_URL

    async def text(self):
        return "Service Unavailable"


class _FakeLoginStartSession:
    def __init__(self, status):
        self.status = status

    def get(self, *args, **kwargs):
        return _FakeLoginStartResponse(self.status)


def test_hems_context_empty_body_returns_empty_context():
    client = KiwiGridHEMSClient(_FakeContextSession())

    assert asyncio.run(client._async_fetch_context()) == {}


class _TimeoutRecordingResponse(_FakeContextResponse):
    headers = {"Content-Type": "application/json"}

    async def json(self):
        return {"timeseries": []}


class _TimeoutRecordingSession:
    """Session stub that records the timeout each request was given."""

    def __init__(self):
        self.timeouts = []

    def get(self, *args, **kwargs):
        self.timeouts.append(kwargs.get("timeout"))
        return _TimeoutRecordingResponse()


@pytest.mark.parametrize(
    ("getter", "expected"),
    [
        ("async_get_analytics_finance", 10),
        ("async_get_analytics_consumption_work_today", 10),
        ("async_get_analytics_production_work_today", 10),
        ("async_get_analytics_storage_work_today", 10),
        ("async_get_analytics_finance_month", hems_client.SUMMARY_REQUEST_TIMEOUT),
        ("async_get_analytics_finance_year", hems_client.SUMMARY_REQUEST_TIMEOUT),
        ("async_get_analytics_consumption_year", hems_client.SUMMARY_REQUEST_TIMEOUT),
        ("async_get_analytics_independence_month", hems_client.SUMMARY_REQUEST_TIMEOUT),
    ],
)
def test_summary_ranges_wait_longer_than_a_single_day(getter, expected):
    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, *, where, timeout=None):
            self.used_timeout = timeout
            return {"timeseries": []}

    client = FakeClient(session=None)
    asyncio.run(getattr(client, getter)())

    assert client.used_timeout == expected


def test_summary_timeout_never_shortens_a_longer_configured_timeout():
    client = KiwiGridHEMSClient(session=None, request_timeout=300)

    assert client._summary_request_timeout == 300


def test_request_timeout_is_applied_to_the_session():
    session = _TimeoutRecordingSession()
    client = KiwiGridHEMSClient(session, access_token="token")

    asyncio.run(client._async_get_json("/x", where="GET /x"))
    asyncio.run(client._async_get_json("/y", where="GET /y", timeout=45))

    assert session.timeouts == [10, 45]


@pytest.mark.parametrize("kind", ["consumption", "production", "storage"])
def test_work_today_requests_energy_series_for_the_current_day(kind):
    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, *, where, timeout=None):
            self.requested_path = path
            return {"timeseries": []}

    client = FakeClient(session=None)
    asyncio.run(getattr(client, f"async_get_analytics_{kind}_work_today")(
        from_time=datetime(2026, 9, 16, 0, 0),
        to_time=datetime(2026, 9, 16, 14, 30),
    ))
    url = urlsplit(client.requested_path)
    assert url.path == f"/analytics/{kind}"
    assert parse_qs(url.query) == {
        "from": ["2026-09-16T00:00:00"],
        "to": ["2026-09-16T14:30:00"],
        "type": ["WORK"],
        **({"isDetailed": ["true"]} if kind == "production" else {}),
    }


@pytest.mark.parametrize("kind", ["consumption", "production", "storage"])
@pytest.mark.parametrize("period", ["month", "year"])
def test_energy_summary_merge_preserves_existing_sensor_names_and_units(kind, period):
    anchor = globals()[f"ANALYTICS_{kind.upper()}_{period.upper()}_PAYLOAD"]
    today = {
        "timeseries": [dict(series, aggregated=500) for series in anchor["timeseries"]],
        "devices": anchor.get("devices", []),
    }
    merged = hems_client.merge_analytics_aggregates(anchor, today)
    key = f"analytics_{kind}_{period}"
    previous = hems_payloads_to_items(**{key: anchor})
    current = hems_payloads_to_items(**{
        key: merged,
        "analytics_production_work_today": today,
        "analytics_storage_work_today": today,
    })
    assert [item["name"] for item in current] == [item["name"] for item in previous]
    assert [item["label"] for item in current] == [item["label"] for item in previous]
    assert any(item["type"] == "Number:Energy" for item in current)
    for before, after in zip(previous, current, strict=True):
        if before["type"] != "Number:Energy":
            assert after == before
            continue
        assert after["state"].endswith(" kWh")
        assert float(after["state"].split()[0]) == pytest.approx(
            float(before["state"].split()[0]) + 0.5,
        )
    assert hems_payloads_to_things(**{
        key: merged,
        "analytics_production_work_today": today,
        "analytics_storage_work_today": today,
    }) == hems_payloads_to_things(**{key: merged})


def test_hems_login_start_http_503_is_temporary_connection_error():
    client = KiwiGridHEMSClient(
        _FakeLoginStartSession(503),
        username="user@example.com",
        password="secret",
    )

    with pytest.raises(
        KiwiGridHEMSConnectionError,
        match="HEMS login start failed with HTTP 503",
    ):
        asyncio.run(client.async_login())


def test_hems_login_start_http_401_is_authentication_error():
    client = KiwiGridHEMSClient(
        _FakeLoginStartSession(401),
        username="user@example.com",
        password="secret",
    )

    with pytest.raises(
        KiwiGridHEMSAuthError,
        match="HEMS login start failed with HTTP 401",
    ):
        asyncio.run(client.async_login())


def test_concurrent_authentication_uses_one_login():
    class FakeClient(KiwiGridHEMSClient):
        def __init__(self):
            super().__init__(session=None, username="user", password="pass")
            self.login_calls = 0

        async def async_login(self):
            self.login_calls += 1
            await asyncio.sleep(0)
            self._access_token = "token"

    client = FakeClient()

    async def _authenticate_concurrently():
        await asyncio.gather(
            *(client.async_ensure_authenticated() for _ in range(10))
        )

    asyncio.run(_authenticate_concurrently())

    assert client.login_calls == 1


def test_hems_payloads_to_items_maps_battery_measurements_without_metadata_sensors():
    items = hems_payloads_to_items(
        batteries=[
            {
                "id": BATTERY_ID,
                "name": "SOLARWATT Battery vision three",
                "type": "BATTERY",
                "manufacturer": "SOLARWATT",
                "model_code": "Battery vision three",
                "serial_number": "BAT-123",
                "firmware": "1.2.3",
                "state_device": "OK",
                "configured_in_location": True,
                "state_of_charge": 0.82,
                "backup_active": False,
                "work_capacity": 5120,
            }
        ],
    )

    states = {item["name"]: item["state"] for item in items}

    assert f"hems_battery_{BATTERY_ID.replace('-', '_')}_state_of_charge" in states
    assert states[f"hems_battery_{BATTERY_ID.replace('-', '_')}_state_of_charge"] == "82 %"
    assert states[f"hems_battery_{BATTERY_ID.replace('-', '_')}_backup_active"] == "false"
    assert states[f"hems_battery_{BATTERY_ID.replace('-', '_')}_work_capacity"] == "5120 Wh"
    assert next(
        item
        for item in items
        if item["name"] == f"hems_battery_{BATTERY_ID.replace('-', '_')}_type"
    )["entityCategory"] == "diagnostic"
    assert next(
        item
        for item in items
        if item["name"] == f"hems_battery_{BATTERY_ID.replace('-', '_')}_state_device"
    )["entityCategory"] == "diagnostic"
    assert not any(item["name"].endswith("_name") for item in items)
    assert not any(item["name"].endswith("_manufacturer") for item in items)
    assert not any(item["name"].endswith("_serial_number") for item in items)
    assert not any(item["name"].endswith("_firmware") for item in items)


@pytest.mark.parametrize("backup_active", [False, True])
@pytest.mark.parametrize("backup_available", [False, True])
@pytest.mark.parametrize("reserve", [0, 0.15, 1])
def test_battery_backup_fields_are_exposed_on_the_battery_device(
    backup_active, backup_available, reserve,
):
    battery = {
        "id": BATTERY_ID,
        "backup_active": backup_active,
        "backup_available": backup_available,
        "backup_state_of_charge": reserve,
        "battery_type": "BATTERY",
        "manufacturer": "KATEK Memmingen GmbH",
        "mode": "DISCHARGING",
        "model_code": "SolBrid 10-3-2",
        "state_of_charge": 0.92,
        "type": "BATTERY",
    }
    items = {item["name"]: item for item in hems_payloads_to_items(batteries=[battery])}
    things = hems_payloads_to_things(batteries=[battery])
    assert len(things) == 1
    assert things[0]["UID"] == BATTERY_ID
    linked_items = {
        name for channel in things[0]["channels"] for name in channel["linkedItems"]
    }
    parse_state = load_component_module("state_parser").parse_state
    expected = {
        "backup_active": (str(backup_active).lower(), None),
        "backup_available": (str(backup_available).lower(), None),
        "backup_state_of_charge": (reserve * 100, "%"),
        "mode": ("DISCHARGING", None),
        "state_of_charge": (92, "%"),
    }
    for suffix, (value, unit) in expected.items():
        name = f"hems_battery_{BATTERY_ID.replace('-', '_')}_{suffix}"
        assert name in linked_items
        item = items[name]
        parsed = parse_state(item["state"], oh_type=item["type"])
        assert (parsed.value, parsed.unit) == (value, unit)
        assert item["editable"] is False


@pytest.mark.parametrize("optional_fields", [{}, {
    "backup_active": None,
    "backup_available": None,
    "backup_state_of_charge": None,
}])
def test_battery_without_backup_fields_has_no_backup_items(optional_fields):
    items = hems_payloads_to_items(batteries=[{
        "id": BATTERY_ID, "state_of_charge": 0.92, **optional_fields,
    }])

    assert not any("_backup_" in item["name"] for item in items)


def test_hems_payloads_to_items_maps_smart_heater_temperature():
    items = hems_payloads_to_items(
        smart_heaters=[
            {
                "id": SMART_HEATER_ID,
                "configured_in_location": True,
                "firmware": "00024.10",
                "manufacturer": "my-PV GmbH",
                "model_code": "160150",
                "name": "Heizstab (AC ELWA)",
                "power_ac_in_max": 3500,
                "state_device": "OK",
                "temperature": 66.6,
                "type": "SMART_HEATER",
            }
        ],
    )

    prefix = f"hems_smart_heater_{SMART_HEATER_ID.replace('-', '_')}"
    mapped = {item["name"]: item for item in items}

    assert mapped[f"{prefix}_temperature"]["state"] == "66.6 °C"
    assert mapped[f"{prefix}_temperature"]["label"] == "Temperature"
    assert mapped[f"{prefix}_temperature"]["type"] == "Number:Temperature"
    assert mapped[f"{prefix}_power_ac_in_max"]["state"] == "3500 W"


def test_hems_payloads_to_things_uses_smart_heater_name_and_metadata():
    things = hems_payloads_to_things(
        smart_heaters=[
            {
                "id": SMART_HEATER_ID,
                "firmware": "00024.10",
                "manufacturer": "my-PV GmbH",
                "model_code": "160150",
                "name": "Heizstab (AC ELWA)",
                "power_ac_in_max": 3500,
                "serial_number": "1601502404030121",
                "state_device": "OK",
                "temperature": 66.6,
                "type": "SMART_HEATER",
            }
        ],
    )

    assert len(things) == 1
    thing = things[0]
    assert thing["UID"] == SMART_HEATER_ID
    assert thing["label"] == "Heizstab (AC ELWA)"
    assert thing["thingTypeUID"] == "kiwigrid-hems:smart_heater"
    assert thing["properties"]["kiwigridEndpoint"] == "/v13/smart-heater"
    assert thing["properties"]["generatedLabel"] == "SMART_HEATER"
    assert (
        f"hems_smart_heater_{SMART_HEATER_ID.replace('-', '_')}_temperature"
        in {channel["linkedItems"][0] for channel in thing["channels"]}
    )


def test_hems_payloads_to_items_maps_energy_flow_to_kiwigrid_flow_items():
    items = hems_payloads_to_items(
        energy_flow={
            "consumption": {"in": 949, "direct_consumption": 0},
            "grid": {"in": 0, "out": 0, "balance": 0},
            "pv": {"out": 0},
            "battery": {
                "in": 0,
                "out": 949,
                "in_from_grid": 0,
                "out_to_grid": 6,
                "soc": 0.5444444444444444,
                "balance": -949,
            },
            "ev": {"in": 0, "out": 0, "balance": 0},
        }
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_consumption_in"] == "949 W"
    assert states["hems_flow_consumption_direct_consumption"] == "0 W"
    assert states["hems_flow_grid_in"] == "0 W"
    assert states["hems_flow_grid_out"] == "0 W"
    assert states["hems_flow_pv_out"] == "0 W"
    assert states["hems_flow_battery_in"] == "0 W"
    assert states["hems_flow_battery_out"] == "949 W"
    assert states["hems_flow_battery_out_to_grid"] == "6 W"
    assert states["hems_flow_battery_soc"] == "54.4 %"


def test_hems_payloads_to_items_maps_energy_flow_grid_import_and_battery_discharge():
    items = hems_payloads_to_items(
        energy_flow={
            "consumption": {"in": 1041, "direct_consumption": 0},
            "grid": {"in": 11, "out": 0, "balance": 11},
            "pv": {"out": 0},
            "battery": {
                "in": 0,
                "out": 1030,
                "in_from_grid": 0,
                "out_to_grid": 0,
                "soc": 0.5,
                "balance": -1030,
            },
            "ev": {"in": 0, "out": 0, "balance": 0},
        }
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_consumption_in"] == "1041 W"
    assert states["hems_flow_grid_in"] == "11 W"
    assert states["hems_flow_grid_out"] == "0 W"
    assert states["hems_flow_grid_balance"] == "11 W"
    assert states["hems_flow_battery_out"] == "1030 W"
    assert states["hems_flow_battery_balance"] == "-1030 W"
    assert states["hems_flow_battery_balance_evcc"] == "1030 W"
    assert states["hems_flow_battery_soc"] == "50 %"


def test_energy_flow_endpoint_to_items_inverts_battery_charging_for_evcc():
    items = energy_flow_endpoint_to_items(
        {"battery": {"balance": 750}}
    )

    states = {item["name"]: item["state"] for item in items}
    labels = {item["name"]: item["label"] for item in items}
    assert states["hems_flow_battery_balance"] == "750 W"
    assert states["hems_flow_battery_balance_evcc"] == "-750 W"
    assert labels["hems_flow_battery_balance_evcc"] == "Battery Balance EVCC"


def test_energy_flow_endpoint_to_items_maps_current_hems_payload_as_json_paths():
    items = energy_flow_endpoint_to_items(
        {
            "consumption": {
                "in": 499,
                "direct_consumption": 0,
                "devices": [{"id": GRID_METER_ID}],
            },
            "grid": {
                "in": 0,
                "out": 0,
                "balance": 0,
                "devices": [{"id": GRID_METER_ID}],
            },
            "pv": {"out": 0, "devices": [{"id": PV_ID, "out": 0}]},
            "battery": {
                "in": 0,
                "out": 499,
                "in_from_grid": 0,
                "out_to_grid": 2,
                "soc": 0.34444444444444444,
                "balance": -499,
                "devices": [
                    {
                        "id": BATTERY_ID,
                        "in": 0,
                        "out": 490,
                        "soc": 0.34444444444444444,
                        "balance": -490,
                    }
                ],
            },
            "ev": {
                "in": 0,
                "out": 0,
                "balance": 0,
                "bidirectional": False,
                "devices": [{"id": EVSTATION_ID, "in": 0}],
            },
        }
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_consumption_in"] == "499 W"
    assert states["hems_flow_consumption_direct_consumption"] == "0 W"
    assert states["hems_flow_grid_in"] == "0 W"
    assert states["hems_flow_grid_out"] == "0 W"
    assert states["hems_flow_grid_balance"] == "0 W"
    assert states["hems_flow_pv_out"] == "0 W"
    assert states["hems_flow_battery_in"] == "0 W"
    assert states["hems_flow_battery_out"] == "499 W"
    assert states["hems_flow_battery_in_from_grid"] == "0 W"
    assert states["hems_flow_battery_out_to_grid"] == "2 W"
    assert states["hems_flow_battery_soc"] == "34.4 %"
    assert states["hems_flow_battery_balance"] == "-499 W"
    assert states["hems_flow_battery_balance_evcc"] == "499 W"
    assert states["hems_flow_ev_in"] == "0 W"
    assert states["hems_flow_ev_out"] == "0 W"
    assert states["hems_flow_ev_balance"] == "0 W"
    assert states["hems_flow_ev_bidirectional"] == "false"
    assert not any(name.startswith("hems_flow_device_") for name in states)


def test_hems_payloads_to_items_uses_device_names_for_flow_device_values():
    items = hems_payloads_to_items(
        batteries=[{"id": BATTERY_ID, "name": "SOLARWATT Battery vision three"}],
        pv_plants=[{"id": PV_ID, "name": "PV Anlage"}],
        evstations=[{"id": EVSTATION_ID, "name": "Keba P30 PV-Edition"}],
        energy_flow={
            "pv": {"out": 0, "devices": [{"id": PV_ID, "out": 0}]},
            "battery": {
                "out": 499,
                "devices": [{"id": BATTERY_ID, "out": 490, "balance": -490}],
            },
            "ev": {"in": 0, "devices": [{"id": EVSTATION_ID, "in": 0}]},
        },
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_solarwatt_battery_vision_three_out"] == "490 W"
    assert states["hems_flow_solarwatt_battery_vision_three_balance"] == "-490 W"
    assert states["hems_flow_pv_anlage_out"] == "0 W"
    assert states["hems_flow_keba_p30_pv_edition_in"] == "0 W"


def test_hems_payloads_to_items_uses_device_endpoint_names_for_flow_device_values():
    items = hems_payloads_to_items(
        devices=[
            {"id": BATTERY_ID, "name": "SOLARWATT Battery vision three"},
            {"id": PV_ID, "name": "PV Anlage"},
            {"id": EVSTATION_ID, "name": "Keba P30 PV-Edition"},
        ],
        energy_flow={
            "pv": {"out": 0, "devices": [{"id": PV_ID, "out": 0}]},
            "battery": {
                "out": 499,
                "devices": [{"id": BATTERY_ID, "out": 490, "balance": -490}],
            },
            "ev": {"in": 0, "devices": [{"id": EVSTATION_ID, "in": 0}]},
        },
    )

    states = {item["name"]: item["state"] for item in items}
    assert "hems_flow_device_9c319824_bda6_4bbd_ac20_764dc1cfa34c_out" not in states
    assert states["hems_flow_solarwatt_battery_vision_three_out"] == "490 W"
    assert states["hems_flow_solarwatt_battery_vision_three_balance"] == "-490 W"
    assert states["hems_flow_pv_anlage_out"] == "0 W"
    assert states["hems_flow_keba_p30_pv_edition_in"] == "0 W"


def test_hems_payloads_to_items_uses_optimization_names_for_flow_device_values():
    items = hems_payloads_to_items(
        device_optimizations=[
            {"id": BATTERY_ID, "name": "SOLARWATT Battery vision three"},
            {"id": EVSTATION_ID, "name": "Keba P30 PV-Edition"},
        ],
        energy_flow={
            "battery": {
                "out": 499,
                "devices": [{"id": BATTERY_ID, "out": 490, "balance": -490}],
            },
            "ev": {"in": 0, "devices": [{"id": EVSTATION_ID, "in": 0}]},
        },
    )

    states = {item["name"]: item["state"] for item in items}
    assert "hems_flow_device_9c319824_bda6_4bbd_ac20_764dc1cfa34c_out" not in states
    assert states["hems_flow_solarwatt_battery_vision_three_out"] == "490 W"
    assert states["hems_flow_keba_p30_pv_edition_in"] == "0 W"


def test_consumers_endpoint_to_items_maps_live_consumption_to_flow_items():
    items = consumers_endpoint_to_items(
        [
            {
                "id": "15922327-c7d9-4fb9-ba65-9073bb627993",
                "name": "myStrom (Waschmaschine)",
                "consumption": 1.68,
            },
            {
                "id": EVSTATION_ID,
                "name": "Keba P30 PV-Edition",
                "consumption": 0.0,
            },
            {
                "id": "6b008e41-5453-416f-a842-a391bb7f106a",
                "name": "myStrom (Wasserpumpe)",
                "consumption": 0.0,
            },
        ]
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_mystrom_waschmaschine_consumption"] == "1.68 W"
    assert states["hems_flow_keba_p30_pv_edition_consumption"] == "0 W"
    assert states["hems_flow_mystrom_wasserpumpe_consumption"] == "0 W"
    assert {item["category"] for item in items} == {"kiwigrid_flow"}


def test_hems_payloads_to_items_maps_home_consumption_consumers_to_flow_items():
    items = hems_payloads_to_items(
        home_consumption_consumers=[
            {
                "id": "15922327-c7d9-4fb9-ba65-9073bb627993",
                "name": "myStrom (Waschmaschine)",
                "consumption": 1.68,
            }
        ]
    )

    states = {item["name"]: item["state"] for item in items}
    assert states["hems_flow_mystrom_waschmaschine_consumption"] == "1.68 W"


def test_async_get_energy_flow_uses_live_endpoint_without_query_parameters():
    class FakeClient(KiwiGridHEMSClient):
        def __init__(self):
            super().__init__(session=None, username="user", password="pass")
            self.requested_path = None

        async def _async_get_json(self, path, *, where, timeout=None):
            self.requested_path = path
            return {}

    client = FakeClient()

    asyncio.run(client.async_get_energy_flow())

    assert client.requested_path == "/energy-flow"


def test_async_get_home_consumption_consumers_uses_live_endpoint_without_query_parameters():
    class FakeClient(KiwiGridHEMSClient):
        def __init__(self):
            super().__init__(session=None, username="user", password="pass")
            self.requested_path = None

        async def _async_get_json(self, path, *, where, timeout=None):
            self.requested_path = path
            return []

    client = FakeClient()

    asyncio.run(client.async_get_home_consumption_consumers())

    assert client.requested_path == "/home/consumption/consumers"


def test_async_get_smart_heaters_uses_live_endpoint_without_query_parameters():
    class FakeClient(KiwiGridHEMSClient):
        def __init__(self):
            super().__init__(session=None, username="user", password="pass")
            self.requested_path = None

        async def _async_get_json(self, path, *, where, timeout=None):
            self.requested_path = path
            return []

    client = FakeClient()

    asyncio.run(client.async_get_smart_heaters())

    assert client.requested_path == "/smart-heater"


def test_hems_payloads_to_items_skips_generic_device_when_specific_endpoint_exists():
    items = hems_payloads_to_items(
        batteries=[
            {
                "id": BATTERY_ID,
                "name": "SOLARWATT Battery vision three",
                "state_of_charge": 0.4,
            }
        ],
        devices=[
            {
                "id": BATTERY_ID,
                "name": "SOLARWATT Battery vision three",
                "type": "BATTERY",
                "mode": "AUTO",
            }
        ],
    )

    assert any(item["name"].startswith("hems_battery_") for item in items)
    assert not any(item["name"].startswith("hems_device_") for item in items)


def test_hems_payloads_to_items_skips_generic_smart_heater_device():
    items = hems_payloads_to_items(
        smart_heaters=[
            {
                "id": SMART_HEATER_ID,
                "name": "Heizstab (AC ELWA)",
                "temperature": 66.6,
            }
        ],
        devices=[
            {
                "id": SMART_HEATER_ID,
                "name": "Heizstab (AC ELWA)",
                "type": "SMART_HEATER",
            }
        ],
    )

    assert any(item["name"].startswith("hems_smart_heater_") for item in items)
    assert not any(item["name"].startswith("hems_device_") for item in items)


def test_hems_payloads_merge_device_optimization_metadata():
    items = hems_payloads_to_items(
        evstations=[
            {
                "id": EVSTATION_ID,
                "name": "Keba P30 PV-Edition",
                "type": "EV_STATION",
                "state_device": "OK",
            }
        ],
        device_optimizations=[
            {
                "id": EVSTATION_ID,
                "name": "Keba P30 PV-Edition",
                "supported_optimization_modes": [
                    "NOT_OPTIMIZED",
                    "PV_EXCESS",
                    "DEPARTURE_TIME",
                ],
                "supports_switching": True,
                "switch_state": "OFF",
                "config": {"optimization_mode": "NOT_OPTIMIZED"},
            }
        ],
    )
    states = {item["name"]: item["state"] for item in items}
    prefix = f"hems_evstation_{EVSTATION_ID.replace('-', '_')}"

    assert states[f"{prefix}_optimization_mode"] == "NOT_OPTIMIZED"
    assert states[f"{prefix}_supports_switching"] == "true"
    assert states[f"{prefix}_switch_state"] == "OFF"

    things = hems_payloads_to_things(
        evstations=[
            {
                "id": EVSTATION_ID,
                "name": "Keba P30 PV-Edition",
                "type": "EV_STATION",
                "state_device": "OK",
            }
        ],
        device_optimizations=[
            {
                "id": EVSTATION_ID,
                "name": "Keba P30 PV-Edition",
                "supported_optimization_modes": [
                    "NOT_OPTIMIZED",
                    "PV_EXCESS",
                    "DEPARTURE_TIME",
                ],
                "supports_switching": True,
                "switch_state": "OFF",
                "config": {"optimization_mode": "NOT_OPTIMIZED"},
            }
        ],
    )
    props = things[0]["properties"]

    assert props["optimizationMode"] == "NOT_OPTIMIZED"
    assert props["optimizationSupportsSwitching"] == "True"
    assert props["optimizationSupportedModes"] == "NOT_OPTIMIZED,PV_EXCESS,DEPARTURE_TIME"


def test_hems_payloads_to_things_uses_payload_name_and_device_metadata():
    things = hems_payloads_to_things(
        pv_plants=[
            {
                "id": PV_ID,
                "name": "SMA Sunny Tripower 20000TL",
                "type": "INVERTER",
                "manufacturer": "SMA",
                "model_code": "Sunny Tripower 20000TL",
                "serial_number": "1901399614",
                "firmware": "4.1.0",
                "state_device": "OK",
                "power_installed_peak": 20000,
            }
        ],
    )

    assert len(things) == 1
    thing = things[0]

    assert thing["UID"] == PV_ID
    assert thing["label"] == "SMA Sunny Tripower 20000TL"
    assert thing["thingTypeUID"] == "kiwigrid-hems:pv_plant"
    assert thing["statusInfo"]["status"] == "ONLINE"
    assert thing["properties"] == {
        "thingTypeTitle": "KiwiGrid HEMS PV Plant",
        "thingTypeCategory": "KIWIGRID_HEMS",
        "kiwigridEndpoint": "/v13/pv-plant",
        "kiwigridKind": "pv_plant",
        "generatedLabel": "Sunny Tripower 20000TL",
        "vendor": "SMA",
        "manufacturer": "SMA",
        "serialNumber": "1901399614",
        "firmware": "4.1.0",
        "model": "Sunny Tripower 20000TL",
        "identifier": PV_ID,
    }
    assert [channel["linkedItems"][0] for channel in thing["channels"]] == [
        f"hems_pv_plant_{PV_ID.replace('-', '_')}_type",
        f"hems_pv_plant_{PV_ID.replace('-', '_')}_state_device",
        f"hems_pv_plant_{PV_ID.replace('-', '_')}_power_installed_peak",
    ]


def test_hems_payloads_to_things_ignores_numeric_only_model_code():
    plug_id = "15922327-c7d9-4fb9-ba65-9073bb627993"
    things = hems_payloads_to_things(
        plugs=[
            {
                "id": plug_id,
                "name": "myStrom (Waschmaschine)",
                "type": "PLUG",
                "manufacturer": "myStrom AG",
                "model_code": "107",
                "firmware": "4.0.14",
                "state_device": "OK",
            }
        ],
    )

    props = things[0]["properties"]

    assert props["generatedLabel"] == "PLUG"
    assert props["model"] == "PLUG"
    assert props["manufacturer"] == "myStrom AG"
    assert "107" not in props.values()


def test_hems_payloads_to_items_maps_analytics_production_summary():
    items = hems_payloads_to_items(analytics_production=ANALYTICS_PRODUCTION_PAYLOAD)
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_production_today_production_powerproduced"] == "60237 Wh"
    assert states["hems_analytics_production_today_production_powerproduced_latest"] == "381 W"
    assert states["hems_analytics_production_today_production_powerout"] == "61111 Wh"
    assert states["hems_analytics_production_today_production_powerbuffered"] == "3895 Wh"
    assert f"hems_pv_plant_{PV_ID.replace('-', '_')}_today_production_poweracout" not in states
    assert f"hems_pv_plant_{PV_ID.replace('-', '_')}_today_poweracout" not in states


def test_hems_payloads_to_things_adds_analytics_production_channels_to_kiwigrid_hems():
    things = hems_payloads_to_things(analytics_production=ANALYTICS_PRODUCTION_PAYLOAD)

    assert len(things) == 1
    thing = things[0]

    assert thing["UID"] == "kiwigrid-hems"
    assert thing["label"] == "KiwiGrid Stats"
    assert thing["thingTypeUID"] == "kiwigrid-hems:analytics_production"
    assert thing["properties"]["kiwigridEndpoint"] == "/v13/analytics/production"
    assert thing["properties"]["generatedLabel"] == "KiwiGrid HEMS v13"
    assert thing["properties"]["model"] == "KiwiGrid HEMS v13"
    assert "identifier" not in thing["properties"]
    assert "serialNumber" not in thing["properties"]
    assert "hems_analytics_production_today_production_powerproduced" in {
        channel["linkedItems"][0] for channel in thing["channels"]
    }


def test_hems_payloads_to_items_maps_analytics_storage_summary():
    items = hems_payloads_to_items(analytics_storage=ANALYTICS_STORAGE_PAYLOAD)
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_storage_today_storage_poweracin"] == "5959 Wh"
    assert states["hems_analytics_storage_today_storage_poweracin_latest"] == "0 W"
    assert states["hems_analytics_storage_today_storage_poweracout"] == "6800 Wh"
    assert states["hems_analytics_storage_today_storage_powerbuffered"] == "3895 Wh"
    assert states["hems_analytics_storage_today_storage_powerbuffered_latest"] == "2618 W"
    assert states["hems_analytics_storage_today_storage_powerreleased"] == "6761 Wh"
    assert states["hems_analytics_storage_today_storage_powerreleased_latest"] == "0 W"
    assert states["hems_analytics_storage_today_storage_stateofcharge_latest"] == "39 %"
    assert f"hems_battery_{BATTERY_ID.replace('-', '_')}_today_storage_poweracin" not in states
    assert f"hems_battery_{BATTERY_ID.replace('-', '_')}_today_poweracin" not in states
    assert "hems_analytics_storage_today_storage_stateofcharge" not in states


def test_hems_payloads_to_things_adds_analytics_storage_channels_to_kiwigrid_hems():
    things = hems_payloads_to_things(analytics_storage=ANALYTICS_STORAGE_PAYLOAD)

    assert len(things) == 1
    thing = things[0]

    assert thing["UID"] == "kiwigrid-hems"
    assert thing["label"] == "KiwiGrid Stats"
    assert thing["thingTypeUID"] == "kiwigrid-hems:analytics_storage"
    assert thing["properties"]["kiwigridEndpoint"] == "/v13/analytics/storage"
    assert thing["properties"]["generatedLabel"] == "KiwiGrid HEMS v13"
    assert thing["properties"]["model"] == "KiwiGrid HEMS v13"
    assert "identifier" not in thing["properties"]
    linked_items = {channel["linkedItems"][0] for channel in thing["channels"]}
    assert "hems_analytics_storage_today_storage_powerbuffered" in linked_items
    assert "hems_analytics_storage_today_storage_poweracin" in linked_items


def test_hems_payloads_to_items_maps_analytics_independence_summary():
    items = hems_payloads_to_items(analytics_independence=ANALYTICS_INDEPENDENCE_PAYLOAD)
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_independence_today_independence_autarky"] == "100 %"
    assert states["hems_analytics_independence_today_independence_autarky_latest"] == "99 %"
    assert (
        states["hems_analytics_independence_today_independence_selfconsumptionrate"]
        == "100 %"
    )
    assert (
        states[
            "hems_analytics_independence_today_independence_selfconsumptionrate_latest"
        ]
        == "100 %"
    )


def test_hems_payloads_to_things_adds_analytics_independence_channels_to_kiwigrid_hems():
    things = hems_payloads_to_things(analytics_independence=ANALYTICS_INDEPENDENCE_PAYLOAD)

    assert len(things) == 1
    thing = things[0]

    assert thing["UID"] == "kiwigrid-hems"
    assert thing["label"] == "KiwiGrid Stats"
    assert thing["thingTypeUID"] == "kiwigrid-hems:analytics_independence"
    assert thing["properties"]["kiwigridEndpoint"] == "/v13/analytics/independence"
    assert thing["properties"]["generatedLabel"] == "KiwiGrid HEMS v13"
    assert thing["properties"]["model"] == "KiwiGrid HEMS v13"
    assert "identifier" not in thing["properties"]
    assert "hems_analytics_independence_today_independence_autarky" in {
        channel["linkedItems"][0] for channel in thing["channels"]
    }


def test_hems_payloads_to_items_maps_analytics_consumption_summary():
    items = hems_payloads_to_items(analytics_consumption=ANALYTICS_CONSUMPTION_PAYLOAD)
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_consumption_today_consumption_powerconsumed"] == "12036 Wh"
    assert (
        states["hems_analytics_consumption_today_consumption_powerconsumed_latest"]
        == "659 W"
    )
    assert states["hems_analytics_consumption_today_consumption_powerin"] == "404 Wh"
    assert states["hems_analytics_consumption_today_consumption_powerin_latest"] == "3 W"


def test_hems_payloads_to_things_adds_analytics_consumption_channels_to_kiwigrid_hems():
    things = hems_payloads_to_things(
        analytics_consumption=ANALYTICS_CONSUMPTION_PAYLOAD,
    )

    assert len(things) == 1
    thing = things[0]

    assert thing["UID"] == "kiwigrid-hems"
    assert thing["label"] == "KiwiGrid Stats"
    assert thing["thingTypeUID"] == "kiwigrid-hems:analytics_consumption"
    assert thing["statusInfo"]["status"] == "ONLINE"
    assert thing["properties"]["kiwigridEndpoint"] == "/v13/analytics/consumption"
    assert "hems_analytics_consumption_today_consumption_powerconsumed" in {
        channel["linkedItems"][0] for channel in thing["channels"]
    }


def test_hems_payloads_to_items_maps_analytics_finance_summary():
    items = hems_payloads_to_items(
        analytics_finance=ANALYTICS_FINANCE_PAYLOAD,
        user_profile={"currency": "EUR"},
    )
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_finance_today_finance_revenue"] == "12.34 EUR"
    assert states["hems_analytics_finance_today_finance_revenue_latest"] == "0.12 EUR"


def test_hems_payloads_to_items_maps_analytics_finance_month_and_year_payloads():
    items = hems_payloads_to_items(
        analytics_finance_month=ANALYTICS_FINANCE_MONTH_PAYLOAD,
        analytics_finance_year=ANALYTICS_FINANCE_YEAR_PAYLOAD,
        user_profile={"currency": "EUR"},
    )
    states = {item["name"]: item["state"] for item in items}
    labels = {item["name"]: item["label"] for item in items}

    assert states["hems_analytics_finance_month_finance_cost"] == "0.44 EUR"
    assert labels["hems_analytics_finance_month_finance_cost"] == "Month Finance cost"
    assert states["hems_analytics_finance_month_finance_profit"] == "23.31 EUR"
    assert states["hems_analytics_finance_year_finance_cost"] == "11.23 EUR"
    assert states["hems_analytics_finance_year_finance_balance"] == "684.87 EUR"
    assert labels["hems_analytics_finance_year_finance_balance"] == "Year Finance balance"
    assert not any(name.endswith("_latest") for name in states)


def test_hems_payloads_to_items_maps_analytics_work_year_payloads():
    items = hems_payloads_to_items(
        analytics_consumption_year=ANALYTICS_CONSUMPTION_YEAR_PAYLOAD,
        analytics_production_year=ANALYTICS_PRODUCTION_YEAR_PAYLOAD,
    )
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_consumption_year_consumption_workconsumed"] == "4477.421 kWh"
    assert (
        states["hems_analytics_consumption_year_consumption_workacin"]
        == "2680.271 kWh"
    )
    assert states["hems_analytics_production_year_production_workproduced"] == "11338.531 kWh"
    assert states["hems_analytics_production_year_production_workout"] == "8405.903 kWh"
    assert states["hems_analytics_production_year_production_workbuffered"] == "1046.393 kWh"
    assert (
        states["hems_analytics_production_year_production_workacout"]
        == "11338.531 kWh"
    )
    assert not any(name.endswith("_latest") for name in states)


def test_hems_payloads_to_items_maps_analytics_work_month_payloads():
    items = hems_payloads_to_items(
        analytics_consumption_month=ANALYTICS_CONSUMPTION_MONTH_PAYLOAD,
        analytics_production_month=ANALYTICS_PRODUCTION_MONTH_PAYLOAD,
    )
    states = {item["name"]: item["state"] for item in items}

    assert states["hems_analytics_consumption_month_consumption_workconsumed"] == "83.058 kWh"
    assert (
        states["hems_analytics_consumption_month_consumption_workacin"]
        == "46.874 kWh"
    )
    assert states["hems_analytics_production_month_production_workproduced"] == "203.998 kWh"
    assert states["hems_analytics_production_month_production_workout"] == "211.607 kWh"
    assert states["hems_analytics_production_month_production_workbuffered"] == "44.878 kWh"
    assert (
        states["hems_analytics_production_month_production_workacout"]
        == "203.998 kWh"
    )
    assert not any(name.endswith("_latest") for name in states)


def test_hems_payloads_to_items_maps_storage_and_independence_month_payloads():
    items = hems_payloads_to_items(
        analytics_storage_month=ANALYTICS_STORAGE_MONTH_PAYLOAD,
        analytics_independence_month=ANALYTICS_INDEPENDENCE_MONTH_PAYLOAD,
    )
    states = {item["name"]: item["state"] for item in items}
    labels = {item["name"]: item["label"] for item in items}

    assert states["hems_analytics_storage_month_storage_workacin"] == "64.691 kWh"
    assert (
        labels["hems_analytics_storage_month_storage_workacin"]
        == "Month Storage WorkACIn"
    )
    assert (
        states["hems_analytics_storage_month_storage_workreleased"]
        == "57.093 kWh"
    )
    assert (
        states["hems_analytics_independence_month_independence_autarky"]
        == "98 %"
    )
    assert (
        labels["hems_analytics_independence_month_independence_autarky"]
        == "Month Independence Autarky"
    )
    assert not any(name.endswith("_latest") for name in states)


def test_hems_payloads_to_items_maps_storage_and_independence_year_payloads():
    items = hems_payloads_to_items(
        analytics_storage_year=ANALYTICS_STORAGE_YEAR_PAYLOAD,
        analytics_independence_year=ANALYTICS_INDEPENDENCE_YEAR_PAYLOAD,
    )
    states = {item["name"]: item["state"] for item in items}
    labels = {item["name"]: item["label"] for item in items}

    assert states["hems_analytics_storage_year_storage_workacin"] == "1072.447 kWh"
    assert (
        labels["hems_analytics_storage_year_storage_workacin"]
        == "Year Storage WorkACIn"
    )
    assert (
        states["hems_analytics_storage_year_storage_workbuffered"]
        == "1064.067 kWh"
    )
    assert (
        states["hems_analytics_independence_year_independence_autarky"]
        == "68 %"
    )
    assert (
        labels["hems_analytics_independence_year_independence_autarky"]
        == "Year Independence Autarky"
    )
    assert not any(name.endswith("_latest") for name in states)


def test_hems_payloads_to_items_maps_device_consumption_work_today_payloads():
    items = hems_payloads_to_items(
        analytics_consumption_work_today=ANALYTICS_CONSUMPTION_WORK_TODAY_PAYLOAD,
    )
    states = {item["name"]: item["state"] for item in items}

    assert (
        states["hems_analytics_consumption_today_consumption_workconsumed"]
        == "37.51 kWh"
    )
    assert (
        states[
            "hems_analytics_consumption_today_consumption_keba_p30_pv_edition_workacin"
        ]
        == "25.643 kWh"
    )
    assert (
        states[
            "hems_analytics_consumption_today_consumption_mystrom_waschmaschine_workin"
        ]
        == "0.123 kWh"
    )
    assert (
        states[
            "hems_analytics_consumption_today_consumption_mystrom_wasserpumpe_workin"
        ]
        == "0.456 kWh"
    )
    assert f"hems_evstation_{EVSTATION_ID.replace('-', '_')}_today_consumption_workacin" not in states
    assert f"hems_evstation_{EVSTATION_ID.replace('-', '_')}_today_workacin" not in states
    assert "hems_analytics_consumption_today_consumption_workin" not in states


def test_hems_payloads_to_things_adds_new_hems_summary_channels():
    things = hems_payloads_to_things(
        analytics_finance=ANALYTICS_FINANCE_PAYLOAD,
        analytics_production_year=ANALYTICS_PRODUCTION_YEAR_PAYLOAD,
    )
    thing_types = {thing["thingTypeUID"] for thing in things}

    assert "kiwigrid-hems:analytics_finance" in thing_types
    assert "kiwigrid-hems:analytics_production" in thing_types


def test_hems_payloads_to_things_groups_synthetic_periods_under_one_device():
    things = hems_payloads_to_things(
        analytics_consumption=ANALYTICS_CONSUMPTION_PAYLOAD,
        analytics_consumption_month=ANALYTICS_CONSUMPTION_MONTH_PAYLOAD,
        analytics_consumption_year=ANALYTICS_CONSUMPTION_YEAR_PAYLOAD,
        analytics_storage_month=ANALYTICS_STORAGE_MONTH_PAYLOAD,
        analytics_independence_year=ANALYTICS_INDEPENDENCE_YEAR_PAYLOAD,
        analytics_finance_month=ANALYTICS_FINANCE_MONTH_PAYLOAD,
        analytics_finance_year=ANALYTICS_FINANCE_YEAR_PAYLOAD,
    )

    assert {thing["UID"] for thing in things} == {"kiwigrid-hems"}
    linked_items = {
        linked_item
        for thing in things
        for channel in thing["channels"]
        for linked_item in channel["linkedItems"]
    }
    assert "hems_analytics_consumption_today_consumption_powerconsumed" in linked_items
    assert "hems_analytics_consumption_month_consumption_workconsumed" in linked_items
    assert "hems_analytics_consumption_year_consumption_workconsumed" in linked_items
    assert "hems_analytics_storage_month_storage_workacin" in linked_items
    assert "hems_analytics_independence_year_independence_autarky" in linked_items
    assert "hems_analytics_finance_month_finance_cost" in linked_items
    assert "hems_analytics_finance_year_finance_balance" in linked_items


@pytest.mark.parametrize("payload", [[], None, "invalid"])
def test_selfsupply_rejects_non_object_response(payload):
    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, **kwargs):
            assert path == "/home/selfsupply"
            return payload

    client = FakeClient(session=None)
    with pytest.raises(hems_client.KiwiGridHEMSProtocolError):
        asyncio.run(client.async_get_home_selfsupply())


def test_selfsupply_live_endpoint_and_percentage_mapping():
    payload = {
        "self_sufficiency": 1.0,
        "self_sufficiency_composition": {"battery": 0.75, "pv": 0.25},
        "self_consumption": 0.0,
    }

    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, **kwargs):
            assert path == "/home/selfsupply"
            return payload

    assert hems_client.KIWIGRID_API_BASE == "https://hems.kiwigrid.com/v13"
    client = FakeClient(session=None)
    assert asyncio.run(client.async_get_home_selfsupply()) is payload
    items = hems_payloads_to_items(home_selfsupply=payload)
    mapped = {item["name"]: item for item in items}
    for suffix, state in {
        "self_sufficiency": "100 %",
        "self_consumption": "0 %",
        "self_sufficiency_composition_battery": "75 %",
        "self_sufficiency_composition_pv": "25 %",
    }.items():
        item = mapped[f"hems_flow_{suffix}"]
        assert item["state"] == state
        assert item["category"] == "kiwigrid_flow"
        assert item["type"] == "Number:Dimensionless"


@pytest.mark.parametrize("value", [None, True, "invalid", float("nan"), float("inf")])
def test_selfsupply_ignores_missing_or_invalid_ratios(value):
    assert hems_client.selfsupply_endpoint_to_items({
        "self_sufficiency": value,
        "self_sufficiency_composition": None,
    }) == []


@pytest.mark.parametrize("duration", [None, 15])
def test_override_requests_and_reset_match_portal(duration):
    calls = []

    class FakeClient(KiwiGridHEMSClient):
        async def _async_send_json(self, method, path, *, payload=None, where):
            calls.append((method, path, payload))

    client = FakeClient(session=None)
    asyncio.run(client.async_set_device_optimization_state(
        "device/id", "ON", duration_of_override=duration,
    ))
    expected = {"target_state": "ON"}
    if duration is not None:
        expected["duration_of_override"] = duration
    assert calls[-1] == ("PUT", "/device/device%2Fid/optimization/state", expected)
    asyncio.run(client.async_clear_device_optimization_state("device/id"))
    assert calls[-1] == ("DELETE", "/device/device%2Fid/optimization/state", None)


@pytest.mark.parametrize("duration", [0, -1, True, 1.5, "15"])
def test_override_rejects_invalid_duration_before_network(duration):
    client = KiwiGridHEMSClient(session=None)
    with pytest.raises(hems_client.KiwiGridHEMSProtocolError):
        asyncio.run(client.async_set_device_optimization_state(
            "device", "ON", duration_of_override=duration,
        ))


def test_composition_live_endpoint_and_ratios():
    payload = {"battery": 0.75, "grid": 0.25, "pv": 0.0}

    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, **kwargs):
            assert path == "/home/consumption/composition"
            return payload

    assert asyncio.run(FakeClient(session=None).async_get_home_consumption_composition()) is payload
    items = hems_payloads_to_items(home_consumption_composition=payload)
    assert {item["name"]: item["state"] for item in items if "composition" in item["name"]} == {
        "hems_flow_consumption_composition_battery": "75 %",
        "hems_flow_consumption_composition_grid": "25 %",
        "hems_flow_consumption_composition_pv": "0 %",
    }
    assert hems_client.consumption_composition_to_items({"battery": None, "grid": True, "pv": float("nan")}) == []


def test_optimization_config_metadata_preserves_units_and_capabilities():
    props = hems_client._hems_optimization_properties({"optimization": {
        "supported_configs": ["MIN_RUNTIME", "TARGET_TIME.CAPACITY", "TARGET_TIME.TARGET_TIME"],
        "config": {"min_runtime": 5, "target_time": {"capacity": 30000, "target_time": 50400000}},
    }})
    assert props["optimizationSupportedConfigs"] == "MIN_RUNTIME,TARGET_TIME.CAPACITY,TARGET_TIME.TARGET_TIME"
    assert float(props["optimizationConfig_min_runtime"]) == 5
    assert float(props["optimizationConfig_target_time.capacity"]) == 30000
    assert float(props["optimizationConfig_target_time.target_time"]) == 50400000


def test_config_update_only_patches_config_and_never_schedules():
    calls = []

    class FakeClient(KiwiGridHEMSClient):
        async def _async_send_json(self, method, path, *, payload=None, where):
            calls.append((method, path, payload))

    config = {"optimization_mode": "PV_EXCESS", "min_runtime": 3}
    asyncio.run(FakeClient(session=None).async_update_device_optimization_config("device/id", config))
    assert calls == [("PATCH", "/device/device%2Fid/optimization/config", config)]


def test_schedule_get_and_put_use_device_schedule_endpoint():
    payload = {"monday": []}
    calls = []

    class FakeClient(KiwiGridHEMSClient):
        async def _async_get_json(self, path, **kwargs):
            calls.append(("GET", path, kwargs))
            return payload

        async def _async_send_json(self, method, path, *, payload=None, where):
            calls.append((method, path, payload, where))

    client = FakeClient(session=None)
    assert asyncio.run(client.async_get_device_schedule("device/id")) is payload
    asyncio.run(client.async_set_device_schedule("device/id", payload))

    assert calls == [
        (
            "GET",
            "/device/device%2Fid/schedule",
            {"where": "GET /v13/device/{id}/schedule", "not_found_is_empty": True},
        ),
        (
            "PUT",
            "/device/device%2Fid/schedule",
            payload,
            "PUT /v13/device/{id}/schedule",
        ),
    ]


@pytest.mark.parametrize("method", ["get", "set"])
def test_schedule_endpoint_rejects_missing_device_id(method):
    client = KiwiGridHEMSClient(session=None)
    with pytest.raises(hems_client.KiwiGridHEMSProtocolError, match="device id is missing"):
        if method == "get":
            asyncio.run(client.async_get_device_schedule(" "))
        else:
            asyncio.run(client.async_set_device_schedule(" ", {}))



@pytest.mark.parametrize("mode", ["PV_EXCESS", "DEPARTURE_TIME"])
def test_reset_uses_device_defaults_and_preserves_active_mode(mode):
    from copy import deepcopy

    payload = {
        "config": {"optimization_mode": mode, "min_runtime": 5},
        "config_defaults": {"optimization_mode": "NOT_OPTIMIZED", "min_runtime": 0,
                            "lowest_power": 4200, "max_power": 11000,
                            "target_time": {"capacity": 30000, "target_time": 28800000}},
        "supported_configs": ["MIN_RUNTIME", "LOWEST_POWER", "MAX_POWER", "TARGET_TIME.CAPACITY", "TARGET_TIME.TARGET_TIME"],
    }
    before = deepcopy(payload)
    result = hems_client.optimization_reset_config(payload)
    assert result == {
        "optimization_mode": mode, "min_runtime": 0, "lowest_power": 4200, "max_power": 11000,
        **({"target_time": {"capacity": 30000, "target_time": 28800000}} if mode == "DEPARTURE_TIME" else {}),
    }
    assert payload == before


@pytest.mark.parametrize("payload", [
    {}, {"config": {"optimization_mode": "NOT_OPTIMIZED"}},
    {"config": {"optimization_mode": "UNKNOWN"}},
    {"config": {"optimization_mode": "PV_EXCESS"}, "config_defaults": {}, "supported_configs": []},
    {"config": {"optimization_mode": "PV_EXCESS"}, "config_defaults": {}, "supported_configs": ["MIN_RUNTIME"]},
    {"config": {"optimization_mode": "DEPARTURE_TIME"}, "config_defaults": {"target_time": {}}, "supported_configs": ["TARGET_TIME.CAPACITY"]},
])
def test_reset_rejects_inactive_mode_or_incomplete_defaults(payload):
    with pytest.raises(hems_client.KiwiGridHEMSProtocolError):
        hems_client.optimization_reset_config(payload)


def test_reset_excludes_defaults_not_advertised_by_device():
    payload = {"config": {"optimization_mode": "PV_EXCESS"},
               "config_defaults": {"min_runtime": 7, "max_power": 10000},
               "supported_configs": ["MIN_RUNTIME"]}
    assert hems_client.optimization_reset_config(payload) == {"optimization_mode": "PV_EXCESS", "min_runtime": 7}
    props = hems_client._hems_optimization_properties({"optimization": payload})
    assert props["optimizationResetAvailable"] == "true"
    payload["config"]["optimization_mode"] = "NOT_OPTIMIZED"
    props = hems_client._hems_optimization_properties({"optimization": payload})
    assert props["optimizationResetAvailable"] == "false"
    assert props["optimizationHasDefaults"] == "true"


def test_send_json_bad_request_includes_server_message():
    class _BadRequestResponse(_FakeContextResponse):
        status = 400

        async def text(self):
            return '{"message":"target_time is not allowed"}'

    class _BadRequestSession:
        def request(self, *args, **kwargs):
            return _BadRequestResponse()

    client = KiwiGridHEMSClient(_BadRequestSession(), access_token="token")

    with pytest.raises(KiwiGridHEMSConnectionError, match="HTTP 400 .*target_time is not allowed"):
        asyncio.run(client.async_update_device_optimization_config("device", {"optimization_mode": "PV_EXCESS"}))


def test_reset_omits_user_importance():
    payload = {
        "config": {"optimization_mode": "PV_EXCESS", "lowest_power": 1000, "min_resttime": 5, "min_runtime": 4,
                   "must_runtime": 5, "user_importance": {"is_anchored": False, "value": 0}},
        "config_defaults": {"optimization_mode": "NOT_OPTIMIZED", "lowest_power": 0, "min_resttime": 0, "min_runtime": 0,
                            "must_runtime": 0, "user_importance": {"is_anchored": False, "value": 0}},
        "supported_configs": ["MIN_RUNTIME", "MIN_RESTTIME", "MUST_RUNTIME", "USER_IMPORTANCE", "LOWEST_POWER"],
    }
    assert hems_client.optimization_reset_config(payload) == {
        "optimization_mode": "PV_EXCESS", "min_runtime": 0, "min_resttime": 0, "must_runtime": 0, "lowest_power": 0,
    }


@pytest.mark.parametrize("message,ends_quietly", [
    ("Device does not have override info. Device id: device", True),
    ("Gateway unreachable", False),
])
def test_clear_override_without_active_override_is_no_op(message, ends_quietly):
    class _BadGatewayResponse(_FakeContextResponse):
        status = 502

        async def text(self):
            return f'{{"status":502,"error":"Bad Gateway","message":"{message}"}}'

    class _BadGatewaySession:
        def request(self, *args, **kwargs):
            return _BadGatewayResponse()

    client = KiwiGridHEMSClient(_BadGatewaySession(), access_token="token")

    if ends_quietly:
        asyncio.run(client.async_clear_device_optimization_state("device"))
    else:
        with pytest.raises(KiwiGridHEMSConnectionError, match="HTTP 502"):
            asyncio.run(client.async_clear_device_optimization_state("device"))


@pytest.mark.parametrize("mode", ["PV_EXCESS", "DEPARTURE_TIME", "DYNAMIC_TARIFF"])
def test_tariff_metadata_and_mode_specific_reset(mode):
    from copy import deepcopy

    optimization = {
        "supported_configs": ["DYNAMIC_TARIFF.OPERATION_TIME", "DYNAMIC_TARIFF.CAPACITY",
                              "DYNAMIC_TARIFF.TARGET_STATE_OF_CHARGE", "LOWEST_POWER",
                              "TARGET_TIME.CAPACITY", "USER_IMPORTANCE"],
        "config": {"optimization_mode": mode, "dynamic_tariff": {
            "operation_time": 2, "capacity": 9000, "target_state_of_charge": 80}},
        "config_defaults": {"dynamic_tariff": {
            "operation_time": 4, "capacity": 14780, "target_state_of_charge": 100},
            "lowest_power": 0, "target_time": {"capacity": 30000}},
    }
    before = deepcopy(optimization)
    props = hems_client._hems_optimization_properties({"optimization": optimization})
    assert float(props["optimizationConfig_dynamic_tariff.capacity"]) == 9000
    assert float(props["optimizationConfig_dynamic_tariff.operation_time"]) == 2
    assert float(props["optimizationConfig_dynamic_tariff.target_state_of_charge"]) == 80
    assert props["optimizationResetAvailable"] == "true"
    result = hems_client.optimization_reset_config(optimization)
    assert result == {"optimization_mode": mode, "lowest_power": 0,
                      **({"dynamic_tariff": optimization["config_defaults"]["dynamic_tariff"]}
                         if mode == "DYNAMIC_TARIFF" else {}),
                      **({"target_time": {"capacity": 30000}} if mode == "DEPARTURE_TIME" else {})}
    assert optimization == before


def test_backup_reserve_patch_matches_v13_har_and_accepts_empty_204():
    calls = []
    class Response(_FakeContextResponse):
        status = 204
    class Session:
        def request(self, method, url, **kwargs):
            calls.append((method, url, kwargs["json"]))
            return Response()
    client = KiwiGridHEMSClient(Session(), access_token="test-token")
    asyncio.run(client.async_set_battery_backup_state_of_charge("battery/id", 0.25))
    assert calls == [("PATCH", "https://hems.kiwigrid.com/v13/battery/battery%2Fid",
                      {"backup_state_of_charge": 0.25})]
