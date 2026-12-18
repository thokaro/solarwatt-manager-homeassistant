from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any, TypeVar

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_HOST,
    DOMAIN,
    OPTIMIZATION_CONFIG_FIELDS,
    SOLARWATTConfigEntry,
    build_device_info,
    build_thing_device_identifier,
    build_thing_device_info,
    get_device_registry_anchor,
    get_preferred_parent_thing_uid,
    get_selected_thing_uids,
)
from .naming import clean_item_key
from .hems_api import ENERGY_OVERVIEW_THING_UID, GATEWAY_VERSION_ITEM_NAME
from .registry import (
    device_has_config_entry,
    get_device_by_identifier,
    remove_device_config_entry,
)

_ThingEntityT = TypeVar("_ThingEntityT")


# Item helpers.
def build_item_sensor_unique_id(entry_id: str, item_name: str) -> str:
    """Return the stable unique_id for an item sensor."""
    return f"{entry_id}_{clean_item_key(item_name or '')}"


def build_stats_total_sensor_unique_id(entry_id: str, item_name: str) -> str:
    """Return the stable unique_id for a derived stats total sensor."""
    return f"{build_item_sensor_unique_id(entry_id, item_name)}_total"


def build_thing_sensor_unique_id(entry_id: str, thing_uid: str) -> str:
    """Return the stable unique_id for a thing diagnostics sensor."""
    return f"{entry_id}_thing_{thing_uid}"


def build_thing_diagnostics_refresh_unique_id(entry_id: str, thing_uid: str) -> str:
    """Return the stable unique_id for a thing diagnostics refresh button."""
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_diagnostics_refresh"


def build_thing_evstation_optimization_select_unique_id(entry_id: str, thing_uid: str) -> str:
    """Return the stable unique_id for a KiwiGrid HEMS optimization select."""
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_evstation_optimization_mode"


def build_thing_optimization_switch_unique_id(entry_id: str, thing_uid: str) -> str:
    """Return the stable unique_id for a KiwiGrid HEMS switch."""
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_optimization_switch"


def get_hems_device_id(thing: Mapping[str, Any], fallback_uid: str) -> str:
    """Return the HEMS identifier used by device controls."""
    properties = thing.get("properties")
    props = properties if isinstance(properties, Mapping) else {}
    return str(props.get("identifier") or fallback_uid or "").strip()


def build_thing_override_reset_unique_id(entry_id: str, thing_uid: str) -> str:
    """Stable identity for the override reset action."""
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_override_reset"


def build_thing_config_reset_unique_id(entry_id: str, thing_uid: str) -> str:
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_optimization_config_reset"


def build_thing_schedule_day_unique_id(entry_id: str, thing_uid: str, day: str) -> str:
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_schedule_{day}"


def build_thing_schedule_refresh_unique_id(entry_id: str, thing_uid: str) -> str:
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_schedule_refresh"


def build_thing_schedule_set_unique_id(entry_id: str, thing_uid: str) -> str:
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_schedule_set"


def is_hems_battery_thing(thing: Mapping[str, Any]) -> bool:
    """Return True for a KiwiGrid HEMS battery thing."""
    properties = thing.get("properties")
    props = properties if isinstance(properties, Mapping) else {}
    kind = str(props.get("kiwigridKind") or "").strip().lower()
    thing_type = str(thing.get("thingTypeUID") or thing.get("thingTypeUid") or "")
    return kind == "battery" or thing_type == "kiwigrid-hems:battery"


def build_thing_backup_state_of_charge_unique_id(entry_id: str, thing_uid: str) -> str:
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_backup_state_of_charge"


def has_optimization_defaults(thing: Mapping[str, Any]) -> bool:
    props = thing.get("properties")
    return isinstance(props, Mapping) and props.get("optimizationHasDefaults") == "true" and bool(props.get("optimizationSupportedConfigs"))


def build_thing_optimization_config_unique_id(entry_id: str, thing_uid: str, field: str) -> str:
    """Stable identity for a configurable optimization field."""
    return f"{build_thing_sensor_unique_id(entry_id, thing_uid)}_optimization_{field.replace('.', '_')}"


def supports_optimization_config(thing: Mapping[str, Any], field: str) -> bool:
    props = thing.get("properties")
    if not isinstance(props, Mapping):
        return False
    return field.upper() in str(props.get("optimizationSupportedConfigs") or "").split(",")


def optimization_config_value(thing: Mapping[str, Any], field: str) -> float | None:
    props = thing.get("properties")
    if not isinstance(props, Mapping):
        return None
    try:
        return float(props[f"optimizationConfig_{field}"])
    except (KeyError, TypeError, ValueError):
        return None


def is_hems_switchable_thing(thing: Mapping[str, Any]) -> bool:
    """Return True for KiwiGrid HEMS things that support switching."""
    properties = thing.get("properties")
    props = properties if isinstance(properties, Mapping) else {}
    supports_switching = str(props.get("optimizationSupportsSwitching") or "").strip().lower()
    return supports_switching == "true"


def is_hems_optimizable_thing(thing: Mapping[str, Any]) -> bool:
    """Return True for KiwiGrid HEMS things advertising multiple supported optimization modes."""
    properties = thing.get("properties")
    props = properties if isinstance(properties, Mapping) else {}
    supported_modes = {
        mode.strip().upper()
        for mode in str(props.get("optimizationSupportedModes") or "").split(",")
        if mode.strip()
    }
    return len(supported_modes & {"NOT_OPTIMIZED", "PV_EXCESS", "DEPARTURE_TIME", "DYNAMIC_TARIFF"}) > 1


def is_switch_item(item: Any) -> bool:
    """Return True for switch-like OpenHAB items that are not exposed as sensors."""
    return (getattr(item, "oh_type", None) or "").startswith("Switch")


def iter_item_sensor_names(
    items: Mapping[str, Any] | None,
    item_to_thing_uid: Mapping[str, str] | None = None,
    selected_thing_uids: set[str] | None = None,
) -> Iterator[str]:
    """Yield non-switch item names that match the selected devices."""
    for item_name, item in (items or {}).items():
        if is_switch_item(item):
            continue
        thing_uid = (item_to_thing_uid or {}).get(item_name)
        if (
            selected_thing_uids is not None
            and thing_uid is not None
            and thing_uid not in selected_thing_uids
        ):
            continue
        yield item_name


def is_stats_total_source_item_name(item_name: str) -> bool:
    """Return True for year-based KiwiGrid energy stats with derived totals."""
    name = str(item_name or "").strip().lower()
    return (
        name.startswith(
            (
                "hems_analytics_consumption_year_",
                "hems_analytics_production_year_",
                "hems_analytics_storage_year_",
            )
        )
    )


def collect_new_thing_entities(
    things: Mapping[str, dict[str, Any]] | None,
    selected_thing_uids: set[str] | None,
    added_thing_uids: set[str],
    entity_factory: Callable[[str, dict[str, Any]], _ThingEntityT],
) -> list[_ThingEntityT]:
    """Build thing-bound entities that were not added before."""
    entities: list[_ThingEntityT] = []
    for thing_uid, thing in (things or {}).items():
        if selected_thing_uids is not None and thing_uid not in selected_thing_uids:
            continue
        if thing_uid in added_thing_uids:
            continue
        added_thing_uids.add(thing_uid)
        entities.append(entity_factory(thing_uid, thing))
    return entities


def setup_hems_control_entities(
    entry: SOLARWATTConfigEntry,
    async_add_entities: Callable[[list[_ThingEntityT]], None],
    is_supported: Callable[[Mapping[str, Any]], bool],
    entity_factory: Callable[
        [str, dict[str, Any], str, set[str] | None], _ThingEntityT
    ],
) -> None:
    """Discover selected HEMS controls and unregister discovery when unloaded."""
    coordinator = entry.runtime_data
    added_thing_uids: set[str] = set()

    @callback
    def _async_discover_new_entities(options: Mapping[str, Any] | None = None) -> None:
        selected_thing_uids = get_selected_thing_uids(
            options if options is not None else entry.options
        )
        entities: list[_ThingEntityT] = []
        for thing_uid, thing in (coordinator.things or {}).items():
            if selected_thing_uids is not None and thing_uid not in selected_thing_uids:
                continue
            if thing_uid in added_thing_uids or not is_supported(thing):
                continue
            hems_device_id = get_hems_device_id(thing, thing_uid)
            if not hems_device_id:
                continue
            added_thing_uids.add(thing_uid)
            entities.append(
                entity_factory(thing_uid, thing, hems_device_id, selected_thing_uids)
            )
        if entities:
            async_add_entities(entities)

    _async_discover_new_entities()
    entry.async_on_unload(coordinator.register_discovery_callback(_async_discover_new_entities))


def _thing_entity_unique_ids(entry_id: str, thing_uid: str) -> tuple[str, str]:
    """Return the managed entity unique_ids for one thing."""
    return (
        build_thing_sensor_unique_id(entry_id, thing_uid),
        build_thing_diagnostics_refresh_unique_id(entry_id, thing_uid),
    )


def _selected_entity_unique_ids(
    entry: SOLARWATTConfigEntry,
    items: Mapping[str, Any] | None,
    item_to_thing_uid: Mapping[str, str] | None,
    selected_thing_uids: set[str],
    things: Mapping[str, Any] | None,
) -> set[str]:
    """Return the expected active entity unique IDs for the selected devices."""
    selected_item_names = set(
        iter_item_sensor_names(
            items,
            item_to_thing_uid,
            selected_thing_uids,
        )
    )
    expected_unique_ids = {
        build_item_sensor_unique_id(entry.entry_id, item_name)
        for item_name in selected_item_names
    }
    expected_unique_ids.update(
        build_stats_total_sensor_unique_id(entry.entry_id, item_name)
        for item_name in selected_item_names
        if is_stats_total_source_item_name(item_name)
    )
    if ENERGY_OVERVIEW_THING_UID in selected_thing_uids:
        expected_unique_ids.add(
            build_item_sensor_unique_id(entry.entry_id, GATEWAY_VERSION_ITEM_NAME)
        )

    for thing_uid in (things or {}).keys():
        thing = (things or {}).get(thing_uid)
        if thing_uid not in selected_thing_uids:
            continue
        expected_unique_ids.update(_thing_entity_unique_ids(entry.entry_id, thing_uid))
        if isinstance(thing, Mapping):
            if is_hems_battery_thing(thing):
                expected_unique_ids.add(
                    build_thing_backup_state_of_charge_unique_id(entry.entry_id, thing_uid)
                )
                expected_unique_ids.update(
                    build_thing_schedule_day_unique_id(entry.entry_id, thing_uid, day)
                    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
                )
                expected_unique_ids.update(
                    {
                        build_thing_schedule_refresh_unique_id(entry.entry_id, thing_uid),
                        build_thing_schedule_set_unique_id(entry.entry_id, thing_uid),
                    }
                )
            if has_optimization_defaults(thing):
                expected_unique_ids.add(build_thing_config_reset_unique_id(entry.entry_id, thing_uid))
            for field in OPTIMIZATION_CONFIG_FIELDS:
                if supports_optimization_config(thing, field):
                    expected_unique_ids.add(build_thing_optimization_config_unique_id(entry.entry_id, thing_uid, field))
        if isinstance(thing, Mapping) and is_hems_optimizable_thing(thing):
            expected_unique_ids.add(
                build_thing_evstation_optimization_select_unique_id(entry.entry_id, thing_uid)
            )
        if isinstance(thing, Mapping) and is_hems_switchable_thing(thing):
            expected_unique_ids.add(
                build_thing_optimization_switch_unique_id(entry.entry_id, thing_uid)
            )
            expected_unique_ids.add(
                build_thing_override_reset_unique_id(entry.entry_id, thing_uid)
            )

    return expected_unique_ids


# Entity-registry helpers.
def _managed_registry_entries(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    *,
    domains: set[str] | None = None,
) -> tuple[er.EntityRegistry, list[er.RegistryEntry]]:
    """Return managed SOLARWATT registry entries for one config entry."""
    ent_reg = er.async_get(hass)
    entries = [
        registry_entry
        for registry_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if registry_entry.platform == DOMAIN
        and registry_entry.unique_id
        and (domains is None or registry_entry.domain in domains)
    ]
    return ent_reg, entries


def item_sensor_entries(
    hass: HomeAssistant, entry: SOLARWATTConfigEntry
) -> tuple[er.EntityRegistry, list[er.RegistryEntry]]:
    """Return sensor registry entries for this config entry excluding thing diagnostics."""
    ent_reg, managed_entries = _managed_registry_entries(hass, entry, domains={"sensor"})
    thing_prefix = f"{entry.entry_id}_thing_"
    entries = [
        registry_entry
        for registry_entry in managed_entries
        if not registry_entry.unique_id.startswith(thing_prefix)
    ]
    return ent_reg, entries


def _apply_expected_entity_selection(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    expected_unique_ids: set[str],
) -> None:
    """Enable expected entities and disable managed entities outside the selection."""
    ent_reg, entries = _managed_registry_entries(
        hass, entry, domains={"sensor", "button", "select", "switch", "number", "time", "text"}
    )
    managed_prefix = f"{entry.entry_id}_"
    for registry_entry in entries:
        if registry_entry.unique_id in expected_unique_ids:
            if registry_entry.disabled_by == er.RegistryEntryDisabler.INTEGRATION:
                ent_reg.async_update_entity(registry_entry.entity_id, disabled_by=None)
            continue

        if registry_entry.disabled_by == er.RegistryEntryDisabler.USER:
            continue
        if not registry_entry.unique_id.startswith(managed_prefix):
            continue

        ent_reg.async_update_entity(
            registry_entry.entity_id,
            disabled_by=er.RegistryEntryDisabler.INTEGRATION,
        )


# Device-registry helpers.
def update_manager_device_info(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    gateway_info: Mapping[str, Any],
) -> None:
    """Update the existing Manager identity with optional gateway metadata."""
    device_info = build_device_info(
        get_device_registry_anchor(entry),
        entry.title,
        str(entry.data.get(CONF_HOST) or "").strip().lower(),
    )
    version = gateway_info.get("kiwiOsEdgeVersion")
    serial = gateway_info.get("serialNumber")
    if isinstance(version, str) and version.strip():
        device_info["sw_version"] = version.strip()
    if isinstance(serial, str) and serial.strip():
        device_info["serial_number"] = serial.strip()
    if "sw_version" in device_info or "serial_number" in device_info:
        dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, **device_info
        )


def ensure_parent_devices_registered(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    things: Mapping[str, Any] | None,
) -> None:
    """Pre-register visible parents so child entities can reference their registry ID."""
    device_anchor = get_device_registry_anchor(entry)
    configuration_host = str(entry.data.get(CONF_HOST) or "").strip().lower()

    selected_thing_uids = get_selected_thing_uids(entry.options)
    things_by_uid = {
        str(uid).strip(): thing
        for uid, thing in (things or {}).items()
        if str(uid).strip() and isinstance(thing, dict)
    }
    dev_reg = dr.async_get(hass)
    parent_uids = {
        parent_uid
        for thing_uid, thing in things_by_uid.items()
        if selected_thing_uids is None or thing_uid in selected_thing_uids
        if (parent_uid := get_preferred_parent_thing_uid(thing, things_by_uid))
        if selected_thing_uids is None or parent_uid in selected_thing_uids
    }

    for parent_uid in parent_uids:
        parent_thing = things_by_uid.get(parent_uid)
        if parent_thing is None:
            continue

        device_info = build_thing_device_info(
            hass,
            device_anchor,
            parent_thing,
            things_by_uid,
            selected_thing_uids,
            configuration_host,
            config_entry_id=entry.entry_id,
        )
        dev_reg.async_get_or_create(
            config_entry_id=entry.entry_id,
            **{
                key: value
                for key, value in device_info.items()
                if value is not None
            },
        )


def detach_entityless_thing_devices(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    things: Iterable[str] | None,
) -> None:
    """Detach this config entry from thing devices that have no managed entities."""
    device_anchor = get_device_registry_anchor(entry)

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    managed_device_ids = {
        registry_entry.device_id
        for registry_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if registry_entry.platform == DOMAIN and registry_entry.device_id
    }

    for thing_uid in things or ():
        device = get_device_by_identifier(
            dev_reg, build_thing_device_identifier(device_anchor, thing_uid), entry.entry_id
        )
        if not device or not device_has_config_entry(device, entry.entry_id):
            continue
        if device.id in managed_device_ids:
            continue
        remove_device_config_entry(dev_reg, device, entry.entry_id)


def _sync_thing_device_assignments(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    things: Mapping[str, Any] | None,
    selected_thing_uids: set[str] | None,
) -> None:
    """Attach or detach this config entry on thing devices based on selection."""
    device_anchor = get_device_registry_anchor(entry)

    dev_reg = dr.async_get(hass)
    for thing_uid in (things or {}).keys():
        device = get_device_by_identifier(
            dev_reg, build_thing_device_identifier(device_anchor, thing_uid), entry.entry_id
        )
        if not device:
            continue
        is_selected = selected_thing_uids is None or thing_uid in selected_thing_uids
        has_entry = device_has_config_entry(device, entry.entry_id)
        if is_selected and not has_entry:
            dev_reg.async_update_device(
                device_id=device.id,
                add_config_entry_id=entry.entry_id,
            )
        elif not is_selected and has_entry:
            remove_device_config_entry(dev_reg, device, entry.entry_id)


# Public orchestration.
def sync_selected_thing_entities(
    hass: HomeAssistant,
    entry: SOLARWATTConfigEntry,
    items: Mapping[str, Any] | None,
    item_to_thing_uid: Mapping[str, str] | None,
    things: Mapping[str, Any] | None,
    options: Mapping[str, Any] | None = None,
) -> None:
    """Enable selected devices and disable deselected ones in the entity registry."""
    resolved_options = options if options is not None else entry.options
    selected_thing_uids = get_selected_thing_uids(resolved_options)
    if selected_thing_uids is None:
        selected_thing_uids = set((things or {}).keys())
        expected_unique_ids = _selected_entity_unique_ids(
            entry,
            items,
            item_to_thing_uid,
            selected_thing_uids,
            things,
        )
        _apply_expected_entity_selection(hass, entry, expected_unique_ids)
        _sync_thing_device_assignments(hass, entry, things, None)
        return

    expected_unique_ids = _selected_entity_unique_ids(
        entry,
        items,
        item_to_thing_uid,
        selected_thing_uids,
        things,
    )
    _apply_expected_entity_selection(hass, entry, expected_unique_ids)
    _sync_thing_device_assignments(hass, entry, things, selected_thing_uids)
