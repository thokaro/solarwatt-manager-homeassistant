from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from math import isclose, isfinite
import time
from typing import TYPE_CHECKING, Any, Callable
from uuid import uuid4

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant, callback as ha_callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .client import SOLARWATTClient, SolarwattAuthError, SolarwattError
from .const import (
    CONF_KIWIGRID_HEMS_SCAN_INTERVAL,
    CONF_KIWIGRID_FLOW_SCAN_INTERVAL,
    CONF_KIWIGRID_STATS_SCAN_INTERVAL,
    CONF_KIWIGRID_PROFILE_CACHE_INTERVAL,
    CONF_KIWIGRID_OVERRIDE_DURATION,
    CONF_SCAN_INTERVAL,
    OPTIMIZATION_CONFIG_FIELDS,
    DEFAULT_KIWIGRID_HEMS_SCAN_INTERVAL,
    DEFAULT_KIWIGRID_PROFILE_CACHE_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    get_kiwigrid_hems_credentials,
)
from .entity_helpers import (
    detach_entityless_thing_devices,
    ensure_parent_devices_registered,
    get_hems_device_id,
    update_manager_device_info,
)
from .hems_api import item_names_to_thing_uids
from .schedule import ScheduleError, format_schedule_text, merge_week, parse_schedule_text, snapshot
from .state_parser import SOLARWATTItem, parse_state
from .thing_matching import (
    merge_thing_records as _merge_thing_records,
    resolve_thing_uid as _resolve_thing_uid,
)

if TYPE_CHECKING:
    from .stats_total import StatsTotalStore


_SCHEDULE_MEASUREMENT_LIMIT = 24 * 60 * 60
# Absolute offsets from the write. After these, use the normal profile refresh.
_SCHEDULE_CHECKS = (15, 60, 300)


@dataclass
class ScheduleMeasurement:
    started: float
    previous_revision: str
    expected: dict[str, Any]
    remaining: dict[str, Any] | None = None
    timing: dict[str, str | float] = field(default_factory=dict)
    pending_id: str = field(default_factory=lambda: uuid4().hex)

    def observe_removal(self, current: dict[str, Any]) -> bool:
        """Only accept a strict subset of the last readable week during a full clear."""
        previous = self.remaining
        days = current["days"]
        if not previous or not current["editable"] or days == previous:
            return False
        if any(slot not in previous[day] for day, slots in days.items() for slot in slots):
            return False
        self.remaining = days
        self.previous_revision = current["revision"]
        return True

    def observe(self, current: dict[str, Any], now: float) -> bool:
        """Finish only on a matching user week or the end of the observation period."""
        elapsed = now - self.started
        seconds = round(elapsed, 2)
        if current["editable"] and current["days"] == self.expected:
            clearing = not any(self.expected.values())
            self.timing["measurement"] = "cleared" if clearing else "updated"
            self.timing["clear_seconds" if clearing else "update_seconds"] = seconds
            return True
        if current.get("overlap_days"):
            self.timing["measurement"] = "overlap"
        elif current["revision"] != self.previous_revision:
            if self.observe_removal(current):
                self.timing["measurement"] = "partial"
                self.timing.setdefault("first_partial_seconds", seconds)
            else:
                self.timing["measurement"] = "conflict"
        elif self.timing.get("measurement") == "overlap":
            self.timing["measurement"] = "clearing" if self.remaining is not None else "updating"
        self.timing["last_mismatch_seconds"] = seconds
        if elapsed < _SCHEDULE_MEASUREMENT_LIMIT:
            return False
        self.timing["measurement"] = "timeout"
        return True


@dataclass
class ScheduleDiagnostic:
    profile: str
    registry_id: str
    language: str
    callback: Callable[[str | None], None]
    last_text: str | None = None
    last_read: float | None = None
    active: bool | None = None
    last_flag: bool | None = None
    timing: dict[str, str | float] = field(default_factory=dict)

    def publish(self, text: str | None) -> None:
        self.last_text = text
        self.callback(text)


@dataclass
class PendingBackupReserve:
    value: float
    cancel_timeout: Callable[[], None] | None = None


class SOLARWATTCoordinator(DataUpdateCoordinator[dict[str, SOLARWATTItem]]):
    data: dict[str, SOLARWATTItem]

    def __init__(self, hass: HomeAssistant, entry, client: SOLARWATTClient):
        self.entry = entry
        self.client = client
        self.stats_total_store: StatsTotalStore | None = None
        self.things: dict[str, dict[str, Any]] = {}
        self._update_lock = asyncio.Lock()
        self._schedule_locks: dict[str, asyncio.Lock] = {}
        self._schedule_cache: dict[str, dict[str, Any]] = {}
        self._schedule_diagnostics: dict[str, ScheduleDiagnostic] = {}
        # A card, an automation and the text action share the same device guard,
        # even when the optional diagnostic sensor is disabled.
        self._pending_schedules: dict[str, ScheduleMeasurement] = {}
        self._cancel_backup_poll: Callable[[], None] | None = None
        self._backup_readback_task: asyncio.Task[None] | None = None
        self.pending_backup_reserves: dict[str, PendingBackupReserve] = {}
        self.gateway_info: dict[str, Any] = {}
        self._gateway_info_last_attempt: float | None = None
        self.item_to_thing_uid: dict[str, str] = {}
        self.item_to_channel_metadata: dict[str, dict[str, str]] = {}
        self._discovery_callbacks: set[Callable[[Mapping[str, Any] | None], None]] = set()
        self._local_items_cache: list[dict[str, Any]] = []
        self._local_last_attempt: float | None = None
        self._local_items_error: SolarwattError | None = None
        self.local_last_error: str | None = None
        self._hems_items_cache: list[dict[str, Any]] = []
        self._hems_energy_flow_cache: list[dict[str, Any]] = []
        self._hems_items_error: SolarwattError | None = None
        self._hems_energy_flow_error: SolarwattError | None = None
        self._hems_battery_last_attempt: float | None = None
        self._hems_last_attempt: float | None = None
        self._hems_stats_last_attempt: float | None = None
        self._hems_energy_flow_last_attempt: float | None = None
        self._hems_energy_flow_retry_at: float | None = None
        self._hems_last_poll: float | None = None
        self.hems_last_success: float | None = None
        self.hems_last_error: str | None = None
        self._hems_items_partial_errors: tuple[str, ...] = ()
        self.hems_partial_errors: tuple[str, ...] = ()

        scan = _validated_scan_interval(
            entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            default=DEFAULT_SCAN_INTERVAL,
        )
        self._hems_scan_interval = _validated_scan_interval(
            entry.options.get(CONF_KIWIGRID_HEMS_SCAN_INTERVAL, DEFAULT_KIWIGRID_HEMS_SCAN_INTERVAL),
            default=DEFAULT_KIWIGRID_HEMS_SCAN_INTERVAL,
        )
        self._local_scan_interval = scan
        self._hems_flow_scan_interval = _validated_scan_interval(
            entry.options.get(CONF_KIWIGRID_FLOW_SCAN_INTERVAL, scan),
            default=scan,
        )
        self._hems_stats_scan_interval = _validated_scan_interval(
            entry.options.get(CONF_KIWIGRID_STATS_SCAN_INTERVAL, self._hems_scan_interval),
            default=self._hems_scan_interval,
        )
        self._hems_profile_cache_interval = _validated_scan_interval(
            entry.options.get(
                CONF_KIWIGRID_PROFILE_CACHE_INTERVAL,
                DEFAULT_KIWIGRID_PROFILE_CACHE_INTERVAL,
            ),
            default=DEFAULT_KIWIGRID_PROFILE_CACHE_INTERVAL,
        )
        poll_interval = scan
        if all(get_kiwigrid_hems_credentials(entry.options)):
            poll_interval = min(
                scan,
                self._hems_flow_scan_interval,
                self._hems_scan_interval,
                self._hems_stats_scan_interval,
            )
        super().__init__(
            hass,
            logger=logging.getLogger(__name__),
            name="solarwatt_items",
            update_interval=timedelta(seconds=int(poll_interval)),
        )

    def register_discovery_callback(
        self,
        callback: Callable[[Mapping[str, Any] | None], None],
    ) -> Callable[[], None]:
        """Register a callback that discovers new entities on demand."""
        self._discovery_callbacks.add(callback)

        def _remove() -> None:
            self._discovery_callbacks.discard(callback)

        return _remove

    def run_discovery_callbacks(self, options: Mapping[str, Any] | None = None) -> None:
        """Run registered entity discovery callbacks."""
        for callback in tuple(self._discovery_callbacks):
            try:
                callback(options)
            except Exception:
                self.logger.exception("Error running discovery callback")

    async def async_refresh_discovery_data(self) -> None:
        """Refresh items/things and run one-shot entity discovery."""
        self._local_last_attempt = None
        await self.async_refresh()
        await self.async_refresh_things()
        await self.async_refresh_gateway_info()
        ensure_parent_devices_registered(self.hass, self.entry, self.things)
        self.run_discovery_callbacks()
        detach_entityless_thing_devices(self.hass, self.entry, self.things)

    async def _async_update_data(self) -> dict[str, SOLARWATTItem]:
        async with self._update_lock:
            return await self._async_update_items()

    async def _async_update_items(self) -> dict[str, SOLARWATTItem]:
        # Best practice for Home Assistant: do a single poll per update interval and
        # let all entities read from the same snapshot.
        items: list[dict[str, Any]] = []
        source_successes = 0
        source_errors: list[SolarwattError] = []

        if self._local_configured():
            await self.async_refresh_gateway_info(force=False)
            local_items, local_success, local_errors = (
                await self._async_update_local_items()
            )
            items.extend(local_items)
            source_successes += int(local_success)
            source_errors.extend(local_errors)

        hems_enabled, hems_username, hems_password = self._hems_credentials()
        if hems_enabled:
            hems_items, hems_success, hems_errors = await self._async_update_hems_items(
                username=hems_username,
                password=hems_password,
            )
            items.extend(hems_items)
            source_successes += int(hems_success)
            source_errors.extend(hems_errors)
        else:
            self._reset_hems_update_state()

        self._handle_source_errors(items, source_successes, source_errors)

        out_all: dict[str, SOLARWATTItem] = {}
        for idx, it in enumerate(items):
            n = it.get("name", f"unknown_{idx}")
            out_all[n] = self._to_item(n, it)
        self._confirm_backup_reserves(out_all)
        return out_all

    @staticmethod
    def _to_item(name: str, it: dict[str, Any]) -> SOLARWATTItem:
        pattern = (it.get("stateDescription") or {}).get("pattern")
        return SOLARWATTItem(
            name=name,
            raw=it,
            parsed=parse_state(it.get("state"), pattern, it.get("type")),
            oh_type=it.get("type"),
            editable=bool(it.get("editable")),
            label=it.get("label"),
            category=it.get("category"),
        )

    async def _async_update_local_items(
        self,
    ) -> tuple[list[dict[str, Any]], bool, list[SolarwattError]]:
        """Update the local source and return its latest usable snapshot."""
        now = time.monotonic()
        errors: list[SolarwattError] = []
        if (
            self._local_last_attempt is not None
            and now - self._local_last_attempt < self._local_scan_interval
        ):
            errors = [self._local_items_error] if self._local_items_error else []
            return list(self._local_items_cache), not errors, errors
        self._local_last_attempt = now
        try:
            self._local_items_cache = list(
                await self.client.async_get_energy_overview_items()
            )
        except SolarwattAuthError as err:
            errors.append(err)
            self._set_local_error(str(err))
        except SolarwattError as err:
            errors.append(err)
            self._set_local_error(str(err))
        except Exception as err:
            wrapped_error = SolarwattError(
                f"Unexpected error fetching local SOLARWATT data: {err}"
            )
            errors.append(wrapped_error)
            self._set_local_error(str(wrapped_error))
            self.logger.debug(
                "Unexpected error fetching local SOLARWATT data",
                exc_info=True,
            )
        else:
            self._set_local_error(None)
        self._local_items_error = errors[0] if errors else None
        return list(self._local_items_cache), not errors, errors

    async def _async_update_hems_items(
        self,
        *,
        username: str,
        password: str,
    ) -> tuple[list[dict[str, Any]], bool, list[SolarwattError]]:
        """Update HEMS sources and return their latest usable snapshots."""
        if not (username and password):
            auth_error = SolarwattAuthError(
                "KiwiGrid HEMS login credentials are not configured"
            )
            self._set_hems_error(str(auth_error))
            return [], False, [auth_error]

        hems_items, hems_items_error = await self._async_get_hems_items_for_update(
            username=username,
            password=password,
        )
        energy_flow_items, energy_flow_error = (
            await self._async_get_hems_energy_flow_items_for_update(
                username=username,
                password=password,
            )
        )
        errors = [
            error
            for error in (hems_items_error, energy_flow_error)
            if error is not None
        ]
        source_available = hems_items_error is None or energy_flow_error is None
        if not source_available:
            self._set_hems_partial_errors(())
            self._set_hems_error("; ".join(str(error) for error in errors))
        else:
            self._set_hems_partial_errors(
                (
                    *self._hems_items_partial_errors,
                    *(str(error) for error in errors),
                )
            )
            self.hems_last_success = time.time()
            self._set_hems_error(None)
        return (
            [*hems_items, *energy_flow_items],
            source_available,
            errors,
        )

    def _reset_hems_update_state(self) -> None:
        """Clear HEMS cache and availability state when the source is disabled."""
        self._hems_items_cache = []
        self._hems_energy_flow_cache = []
        self._hems_items_error = None
        self._hems_energy_flow_error = None
        self._hems_last_attempt = None
        self._hems_stats_last_attempt = None
        self._hems_energy_flow_last_attempt = None
        self._hems_energy_flow_retry_at = None
        self._hems_last_poll = None
        self.hems_last_success = None
        self.hems_last_error = None
        self._hems_items_partial_errors = ()
        self.hems_partial_errors = ()

    def _handle_source_errors(
        self,
        items: list[dict[str, Any]],
        source_successes: int,
        source_errors: list[SolarwattError],
    ) -> None:
        """Start reauthentication or fail when no configured source is usable."""
        auth_errors = [
            error
            for error in source_errors
            if isinstance(error, SolarwattAuthError)
        ]
        if auth_errors:
            if source_successes == 0 and not items:
                raise ConfigEntryAuthFailed(str(auth_errors[0])) from auth_errors[0]
            self._start_reauth()
        if source_successes == 0 and source_errors and not items:
            raise source_errors[0]

    async def _async_get_hems_items_for_update(
        self,
        *,
        username: str,
        password: str,
        include_energy_flow: bool = False,
    ) -> tuple[list[dict[str, Any]], SolarwattError | None]:
        now = time.monotonic()
        refresh_devices = (
            self._hems_last_attempt is None
            or now - self._hems_last_attempt >= self._hems_scan_interval
        )
        refresh_statistics = (
            self._hems_stats_last_attempt is None
            or now - self._hems_stats_last_attempt >= self._hems_stats_scan_interval
        )
        if not (refresh_devices or refresh_statistics):
            return (
                _without_kiwigrid_flow_items(self._hems_items_cache),
                self._hems_items_error,
            )

        if refresh_devices:
            self._hems_battery_last_attempt = now
        if refresh_devices:
            self._hems_last_attempt = now
        if refresh_statistics:
            self._hems_stats_last_attempt = now
        try:
            hems_items = await self.client.async_get_hems_items(
                username=username,
                password=password,
                include_energy_flow=include_energy_flow,
                refresh_devices=refresh_devices,
                refresh_statistics=refresh_statistics,
                profile_cache_interval=self._hems_profile_cache_interval,
            )
            self._hems_items_cache = _without_kiwigrid_flow_items(hems_items or [])
            self._hems_last_poll = now
            if refresh_devices and self._schedule_diagnostics:
                flags = self.client.cached_schedule_flags()
                for portal_id, diagnostic in self._schedule_diagnostics.items():
                    self._refresh_schedule_diagnostic(portal_id, diagnostic, flags.get(portal_id))
            partial_errors = tuple(
                getattr(self.client, "hems_partial_errors", ()) or ()
            )
            self._hems_items_partial_errors = partial_errors
            self._hems_items_error = None
            if hems_items:
                self.logger.debug("Fetched %s KiwiGrid HEMS items", len(hems_items))
            else:
                self.logger.debug("KiwiGrid HEMS is enabled but returned no items")
        except SolarwattAuthError as err:
            self._hems_items_partial_errors = ()
            self._hems_items_error = err
        except SolarwattError as err:
            self._hems_items_partial_errors = ()
            self._hems_items_error = SolarwattError(
                f"Unable to fetch KiwiGrid HEMS data: {err}"
            )
        except Exception as err:
            self._hems_items_partial_errors = ()
            self._hems_items_error = SolarwattError(
                f"Unexpected error fetching KiwiGrid HEMS data: {err}"
            )
            self.logger.debug(
                "Unexpected error fetching KiwiGrid HEMS data",
                exc_info=True,
            )
        return (
            _without_kiwigrid_flow_items(self._hems_items_cache),
            self._hems_items_error,
        )

    async def _async_get_hems_energy_flow_items_for_update(
        self,
        *,
        username: str,
        password: str,
    ) -> tuple[list[dict[str, Any]], SolarwattError | None]:
        now = time.monotonic()
        if (
            self._hems_energy_flow_retry_at is not None
            and now < self._hems_energy_flow_retry_at
        ):
            return list(self._hems_energy_flow_cache), self._hems_energy_flow_error

        if (
            self._hems_energy_flow_last_attempt is not None
            and now - self._hems_energy_flow_last_attempt < self._hems_flow_scan_interval
        ):
            return list(self._hems_energy_flow_cache), self._hems_energy_flow_error

        self._hems_energy_flow_last_attempt = now
        try:
            energy_flow_items = await self.client.async_get_hems_energy_flow_items(
                username=username,
                password=password,
            )
            self._hems_energy_flow_cache = list(energy_flow_items or [])
            self._hems_energy_flow_error = None
            self._hems_energy_flow_retry_at = None
            if energy_flow_items:
                self.logger.debug(
                    "Fetched %s KiwiGrid HEMS energy flow items",
                    len(energy_flow_items),
                )
            return list(self._hems_energy_flow_cache), None
        except SolarwattAuthError as err:
            self._hems_energy_flow_error = err
        except SolarwattError as err:
            self._hems_energy_flow_error = SolarwattError(
                f"Unable to fetch KiwiGrid HEMS energy flow: {err}"
            )
        except Exception as err:
            self._hems_energy_flow_error = SolarwattError(
                f"Unexpected error fetching KiwiGrid HEMS energy flow: {err}"
            )
            self.logger.debug(
                "Unexpected error fetching KiwiGrid HEMS energy flow",
                exc_info=True,
            )
        self._hems_energy_flow_retry_at = now + self._hems_scan_interval
        return list(self._hems_energy_flow_cache), self._hems_energy_flow_error

    @ha_callback
    def async_track_schedule(
        self, portal_id: str, profile: str, registry_id: str, language: str,
        publish: Callable[[str | None], None],
    ) -> Callable[[], None]:
        """Only fetch diagnostics for enabled schedule sensors."""
        diagnostic = ScheduleDiagnostic(profile, registry_id, language, publish)
        if pending := self._pending_schedules.get(portal_id):
            diagnostic.timing = pending.timing
            diagnostic.timing["last_sent_schedule"] = format_schedule_text(pending.expected, language)
        self._schedule_diagnostics[portal_id] = diagnostic
        self._refresh_schedule_diagnostic(
            portal_id, diagnostic, self.client.cached_schedule_flags().get(portal_id)
        )

        def remove() -> None:
            if self._schedule_diagnostics.get(portal_id) is diagnostic:
                del self._schedule_diagnostics[portal_id]

        return remove

    def _refresh_schedule_diagnostic(
        self, portal_id: str, diagnostic: ScheduleDiagnostic, exists: bool | None,
    ) -> None:
        """React to existence changes and recheck other edits at the profile interval."""
        lock = self._schedule_locks.get(portal_id)
        if lock and lock.locked():
            return
        changed = exists is not None and exists != diagnostic.last_flag
        if exists is not None:
            diagnostic.last_flag = exists
        if measurement := self._pending_schedules.get(portal_id):
            now = time.monotonic()
            elapsed = now - measurement.started
            if elapsed < _SCHEDULE_CHECKS[-1]:
                return
            # A false flag is insufficient to confirm a reset. Read the actual week.
            if (
                elapsed < _SCHEDULE_MEASUREMENT_LIMIT and diagnostic.last_read is not None
                and not (changed and exists == any(measurement.expected.values()))
                and now - diagnostic.last_read < self._hems_profile_cache_interval
            ):
                return
        elif exists is False and diagnostic.active is not True:
            if diagnostic.active is None:
                diagnostic.active = False
                diagnostic.publish("")
            return
        elif (
            diagnostic.last_read is not None
            and (not changed or exists == diagnostic.active)
            and time.monotonic() - diagnostic.last_read < self._hems_profile_cache_interval
        ):
            return

        async def refresh() -> None:
            try:
                await self.async_device_schedule(portal_id, diagnostic.profile, diagnostic.registry_id)
            except (SolarwattError, ScheduleError) as err:
                self.logger.debug("Schedule diagnostic unavailable (%s)", type(err).__name__)

        self.entry.async_create_background_task(self.hass, refresh(), "solarwatt_schedule")

    def schedule_timing(self, portal_id: str) -> dict[str, str | float]:
        diagnostic = self._schedule_diagnostics.get(portal_id)
        return dict(diagnostic.timing) if diagnostic else {}

    async def _async_measure_schedule(
        self, portal_id: str, diagnostic: ScheduleDiagnostic, measurement: ScheduleMeasurement,
    ) -> None:
        """Check at fixed times without holding the lock between background reads."""
        offsets = _SCHEDULE_CHECKS[1:] if diagnostic.profile == "battery" else _SCHEDULE_CHECKS
        for offset in offsets:
            due = measurement.started + offset
            await asyncio.sleep(max(0, due - time.monotonic()))
            if (
                self._pending_schedules.get(portal_id) is not measurement
                or self._schedule_diagnostics.get(portal_id) is not diagnostic
                or self.entry.runtime_data is not self
            ):
                return
            if self._schedule_locks[portal_id].locked() or (
                diagnostic.last_read is not None and diagnostic.last_read >= due
            ):
                continue
            try:
                await self.async_device_schedule(portal_id, diagnostic.profile, diagnostic.registry_id)
            except SolarwattAuthError:
                self.logger.debug("Schedule confirmation paused after authentication failure")
                return
            except (SolarwattError, ScheduleError) as err:
                self.logger.debug("Schedule confirmation read failed (%s)", type(err).__name__)
            if self._pending_schedules.get(portal_id) is not measurement:
                return

    async def async_release_schedule_lock(self, portal_id: str, pending_id: str) -> None:
        """End only the observed local check. The portal may still apply the write."""
        async with self._schedule_locks.setdefault(portal_id, asyncio.Lock()):
            pending = self._pending_schedules.get(portal_id)
            if not pending or pending.pending_id != pending_id or self.entry.runtime_data is not self:
                raise ScheduleError("schedule_pending_changed")
            del self._pending_schedules[portal_id]
            if diagnostic := self._schedule_diagnostics.get(portal_id):
                diagnostic.timing["measurement"] = "released"
                diagnostic.publish(diagnostic.last_text)

    def _schedule_status(self, portal_id: str) -> dict[str, Any]:
        if pending := self._pending_schedules.get(portal_id):
            return {"pending": True, "pending_id": pending.pending_id}
        return {"pending": False}

    async def async_device_schedule(
        self, portal_id: str, profile: str, registry_id: str, *,
        revision: str | None = None, changes: dict[str, Any] | None = None,
        schedule_text: str | None = None, preview: bool = False,
    ) -> dict[str, Any]:
        """Read on demand, coalesce concurrent reads, and verify whole-week writes."""
        enabled, username, password = self._hems_credentials()
        if not enabled:
            raise SolarwattError("KiwiGrid HEMS is not configured")

        if schedule_text is not None:
            changes = parse_schedule_text(schedule_text, profile)

        async def read() -> dict[str, Any]:
            try:
                raw = await self.client.async_get_hems_device_schedule(
                    portal_id, username=username, password=password,
                )
                current = snapshot(raw, profile, registry_id, portal_id)
            except (SolarwattError, ScheduleError) as err:
                now = time.monotonic()
                if measurement := self._pending_schedules.get(portal_id):
                    elapsed = now - measurement.started
                    measurement.timing["last_read_error_seconds"] = round(elapsed, 2)
                    if elapsed >= _SCHEDULE_MEASUREMENT_LIMIT:
                        self._pending_schedules.pop(portal_id)
                        measurement.timing["measurement"] = "timeout"
                    elif isinstance(err, SolarwattAuthError):
                        measurement.timing["measurement"] = "failed"
                if diagnostic := self._schedule_diagnostics.get(portal_id):
                    diagnostic.active = None
                    diagnostic.last_read = now
                    diagnostic.timing.pop("automatic_schedule", None)
                    diagnostic.publish(None)
                raise
            self._schedule_cache[portal_id] = raw
            now = time.monotonic()
            if measurement := self._pending_schedules.get(portal_id):
                if measurement.observe(current, now):
                    self._pending_schedules.pop(portal_id)
            if diagnostic := self._schedule_diagnostics.get(portal_id):
                text = format_schedule_text(current["days"], diagnostic.language)
                if automatic := current.get("automatic_days"):
                    diagnostic.timing["automatic_schedule"] = format_schedule_text(automatic, diagnostic.language)
                else:
                    diagnostic.timing.pop("automatic_schedule", None)
                diagnostic.last_read = now
                diagnostic.active = bool(text or automatic)
                diagnostic.publish(text)
            return current

        previous = self._schedule_cache.get(portal_id)
        async with self._schedule_locks.setdefault(portal_id, asyncio.Lock()):
            raw = self._schedule_cache.get(portal_id)
            if changes is not None or raw is None or raw is previous:
                current = await read()
                raw = self._schedule_cache[portal_id]
            else:
                current = snapshot(raw, profile, registry_id, portal_id)
            current.update(self._schedule_status(portal_id))
            if changes is None:
                return current
            if current["pending"] and not preview:
                raise ScheduleError("schedule_pending")
            if (schedule_text is None or revision is not None) and revision != current["revision"]:
                raise ScheduleError("schedule_conflict")
            if not current["editable"]:
                raise ScheduleError("schedule_invalid")
            week = merge_week(raw, profile, changes)
            expected = snapshot(week, profile, registry_id, portal_id)
            if preview:
                current.pop("overlap_days", None)
                return {**current, "days": expected["days"], "preview": True, "confirmed": False}
            if expected["days"] == current["days"]:
                return {**current, "confirmed": True}
            if self.entry.runtime_data is not self:
                raise ScheduleError("schedule_unavailable")
            self._schedule_cache.pop(portal_id, None)
            started = time.monotonic()
            await self.client.async_set_hems_device_schedule(
                portal_id, week, username=username, password=password,
            )
            self.invalidate_hems_cache()
            diagnostic = self._schedule_diagnostics.get(portal_id)
            clearing = not any(expected["days"].values())
            measurement = ScheduleMeasurement(
                started, current["revision"], expected["days"], remaining=current["days"] if clearing else None,
            )
            self._pending_schedules[portal_id] = measurement
            if diagnostic and profile == "battery":
                measurement.timing = diagnostic.timing
                for key in (
                    "first_partial_seconds", "clear_seconds" if clearing else "update_seconds",
                    "last_mismatch_seconds", "last_read_error_seconds",
                ):
                    diagnostic.timing.pop(key, None)
            measurement.timing["measurement"] = "clearing" if clearing else "updating"
            try:
                if diagnostic:
                    if profile != "battery":
                        diagnostic.timing.pop("measurement", None)
                    diagnostic.timing["last_sent_schedule"] = format_schedule_text(
                        expected["days"], diagnostic.language,
                    )
                    diagnostic.publish(diagnostic.last_text)
                if profile == "battery":
                    await asyncio.sleep(max(0, started + _SCHEDULE_CHECKS[0] - time.monotonic()))
                if self.entry.runtime_data is not self:
                    raise ScheduleError("schedule_unavailable")
                try:
                    latest = await read()
                except (SolarwattError, ScheduleError) as err:
                    # The PUT was accepted. A failed GET must not prompt another write.
                    raise ScheduleError("schedule_unconfirmed") from err
                latest.update(self._schedule_status(portal_id))
                confirmed = not latest["pending"] and latest["editable"] and latest["days"] == expected["days"]
                return {**latest, "confirmed": confirmed}
            finally:
                if (
                    diagnostic and self._pending_schedules.get(portal_id) is measurement
                    and self._schedule_diagnostics.get(portal_id) is diagnostic
                    and self.entry.runtime_data is self
                ):
                    self.entry.async_create_background_task(
                        self.hass, self._async_measure_schedule(portal_id, diagnostic, measurement),
                        "solarwatt_schedule_confirmation",
                    )

    async def async_set_hems_device_optimization_mode(
        self,
        device_id: str,
        optimization_mode: str,
    ) -> None:
        """Set the optimization mode for one KiwiGrid HEMS device."""
        hems_enabled, hems_username, hems_password = self._hems_credentials()
        if not hems_enabled or not (hems_username and hems_password):
            raise SolarwattError("KiwiGrid HEMS is not configured")

        if optimization_mode not in {"PV_EXCESS", "NOT_OPTIMIZED", "DEPARTURE_TIME", "DYNAMIC_TARIFF"}:
            raise SolarwattError(
                f"Unsupported KiwiGrid HEMS optimization mode: {optimization_mode}"
            )
        await self.client.async_set_hems_device_optimization_mode(
            device_id,
            optimization_mode,
            username=hems_username,
            password=hems_password,
        )
        self.invalidate_hems_cache()
        await self.async_refresh_things()
        if self._patch_hems_thing_property(
            device_id,
            "optimizationMode",
            optimization_mode,
        ):
            self.async_update_listeners()
        await self.async_request_refresh()

    async def async_update_hems_device_optimization_config(
        self, device_id: str, field: str, value: int,
    ) -> None:
        """Validate API units, update settings and publish fresh device metadata."""
        if field not in OPTIMIZATION_CONFIG_FIELDS:
            raise SolarwattError("Unknown optimization setting")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 2_147_483_647:
            raise SolarwattError("Optimization value must be a non-negative 32-bit integer")
        if field == "dynamic_tariff.target_state_of_charge" and value > 100:
            raise SolarwattError("Target state of charge must be between 0 and 100")
        if field == "dynamic_tariff.operation_time" and value > 24:
            raise SolarwattError("Daily tariff operation time must be between 0 and 24 hours")
        if field == "target_time.target_time" and (value >= 86_400_000 or value % 60_000):
            raise SolarwattError("Departure time must be a minute within the day")
        enabled, username, password = self._hems_credentials()
        if not enabled or not (username and password):
            raise SolarwattError("KiwiGrid HEMS is not configured")
        await self.client.async_update_hems_device_optimization_config(
            device_id, field, value, username=username, password=password,
        )
        self.invalidate_hems_cache()
        await self.async_refresh_things()
        self.async_update_listeners()
        await self.async_request_refresh()

    async def async_update_hems_battery_backup_state_of_charge(
        self, device_id: str, value: float,
    ) -> None:
        """Write the reserve and refresh confirmed battery data."""
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not 0 <= value <= 100:
            raise SolarwattError("Backup state of charge must be between 0 and 100 percent")
        enabled, username, password = self._hems_credentials()
        if not enabled or not (username and password):
            raise SolarwattError("KiwiGrid HEMS is not configured")
        previous = self.pending_backup_reserves.get(device_id)
        if previous and previous.cancel_timeout:
            previous.cancel_timeout()
        pending = PendingBackupReserve(float(value))
        self.pending_backup_reserves[device_id] = pending
        self.async_update_listeners()
        accepted = False
        try:
            await self.client.async_set_hems_battery_backup_state_of_charge(
                device_id, value / 100, username=username, password=password,
            )
            accepted = True
        finally:
            if not accepted and self.pending_backup_reserves.get(device_id) is pending:
                self.pending_backup_reserves.pop(device_id)
                self._stop_backup_poll_if_idle()
                self.async_update_listeners()
        # A newer edit or unloading may have superseded this request.
        if self.pending_backup_reserves.get(device_id) is not pending:
            return

        @ha_callback
        def expire_pending(_now: Any) -> None:
            if self.pending_backup_reserves.get(device_id) is pending:
                self.pending_backup_reserves.pop(device_id)
                self.logger.warning("Battery backup reserve was not confirmed before the readback timeout")
                self._stop_backup_poll_if_idle()
                self.async_update_listeners()

        pending.cancel_timeout = async_call_later(
            self.hass, 60, expire_pending,
        )
        self._schedule_backup_readback()

    def _confirm_backup_reserves(self, items: Mapping[str, SOLARWATTItem]) -> None:
        """End optimistic display when the polled reserve matches the accepted target."""
        if not self.pending_backup_reserves:
            return
        for name, thing_uid in self.item_to_thing_uid.items():
            if not name.endswith("_backup_state_of_charge"):
                continue
            device_id = get_hems_device_id(self.things.get(thing_uid, {}), thing_uid)
            pending = self.pending_backup_reserves.get(device_id)
            item = items.get(name)
            if pending is None or pending.cancel_timeout is None or item is None:
                continue
            value = item.parsed.value
            if isinstance(value, (int, float)) and not isinstance(value, bool) and isclose(value, pending.value, abs_tol=1e-6):
                pending.cancel_timeout()
                self.pending_backup_reserves.pop(device_id)
        self._stop_backup_poll_if_idle()

    @ha_callback
    def clear_pending_backup_reserves(self) -> None:
        """Discard optimistic values and cancel their timers on unload."""
        for pending in self.pending_backup_reserves.values():
            if pending.cancel_timeout:
                pending.cancel_timeout()
        self.pending_backup_reserves.clear()
        self._stop_backup_poll_if_idle()

    def _stop_backup_poll_if_idle(self) -> None:
        if any(pending.cancel_timeout for pending in self.pending_backup_reserves.values()):
            return
        if self._cancel_backup_poll:
            self._cancel_backup_poll()
            self._cancel_backup_poll = None
        task = self._backup_readback_task
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def async_stop_backup_readback(self) -> None:
        """Cancel and await readback before the API client is closed."""
        task = self._backup_readback_task
        self.clear_pending_backup_reserves()
        if task is not None:
            with suppress(asyncio.CancelledError):
                await task

    def _schedule_backup_readback(self) -> None:
        if self._cancel_backup_poll or (self._backup_readback_task is not None and not self._backup_readback_task.done()):
            return
        if not any(pending.cancel_timeout for pending in self.pending_backup_reserves.values()):
            return

        @ha_callback
        def start_readback(_now: Any) -> None:
            self._cancel_backup_poll = None
            self._backup_readback_task = self.hass.async_create_task(
                self._async_readback_backup_reserves(),
            )

        self._cancel_backup_poll = async_call_later(self.hass, 5, start_readback)

    async def _async_readback_backup_reserves(self) -> None:
        try:
            async with self._update_lock:
                if not any(pending.cancel_timeout for pending in self.pending_backup_reserves.values()):
                    return
                now = time.monotonic()
                # Reuse a normal device poll if it just fetched the same endpoint.
                if self._hems_battery_last_attempt is not None and now - self._hems_battery_last_attempt < 5:
                    return
                enabled, username, password = self._hems_credentials()
                if not enabled:
                    self.clear_pending_backup_reserves()
                    return
                self._hems_battery_last_attempt = now
                items = await self.client.async_get_hems_battery_items(
                    username=username, password=password,
                )
                # Preserve other sensors and update the shared cache for subsequent polls.
                updated = dict(self.data or {})
                by_name = {item["name"]: item for item in items}
                self._hems_items_cache = [
                    by_name.pop(item["name"], item) for item in self._hems_items_cache
                ]
                self._hems_items_cache.extend(by_name.values())
                for item in items:
                    name = item["name"]
                    updated[name] = self._to_item(name, item)
                self._confirm_backup_reserves(updated)
                self.data = updated
                self.async_update_listeners()
        except SolarwattAuthError as err:
            self.logger.warning("Battery reserve confirmation failed: %s", err)
            self.clear_pending_backup_reserves()
            self._start_reauth()
            self.async_update_listeners()
        except Exception:
            self.logger.exception("Battery reserve confirmation failed")
            self.clear_pending_backup_reserves()
            self.async_update_listeners()
        finally:
            self._backup_readback_task = None
            self._schedule_backup_readback()

    async def async_reset_hems_device_optimization_config(self, device_id: str) -> None:
        """Reset defaults for the active mode and refresh device metadata."""
        enabled, username, password = self._hems_credentials()
        if not enabled or not (username and password):
            raise SolarwattError("KiwiGrid HEMS is not configured")
        await self.client.async_reset_hems_device_optimization_config(
            device_id, username=username, password=password,
        )
        self.invalidate_hems_cache()
        await self.async_refresh_things()
        self.async_update_listeners()
        await self.async_request_refresh()

    async def async_clear_hems_device_optimization_state(self, device_id: str) -> None:
        """End a manual override and refresh the server's resulting state."""
        enabled, username, password = self._hems_credentials()
        if not enabled or not (username and password):
            raise SolarwattError("KiwiGrid HEMS is not configured")
        await self.client.async_clear_hems_device_optimization_state(
            device_id, username=username, password=password,
        )
        self.invalidate_hems_cache()
        await self.async_refresh_things()
        self.async_update_listeners()
        await self.async_request_refresh()

    async def async_set_hems_device_optimization_state(
        self,
        device_id: str,
        target_state: str,
    ) -> None:
        """Switch one KiwiGrid HEMS optimizable device on or off."""
        hems_enabled, hems_username, hems_password = self._hems_credentials()
        if not hems_enabled or not (hems_username and hems_password):
            raise SolarwattError("KiwiGrid HEMS is not configured")

        if target_state not in {"ON", "OFF"}:
            raise SolarwattError(f"Unsupported KiwiGrid HEMS switch state: {target_state}")
        await self.client.async_set_hems_device_optimization_state(
            device_id,
            target_state,
            duration_of_override=self.entry.options.get(CONF_KIWIGRID_OVERRIDE_DURATION, 0) or None,
            username=hems_username,
            password=hems_password,
        )
        self.invalidate_hems_cache()
        await self.async_refresh_things()
        if self._patch_hems_thing_property(
            device_id,
            "optimizationSwitchState",
            target_state,
        ):
            self.async_update_listeners()
        await self.async_request_refresh()

    async def async_refresh_gateway_info(self, *, force: bool = True) -> None:
        """Refresh optional gateway metadata without affecting energy availability."""
        if not self._local_configured():
            return
        now = time.monotonic()
        if not force and (
            self._gateway_info_last_attempt is None
            or now - self._gateway_info_last_attempt < timedelta(days=1).total_seconds()
        ):
            return
        self._gateway_info_last_attempt = now
        try:
            self.gateway_info = await self.client.async_get_gateway_info()
        except SolarwattError as err:
            self.logger.warning("Unable to refresh optional gateway info: %s", err)
            return
        update_manager_device_info(self.hass, self.entry, self.gateway_info)
        self.async_update_listeners()

    async def async_refresh_things(self, *, prefer_hems_cache: bool = False) -> None:
        if self._local_configured():
            try:
                things = await self.client.async_get_things()
            except SolarwattAuthError as err:
                self._start_reauth()
                self.logger.debug(
                    "Diagnostics: authentication failed fetching local thing metadata: %s",
                    err,
                )
                things = []
            except SolarwattError as err:
                self.logger.debug("Diagnostics: unable to fetch local thing metadata: %s", err)
                things = []
            except Exception as err:
                self.logger.debug(
                    "Diagnostics: unexpected error fetching local thing metadata: %s",
                    err,
                    exc_info=True,
                )
                things = []
        else:
            things = []

        hems_enabled, hems_username, hems_password = self._hems_credentials()
        if hems_enabled and hems_username and hems_password:
            try:
                hems_things = await self.client.async_get_hems_things(
                    username=hems_username,
                    password=hems_password,
                    include_energy_flow=True,
                    use_cached=prefer_hems_cache,
                    profile_cache_interval=self._hems_profile_cache_interval,
                )
                if hems_things:
                    self.logger.debug("Fetched %s KiwiGrid HEMS devices", len(hems_things))
                    things = list(things or []) + hems_things
            except SolarwattAuthError as err:
                self._start_reauth()
                self.logger.debug(
                    "Authentication failed fetching KiwiGrid HEMS devices: %s",
                    err,
                )
            except SolarwattError as err:
                self.logger.warning("Unable to fetch KiwiGrid HEMS devices: %s", err)
            except Exception as err:
                self.logger.warning(
                    "Unexpected error fetching KiwiGrid HEMS devices: %s",
                    err,
                    exc_info=True,
                )

        if not things:
            return

        out: dict[str, dict[str, Any]] = {}
        item_to_thing_uid: dict[str, str] = {}
        item_to_channel_metadata: dict[str, dict[str, str]] = {}
        for idx, thing in enumerate(things or []):
            raw_uid = str(thing.get("UID") or thing.get("uid") or f"unknown_{idx}").strip()
            uid = _resolve_thing_uid(out, thing, raw_uid)
            if uid != raw_uid:
                thing = dict(thing)
                thing["UID"] = uid
                thing["uid"] = uid
            if uid in out:
                thing = _merge_thing_records(out[uid], thing)
            out[uid] = thing
            for channel in thing.get("channels") or []:
                if not isinstance(channel, dict):
                    continue
                linked_items = channel.get("linkedItems")
                if not isinstance(linked_items, list):
                    continue
                channel_metadata = _channel_item_metadata(channel)
                for linked_item in linked_items:
                    if not linked_item:
                        continue
                    item_name = str(linked_item)
                    if item_name not in item_to_thing_uid:
                        item_to_thing_uid[item_name] = uid
                    _merge_channel_item_metadata(
                        item_to_channel_metadata,
                        item_name,
                        channel_metadata,
                    )
        for item_name, thing_uid in item_names_to_thing_uids(
            tuple((self.data or {}).keys()),
            tuple(out.values()),
        ).items():
            item_to_thing_uid.setdefault(item_name, thing_uid)

        self.things = out
        self.item_to_thing_uid = item_to_thing_uid
        self.item_to_channel_metadata = item_to_channel_metadata
        self.async_update_listeners()

    def _hems_credentials(self) -> tuple[bool, str, str]:
        """Return inferred enabled state and normalized KiwiGrid HEMS credentials."""
        username, password = get_kiwigrid_hems_credentials(self.entry.options)
        return bool(username and password), username, password

    def _local_configured(self) -> bool:
        """Return True when the local SOLARWATT Manager connection is configured."""
        return bool(self.client.host and self.client.username and self.client.password)

    def invalidate_hems_cache(self) -> None:
        """Force the next refresh to fetch KiwiGrid HEMS data immediately."""
        self._hems_last_attempt = None
        self._hems_stats_last_attempt = None
        self._hems_energy_flow_last_attempt = None
        self._hems_energy_flow_retry_at = None
        self._hems_last_poll = None

    def _set_local_error(self, error: str | None) -> None:
        """Log local source availability transitions without repeated warnings."""
        previous_error = self.local_last_error
        self.local_last_error = error
        if error and previous_error is None:
            self.logger.warning("Local SOLARWATT data became unavailable: %s", error)
        elif error and error != previous_error:
            self.logger.debug("Local SOLARWATT data remains unavailable: %s", error)
        elif error is None and previous_error is not None:
            self.logger.info("Local SOLARWATT data is available again")

    def _set_hems_error(self, error: str | None) -> None:
        """Log HEMS availability transitions without repeated warnings."""
        previous_error = self.hems_last_error
        self.hems_last_error = error
        if error and previous_error is None:
            self.logger.warning("KiwiGrid HEMS became unavailable: %s", error)
        elif error and error != previous_error:
            self.logger.debug("KiwiGrid HEMS remains unavailable: %s", error)
        elif error is None and previous_error is not None:
            self.logger.info("KiwiGrid HEMS is available again")

    def _set_hems_partial_errors(self, errors: tuple[str, ...]) -> None:
        """Track endpoint failures without marking the HEMS source unavailable."""
        previous_errors = self.hems_partial_errors
        self.hems_partial_errors = errors
        if errors and errors != previous_errors:
            self.logger.debug(
                "Some KiwiGrid HEMS endpoints are temporarily unavailable; cached "
                "values remain in use: %s",
                "; ".join(errors),
            )
        elif not errors and previous_errors:
            self.logger.debug("All KiwiGrid HEMS endpoints are available again")

    def _start_reauth(self) -> None:
        """Start reauthentication while cached source data stays usable."""
        self.entry.async_start_reauth(self.hass)

    @property
    def hems_cache_age_seconds(self) -> int | None:
        """Return the age of the cached HEMS item snapshot."""
        if self._hems_last_poll is None:
            return None
        return max(0, int(time.monotonic() - self._hems_last_poll))

    async def async_calculate_hems_stats_total_value(
        self,
        item_name: str,
        *,
        max_years: int = 20,
        history_cache: dict[tuple[str, int], dict[str, Any]] | None = None,
    ) -> tuple[float, list[int]]:
        """Calculate a KiwiGrid stats offset from completed historic year values."""
        hems_enabled, hems_username, hems_password = self._hems_credentials()
        if not hems_enabled or not (hems_username and hems_password):
            raise SolarwattError("KiwiGrid HEMS is not configured")
        return await self.client.async_calculate_hems_stats_total_value(
            item_name,
            username=hems_username,
            password=hems_password,
            max_years=max_years,
            history_cache=history_cache,
        )

    def _patch_hems_thing_property(self, device_id: str, key: str, value: str) -> bool:
        """Patch freshly changed HEMS properties into thing metadata."""
        target_id = str(device_id or "").strip()
        if not target_id:
            return False

        for thing_uid, thing in tuple(self.things.items()):
            properties = thing.get("properties")
            props = properties if isinstance(properties, dict) else {}
            identifier = str(props.get("identifier") or thing_uid or "").strip()
            thing_id = str(thing.get("UID") or thing.get("uid") or "")
            if identifier != target_id and thing_id != target_id:
                continue
            patched = dict(thing)
            patched_props = dict(props)
            patched_props[key] = value
            patched["properties"] = patched_props
            self.things[thing_uid] = patched
            return True
        return False


def _validated_scan_interval(value: Any, *, default: int) -> int:
    if not isinstance(value, int) or value < MIN_SCAN_INTERVAL:
        return default
    return min(value, MAX_SCAN_INTERVAL)
def _channel_item_metadata(channel: dict[str, Any]) -> dict[str, str]:
    """Extract item-relevant metadata from a thing channel."""
    properties = channel.get("properties")
    props = properties if isinstance(properties, dict) else {}
    return {
        key: text
        for key, value in (
            ("channel_uid", channel.get("uid")),
            ("channel_type_uid", channel.get("channelTypeUID")),
            ("item_type", channel.get("itemType")),
            ("harmonized_item_type", props.get("kig.meta.harmonized.itemtype")),
            ("scope", props.get("kig.meta.scope")),
            ("channel_label", channel.get("label")),
        )
        if (text := str(value or "").strip())
    }


def _without_kiwigrid_flow_items(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return HEMS items without live KiwiGrid Flow values.

    KiwiGrid Flow values are fetched separately on every normal update. Keeping
    them out of the slower HEMS cache prevents stale energy-flow values from
    being reused when the live request fails.
    """
    return [
        item
        for item in items
        if str(item.get("category") or "").strip().lower() != "kiwigrid_flow"
    ]


def _merge_channel_item_metadata(
    item_to_channel_metadata: dict[str, dict[str, str]],
    item_name: str,
    channel_metadata: dict[str, str],
) -> None:
    """Store channel metadata for one linked item, preferring richer typing."""
    if not channel_metadata:
        return

    existing = item_to_channel_metadata.get(item_name)
    if existing is None:
        item_to_channel_metadata[item_name] = dict(channel_metadata)
        return

    # Prefer metadata that provides a harmonized typed view, then fill gaps.
    if (
        "harmonized_item_type" in channel_metadata
        and "harmonized_item_type" not in existing
    ):
        existing.update(channel_metadata)
        return

    for key, value in channel_metadata.items():
        existing.setdefault(key, value)
