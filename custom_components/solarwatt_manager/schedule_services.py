"""Device-scoped Home Assistant actions for portal schedules."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .client import SolarwattError
from .const import (
    DOMAIN,
    SOLARWATTConfigEntry,
    build_thing_device_identifier,
    get_device_registry_anchor,
    get_kiwigrid_hems_credentials,
    get_registry_entry_device_name,
    get_selected_thing_uids,
)
from .entity_helpers import get_hems_device_id, get_schedule_profile
from .registry import device_has_config_entry, get_device_by_identifier
from .schedule import ScheduleError

_TARGET = vol.Schema({
    vol.Required("device_id"): vol.All(cv.ensure_list, [str], vol.Length(min=1, max=1)),
})
_WRITE = _TARGET.extend({
    vol.Required("revision"): vol.All(str, vol.Length(min=1)),
    vol.Required("changes"): vol.All(dict, vol.Length(min=1)),
})

_RELEASE = _TARGET.extend({
    vol.Required("pending_id"): vol.All(str, vol.Length(min=1)),
    vol.Required("confirm"): vol.All(bool, vol.Equal(True)),
})

_TEXT = _TARGET.extend({
    vol.Required("schedule"): vol.All(str, vol.Length(max=8192)),
    vol.Optional("preview", default=False): cv.boolean,
    vol.Optional("revision"): vol.All(str, vol.Length(min=1)),
})


@dataclass(frozen=True)
class ScheduleDevice:
    entry: SOLARWATTConfigEntry
    registry_id: str
    portal_id: str
    profile: str
    name: str


def _devices(hass: HomeAssistant) -> Iterator[ScheduleDevice]:
    registry = dr.async_get(hass)
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if not all(get_kiwigrid_hems_credentials(entry.options)):
            continue
        selected = get_selected_thing_uids(entry.options)
        anchor = get_device_registry_anchor(entry)
        for uid, thing in entry.runtime_data.things.items():
            if selected is not None and uid not in selected:
                continue
            profile = get_schedule_profile(thing)
            if not profile:
                continue
            portal_id = get_hems_device_id(thing, "")
            device = get_device_by_identifier(
                registry, build_thing_device_identifier(anchor, uid), entry.entry_id
            )
            if not device or device.disabled_by or not device_has_config_entry(device, entry.entry_id):
                continue
            yield ScheduleDevice(
                entry, device.id, portal_id, profile,
                get_registry_entry_device_name(device) or thing.get("label") or "",
            )


async def _visible(
    hass: HomeAssistant, call: ServiceCall,
) -> dict[str, tuple[ScheduleDevice, bool]]:
    user_id = call.context.user_id
    user = await hass.auth.async_get_user(user_id) if user_id else None
    if user_id and user is None:
        return {}
    permissions = user.permissions if user and not user.is_admin else None
    visible: dict[str, tuple[ScheduleDevice, bool]] = {}
    seen: set[str] = set()
    for device in _devices(hass):
        key = device.registry_id
        if key in seen:
            visible.pop(key, None)
            continue
        seen.add(key)
        write = True
        if permissions:
            entities = [
                entity.entity_id for entity in er.async_entries_for_device(er.async_get(hass), key)
                if entity.platform == DOMAIN and not entity.disabled_by
            ]
            if not entities or not all(permissions.check_entity(e, POLICY_READ) for e in entities):
                continue
            write = all(permissions.check_entity(e, POLICY_CONTROL) for e in entities)
        visible[key] = (device, write)
    return visible


def async_register_schedule_services(hass: HomeAssistant) -> None:
    """Register once. Resolve entries and permissions afresh for every request."""
    async def devices(call: ServiceCall) -> ServiceResponse:
        return {"configured": True, "devices": [
            {"id": device.registry_id, "profile": device.profile, "name": device.name}
            for device, _ in (await _visible(hass, call)).values()
        ]}

    async def schedule(call: ServiceCall) -> ServiceResponse:
        target = (await _visible(hass, call)).get(call.data["device_id"][0])
        if target is None or (call.service != "get_schedule" and not target[1]):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="schedule_unavailable")
        device, write = target
        try:
            if call.service == "release_schedule_lock":
                await device.entry.runtime_data.async_release_schedule_lock(device.portal_id, call.data["pending_id"])
                return None
            result: dict[str, Any] = await device.entry.runtime_data.async_device_schedule(
                device.portal_id, device.profile, device.registry_id,
                revision=call.data.get("revision"), changes=call.data.get("changes"),
                schedule_text=call.data.get("schedule"), preview=call.data.get("preview", False),
            )
            if not call.return_response and not result.get("preview") and result.get("confirmed") is False:
                raise ScheduleError("schedule_unconfirmed")
        except ScheduleError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key=str(err),
                translation_placeholders={"line": str(err.line)} if err.line else None,
            ) from err
        except SolarwattError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="schedule_failed") from err
        if not write:
            result.pop("pending_id", None)
        result["editable"] = write and result["editable"]
        return result if call.return_response else None

    hass.services.async_register(
        DOMAIN, "list_schedule_devices", devices, schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, "get_schedule", schedule, schema=_TARGET, supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(DOMAIN, "release_schedule_lock", schedule, schema=_RELEASE)
    hass.services.async_register(
        DOMAIN, "set_schedule", schedule, schema=_WRITE, supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, "set_schedule_text", schedule, schema=_TEXT, supports_response=SupportsResponse.OPTIONAL,
    )
