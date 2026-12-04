"""Shared hub coordinator and heating control logic for ZoneTherm."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging
import math
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    ANTI_FREEZE_HYSTERESIS,
    ANTI_SEIZE_DURATION_SECONDS,
    ANTI_SEIZE_HOUR,
    ANTI_SEIZE_MINUTE,
    ANTI_SEIZE_WEEKDAY,
    BOILER_RELAY_FAILSAFE,
    BOILER_RELAY_STANDARD,
    BOILER_START_DELAY_SECONDS,
    CONF_ANTI_FREEZE_ENABLED,
    CONF_ANTI_FREEZE_TEMP,
    CONF_ANTI_SEIZE_ENABLED,
    CONF_APARTMENT_ID,
    CONF_APARTMENTS,
    CONF_AUTO_LEARN_ENABLED,
    CONF_BATTERY_ENTITY,
    CONF_BATTERY_ENTITY_2,
    CONF_BOILER_COOLDOWN_MINUTES,
    CONF_BOILER_ENTITY,
    CONF_BOILER_HEARTBEAT_MINUTES,
    CONF_BOILER_RELAY_MODE,
    CONF_COMFORT_TARGET,
    CONF_DAY_OVERHEAT_OFFSET,
    CONF_DELTA_OFF,
    CONF_DELTA_ON,
    CONF_DRY_RUN,
    CONF_ECO_TARGET,
    CONF_ENTRY_TYPE,
    CONF_FULL_OPEN_DEMAND,
    CONF_HEATING_COEFFICIENT,
    CONF_HOLIDAY_ENTITY,
    CONF_MAINTENANCE_VALVE_POSITION,
    CONF_MIN_BOILER_OFF_MINUTES,
    CONF_MIN_BOILER_RUN_MINUTES,
    CONF_MIN_TOTAL_VALVE_OPEN,
    CONF_NIGHT_END,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_LOSS_RATE,
    CONF_NIGHT_OVERHEAT_OFFSET,
    CONF_NIGHT_START,
    CONF_NOTIFICATION_SETTINGS,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_POST_VENTILATION_DELAY,
    CONF_PRIMARY_VALVE,
    CONF_ROOM_SCHEDULE_MODE,
    CONF_ROOMS_THRESHOLD,
    CONF_SEASON_ENTITY,
    CONF_SEASON_MODE,
    CONF_SECONDARY_VALVE,
    CONF_TEMP_BATTERY_ENTITY,
    CONF_TEMP_CONTROL_MODE,
    CONF_TEMP_ENTITY,
    CONF_UPDATE_INTERVAL,
    CONF_VENTILATION_MODE,
    CONF_VENTILATION_TEMP_DROP,
    CONF_WEATHER_ENTITY,
    CONF_WEEKLY_SCHEDULE,
    CONF_WINDOW_SENSORS,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DEFAULT_ANTI_FREEZE_ENABLED,
    DEFAULT_ANTI_FREEZE_TEMP,
    DEFAULT_ANTI_SEIZE_ENABLED,
    DEFAULT_AUTO_LEARN_ENABLED,
    resolve_zone_battery_entities,
    DEFAULT_BOILER_COOLDOWN_MINUTES,
    DEFAULT_BOILER_HEARTBEAT_MINUTES,
    DEFAULT_BOILER_RELAY_MODE,
    DEFAULT_BOOST_DURATION_MINUTES,
    DEFAULT_BOOST_TEMP_OFFSET,
    DEFAULT_COMFORT_TARGET,
    DEFAULT_DAY_OVERHEAT_OFFSET,
    DEFAULT_DELTA_OFF,
    DEFAULT_DELTA_ON,
    DEFAULT_DRY_RUN,
    DEFAULT_ECO_TARGET,
    DEFAULT_FULL_OPEN_DEMAND,
    DEFAULT_HEATING_COEFFICIENT,
    DEFAULT_MAINTENANCE_VALVE_POSITION,
    DEFAULT_MIN_BOILER_OFF_MINUTES,
    DEFAULT_MIN_BOILER_RUN_MINUTES,
    DEFAULT_MIN_TOTAL_VALVE_OPEN,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_LOCK_ENABLED,
    DEFAULT_NIGHT_LOSS_RATE,
    DEFAULT_NIGHT_OVERHEAT_OFFSET,
    DEFAULT_NIGHT_START,
    DEFAULT_POST_VENTILATION_DELAY,
    DEFAULT_ROOMS_THRESHOLD,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VENTILATION_MODE,
    DEFAULT_VENTILATION_TEMP_DROP,
    DOMAIN,
    ENTITY_HEATING_SEASON,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MAX_ANTI_FREEZE_TEMP,
    MAX_BOILER_COOLDOWN_MINUTES,
    MAX_BOILER_HEARTBEAT_MINUTES,
    MAX_COEFFICIENT,
    MAX_DAY_OVERHEAT_OFFSET,
    MAX_FULL_OPEN_DEMAND,
    MAX_MAINTENANCE_VALVE_POSITION,
    MAX_MIN_BOILER_OFF_MINUTES,
    MAX_MIN_BOILER_RUN_MINUTES,
    MAX_MIN_TOTAL_VALVE_OPEN,
    MAX_NIGHT_LOSS_RATE,
    MAX_NIGHT_OVERHEAT_OFFSET,
    MAX_POST_VENTILATION_DELAY,
    MAX_UPDATE_INTERVAL,
    MAX_VALVE_POSITION,
    MAX_VENTILATION_TEMP_DROP,
    MIN_ANTI_FREEZE_TEMP,
    MIN_BOILER_HEARTBEAT_MINUTES,
    MIN_COEFFICIENT,
    MIN_DAY_OVERHEAT_OFFSET,
    MIN_FULL_OPEN_DEMAND,
    MIN_MAINTENANCE_VALVE_POSITION,
    MIN_NIGHT_LOSS_RATE,
    MIN_NIGHT_OVERHEAT_OFFSET,
    MIN_POST_VENTILATION_DELAY,
    MIN_UPDATE_INTERVAL,
    MIN_VALVE_POSITION,
    MIN_VENTILATION_TEMP_DROP,
    MODE_COMFORT,
    MODE_ECO,
    NIGHT_END_HOUR,
    NIGHT_HOURS,
    NIGHT_INDOOR_REF_TEMP,
    NIGHT_MIN_OUTDOOR_FACTOR,
    NIGHT_OUTDOOR_REF_TEMP,
    NIGHT_START_HOUR,
    ROOM_SCHEDULE_APARTMENT,
    ROOM_SCHEDULE_ROOM,
    SEASON_MODE_BUILTIN,
    SEASON_MODE_EXTERNAL,
    SENSOR_OUTAGE_GRACE_SECONDS,
    SENSOR_OUTAGE_VALVE_POSITION,
    SUBENTRY_TYPE_ROOM,
    SUMMER_EXERCISE_VALVE_POSITION,
    SUMMER_VALVE_POSITION,
    TEMP_CONTROL_APARTMENT,
    TEMP_CONTROL_ROOM,
    TRV_COMMAND_DELAY_SECONDS,
    TRV_POSITION_TOLERANCE,
    UPDATE_INTERVAL_MINUTES,
    VALVE_STEP,
    VENTILATION_MODE_TEMP_DROP,
    VENTILATION_MODE_WINDOW_SENSOR,
    VENTILATION_VALVE_INCREASE,
)
from .schedule import (
    default_weekly_schedule,
    is_comfort_at,
    normalize_weekly_schedule,
)
from .notifications import (
    ZoneThermNotificationManager,
    normalize_notification_settings,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class ZoneRuntimeState:
    """Calculated runtime state for a single heating zone."""

    zone_id: str
    name: str
    virtual_valve: int = 0
    hungry: bool = False
    predicted_morning_temp: float | None = None
    current_temp: float | None = None
    target_temp: float | None = None
    night_lock_enabled: bool = DEFAULT_NIGHT_LOCK_ENABLED
    night_lock_active: bool = False
    ventilation_mode: str = DEFAULT_VENTILATION_MODE
    window_open: bool = False
    post_ventilation_active: bool = False
    post_ventilation_until: str | None = None
    sensor_disconnected: bool = False
    trv_unavailable: bool = False
    window_sensor_unavailable: bool = False
    flow_protection_active: bool = False
    maintaining_temp: bool = False
    boost_active: bool = False
    boost_remaining_minutes: int = 0
    boost_until: str | None = None
    boost_indefinite: bool = False
    anti_freeze_active: bool = False
    holiday_active: bool = False
    holiday_scope: str | None = None
    want_heat: bool = False
    active_mode: str = MODE_COMFORT
    learning_samples_loss: int = 0
    learning_samples_heat: int = 0
    learning_samples_maint: int = 0
    last_learned_at: str | None = None


@dataclass(slots=True)
class HeatingData:
    """Coordinator data container."""

    zones: dict[str, ZoneRuntimeState]
    avg_night_outdoor_temp: float | None = None
    outdoor_factor: float = 1.0
    boiler_hold_reason: str | None = None
    boiler_hold_remaining_seconds: int = 0
    boiler_cooldown_active: bool = False
    boiler_cooldown_remaining_seconds: int = 0
    boiler_unavailable: bool = False
    flow_protection_active: bool = False
    total_valve_open_percent: int = 0
    auto_learn_enabled: bool = DEFAULT_AUTO_LEARN_ENABLED
    anti_freeze_active: bool = False
    house_mode: str = MODE_COMFORT


def get_entry_zones(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Collect rooms owned directly by a single config entry."""
    rooms: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    apt_id = (
        entry.data.get(CONF_APARTMENT_ID)
        if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
        else None
    )

    for sub in entry.subentries.values():
        if sub.subentry_type != SUBENTRY_TYPE_ROOM:
            continue
        room = dict(sub.data)
        room["_subentry_id"] = sub.subentry_id
        if apt_id and CONF_APARTMENT_ID not in room:
            room[CONF_APARTMENT_ID] = apt_id
        if zid := room.get(CONF_ZONE_ID):
            seen_ids.add(zid)
        rooms.append(room)

    for zone in entry.options.get(CONF_ZONES, []):
        if zone.get(CONF_ZONE_ID) not in seen_ids:
            rooms.append(dict(zone))
    return rooms


def parse_time_hhmm(raw: Any, fallback: str) -> tuple[int, int]:
    """Parse HH:MM[:SS] string into (hour, minute)."""
    text = str(raw or fallback).strip()
    parts = text.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    except (ValueError, IndexError):
        pass
    fb_parts = fallback.split(":")
    return int(fb_parts[0]), int(fb_parts[1])


def is_minutes_in_window(
    now_minutes: int, start_minutes: int, end_minutes: int
) -> bool:
    """Return True if now_minutes falls inside [start_minutes, end_minutes) wrapping midnight."""
    if start_minutes == end_minutes:
        return False
    if start_minutes < end_minutes:
        return start_minutes <= now_minutes < end_minutes
    return now_minutes >= start_minutes or now_minutes < end_minutes


def window_duration_hours(start_minutes: int, end_minutes: int) -> float:
    """Calculate night window duration in hours."""
    diff = (end_minutes - start_minutes) % (24 * 60)
    return (diff / 60.0) if diff > 0 else NIGHT_HOURS


def calculate_proportional_valves(
    weighted_demands: dict[str, float],
    full_open_demand: float = DEFAULT_FULL_OPEN_DEMAND,
) -> dict[str, int]:
    """Calculate proportional valve positions (0 or 25-95% in steps of 5)."""
    positive = {zid: val for zid, val in weighted_demands.items() if val > 0.0}
    if not positive:
        return {zid: 0 for zid in weighted_demands}

    h_max = max(positive.values())
    scale = max(h_max, max(0.1, float(full_open_demand)))
    result: dict[str, int] = {}
    for zid, demand in weighted_demands.items():
        if demand <= 0.0:
            result[zid] = 0
        else:
            raw = (demand / scale) * MAX_VALVE_POSITION
            rounded = int(round(raw / VALVE_STEP) * VALVE_STEP)
            result[zid] = max(MIN_VALVE_POSITION, min(MAX_VALVE_POSITION, rounded))
    return result


class ZoneThermCoordinator(DataUpdateCoordinator[HeatingData]):
    """Shared house-wide coordinator aggregating the global entry and all apartments."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the shared coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=0.0, immediate=True
            ),
        )
        self.dry_run: bool = bool(self.global_data.get(CONF_DRY_RUN, DEFAULT_DRY_RUN))
        self.builtin_season_on: bool = True
        self.delta_on: float = float(
            self.global_data.get(CONF_DELTA_ON, DEFAULT_DELTA_ON)
        )
        self.delta_off: float = float(
            self.global_data.get(CONF_DELTA_OFF, DEFAULT_DELTA_OFF)
        )
        self.rooms_threshold: int = int(
            round(float(self.global_data.get(CONF_ROOMS_THRESHOLD, DEFAULT_ROOMS_THRESHOLD)))
        )

        self.zone_coefficients: dict[str, float] = {}
        self.zone_night_loss_rates: dict[str, float] = {}
        self.zone_maintenance_positions: dict[str, int] = {}
        self.apartment_comfort_temps: dict[str, float] = {}
        self.apartment_eco_temps: dict[str, float] = {}
        self.apartment_holidays: dict[str, bool] = {}
        self.zone_holidays: dict[str, bool] = {}
        self.apartment_holiday_schedules: dict[
            str, tuple[datetime | None, datetime | None]
        ] = {}
        self.zone_holiday_schedules: dict[
            str, tuple[datetime | None, datetime | None]
        ] = {}
        self._pending_holiday_timers: dict[str, CALLBACK_TYPE] = {}
        self.zone_comfort_temps: dict[str, float] = {}
        self.zone_eco_temps: dict[str, float] = {}

        self.simulated_boiler_on: bool = False
        self.simulated_boiler_last_changed: datetime | None = None
        self.simulated_valves: dict[str, int] = {}
        self.simulated_hour: int | None = None

        self._cycle_peak_temps: dict[str, float] = {}
        self._window_open_zones: set[str] = set()
        self._was_window_open: set[str] = set()
        self._post_ventilation_until: dict[str, datetime] = {}
        self._pending_post_ventilation_timers: dict[str, CALLBACK_TYPE] = {}
        self._outage_closed_zones: set[str] = set()
        self._last_valid_temps: dict[str, float] = {}
        self._sensor_outage_since: dict[str, datetime] = {}
        self._pending_outage_timers: dict[str, CALLBACK_TYPE] = {}
        self._zone_boost_until: dict[str, datetime] = {}
        self._zone_boost_indefinite: set[str] = set()
        self._zone_boost_offset: dict[str, float] = {}
        self._pending_boost_timers: dict[str, CALLBACK_TYPE] = {}
        self._boost_unlocked_zones: set[str] = set()
        self._night_locked_groups: set[str] = set()
        self._night_predicted_temps: dict[str, float | None] = {}
        self._night_target_valves: dict[str, int] = {}
        self._night_overheat_closed_zones: set[str] = set()
        self._day_overheat_closed_zones: set[str] = set()
        self._desired_zone_valves: dict[str, int] = {}
        self._last_sent_zone_valves: dict[str, int] = {}
        self._last_valve_command_at: dict[str, datetime] = {}
        self._last_trv_command_monotonic: float | None = None
        self._night_avg_outdoor_temp: float | None = None
        self._night_outdoor_factor: float | None = None
        self._pending_boiler_timer: CALLBACK_TYPE | None = None
        self.last_boiler_on_time: datetime | None = None
        self.last_boiler_off_time: datetime | None = None
        self.last_boiler_command_time: datetime | None = None
        self.last_heartbeat_sent: datetime | None = None
        self._prev_boiler_on: bool | None = None
        self._desired_boiler_on: bool = False
        self._boiler_hold_reason: str | None = None
        self._boiler_hold_remaining_seconds: int = 0
        self._boiler_cooldown_active: bool = False
        self._boiler_cooldown_remaining_seconds: int = 0
        self._flow_protection_active: bool = False
        self._flow_boosted_zones: set[str] = set()
        self._total_valve_open_percent: int = 0
        self._active_cycle_zones: set[str] = set()
        self._pending_anti_short_cycle_timer: CALLBACK_TYPE | None = None
        self._pending_boiler_cooldown_timer: CALLBACK_TYPE | None = None
        self._pending_heartbeat_timer: CALLBACK_TYPE | None = None
        self._boiler_off_since: datetime | None = None
        self._loss_sample_start: dict[str, tuple[datetime, float]] = {}
        self._heat_sample_windows: dict[str, tuple[datetime, float, list[int]]] = {}
        self._maint_sample_windows: dict[str, dict[str, Any]] = {}
        self._learning_prev_temps: dict[str, tuple[datetime, float]] = {}
        self._learning_samples_loss: dict[str, int] = {}
        self._learning_samples_heat: dict[str, int] = {}
        self._learning_samples_maint: dict[str, int] = {}
        self._last_learned_at: dict[str, datetime] = {}
        self._anti_seize_active: bool = False
        self._last_anti_seize_date: date | None = None
        self._pending_anti_seize_timer: CALLBACK_TYPE | None = None
        self._anti_freeze_zones: set[str] = set()
        self._state_unsub: CALLBACK_TYPE | None = None
        self._valve_unsub: CALLBACK_TYPE | None = None
        self._time_unsubs: list[CALLBACK_TYPE] = []
        self._eval_lock = asyncio.Lock()
        self._notifications = ZoneThermNotificationManager(hass)

        self.sync_config_defaults()

    @property
    def _night_lock_active(self) -> bool:
        """Backwards-compatible flag indicating any group currently holds a night lock."""
        return bool(self._night_locked_groups)

    @property
    def night_lock_active(self) -> bool:
        """Return True while overnight silent valve lock is active for any apartment."""
        return bool(self._night_locked_groups)

    @property
    def anti_seize_enabled(self) -> bool:
        """Return True if weekly off-season valve exercise is enabled."""
        return bool(
            self.global_data.get(
                CONF_ANTI_SEIZE_ENABLED, DEFAULT_ANTI_SEIZE_ENABLED
            )
        )

    @property
    def auto_learn_enabled(self) -> bool:
        """Return True if adaptive thermal auto-calibration is enabled."""
        return bool(
            self.global_data.get(
                CONF_AUTO_LEARN_ENABLED, DEFAULT_AUTO_LEARN_ENABLED
            )
        )

    @property
    def anti_freeze_enabled(self) -> bool:
        """Return True if off-season and in-season Anti-Freeze protection is enabled."""
        return bool(
            self.global_data.get(
                CONF_ANTI_FREEZE_ENABLED, DEFAULT_ANTI_FREEZE_ENABLED
            )
        )

    @property
    def anti_freeze_temp(self) -> float:
        """Return configured Anti-Freeze threshold temperature in °C."""
        raw = self.global_data.get(CONF_ANTI_FREEZE_TEMP, DEFAULT_ANTI_FREEZE_TEMP)
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_ANTI_FREEZE_TEMP
        return max(MIN_ANTI_FREEZE_TEMP, min(MAX_ANTI_FREEZE_TEMP, round(val, 1)))

    @property
    def anti_freeze_active(self) -> bool:
        """Return True while Anti-Freeze protection is actively engaged in any zone."""
        return bool(self._anti_freeze_zones)

    @property
    def night_overheat_offset(self) -> float:
        """Return configured night overheat safety margin above Comfort (°C)."""
        raw = self.global_data.get(
            CONF_NIGHT_OVERHEAT_OFFSET, DEFAULT_NIGHT_OVERHEAT_OFFSET
        )
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_NIGHT_OVERHEAT_OFFSET
        return max(
            MIN_NIGHT_OVERHEAT_OFFSET, min(MAX_NIGHT_OVERHEAT_OFFSET, round(val, 1))
        )

    @property
    def maintenance_valve_position(self) -> int:
        """Return configured daytime maintenance valve opening (%) after reaching target."""
        raw = self.global_data.get(
            CONF_MAINTENANCE_VALVE_POSITION, DEFAULT_MAINTENANCE_VALVE_POSITION
        )
        try:
            val = int(round(float(raw)))
        except (TypeError, ValueError):
            return DEFAULT_MAINTENANCE_VALVE_POSITION
        return max(
            MIN_MAINTENANCE_VALVE_POSITION,
            min(MAX_MAINTENANCE_VALVE_POSITION, val),
        )

    def get_zone_maintenance_position(
        self, zone_or_id: dict[str, Any] | str
    ) -> int:
        """Return effective daytime maintenance valve opening (%) for a zone."""
        if isinstance(zone_or_id, dict):
            zid = zone_or_id.get(CONF_ZONE_ID, "")
            raw = zone_or_id.get(CONF_MAINTENANCE_VALVE_POSITION)
        else:
            zid = zone_or_id
            raw = None
        if zid and zid in self.zone_maintenance_positions:
            return self.zone_maintenance_positions[zid]
        if raw is not None:
            try:
                val = int(round(float(raw)))
            except (TypeError, ValueError):
                return self.maintenance_valve_position
            return max(
                MIN_MAINTENANCE_VALVE_POSITION,
                min(MAX_MAINTENANCE_VALVE_POSITION, val),
            )
        return self.maintenance_valve_position

    @property
    def day_overheat_offset(self) -> float:
        """Return configured daytime overheat shutoff margin above target (°C)."""
        raw = self.global_data.get(
            CONF_DAY_OVERHEAT_OFFSET, DEFAULT_DAY_OVERHEAT_OFFSET
        )
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_DAY_OVERHEAT_OFFSET
        return max(
            MIN_DAY_OVERHEAT_OFFSET, min(MAX_DAY_OVERHEAT_OFFSET, round(val, 1))
        )

    @property
    def full_open_demand(self) -> float:
        """Return minimum weighted deficit denominator for full 95% valve opening."""
        raw = self.global_data.get(CONF_FULL_OPEN_DEMAND, DEFAULT_FULL_OPEN_DEMAND)
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_FULL_OPEN_DEMAND
        return max(MIN_FULL_OPEN_DEMAND, min(MAX_FULL_OPEN_DEMAND, round(val, 1)))

    @property
    def season_mode(self) -> str:
        """Return heating season source ('builtin' or 'external')."""
        raw = self.global_data.get(CONF_SEASON_MODE)
        if raw in (SEASON_MODE_BUILTIN, SEASON_MODE_EXTERNAL):
            return raw
        return SEASON_MODE_EXTERNAL

    @property
    def effective_season_entity(self) -> str | None:
        """Return entity ID driving heating season (built-in switch or external helper)."""
        if self.season_mode == SEASON_MODE_BUILTIN:
            return ENTITY_HEATING_SEASON
        return self.global_data.get(CONF_SEASON_ENTITY)

    @property
    def notification_settings(self) -> dict[str, Any]:
        """Return normalized mobile notification settings."""
        return normalize_notification_settings(
            self.global_data.get(CONF_NOTIFICATION_SETTINGS)
        )

    def _persist_global_fields(self, updates: dict[str, Any]) -> None:
        """Persist keys on the global config entry without triggering integration reload."""
        domain_data = self.hass.data.setdefault(DOMAIN, {})
        suppress: dict[str, int] = domain_data.setdefault(
            "suppress_reload_entries", {}
        )
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL) == ENTRY_TYPE_GLOBAL:
                new_data = dict(entry.data)
                new_data.update(updates)
                suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                self.hass.config_entries.async_update_entry(entry, data=new_data)
                break

    async def async_set_notification_settings(
        self, settings: dict[str, Any]
    ) -> dict[str, Any]:
        """Persist mobile notification settings on the global entry without reloading."""
        norm = normalize_notification_settings(settings)
        self._persist_global_fields({CONF_NOTIFICATION_SETTINGS: norm})
        await self.async_refresh()
        return norm

    def set_dry_run_persisted(self, enabled: bool) -> None:
        """Update dry_run flag and persist CONF_DRY_RUN on global entry without reloading."""
        self.dry_run = enabled
        self._desired_zone_valves.clear()
        self._last_valve_command_at.clear()
        self._persist_global_fields({CONF_DRY_RUN: enabled})

    def set_global_number_persisted(self, key: str, value: float | int) -> None:
        """Update delta_on/delta_off/rooms_threshold and persist without reloading."""
        if key == CONF_DELTA_ON:
            self.delta_on = float(value)
        elif key == CONF_DELTA_OFF:
            self.delta_off = float(value)
        elif key == CONF_ROOMS_THRESHOLD:
            self.rooms_threshold = int(round(float(value)))
        self._persist_global_fields({key: self.rooms_threshold if key == CONF_ROOMS_THRESHOLD else float(value)})

    async def async_send_test_notification(
        self,
        *,
        target_id: str,
        category: str,
        dashboard_url: str | None = None,
    ) -> list[str]:
        """Send an immediate test notification to resolved mobile devices."""
        url = (
            str(dashboard_url).strip()
            if dashboard_url
            else self.notification_settings["dashboard_url"]
        )
        return await self._notifications.async_send_test(
            target_id=target_id,
            category=category,
            dashboard_url=url,
        )

    async def _async_dispatch_notifications(
        self,
        *,
        zone_states: dict[str, ZoneRuntimeState],
        planned_valves: dict[str, int],
        boiler_running_now: bool,
        boiler_unavailable: bool = False,
        now_utc: datetime,
    ) -> None:
        """Evaluate and dispatch live heating, warnings, and critical notifications."""
        zones = self.zones_config
        await self._notifications.async_process_cycle(
            settings=self.notification_settings,
            apartments=self.apartments_config,
            zones=zones,
            boiler_running_now=boiler_running_now,
            dry_run=self.dry_run,
            planned_valves=planned_valves,
            virtual_valves={
                zid: st.virtual_valve for zid, st in zone_states.items()
            },
            hungry_map={zid: st.hungry for zid, st in zone_states.items()},
            temp_failed_map={
                zid: st.sensor_disconnected for zid, st in zone_states.items()
            },
            window_open_map={
                zid: st.window_open for zid, st in zone_states.items()
            },
            post_vent_map={
                zid: st.post_ventilation_active for zid, st in zone_states.items()
            },
            anti_freeze_map={
                zid: st.anti_freeze_active for zid, st in zone_states.items()
            },
            trv_unavailable_map={
                zid: st.trv_unavailable for zid, st in zone_states.items()
            },
            window_unavail_map={
                zid: st.window_sensor_unavailable for zid, st in zone_states.items()
            },
            boiler_unavailable=boiler_unavailable,
            now_utc=now_utc,
        )

    def get_room_schedule_mode(self, zone: dict[str, Any]) -> str:
        """Return room schedule mode ('apartment' or 'room')."""
        if not zone.get(CONF_APARTMENT_ID):
            return ROOM_SCHEDULE_ROOM
        if zone.get(CONF_ROOM_SCHEDULE_MODE) == ROOM_SCHEDULE_ROOM:
            return ROOM_SCHEDULE_ROOM
        return ROOM_SCHEDULE_APARTMENT

    def get_weekly_schedule(
        self, scope: str, target_id: str | None = None
    ) -> dict[str, list[str]]:
        """Return normalized 30-min Comfort/Eco schedule for an apartment or room."""
        if scope == "apartment" and target_id:
            apt_cfg = next(
                (a for a in self.apartments_config if a.get(CONF_APARTMENT_ID) == target_id),
                None,
            )
            return normalize_weekly_schedule((apt_cfg or {}).get(CONF_WEEKLY_SCHEDULE))
        if scope in ("room", "zone") and target_id:
            zone_cfg = next(
                (z for z in self.zones_config if z.get(CONF_ZONE_ID) == target_id),
                None,
            )
            return normalize_weekly_schedule((zone_cfg or {}).get(CONF_WEEKLY_SCHEDULE))
        return default_weekly_schedule()

    async def async_set_weekly_schedule(
        self,
        scope: str,
        target_id: str | None,
        schedule: dict[str, Any],
    ) -> dict[str, list[str]]:
        """Persist a weekly Comfort/Eco schedule without reloading entries."""
        if scope not in ("apartment", "room", "zone"):
            raise ValueError(f"Unsupported schedule scope: {scope}")
        norm = normalize_weekly_schedule(schedule)
        domain_data = self.hass.data.setdefault(DOMAIN, {})
        suppress: dict[str, int] = domain_data.setdefault(
            "suppress_reload_entries", {}
        )
        updated = False

        for entry in self.hass.config_entries.async_entries(DOMAIN):
            entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
            if scope == "apartment" and target_id:
                if (
                    entry_type == ENTRY_TYPE_APARTMENT
                    and entry.data.get(CONF_APARTMENT_ID) == target_id
                ):
                    new_data = dict(entry.data)
                    new_data[CONF_WEEKLY_SCHEDULE] = norm
                    suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                    self.hass.config_entries.async_update_entry(entry, data=new_data)
                    updated = True
                    break
                if CONF_APARTMENTS in entry.options:
                    apts = [dict(a) for a in entry.options.get(CONF_APARTMENTS, [])]
                    for apt in apts:
                        if apt.get(CONF_APARTMENT_ID) == target_id:
                            apt[CONF_WEEKLY_SCHEDULE] = norm
                            updated = True
                    if updated:
                        suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                        new_opts = dict(entry.options)
                        new_opts[CONF_APARTMENTS] = apts
                        self.hass.config_entries.async_update_entry(
                            entry, options=new_opts
                        )
                        break
            if scope in ("room", "zone") and target_id:
                for sub in entry.subentries.values():
                    if (
                        sub.subentry_type == SUBENTRY_TYPE_ROOM
                        and sub.data.get(CONF_ZONE_ID) == target_id
                    ):
                        new_data = dict(sub.data)
                        new_data[CONF_WEEKLY_SCHEDULE] = norm
                        suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                        self.hass.config_entries.async_update_subentry(
                            entry, sub, data=new_data
                        )
                        updated = True
                        break
                if updated:
                    break
                if CONF_ZONES in entry.options:
                    zones = [dict(z) for z in entry.options.get(CONF_ZONES, [])]
                    for zone in zones:
                        if zone.get(CONF_ZONE_ID) == target_id:
                            zone[CONF_WEEKLY_SCHEDULE] = norm
                            updated = True
                    if updated:
                        suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                        new_opts = dict(entry.options)
                        new_opts[CONF_ZONES] = zones
                        self.hass.config_entries.async_update_entry(
                            entry, options=new_opts
                        )
                        break

        self.sync_config_defaults()
        await self.async_refresh()
        return norm

    def _update_zone_anti_freeze(
        self, zid: str, current_temp: float | None, temp_failed: bool
    ) -> bool:
        """Update and return per-zone Anti-Freeze latching state with +1.0 °C hysteresis."""
        if not self.anti_freeze_enabled or current_temp is None or temp_failed:
            self._anti_freeze_zones.discard(zid)
            return False
        threshold = self.anti_freeze_temp
        if current_temp < threshold:
            self._anti_freeze_zones.add(zid)
            return True
        if zid in self._anti_freeze_zones and current_temp < (
            threshold + ANTI_FREEZE_HYSTERESIS
        ):
            return True
        self._anti_freeze_zones.discard(zid)
        return False

    @property
    def anti_seize_active(self) -> bool:
        """Return True while off-season weekly anti-seize valve exercise is running."""
        return self._anti_seize_active

    def _cancel_anti_seize(self) -> None:
        """Cancel any active off-season anti-seize exercise timer and state."""
        if self._pending_anti_seize_timer is not None:
            self._pending_anti_seize_timer()
            self._pending_anti_seize_timer = None
        self._anti_seize_active = False

    def _maybe_start_anti_seize(self) -> None:
        """Trigger weekly off-season valve exercise (Sunday 10:00, 0% for 2 min)."""
        if not self.anti_seize_enabled:
            self._cancel_anti_seize()
            return
        if self._anti_seize_active:
            return
        now = dt_util.now()
        if (
            now.weekday() == ANTI_SEIZE_WEEKDAY
            and now.hour == ANTI_SEIZE_HOUR
            and now.minute == ANTI_SEIZE_MINUTE
            and self._last_anti_seize_date != now.date()
        ):
            self._anti_seize_active = True
            self._last_anti_seize_date = now.date()

            @callback
            def _on_exercise_done(_now: datetime) -> None:
                self._pending_anti_seize_timer = None
                self._anti_seize_active = False
                self.hass.async_create_task(self.async_refresh())

            self._pending_anti_seize_timer = async_call_later(
                self.hass, ANTI_SEIZE_DURATION_SECONDS, _on_exercise_done
            )

    def _cancel_outage_timer(self, zone_id: str) -> None:
        """Cancel any pending 15-minute sensor outage escalation timer."""
        if unsub := self._pending_outage_timers.pop(zone_id, None):
            unsub()

    def _schedule_outage_escalation(self, zone_id: str) -> None:
        """Schedule re-evaluation when a thermometer outage crosses 15 minutes."""
        if zone_id in self._pending_outage_timers:
            return

        @callback
        def _on_grace_expired(_now: datetime) -> None:
            self._pending_outage_timers.pop(zone_id, None)
            self.hass.async_create_task(self.async_refresh())

        self._pending_outage_timers[zone_id] = async_call_later(
            self.hass, SENSOR_OUTAGE_GRACE_SECONDS + 1, _on_grace_expired
        )

    def _resolve_zone_temperature(
        self, zone: dict[str, Any]
    ) -> tuple[float | None, bool]:
        """Resolve effective temp and long-outage status (15m hold -> safe fallback)."""
        zid = zone[CONF_ZONE_ID]
        raw_temp = self._read_float(zone.get(CONF_TEMP_ENTITY))
        if raw_temp is not None:
            self._last_valid_temps[zid] = raw_temp
            self._sensor_outage_since.pop(zid, None)
            self._cancel_outage_timer(zid)
            return raw_temp, False

        now = dt_util.utcnow()
        outage_start = self._sensor_outage_since.setdefault(zid, now)
        elapsed = (now - outage_start).total_seconds()
        if (
            zid in self._last_valid_temps
            and elapsed <= SENSOR_OUTAGE_GRACE_SECONDS
        ):
            self._schedule_outage_escalation(zid)
            return self._last_valid_temps[zid], False

        self._cancel_outage_timer(zid)
        return None, True

    @property
    def update_interval_minutes(self) -> int:
        """Return configured control loop interval in minutes."""
        raw = self.global_data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        try:
            val = int(round(float(raw)))
        except (TypeError, ValueError):
            return DEFAULT_UPDATE_INTERVAL
        return max(MIN_UPDATE_INTERVAL, min(MAX_UPDATE_INTERVAL, val))

    @property
    def ventilation_temp_drop(self) -> float:
        """Return configured temperature drop threshold (°C) for ventilation detection."""
        raw = self.global_data.get(
            CONF_VENTILATION_TEMP_DROP, DEFAULT_VENTILATION_TEMP_DROP
        )
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return DEFAULT_VENTILATION_TEMP_DROP
        return max(
            MIN_VENTILATION_TEMP_DROP, min(MAX_VENTILATION_TEMP_DROP, val)
        )

    @property
    def post_ventilation_delay_minutes(self) -> int:
        """Return settling delay in minutes after window closes before TRV recalculation."""
        raw = self.global_data.get(
            CONF_POST_VENTILATION_DELAY, DEFAULT_POST_VENTILATION_DELAY
        )
        try:
            val = int(round(float(raw)))
        except (TypeError, ValueError):
            return DEFAULT_POST_VENTILATION_DELAY
        return max(MIN_POST_VENTILATION_DELAY, min(MAX_POST_VENTILATION_DELAY, val))

    def _cancel_post_ventilation(self, zone_id: str) -> None:
        """Cancel pending post-ventilation timer and state for a zone."""
        if unsub := self._pending_post_ventilation_timers.pop(zone_id, None):
            unsub()
        self._post_ventilation_until.pop(zone_id, None)

    def _resolve_post_ventilation(
        self, zone: dict[str, Any], window_open: bool
    ) -> datetime | None:
        """Track post-ventilation settling delay after a window closes."""
        zid = zone[CONF_ZONE_ID]
        if self._get_zone_ventilation_mode(zone) != VENTILATION_MODE_WINDOW_SENSOR:
            self._was_window_open.discard(zid)
            self._cancel_post_ventilation(zid)
            return None

        if window_open:
            self._was_window_open.add(zid)
            self._cancel_post_ventilation(zid)
            return None

        now = dt_util.utcnow()
        if zid in self._was_window_open:
            self._was_window_open.discard(zid)
            delay_min = self.post_ventilation_delay_minutes
            if delay_min <= 0:
                self._cancel_post_ventilation(zid)
                return None

            until = now + timedelta(minutes=delay_min)
            self._cancel_post_ventilation(zid)
            self._post_ventilation_until[zid] = until

            @callback
            def _on_post_vent_done(_now: datetime) -> None:
                self._pending_post_ventilation_timers.pop(zid, None)
                self.hass.async_create_task(self.async_refresh())

            self._pending_post_ventilation_timers[zid] = async_call_later(
                self.hass, delay_min * 60, _on_post_vent_done
            )
            return until

        if until := self._post_ventilation_until.get(zid):
            if until > now and self.post_ventilation_delay_minutes > 0:
                return until
            self._cancel_post_ventilation(zid)
        return None

    def _cancel_boost_timer(self, zone_id: str) -> None:
        """Cancel pending Boost expiration timer for a zone."""
        if unsub := self._pending_boost_timers.pop(zone_id, None):
            unsub()

    def _clear_zone_boost(self, zone_id: str) -> None:
        """Clear Boost state and timer for a single zone."""
        self._cancel_boost_timer(zone_id)
        self._zone_boost_until.pop(zone_id, None)
        self._zone_boost_indefinite.discard(zone_id)
        self._zone_boost_offset.pop(zone_id, None)

    def _resolve_zone_boost(
        self, zone_id: str, now_utc: datetime
    ) -> tuple[bool, int, float, datetime | None]:
        """Return (active, remaining_minutes, offset, boost_until) for a zone."""
        if zone_id in self._zone_boost_indefinite:
            offset = float(
                self._zone_boost_offset.get(zone_id, DEFAULT_BOOST_TEMP_OFFSET)
            )
            return True, 0, offset, None
        until = self._zone_boost_until.get(zone_id)
        if until is None:
            return False, 0, 0.0, None
        remaining_sec = (until - now_utc).total_seconds()
        if remaining_sec <= 0:
            self._clear_zone_boost(zone_id)
            return False, 0, 0.0, None
        remaining_min = max(1, int(math.ceil(remaining_sec / 60.0)))
        offset = float(
            self._zone_boost_offset.get(zone_id, DEFAULT_BOOST_TEMP_OFFSET)
        )
        return True, remaining_min, offset, until

    async def async_activate_boost(
        self,
        zone_id: str,
        *,
        duration_minutes: int = DEFAULT_BOOST_DURATION_MINUTES,
        temp_offset: float = DEFAULT_BOOST_TEMP_OFFSET,
        indefinite: bool = False,
    ) -> None:
        """Activate (timed or manual indefinite) or cancel Zone Boost heating."""
        if indefinite:
            self._cancel_boost_timer(zone_id)
            self._zone_boost_until.pop(zone_id, None)
            self._zone_boost_indefinite.add(zone_id)
            self._zone_boost_offset[zone_id] = float(temp_offset)
            await self.async_refresh()
            return

        if duration_minutes <= 0:
            self._clear_zone_boost(zone_id)
            await self.async_refresh()
            return

        until = dt_util.utcnow() + timedelta(minutes=duration_minutes)
        self._zone_boost_indefinite.discard(zone_id)
        self._zone_boost_until[zone_id] = until
        self._zone_boost_offset[zone_id] = float(temp_offset)
        self._cancel_boost_timer(zone_id)

        @callback
        def _on_boost_expired(_now: datetime) -> None:
            self._pending_boost_timers.pop(zone_id, None)
            self._zone_boost_until.pop(zone_id, None)
            self._zone_boost_offset.pop(zone_id, None)
            self.hass.async_create_task(self.async_request_refresh())

        self._pending_boost_timers[zone_id] = async_call_later(
            self.hass, duration_minutes * 60, _on_boost_expired
        )
        await self.async_refresh()

    def _holiday_maps(
        self, scope: str
    ) -> tuple[dict[str, bool], dict[str, tuple[datetime | None, datetime | None]]]:
        """Return (active_flags, schedules) maps for apartment or zone holiday scope."""
        if scope == "apartment":
            return self.apartment_holidays, self.apartment_holiday_schedules
        return self.zone_holidays, self.zone_holiday_schedules

    def _holiday_timer_key(self, scope: str, target_id: str) -> str:
        """Build unique timer key for a holiday schedule transition."""
        return f"{scope}:{target_id}"

    def _cancel_holiday_timer(self, scope: str, target_id: str) -> None:
        """Cancel pending holiday transition timer if any."""
        if unsub := self._pending_holiday_timers.pop(
            self._holiday_timer_key(scope, target_id), None
        ):
            unsub()

    def _arm_holiday_timer(
        self, scope: str, target_id: str, boundary_utc: datetime, now_utc: datetime
    ) -> None:
        """Schedule a refresh right when a holiday starts or expires."""
        self._cancel_holiday_timer(scope, target_id)
        delay = (boundary_utc - now_utc).total_seconds()
        if delay <= 0:
            return
        timer_key = self._holiday_timer_key(scope, target_id)

        @callback
        def _on_holiday_boundary(_now: datetime) -> None:
            self._pending_holiday_timers.pop(timer_key, None)
            self.hass.async_create_task(self.async_request_refresh())

        self._pending_holiday_timers[timer_key] = async_call_later(
            self.hass, delay, _on_holiday_boundary
        )

    @staticmethod
    def _to_utc(dt: datetime | None) -> datetime | None:
        """Normalize an optional datetime to UTC."""
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return dt_util.as_utc(dt)

    def get_holiday_schedule(
        self, scope: str, target_id: str
    ) -> tuple[datetime | None, datetime | None, bool]:
        """Return (start_utc, end_utc, is_scheduled_future) for an apartment or zone."""
        flags_map, sched_map = self._holiday_maps(scope)
        start_utc, end_utc = sched_map.get(target_id, (None, None))
        now_utc = dt_util.utcnow()
        is_scheduled = (
            start_utc is not None
            and now_utc < start_utc
            and (end_utc is None or end_utc > now_utc)
            and not flags_map.get(target_id, False)
        )
        return start_utc, end_utc, is_scheduled

    def set_holiday_mode(
        self,
        scope: str,
        target_id: str,
        *,
        active: bool | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        clear: bool = False,
    ) -> None:
        """Update active state and/or from-to schedule for an apartment or room holiday."""
        flags_map, sched_map = self._holiday_maps(scope)
        if clear or active is False:
            self._cancel_holiday_timer(scope, target_id)
            sched_map.pop(target_id, None)
            flags_map[target_id] = False
            return

        now_utc = dt_util.utcnow()
        start_utc = self._to_utc(start)
        end_utc = self._to_utc(end)
        if start_utc is not None or end_utc is not None:
            if end_utc is not None and end_utc <= now_utc:
                self._cancel_holiday_timer(scope, target_id)
                sched_map.pop(target_id, None)
                flags_map[target_id] = False
                return
            if start_utc is None:
                start_utc = now_utc
            if end_utc is not None and end_utc <= start_utc:
                self._cancel_holiday_timer(scope, target_id)
                sched_map.pop(target_id, None)
                flags_map[target_id] = False
                return
            sched_map[target_id] = (start_utc, end_utc)
            is_active = now_utc >= start_utc and (end_utc is None or now_utc < end_utc)
            flags_map[target_id] = is_active
            next_boundary = start_utc if now_utc < start_utc else end_utc
            if next_boundary is not None:
                self._arm_holiday_timer(scope, target_id, next_boundary, now_utc)
            return

        if active is True:
            self._cancel_holiday_timer(scope, target_id)
            sched_map.pop(target_id, None)
            flags_map[target_id] = True

    async def async_set_holiday(
        self,
        scope: str,
        target_id: str,
        *,
        active: bool | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        clear: bool = False,
    ) -> None:
        """Set or clear holiday mode/schedule and immediately refresh heating."""
        self.set_holiday_mode(
            scope,
            target_id,
            active=active,
            start=start,
            end=end,
            clear=clear,
        )
        await self.async_refresh()

    def restore_holiday_schedule(
        self,
        scope: str,
        target_id: str,
        *,
        active: bool,
        start_raw: str | None,
        end_raw: str | None,
    ) -> None:
        """Restore persisted holiday state or active/future schedule after restart."""
        start_dt = dt_util.parse_datetime(start_raw) if start_raw else None
        end_dt = dt_util.parse_datetime(end_raw) if end_raw else None
        if start_dt is not None or end_dt is not None:
            self.set_holiday_mode(scope, target_id, start=start_dt, end=end_dt)
        elif active:
            self.set_holiday_mode(scope, target_id, active=True)
        else:
            self.set_holiday_mode(scope, target_id, clear=True)

    def _sync_holiday_schedules(self, now_utc: datetime) -> None:
        """Activate upcoming holidays and expire elapsed holiday schedules."""
        for scope in ("apartment", "zone"):
            flags_map, sched_map = self._holiday_maps(scope)
            for target_id in list(sched_map):
                start_utc, end_utc = sched_map[target_id]
                if end_utc is not None and now_utc >= end_utc:
                    self._cancel_holiday_timer(scope, target_id)
                    sched_map.pop(target_id, None)
                    flags_map[target_id] = False
                    continue
                is_active = start_utc is None or now_utc >= start_utc
                flags_map[target_id] = is_active
                next_boundary = (
                    start_utc
                    if (start_utc is not None and now_utc < start_utc)
                    else end_utc
                )
                if next_boundary is not None and (
                    self._holiday_timer_key(scope, target_id)
                    not in self._pending_holiday_timers
                ):
                    self._arm_holiday_timer(scope, target_id, next_boundary, now_utc)

    @property
    def min_boiler_run_minutes(self) -> int:
        """Return configured minimum boiler run time (minutes)."""
        raw = self.global_data.get(
            CONF_MIN_BOILER_RUN_MINUTES, DEFAULT_MIN_BOILER_RUN_MINUTES
        )
        try:
            return max(0, min(MAX_MIN_BOILER_RUN_MINUTES, int(round(float(raw)))))
        except (TypeError, ValueError):
            return DEFAULT_MIN_BOILER_RUN_MINUTES

    @property
    def min_boiler_off_minutes(self) -> int:
        """Return configured minimum boiler off pause time (minutes)."""
        raw = self.global_data.get(
            CONF_MIN_BOILER_OFF_MINUTES, DEFAULT_MIN_BOILER_OFF_MINUTES
        )
        try:
            return max(0, min(MAX_MIN_BOILER_OFF_MINUTES, int(round(float(raw)))))
        except (TypeError, ValueError):
            return DEFAULT_MIN_BOILER_OFF_MINUTES

    @property
    def boiler_cooldown_minutes(self) -> int:
        """Return configured boiler pump cooldown overrun duration (minutes)."""
        raw = self.global_data.get(
            CONF_BOILER_COOLDOWN_MINUTES, DEFAULT_BOILER_COOLDOWN_MINUTES
        )
        try:
            return max(0, min(MAX_BOILER_COOLDOWN_MINUTES, int(round(float(raw)))))
        except (TypeError, ValueError):
            return DEFAULT_BOILER_COOLDOWN_MINUTES

    @property
    def min_total_valve_open(self) -> int:
        """Return configured minimum combined TRV opening during active heating (%)."""
        raw = self.global_data.get(
            CONF_MIN_TOTAL_VALVE_OPEN, DEFAULT_MIN_TOTAL_VALVE_OPEN
        )
        try:
            return max(0, min(MAX_MIN_TOTAL_VALVE_OPEN, int(round(float(raw)))))
        except (TypeError, ValueError):
            return DEFAULT_MIN_TOTAL_VALVE_OPEN

    @property
    def boiler_relay_mode(self) -> str:
        """Return configured boiler relay mode ('standard' or 'failsafe')."""
        mode = str(
            self.global_data.get(CONF_BOILER_RELAY_MODE, DEFAULT_BOILER_RELAY_MODE)
        )
        return (
            BOILER_RELAY_FAILSAFE
            if mode == BOILER_RELAY_FAILSAFE
            else BOILER_RELAY_STANDARD
        )

    @property
    def boiler_heartbeat_minutes(self) -> int:
        """Return configured failsafe keep-alive heartbeat interval (minutes)."""
        raw = self.global_data.get(
            CONF_BOILER_HEARTBEAT_MINUTES, DEFAULT_BOILER_HEARTBEAT_MINUTES
        )
        try:
            return max(
                MIN_BOILER_HEARTBEAT_MINUTES,
                min(MAX_BOILER_HEARTBEAT_MINUTES, int(round(float(raw)))),
            )
        except (TypeError, ValueError):
            return DEFAULT_BOILER_HEARTBEAT_MINUTES

    @property
    def boiler_hold_reason(self) -> str | None:
        """Return active anti-short-cycling hold reason or None."""
        return self._boiler_hold_reason

    @property
    def boiler_hold_remaining_seconds(self) -> int:
        """Return remaining seconds for active boiler anti-short-cycling hold."""
        return self._boiler_hold_remaining_seconds

    @property
    def boiler_cooldown_active(self) -> bool:
        """Return True while post-shutoff boiler pump cooldown overrun is active."""
        return self._boiler_cooldown_active

    @property
    def boiler_cooldown_remaining_seconds(self) -> int:
        """Return remaining seconds for active boiler cooldown overrun."""
        return self._boiler_cooldown_remaining_seconds

    @property
    def boiler_unavailable(self) -> bool:
        """Return True if the configured boiler entity is missing, unavailable, or unknown."""
        return self._is_entity_unavailable(self.global_data.get(CONF_BOILER_ENTITY))

    @property
    def flow_protection_active(self) -> bool:
        """Return True if hydraulic minimum valve opening boost is active."""
        return self._flow_protection_active

    @property
    def total_valve_open_percent(self) -> int:
        """Return combined percentage of all TRV openings."""
        return self._total_valve_open_percent

    def _cancel_anti_short_cycle(self) -> None:
        """Cancel any scheduled re-evaluation for anti-short-cycling."""
        if self._pending_anti_short_cycle_timer is not None:
            self._pending_anti_short_cycle_timer()
            self._pending_anti_short_cycle_timer = None

    def _schedule_anti_short_cycle(self, delay_seconds: float) -> None:
        """Schedule evaluation when min run or min off timer elapses."""
        self._cancel_anti_short_cycle()

        @callback
        def _on_hold_done(_now: datetime) -> None:
            self._pending_anti_short_cycle_timer = None
            self.hass.async_create_task(self.async_refresh())

        self._pending_anti_short_cycle_timer = async_call_later(
            self.hass, max(1.0, delay_seconds), _on_hold_done
        )

    def _cancel_boiler_cooldown(self) -> None:
        """Cancel any scheduled re-evaluation for boiler cooldown expiry."""
        if self._pending_boiler_cooldown_timer is not None:
            self._pending_boiler_cooldown_timer()
            self._pending_boiler_cooldown_timer = None

    def _schedule_boiler_cooldown(self, delay_seconds: float) -> None:
        """Schedule evaluation when post-shutoff boiler cooldown overrun finishes."""
        self._cancel_boiler_cooldown()

        @callback
        def _on_cooldown_done(_now: datetime) -> None:
            self._pending_boiler_cooldown_timer = None
            self.hass.async_create_task(self.async_refresh())

        self._pending_boiler_cooldown_timer = async_call_later(
            self.hass, max(1.0, delay_seconds), _on_cooldown_done
        )

    def _resolve_boiler_cooldown(
        self, now_utc: datetime, *, boiler_on_now: bool, desired_boiler_on: bool
    ) -> tuple[bool, int]:
        """Return (active, remaining_seconds) for post-shutoff boiler pump overrun."""
        cooldown_sec = self.boiler_cooldown_minutes * 60
        if (
            cooldown_sec <= 0
            or boiler_on_now
            or desired_boiler_on
            or self.last_boiler_off_time is None
        ):
            return False, 0
        elapsed = (now_utc - self.last_boiler_off_time).total_seconds()
        if 0.0 <= elapsed < cooldown_sec:
            return True, max(1, int(math.ceil(cooldown_sec - elapsed)))
        return False, 0

    def _cancel_heartbeat(self) -> None:
        """Cancel any scheduled failsafe boiler heartbeat timer."""
        if self._pending_heartbeat_timer is not None:
            self._pending_heartbeat_timer()
            self._pending_heartbeat_timer = None

    def _schedule_heartbeat(self, delay_seconds: float) -> None:
        """Schedule next failsafe keep-alive switch.turn_on signal."""
        self._cancel_heartbeat()

        @callback
        def _on_heartbeat(_now: datetime) -> None:
            self._pending_heartbeat_timer = None
            self.hass.async_create_task(self._async_send_heartbeat())

        self._pending_heartbeat_timer = async_call_later(
            self.hass, max(1.0, delay_seconds), _on_heartbeat
        )

    async def _async_send_heartbeat(self) -> None:
        """Send periodic keep-alive ON command in failsafe mode while heating."""
        async with self._eval_lock:
            if (
                not self._desired_boiler_on
                or self.boiler_relay_mode != BOILER_RELAY_FAILSAFE
                or (self._resolve_season_on() is not True and not self.anti_freeze_active)
            ):
                return
            await self._async_set_boiler(True, force=True)
            self._schedule_heartbeat(self.boiler_heartbeat_minutes * 60.0)
        self.async_set_updated_data(self.data)

    def _get_zone_ventilation_mode(self, zone: dict[str, Any]) -> str:
        """Return configured ventilation mode for a zone."""
        return str(zone.get(CONF_VENTILATION_MODE) or DEFAULT_VENTILATION_MODE)

    def _is_entity_unavailable(self, entity_id: str | None) -> bool:
        """Return True if a configured entity is missing, unavailable, or unknown."""
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def _is_zone_trv_unavailable(self, zone: dict[str, Any]) -> bool:
        """Return True if the zone's primary or secondary TRV entity is unavailable."""
        return self._is_entity_unavailable(
            zone.get(CONF_PRIMARY_VALVE)
        ) or self._is_entity_unavailable(zone.get(CONF_SECONDARY_VALVE))

    def _is_zone_window_sensor_unavailable(self, zone: dict[str, Any]) -> bool:
        """Return True if window-sensor ventilation is enabled and any sensor is unavailable."""
        if self._get_zone_ventilation_mode(zone) != VENTILATION_MODE_WINDOW_SENSOR:
            return False
        sensors = zone.get(CONF_WINDOW_SENSORS) or []
        return any(self._is_entity_unavailable(sensor_id) for sensor_id in sensors if sensor_id)

    def _is_zone_window_open(self, zone: dict[str, Any]) -> bool:
        """Return True if the zone uses window sensors and at least one sensor is open."""
        if self._get_zone_ventilation_mode(zone) != VENTILATION_MODE_WINDOW_SENSOR:
            return False
        sensors = zone.get(CONF_WINDOW_SENSORS) or []
        return any(self._read_bool(sensor_id) is True for sensor_id in sensors)

    def _current_minutes_of_day(self) -> int:
        """Return active minute-of-day (respecting simulated_hour when set)."""
        if self.simulated_hour is not None:
            return self.simulated_hour * 60
        now = dt_util.now()
        return now.hour * 60 + now.minute

    def get_group_night_window(
        self, group_id: str
    ) -> tuple[str, str, int, int, float]:
        """Return (start_hhmm, end_hhmm, start_min, end_min, hours) for an apartment/group."""
        apt_cfg = next(
            (a for a in self.apartments_config if a.get(CONF_APARTMENT_ID) == group_id),
            None,
        )
        raw_start = (apt_cfg or {}).get(CONF_NIGHT_START, DEFAULT_NIGHT_START)
        raw_end = (apt_cfg or {}).get(CONF_NIGHT_END, DEFAULT_NIGHT_END)
        sh, sm = parse_time_hhmm(raw_start, DEFAULT_NIGHT_START)
        eh, em = parse_time_hhmm(raw_end, DEFAULT_NIGHT_END)
        start_m = sh * 60 + sm
        end_m = eh * 60 + em
        return (
            f"{sh:02d}:{sm:02d}",
            f"{eh:02d}:{em:02d}",
            start_m,
            end_m,
            window_duration_hours(start_m, end_m),
        )

    def _resolve_zone_holiday_info(
        self, zone: dict[str, Any]
    ) -> tuple[bool, str | None]:
        """Return (holiday_active, scope) where scope is 'apartment' or 'room'."""
        apt_id = zone.get(CONF_APARTMENT_ID)
        if apt_id and self.apartment_holidays.get(apt_id) is True:
            return True, "apartment"
        if (zid := zone.get(CONF_ZONE_ID)) and self.zone_holidays.get(zid) is True:
            return True, "room"
        if self._read_bool(zone.get(CONF_HOLIDAY_ENTITY)) is True:
            return True, "room"
        return False, None

    def _is_zone_holiday_active(self, zone: dict[str, Any]) -> bool:
        """Return True if apartment, room, or legacy external holiday is active for this zone."""
        return self._resolve_zone_holiday_info(zone)[0]

    def is_zone_night_locked(self, zone: dict[str, Any]) -> bool:
        """Return True if this specific zone is currently in its night silent lock."""
        zid = zone.get(CONF_ZONE_ID)
        if self.data is not None and zid and zid in self.data.zones:
            return self.data.zones[zid].night_lock_active
        if not zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED):
            return False
        if self._resolve_season_on() is not True:
            return False
        if self._is_zone_holiday_active(zone):
            return False
        if zid:
            if zid in self._anti_freeze_zones:
                return False
            boost_active, _, _, _ = self._resolve_zone_boost(zid, dt_util.utcnow())
            if boost_active:
                return False
        group_id = zone.get(CONF_APARTMENT_ID) or "__global__"
        return group_id in self._night_locked_groups

    @property
    def global_data(self) -> dict[str, Any]:
        """Return global configuration data from the singleton global entry."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if (
                entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
                == ENTRY_TYPE_GLOBAL
            ):
                return dict(entry.data)
        return {}

    @property
    def apartments_config(self) -> list[dict[str, Any]]:
        """Return all apartments across dedicated apartment entries and legacy options."""
        apartments: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT:
                apt = dict(entry.data)
                if aid := apt.get(CONF_APARTMENT_ID):
                    seen_ids.add(aid)
                apartments.append(apt)
            else:
                for apt in entry.options.get(CONF_APARTMENTS, []):
                    if apt.get(CONF_APARTMENT_ID) not in seen_ids:
                        apartments.append(dict(apt))
        return apartments

    @property
    def zones_config(self) -> list[dict[str, Any]]:
        """Return all rooms across all ZoneTherm entries."""
        rooms: list[dict[str, Any]] = []
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            rooms.extend(get_entry_zones(entry))
        return rooms

    @callback
    def sync_config_defaults(self) -> None:
        """Synchronize default maps and coordinator interval when entries change."""
        if CONF_DRY_RUN in self.global_data:
            self.dry_run = bool(self.global_data[CONF_DRY_RUN])
        if CONF_DELTA_ON in self.global_data:
            self.delta_on = float(self.global_data[CONF_DELTA_ON])
        if CONF_DELTA_OFF in self.global_data:
            self.delta_off = float(self.global_data[CONF_DELTA_OFF])
        if CONF_ROOMS_THRESHOLD in self.global_data:
            self.rooms_threshold = int(
                round(float(self.global_data[CONF_ROOMS_THRESHOLD]))
            )
        desired_interval = timedelta(minutes=self.update_interval_minutes)
        if self.update_interval != desired_interval:
            self.update_interval = desired_interval

        current_apts = self.apartments_config
        apt_ids = {a[CONF_APARTMENT_ID] for a in current_apts}
        for apt in current_apts:
            aid = apt[CONF_APARTMENT_ID]
            self.apartment_comfort_temps.setdefault(
                aid, float(apt.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET))
            )
            self.apartment_eco_temps.setdefault(
                aid, float(apt.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET))
            )
            self.apartment_holidays.setdefault(aid, False)

        for aid in list(self.apartment_comfort_temps):
            if aid not in apt_ids:
                self.apartment_comfort_temps.pop(aid, None)
                self.apartment_eco_temps.pop(aid, None)
                self.apartment_holidays.pop(aid, None)
                self.apartment_holiday_schedules.pop(aid, None)
                self._cancel_holiday_timer("apartment", aid)

        current_zones = self.zones_config
        zone_ids = {z[CONF_ZONE_ID] for z in current_zones}
        room_mode_ids = {
            z[CONF_ZONE_ID]
            for z in current_zones
            if z.get(CONF_TEMP_CONTROL_MODE) == TEMP_CONTROL_ROOM
            or (
                not z.get(CONF_APARTMENT_ID)
                and z.get(CONF_TEMP_CONTROL_MODE) != TEMP_CONTROL_APARTMENT
            )
        }
        for zone in current_zones:
            zid = zone[CONF_ZONE_ID]
            self.zone_coefficients.setdefault(
                zid,
                float(
                    zone.get(CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT)
                ),
            )
            self.zone_night_loss_rates.setdefault(
                zid,
                float(zone.get(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE)),
            )
            raw_maint = zone.get(CONF_MAINTENANCE_VALVE_POSITION)
            if raw_maint is not None:
                try:
                    maint_val = max(
                        MIN_MAINTENANCE_VALVE_POSITION,
                        min(
                            MAX_MAINTENANCE_VALVE_POSITION,
                            int(round(float(raw_maint))),
                        ),
                    )
                except (TypeError, ValueError):
                    self.zone_maintenance_positions.pop(zid, None)
                else:
                    self.zone_maintenance_positions[zid] = maint_val
            else:
                self.zone_maintenance_positions.pop(zid, None)
            self.zone_holidays.setdefault(zid, False)
            if zid in room_mode_ids:
                self.zone_comfort_temps.setdefault(
                    zid,
                    float(zone.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET)),
                )
                self.zone_eco_temps.setdefault(
                    zid, float(zone.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET))
                )

        for zid in list(self.zone_coefficients):
            if zid not in zone_ids:
                self.zone_coefficients.pop(zid, None)
                self.zone_night_loss_rates.pop(zid, None)
                self.zone_maintenance_positions.pop(zid, None)
                self.zone_holidays.pop(zid, None)
                self.zone_holiday_schedules.pop(zid, None)
                self._cancel_holiday_timer("zone", zid)
                self._learning_samples_loss.pop(zid, None)
                self._learning_samples_heat.pop(zid, None)
                self._learning_samples_maint.pop(zid, None)
                self._last_learned_at.pop(zid, None)
                self._loss_sample_start.pop(zid, None)
                self._heat_sample_windows.pop(zid, None)
                self._maint_sample_windows.pop(zid, None)
                self._learning_prev_temps.pop(zid, None)
                self._last_valid_temps.pop(zid, None)
                self._sensor_outage_since.pop(zid, None)
                self._window_open_zones.discard(zid)
                self._was_window_open.discard(zid)
                self._cancel_post_ventilation(zid)
                self._outage_closed_zones.discard(zid)
                self._cancel_outage_timer(zid)
                self._clear_zone_boost(zid)
                self._boost_unlocked_zones.discard(zid)

    @callback
    def persist_zone_parameter(
        self, zone_id: str, key: str, value: float
    ) -> None:
        """Persist a learned or manual zone thermal parameter without reloading entries."""
        domain_data = self.hass.data.setdefault(DOMAIN, {})
        suppress: dict[str, int] = domain_data.setdefault(
            "suppress_reload_entries", {}
        )
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            for sub in entry.subentries.values():
                if (
                    sub.subentry_type == SUBENTRY_TYPE_ROOM
                    and sub.data.get(CONF_ZONE_ID) == zone_id
                ):
                    new_data = dict(sub.data)
                    if new_data.get(key) == value:
                        return
                    new_data[key] = value
                    suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                    if not self.hass.config_entries.async_update_subentry(
                        entry, sub, data=new_data
                    ):
                        suppress[entry.entry_id] = max(
                            0, suppress.get(entry.entry_id, 1) - 1
                        )
                    return

            legacy_zones = entry.options.get(CONF_ZONES)
            if isinstance(legacy_zones, list):
                updated_list = []
                found = False
                for z in legacy_zones:
                    if z.get(CONF_ZONE_ID) == zone_id:
                        found = True
                        if z.get(key) == value:
                            return
                        nz = dict(z)
                        nz[key] = value
                        updated_list.append(nz)
                    else:
                        updated_list.append(z)
                if found:
                    new_opts = dict(entry.options)
                    new_opts[CONF_ZONES] = updated_list
                    suppress[entry.entry_id] = suppress.get(entry.entry_id, 0) + 1
                    if not self.hass.config_entries.async_update_entry(
                        entry, options=new_opts
                    ):
                        suppress[entry.entry_id] = max(
                            0, suppress.get(entry.entry_id, 1) - 1
                        )
                    return
        for zid in list(self.zone_comfort_temps):
            if zid not in room_mode_ids:
                self.zone_comfort_temps.pop(zid, None)
                self.zone_eco_temps.pop(zid, None)

    async def async_setup(self) -> None:
        """Register state-change and time-change listeners."""
        await self.async_reload_listeners()

    async def async_reload_listeners(self) -> None:
        """Refresh state-change and schedule-boundary listeners across all entries."""
        if self._state_unsub is not None:
            self._state_unsub()
            self._state_unsub = None
        if self._valve_unsub is not None:
            self._valve_unsub()
            self._valve_unsub = None

        tracked_entities = self._collect_tracked_entities()
        if tracked_entities:
            self._state_unsub = async_track_state_change_event(
                self.hass,
                tracked_entities,
                self._handle_tracked_state_change,
            )

        valve_entities = self._collect_valve_entities()
        if valve_entities:
            self._valve_unsub = async_track_state_change_event(
                self.hass,
                valve_entities,
                self._handle_valve_state_change,
            )

        for unsub in self._time_unsubs:
            unsub()
        self._time_unsubs.clear()

        boundaries: set[tuple[int, int]] = {
            (NIGHT_START_HOUR, 0),
            (NIGHT_END_HOUR, 0),
            (ANTI_SEIZE_HOUR, ANTI_SEIZE_MINUTE),
        }
        for apt in self.apartments_config:
            boundaries.add(
                parse_time_hhmm(apt.get(CONF_NIGHT_START), DEFAULT_NIGHT_START)
            )
            boundaries.add(
                parse_time_hhmm(apt.get(CONF_NIGHT_END), DEFAULT_NIGHT_END)
            )

        for hour, minute in sorted(boundaries):
            if minute in (0, 30):
                continue
            self._time_unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._handle_scheduled_boundary,
                    hour=hour,
                    minute=minute,
                    second=0,
                )
            )

        for minute in (0, 30):
            self._time_unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._handle_scheduled_boundary,
                    minute=minute,
                    second=0,
                )
            )

    @callback
    def async_shutdown(self) -> None:
        """Cancel all active listeners and timers."""
        self._cancel_boiler_start()
        self._cancel_anti_seize()
        for zone_id in list(self._pending_outage_timers):
            self._cancel_outage_timer(zone_id)
        for zone_id in list(self._pending_post_ventilation_timers):
            self._cancel_post_ventilation(zone_id)
        for zone_id in list(self._pending_boost_timers):
            self._cancel_boost_timer(zone_id)
        for timer_key in list(self._pending_holiday_timers):
            if unsub := self._pending_holiday_timers.pop(timer_key, None):
                unsub()
        self._cancel_anti_short_cycle()
        self._cancel_boiler_cooldown()
        self._cancel_heartbeat()
        if self._state_unsub is not None:
            self._state_unsub()
            self._state_unsub = None
        if self._valve_unsub is not None:
            self._valve_unsub()
            self._valve_unsub = None
        for unsub in self._time_unsubs:
            unsub()
        self._time_unsubs.clear()

    def _collect_tracked_entities(self) -> list[str]:
        """Collect all external entity IDs that should trigger re-evaluation."""
        entities: set[str] = set()
        data = self.global_data
        for key in (
            CONF_BOILER_ENTITY,
            CONF_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY,
        ):
            if entity_id := data.get(key):
                entities.add(entity_id)

        for zone in self.zones_config:
            for key in (
                CONF_TEMP_ENTITY,
                CONF_TEMP_BATTERY_ENTITY,
                CONF_HOLIDAY_ENTITY,
                CONF_BATTERY_ENTITY,
                CONF_BATTERY_ENTITY_2,
            ):
                if entity_id := zone.get(key):
                    entities.add(entity_id)
            trv_bats, temp_bats = resolve_zone_battery_entities(self.hass, zone)
            for entity_id in (*trv_bats, *temp_bats):
                entities.add(entity_id)
            for key in (CONF_COMFORT_TARGET, CONF_ECO_TARGET):
                val = zone.get(key)
                if isinstance(val, str) and "." in val:
                    entities.add(val)
            if self._get_zone_ventilation_mode(zone) == VENTILATION_MODE_WINDOW_SENSOR:
                for sensor_id in zone.get(CONF_WINDOW_SENSORS) or []:
                    if sensor_id:
                        entities.add(sensor_id)
        return sorted(entities)

    def _collect_valve_entities(self) -> list[str]:
        """Collect TRV valve entities to monitor availability transitions."""
        entities: set[str] = set()
        for zone in self.zones_config:
            for key in (CONF_PRIMARY_VALVE, CONF_SECONDARY_VALVE):
                if entity_id := zone.get(key):
                    entities.add(entity_id)
        return sorted(entities)

    @callback
    def _handle_valve_state_change(self, event: Event) -> None:
        """Trigger refresh only when a TRV valve availability status changes."""
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        bad = (STATE_UNAVAILABLE, STATE_UNKNOWN)
        old_bad = old_state is None or old_state.state in bad
        new_bad = new_state is None or new_state.state in bad
        if old_bad != new_bad:
            if old_bad and not new_bad:
                entity_id = event.data.get("entity_id")
                for zone in self.zones_config:
                    if entity_id in (
                        zone.get(CONF_PRIMARY_VALVE),
                        zone.get(CONF_SECONDARY_VALVE),
                    ):
                        self._last_valve_command_at.pop(zone[CONF_ZONE_ID], None)
            self.hass.async_create_task(self.async_refresh())

    @callback
    def _handle_tracked_state_change(self, _event: Event) -> None:
        """Trigger refresh when a tracked entity changes state."""
        self.hass.async_create_task(self.async_refresh())

    @callback
    def _handle_scheduled_boundary(self, _now: datetime) -> None:
        """Trigger refresh at 21:00 and 07:00 boundaries."""
        self.hass.async_create_task(self.async_refresh())

    def _read_float(self, entity_id: str | None) -> float | None:
        """Read numeric state of an entity."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    def _read_bool(self, entity_id: str | None) -> bool | None:
        """Read boolean state of an entity."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        return state.state == STATE_ON

    def _resolve_season_on(self) -> bool | None:
        """Determine whether heating season is active (built-in switch, external entity, or True)."""
        if self.season_mode == SEASON_MODE_BUILTIN:
            return bool(self.builtin_season_on)
        season_entity = self.global_data.get(CONF_SEASON_ENTITY)
        if not season_entity:
            return True
        return self._read_bool(season_entity)

    def _current_schedule_local_dt(self) -> datetime:
        """Return local datetime used for 30-min weekly schedule evaluation."""
        now_local = dt_util.now()
        if self.simulated_hour is not None:
            return now_local.replace(
                hour=self.simulated_hour, minute=0, second=0, microsecond=0
            )
        return now_local

    def _resolve_zone_mode(
        self,
        zone: dict[str, Any],
        local_dt: datetime,
    ) -> str:
        """Resolve Comfort/Eco mode for a zone from room or apartment weekly schedule."""
        apt_id = zone.get(CONF_APARTMENT_ID)
        if not apt_id or self.get_room_schedule_mode(zone) == ROOM_SCHEDULE_ROOM:
            sched = self.get_weekly_schedule("room", zone[CONF_ZONE_ID])
        else:
            sched = self.get_weekly_schedule("apartment", apt_id)
        return MODE_COMFORT if is_comfort_at(sched, local_dt) else MODE_ECO

    def _resolve_house_summary_mode(
        self,
        zone_modes: dict[str, str],
    ) -> str:
        """Return house-level summary ('Comfort', 'Eco', or 'Mixed')."""
        if not zone_modes:
            return MODE_COMFORT
        unique = {m.lower() for m in zone_modes.values()}
        if unique == {MODE_COMFORT.lower()}:
            return MODE_COMFORT
        if unique == {MODE_ECO.lower()}:
            return MODE_ECO
        return "Mixed"

    def _resolve_zone_comfort_eco(self, zone: dict[str, Any]) -> tuple[float, float]:
        """Resolve Comfort and Eco temperatures based on room temp_control_mode."""
        mode = zone.get(CONF_TEMP_CONTROL_MODE, TEMP_CONTROL_ROOM)
        apt_id = zone.get(CONF_APARTMENT_ID)
        zid = zone[CONF_ZONE_ID]

        if (
            mode == TEMP_CONTROL_APARTMENT
            and apt_id
            and apt_id in self.apartment_comfort_temps
        ):
            return (
                self.apartment_comfort_temps[apt_id],
                self.apartment_eco_temps[apt_id],
            )

        return (
            self.zone_comfort_temps.get(
                zid,
                float(zone.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET)),
            ),
            self.zone_eco_temps.get(
                zid, float(zone.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET))
            ),
        )

    def _get_effective_target_temp(
        self,
        zone: dict[str, Any],
        comfort_temp: float,
        eco_temp: float,
        global_mode: str,
    ) -> float:
        """Determine effective zone target temperature (Comfort vs Eco)."""
        if self._is_zone_holiday_active(zone):
            return eco_temp
        if global_mode.lower() == MODE_COMFORT.lower():
            return comfort_temp
        return eco_temp

    def _resolve_zone_effective_target(
        self,
        zone: dict[str, Any],
        global_mode: str,
        window_open: bool,
        now_utc: datetime,
    ) -> tuple[float, float, float, float, bool, int, datetime | None]:
        """Return (comfort, eco, active_target, effective_target, boost_active, boost_rem, boost_until)."""
        comfort_temp, eco_temp = self._resolve_zone_comfort_eco(zone)
        active_target = self._get_effective_target_temp(
            zone, comfort_temp, eco_temp, global_mode
        )
        boost_active, boost_rem, boost_off, boost_until = (
            self._resolve_zone_boost(zone[CONF_ZONE_ID], now_utc)
        )
        if boost_active and not window_open:
            target_temp = max(comfort_temp, active_target) + boost_off
        else:
            target_temp = active_target
        return (
            comfort_temp,
            eco_temp,
            active_target,
            target_temp,
            boost_active,
            boost_rem,
            boost_until,
        )

    def _current_zone_valve(self, zone: dict[str, Any]) -> int:
        """Return current primary TRV opening percentage (simulated or live)."""
        zid = zone[CONF_ZONE_ID]
        if self.dry_run:
            return int(round(self.simulated_valves.get(zid, 0)))
        val = self._read_float(zone.get(CONF_PRIMARY_VALVE))
        return int(round(val)) if val is not None else 0

    def _valve_matches_target(
        self, current_pos: float | None, target_pos: int
    ) -> bool:
        """Return True if current_pos matches target_pos (exact at 0/100, ±tolerance otherwise)."""
        if current_pos is None:
            return False
        if target_pos in (0, SUMMER_VALVE_POSITION):
            return round(current_pos) == target_pos
        return abs(current_pos - target_pos) <= TRV_POSITION_TOLERANCE

    def _zone_valves_at_target(self, zone: dict[str, Any], target_pos: int) -> bool:
        """Return True if all configured TRVs for the zone match target_pos."""
        if self.dry_run:
            return int(round(self.simulated_valves.get(zone[CONF_ZONE_ID], 0))) == target_pos
        for trv_key in (CONF_PRIMARY_VALVE, CONF_SECONDARY_VALVE):
            trv_id = zone.get(trv_key)
            if not trv_id:
                continue
            val = self._read_float(trv_id)
            if not self._valve_matches_target(val, target_pos):
                return False
        return True

    def _clear_zone_night_tracking(self, zone_id: str) -> None:
        """Clear stored night-lock target and overheat state for a zone."""
        self._night_target_valves.pop(zone_id, None)
        self._night_overheat_closed_zones.discard(zone_id)

    async def _async_write_zone_valve(
        self,
        zone: dict[str, Any],
        target_pos: int,
        planned_valves: dict[str, int] | None = None,
        *,
        now_utc: datetime | None = None,
        record_desired: bool = True,
    ) -> None:
        """Set zone TRV(s) to target_pos, keeping per-cycle retry cooldown for failed sends."""
        zid = zone[CONF_ZONE_ID]
        if planned_valves is not None:
            planned_valves[zid] = target_pos
        if self._zone_valves_at_target(zone, target_pos):
            if record_desired:
                self._desired_zone_valves[zid] = target_pos
            self._last_sent_zone_valves[zid] = target_pos
            self._last_valve_command_at.pop(zid, None)
            return

        prev_sent = self._last_sent_zone_valves.get(zid)
        last_sent = self._last_valve_command_at.get(zid)
        now = now_utc or dt_util.utcnow()
        retry_cooldown = max(1.0, self.update_interval_minutes * 60 - 5.0)
        if (
            prev_sent == target_pos
            and last_sent is not None
            and (now - last_sent).total_seconds() < retry_cooldown
        ):
            return

        if record_desired:
            self._desired_zone_valves[zid] = target_pos
        self._last_sent_zone_valves[zid] = target_pos
        sent = await self._async_set_zone_valves(zone, target_pos)
        if sent and not self.dry_run:
            self._last_valve_command_at[zid] = now

    async def _async_set_zone_valves(
        self, zone: dict[str, Any], target_pos: int
    ) -> bool:
        """Set primary (and optional secondary) TRV valves if changed, or record simulated position."""
        if self.dry_run:
            self.simulated_valves[zone[CONF_ZONE_ID]] = target_pos
            return True

        sent_any = False
        for trv_key in (CONF_PRIMARY_VALVE, CONF_SECONDARY_VALVE):
            trv_id = zone.get(trv_key)
            if not trv_id or self._is_entity_unavailable(trv_id):
                continue
            current_pos = self._read_float(trv_id)
            if self._valve_matches_target(current_pos, target_pos):
                continue
            if (
                TRV_COMMAND_DELAY_SECONDS > 0
                and self._last_trv_command_monotonic is not None
            ):
                elapsed = time.monotonic() - self._last_trv_command_monotonic
                if elapsed < TRV_COMMAND_DELAY_SECONDS:
                    await asyncio.sleep(TRV_COMMAND_DELAY_SECONDS - elapsed)
            await self.hass.services.async_call(
                "number",
                "set_value",
                {"entity_id": trv_id, "value": target_pos},
                blocking=True,
            )
            self._last_trv_command_monotonic = time.monotonic()
            sent_any = True
        return sent_any

    async def _async_set_boiler(
        self, turn_on: bool, *, force: bool = False
    ) -> None:
        """Turn boiler switch on/off (updating timestamps) or send failsafe heartbeat."""
        now = dt_util.utcnow()
        if self.dry_run:
            if turn_on:
                if not self.simulated_boiler_on:
                    self.simulated_boiler_on = True
                    self.simulated_boiler_last_changed = now
                    self.last_boiler_on_time = now
                if force or self.boiler_relay_mode == BOILER_RELAY_FAILSAFE:
                    self.last_heartbeat_sent = now
                if force or self.last_boiler_command_time is None or self._prev_boiler_on is not True:
                    self.last_boiler_command_time = now
                self._prev_boiler_on = True
            else:
                if self.simulated_boiler_on or self.simulated_boiler_last_changed is None:
                    if self.simulated_boiler_on:
                        self.last_boiler_off_time = now
                    self.simulated_boiler_on = False
                    self.simulated_boiler_last_changed = now
                    self.last_boiler_command_time = now
                self._prev_boiler_on = False
            return

        boiler_id = self.global_data.get(CONF_BOILER_ENTITY)
        if not boiler_id:
            return
        current_on = self._read_bool(boiler_id)
        if turn_on:
            if current_on is True and not force:
                return
            await self.hass.services.async_call(
                "switch",
                "turn_on",
                {"entity_id": boiler_id},
                blocking=True,
            )
            self.last_boiler_command_time = now
            if current_on is not True:
                self.last_boiler_on_time = now
            if force or self.boiler_relay_mode == BOILER_RELAY_FAILSAFE:
                self.last_heartbeat_sent = now
            self._prev_boiler_on = True
        else:
            if current_on is False and not force:
                return
            await self.hass.services.async_call(
                "switch",
                "turn_off",
                {"entity_id": boiler_id},
                blocking=True,
            )
            self.last_boiler_command_time = now
            if current_on is True:
                self.last_boiler_off_time = now
            self._prev_boiler_on = False

    def _schedule_boiler_start(self) -> None:
        """Schedule boiler start after TRV motor travel delay."""
        if self._pending_boiler_timer is not None:
            return

        @callback
        def _on_timer(_now: datetime) -> None:
            self._pending_boiler_timer = None
            self.hass.async_create_task(self._async_complete_boiler_start())

        self._pending_boiler_timer = async_call_later(
            self.hass, BOILER_START_DELAY_SECONDS, _on_timer
        )

    def _cancel_boiler_start(self) -> None:
        """Cancel any pending boiler start timer."""
        if self._pending_boiler_timer is not None:
            self._pending_boiler_timer()
            self._pending_boiler_timer = None

    async def _async_complete_boiler_start(self) -> None:
        """Verify conditions after 15s delay and turn on (or simulate) the boiler."""
        async with self._eval_lock:
            season_on = self._resolve_season_on()
            if season_on is None:
                return

            boiler_on = (
                self.simulated_boiler_on
                if self.dry_run
                else self._read_bool(self.global_data.get(CONF_BOILER_ENTITY)) is True
            )
            if boiler_on:
                return

            now_utc = dt_util.utcnow()
            local_dt = self._current_schedule_local_dt()

            if season_on is False:
                if not self.anti_freeze_enabled:
                    return
                freeze_hungry = any(
                    self._update_zone_anti_freeze(
                        z[CONF_ZONE_ID], *self._resolve_zone_temperature(z)
                    )
                    for z in self.zones_config
                )
                if not freeze_hungry:
                    return
            else:
                hungry_count = 0
                boost_hungry = False
                freeze_hungry = False
                for zone in self.zones_config:
                    zid = zone[CONF_ZONE_ID]
                    current_temp, temp_disconnected = self._resolve_zone_temperature(
                        zone
                    )
                    is_freeze = self._update_zone_anti_freeze(
                        zid, current_temp, temp_disconnected
                    )
                    if is_freeze:
                        hungry_count += 1
                        freeze_hungry = True
                        continue
                    window_open = self._is_zone_window_open(zone)
                    if window_open:
                        continue
                    until = self._post_ventilation_until.get(zid)
                    if until is not None and until > now_utc:
                        continue
                    if current_temp is None or temp_disconnected:
                        continue
                    zone_mode = self._resolve_zone_mode(zone, local_dt)
                    _, _, _, target, boost_active, _, _ = (
                        self._resolve_zone_effective_target(
                            zone, zone_mode, window_open, now_utc
                        )
                    )
                    if current_temp < (target - self.delta_on):
                        hungry_count += 1
                        if boost_active:
                            boost_hungry = True

                if (
                    hungry_count < self.rooms_threshold
                    and not boost_hungry
                    and not freeze_hungry
                ):
                    return

            min_off_sec = self.min_boiler_off_minutes * 60
            if min_off_sec > 0 and self.last_boiler_off_time is not None:
                if (dt_util.utcnow() - self.last_boiler_off_time).total_seconds() < min_off_sec:
                    return

            await self._async_set_boiler(True)

        await self.async_refresh()

    def _resolve_boiler_hold_decision(
        self, boiler_on: bool, quorum_met: bool, now_utc: datetime
    ) -> bool:
        """Apply min_run / min_off anti-short-cycling rules and track hold state."""
        if boiler_on:
            if self._prev_boiler_on is False or self.last_boiler_on_time is None:
                self.last_boiler_on_time = now_utc
        elif self._prev_boiler_on is True:
            self.last_boiler_off_time = now_utc
        self._prev_boiler_on = boiler_on

        hold_reason: str | None = None
        hold_remaining_sec = 0
        if boiler_on:
            if quorum_met:
                desired_boiler_on = True
            else:
                min_run_sec = self.min_boiler_run_minutes * 60
                if min_run_sec > 0 and self.last_boiler_on_time is not None:
                    elapsed = (now_utc - self.last_boiler_on_time).total_seconds()
                    if elapsed < min_run_sec:
                        desired_boiler_on = True
                        hold_reason = "min_run_active"
                        hold_remaining_sec = max(
                            1, int(math.ceil(min_run_sec - elapsed))
                        )
                        self._schedule_anti_short_cycle(min_run_sec - elapsed)
                    else:
                        desired_boiler_on = False
                else:
                    desired_boiler_on = False
        elif quorum_met:
            min_off_sec = self.min_boiler_off_minutes * 60
            if min_off_sec > 0 and self.last_boiler_off_time is not None:
                elapsed = (now_utc - self.last_boiler_off_time).total_seconds()
                if elapsed < min_off_sec:
                    desired_boiler_on = False
                    hold_reason = "min_off_active"
                    hold_remaining_sec = max(
                        1, int(math.ceil(min_off_sec - elapsed))
                    )
                    self._schedule_anti_short_cycle(min_off_sec - elapsed)
                else:
                    desired_boiler_on = True
            else:
                desired_boiler_on = True
        else:
            desired_boiler_on = False

        if hold_reason is None:
            self._cancel_anti_short_cycle()
        self._boiler_hold_reason = hold_reason
        self._boiler_hold_remaining_seconds = hold_remaining_sec
        self._desired_boiler_on = desired_boiler_on
        return desired_boiler_on

    async def _async_update_failsafe_heartbeat(
        self, desired_boiler_on: bool, now_utc: datetime
    ) -> None:
        """Manage periodic ON heartbeat for failsafe boiler relays."""
        boiler_running_now = (
            self.simulated_boiler_on
            if self.dry_run
            else self._read_bool(self.global_data.get(CONF_BOILER_ENTITY)) is True
        )
        if (
            desired_boiler_on
            and boiler_running_now
            and self.boiler_relay_mode == BOILER_RELAY_FAILSAFE
        ):
            hb_sec = self.boiler_heartbeat_minutes * 60.0
            if self.last_boiler_command_time is None:
                self.last_boiler_command_time = now_utc
            elapsed_hb = (now_utc - self.last_boiler_command_time).total_seconds()
            if elapsed_hb >= hb_sec - 1e-6:
                await self._async_set_boiler(True, force=True)
                self._schedule_heartbeat(hb_sec)
            else:
                self._schedule_heartbeat(max(1.0, hb_sec - elapsed_hb))
        else:
            self._cancel_heartbeat()

    @staticmethod
    def _compute_outdoor_factor(outdoor_temp: float | None) -> float:
        """Compute night thermal loss multiplier from outdoor temperature."""
        if outdoor_temp is None:
            return 1.0
        return max(
            NIGHT_MIN_OUTDOOR_FACTOR,
            (NIGHT_INDOOR_REF_TEMP - outdoor_temp)
            / (NIGHT_INDOOR_REF_TEMP - NIGHT_OUTDOOR_REF_TEMP),
        )

    async def _async_fetch_forecast_outdoor_temp(
        self, weather_entity: str
    ) -> float | None:
        """Fetch next 10h hourly forecast and return mean temperature."""
        try:
            response = await self.hass.services.async_call(
                "weather",
                "get_forecasts",
                {"entity_id": weather_entity, "type": "hourly"},
                blocking=True,
                return_response=True,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.warning(
                "Failed to fetch hourly forecast from %s; falling back to outdoor sensor",
                weather_entity,
                exc_info=True,
            )
            return None

        if not isinstance(response, dict):
            return None

        entity_data = response.get(weather_entity)
        forecast = (
            entity_data.get("forecast")
            if isinstance(entity_data, dict)
            else response.get("forecast")
        )
        if not isinstance(forecast, list) or not forecast:
            return None

        temps: list[float] = []
        for entry in forecast[: int(NIGHT_HOURS)]:
            if not isinstance(entry, dict):
                continue
            raw_temp = entry.get("temperature")
            if raw_temp is None:
                continue
            try:
                temps.append(float(raw_temp))
            except (TypeError, ValueError):
                continue

        if not temps:
            return None
        return sum(temps) / len(temps)

    async def _async_resolve_night_outdoor(
        self,
    ) -> tuple[float | None, float]:
        """Resolve overnight outdoor temp (weather forecast -> sensor -> 1.0 factor)."""
        data_cfg = self.global_data
        avg_temp: float | None = None
        if weather_entity := data_cfg.get(CONF_WEATHER_ENTITY):
            avg_temp = await self._async_fetch_forecast_outdoor_temp(
                weather_entity
            )

        if avg_temp is None:
            avg_temp = self._read_float(data_cfg.get(CONF_OUTDOOR_TEMP_ENTITY))

        outdoor_factor = self._compute_outdoor_factor(avg_temp)
        rounded_avg = round(avg_temp, 2) if avg_temp is not None else None
        return rounded_avg, outdoor_factor

    async def _async_update_data(self) -> HeatingData:
        """Run calculation and physical control cycle."""
        async with self._eval_lock:
            return await self._async_evaluate()

    async def _async_evaluate(self) -> HeatingData:
        """Evaluate all zones and apply summer, daytime, or night control."""
        self._sync_holiday_schedules(dt_util.utcnow())
        zones = self.zones_config
        zone_ids_present = {z[CONF_ZONE_ID] for z in zones}
        for stale_zid in set(self._desired_zone_valves) - zone_ids_present:
            self._desired_zone_valves.pop(stale_zid, None)
            self._last_sent_zone_valves.pop(stale_zid, None)
            self._last_valve_command_at.pop(stale_zid, None)
            self._clear_zone_night_tracking(stale_zid)
        self._day_overheat_closed_zones.intersection_update(zone_ids_present)
        data_cfg = self.global_data
        season_on = self._resolve_season_on()

        # 1. Summer mode (heating season toggle is off)
        if season_on is False:
            local_dt = self._current_schedule_local_dt()
            summer_zone_modes = {
                z[CONF_ZONE_ID]: self._resolve_zone_mode(z, local_dt)
                for z in zones
            }
            house_summary = self._resolve_house_summary_mode(summer_zone_modes)
            self._night_locked_groups.clear()
            self._night_predicted_temps.clear()
            self._night_target_valves.clear()
            self._night_overheat_closed_zones.clear()
            self._day_overheat_closed_zones.clear()
            self._night_avg_outdoor_temp = None
            self._night_outdoor_factor = None
            self._cycle_peak_temps.clear()
            self._window_open_zones.clear()
            self._was_window_open.clear()
            for zone_id in list(self._pending_post_ventilation_timers):
                self._cancel_post_ventilation(zone_id)
            self._post_ventilation_until.clear()
            for zone_id in set(self._zone_boost_until) | self._zone_boost_indefinite:
                self._clear_zone_boost(zone_id)
            self._boost_unlocked_zones.clear()
            self._active_cycle_zones.clear()
            self._loss_sample_start.clear()
            self._heat_sample_windows.clear()
            self._learning_prev_temps.clear()
            self._boiler_off_since = None

            now_utc = dt_util.utcnow()
            boiler_on = (
                self.simulated_boiler_on
                if self.dry_run
                else self._read_bool(data_cfg.get(CONF_BOILER_ENTITY)) is True
            )
            summer_temps: dict[str, tuple[float | None, bool]] = {}
            summer_freeze: dict[str, bool] = {}
            zone_ids_present = {z[CONF_ZONE_ID] for z in zones}
            self._anti_freeze_zones.intersection_update(zone_ids_present)
            for zone in zones:
                zid = zone[CONF_ZONE_ID]
                cur_t, failed = self._resolve_zone_temperature(zone)
                summer_temps[zid] = (cur_t, failed)
                summer_freeze[zid] = self._update_zone_anti_freeze(zid, cur_t, failed)

            if any(summer_freeze.values()):
                self._cancel_anti_seize()
                freeze_target = round(
                    self.anti_freeze_temp + ANTI_FREEZE_HYSTERESIS, 2
                )
                desired_boiler_on = self._resolve_boiler_hold_decision(
                    boiler_on=boiler_on, quorum_met=True, now_utc=now_utc
                )
                planned_valves: dict[str, int] = {}
                zone_metrics_summer: dict[
                    str, tuple[float | None, float, float, float, float, float]
                ] = {}
                false_map = {z[CONF_ZONE_ID]: False for z in zones}
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    cur_t, failed = summer_temps[zid]
                    is_frz = summer_freeze[zid]
                    zone_metrics_summer[zid] = (
                        cur_t,
                        freeze_target,
                        freeze_target,
                        freeze_target,
                        DEFAULT_HEATING_COEFFICIENT,
                        DEFAULT_NIGHT_LOSS_RATE,
                    )
                    pos = (
                        MAX_VALVE_POSITION
                        if (desired_boiler_on and is_frz)
                        else 0
                    )
                    await self._async_write_zone_valve(
                        zone, pos, planned_valves, now_utc=now_utc
                    )

                flow_active, total_open = await self._async_apply_flow_safeguard(
                    zones=zones,
                    planned_valves=planned_valves,
                    zone_metrics=zone_metrics_summer,
                    window_open_map=false_map,
                    post_vent_map=false_map,
                    temp_failed_map={
                        z[CONF_ZONE_ID]: summer_temps[z[CONF_ZONE_ID]][1]
                        for z in zones
                    },
                    desired_boiler_on=desired_boiler_on,
                    now_utc=now_utc,
                )
                self._flow_protection_active = flow_active
                self._total_valve_open_percent = total_open

                if desired_boiler_on:
                    if boiler_on:
                        self._cancel_boiler_start()
                    else:
                        self._schedule_boiler_start()
                else:
                    self._cancel_boiler_start()
                    await self._async_set_boiler(False)

                await self._async_update_failsafe_heartbeat(desired_boiler_on, now_utc)

                zone_states_frz: dict[str, ZoneRuntimeState] = {}
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    cur_t, failed = summer_temps[zid]
                    is_frz = summer_freeze[zid]
                    hol_active, hol_scope = self._resolve_zone_holiday_info(zone)
                    zone_states_frz[zid] = ZoneRuntimeState(
                        zone_id=zid,
                        name=zone[CONF_ZONE_NAME],
                        virtual_valve=planned_valves.get(zid, 0),
                        hungry=is_frz,
                        predicted_morning_temp=None,
                        current_temp=cur_t,
                        target_temp=freeze_target if is_frz else None,
                        night_lock_enabled=bool(
                            zone.get(
                                CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED
                            )
                        ),
                        ventilation_mode=self._get_zone_ventilation_mode(zone),
                        window_open=False,
                        sensor_disconnected=failed,
                        trv_unavailable=self._is_zone_trv_unavailable(zone),
                        window_sensor_unavailable=False,
                        flow_protection_active=zid in self._flow_boosted_zones,
                        anti_freeze_active=is_frz,
                        holiday_active=hol_active,
                        holiday_scope=hol_scope,
                        want_heat=is_frz,
                        active_mode=(
                            MODE_ECO
                            if hol_active
                            else summer_zone_modes.get(zid, MODE_COMFORT)
                        ),
                    )
                await self._async_dispatch_notifications(
                    zone_states=zone_states_frz,
                    planned_valves=planned_valves,
                    boiler_running_now=(
                        self.simulated_boiler_on
                        if self.dry_run
                        else self._read_bool(data_cfg.get(CONF_BOILER_ENTITY)) is True
                    ),
                    boiler_unavailable=self.boiler_unavailable,
                    now_utc=now_utc,
                )
                return HeatingData(
                    zones=zone_states_frz,
                    boiler_hold_reason=self._boiler_hold_reason,
                    boiler_hold_remaining_seconds=self._boiler_hold_remaining_seconds,
                    boiler_unavailable=self.boiler_unavailable,
                    flow_protection_active=self._flow_protection_active,
                    total_valve_open_percent=total_open,
                    auto_learn_enabled=self.auto_learn_enabled,
                    anti_freeze_active=True,
                    house_mode=house_summary,
                )

            self._cancel_boiler_start()
            self._cancel_anti_short_cycle()
            self._cancel_boiler_cooldown()
            self._cancel_heartbeat()
            self._prev_boiler_on = False if not boiler_on else self._prev_boiler_on
            self._desired_boiler_on = False
            self._boiler_hold_reason = None
            self._boiler_hold_remaining_seconds = 0
            self._boiler_cooldown_active = False
            self._boiler_cooldown_remaining_seconds = 0
            self._flow_protection_active = False
            self._flow_boosted_zones.clear()
            self._maybe_start_anti_seize()
            target_summer_pos = (
                SUMMER_EXERCISE_VALVE_POSITION
                if self._anti_seize_active
                else SUMMER_VALVE_POSITION
            )

            zone_states: dict[str, ZoneRuntimeState] = {}
            total_open = 0
            for zone in zones:
                zid = zone[CONF_ZONE_ID]
                trv_count = 2 if zone.get(CONF_SECONDARY_VALVE) else 1
                total_open += target_summer_pos * trv_count
                current_temp, sensor_disconnected = summer_temps[zid]
                vent_mode = self._get_zone_ventilation_mode(zone)
                hol_active, hol_scope = self._resolve_zone_holiday_info(zone)
                zone_states[zid] = ZoneRuntimeState(
                    zone_id=zid,
                    name=zone[CONF_ZONE_NAME],
                    virtual_valve=0,
                    hungry=False,
                    predicted_morning_temp=None,
                    current_temp=current_temp,
                    target_temp=None,
                    night_lock_enabled=bool(
                        zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                    ),
                    ventilation_mode=vent_mode,
                    window_open=False,
                    sensor_disconnected=sensor_disconnected,
                    trv_unavailable=self._is_zone_trv_unavailable(zone),
                    window_sensor_unavailable=self._is_zone_window_sensor_unavailable(
                        zone
                    ),
                    flow_protection_active=False,
                    anti_freeze_active=False,
                    holiday_active=hol_active,
                    holiday_scope=hol_scope,
                    want_heat=False,
                    active_mode=(
                        MODE_ECO
                        if hol_active
                        else summer_zone_modes.get(zid, MODE_COMFORT)
                    ),
                )
                await self._async_write_zone_valve(
                    zone, target_summer_pos, now_utc=now_utc
                )

            self._total_valve_open_percent = total_open
            await self._async_set_boiler(False)
            await self._async_dispatch_notifications(
                zone_states=zone_states,
                planned_valves={z[CONF_ZONE_ID]: target_summer_pos for z in zones},
                boiler_running_now=False,
                boiler_unavailable=self.boiler_unavailable,
                now_utc=now_utc,
            )
            return HeatingData(
                zones=zone_states,
                boiler_unavailable=self.boiler_unavailable,
                total_valve_open_percent=total_open,
                house_mode=house_summary,
            )

        self._cancel_anti_seize()
        local_dt = self._current_schedule_local_dt()
        zone_modes = {
            z[CONF_ZONE_ID]: self._resolve_zone_mode(z, local_dt)
            for z in zones
        }
        house_summary = self._resolve_house_summary_mode(zone_modes)
        boiler_on = (
            self.simulated_boiler_on
            if self.dry_run
            else self._read_bool(data_cfg.get(CONF_BOILER_ENTITY)) is True
        )

        sensor_outdoor_temp = self._read_float(
            data_cfg.get(CONF_OUTDOOR_TEMP_ENTITY)
        )
        avg_night_outdoor_temp: float | None = (
            round(sensor_outdoor_temp, 2)
            if sensor_outdoor_temp is not None
            else None
        )
        outdoor_factor = self._compute_outdoor_factor(sensor_outdoor_temp)

        now_minutes = self._current_minutes_of_day()
        now_utc = dt_util.utcnow()

        normal_demands: dict[str, float] = {}
        boost_demands: dict[str, float] = {}
        diffs: dict[str, float | None] = {}
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]] = {}
        hungry_map: dict[str, bool] = {}
        vent_modes: dict[str, str] = {}
        window_open_map: dict[str, bool] = {}
        post_vent_until_map: dict[str, datetime | None] = {}
        post_vent_map: dict[str, bool] = {}
        temp_failed_map: dict[str, bool] = {}
        boost_active_map: dict[str, bool] = {}
        boost_remaining_map: dict[str, int] = {}
        boost_until_map: dict[str, datetime | None] = {}
        anti_freeze_map: dict[str, bool] = {}
        holiday_map: dict[str, bool] = {}
        holiday_scope_map: dict[str, str | None] = {}
        eff_window_map: dict[str, bool] = {}
        eff_post_vent_map: dict[str, bool] = {}
        self._anti_freeze_zones.intersection_update({z[CONF_ZONE_ID] for z in zones})

        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            hol_active, hol_scope = self._resolve_zone_holiday_info(zone)
            holiday_map[zid] = hol_active
            holiday_scope_map[zid] = hol_scope
            vent_mode = self._get_zone_ventilation_mode(zone)
            vent_modes[zid] = vent_mode
            window_open = self._is_zone_window_open(zone)
            window_open_map[zid] = window_open
            post_vent_until = self._resolve_post_ventilation(zone, window_open)
            post_vent_until_map[zid] = post_vent_until
            post_vent_active = post_vent_until is not None
            post_vent_map[zid] = post_vent_active
            current_temp, temp_failed = self._resolve_zone_temperature(zone)
            temp_failed_map[zid] = temp_failed
            is_freeze = self._update_zone_anti_freeze(zid, current_temp, temp_failed)
            anti_freeze_map[zid] = is_freeze
            eff_window = window_open and not is_freeze
            eff_post_vent = post_vent_active and not is_freeze
            eff_window_map[zid] = eff_window
            eff_post_vent_map[zid] = eff_post_vent
            (
                comfort_temp,
                eco_temp,
                active_target,
                target_temp,
                boost_active,
                boost_rem,
                boost_until,
            ) = self._resolve_zone_effective_target(
                zone, zone_modes[zid], eff_window, now_utc
            )
            if is_freeze:
                freeze_ceil = round(
                    self.anti_freeze_temp + ANTI_FREEZE_HYSTERESIS, 2
                )
                target_temp = max(target_temp, freeze_ceil)
                active_target = max(active_target, freeze_ceil)
            boost_active_map[zid] = boost_active
            boost_remaining_map[zid] = boost_rem
            boost_until_map[zid] = boost_until
            coeff = self.zone_coefficients.get(
                zid,
                float(
                    zone.get(CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT)
                ),
            )
            loss_rate = self.zone_night_loss_rates.get(
                zid,
                float(zone.get(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE)),
            )

            zone_metrics[zid] = (
                current_temp,
                comfort_temp,
                eco_temp,
                target_temp,
                coeff,
                loss_rate,
            )

            if current_temp is None or temp_failed or eff_window or eff_post_vent:
                diffs[zid] = (
                    0.0 if (eff_window or eff_post_vent or temp_failed) else None
                )
                normal_demands[zid] = 0.0
                boost_demands[zid] = 0.0
                hungry_map[zid] = False
                continue

            diff = target_temp - current_temp
            normal_diff = active_target - current_temp
            diffs[zid] = diff
            normal_demands[zid] = (normal_diff * coeff) if normal_diff > 0.0 else 0.0
            boost_demands[zid] = (
                (diff * coeff) if (boost_active and diff > 0.0) else 0.0
            )

            if is_freeze:
                hungry_map[zid] = True
            elif boiler_on:
                hungry_map[zid] = current_temp < (target_temp - self.delta_off)
            else:
                hungry_map[zid] = current_temp < (target_temp - self.delta_on)

        # 3. Continuous proportional valve calculation (Boost isolated from normal room h_max)
        full_open = self.full_open_demand
        normal_valves = calculate_proportional_valves(normal_demands, full_open)
        boost_valves = calculate_proportional_valves(boost_demands, full_open)
        virtual_valves = {
            zid: (
                boost_valves.get(zid, 0)
                if boost_active_map.get(zid)
                else normal_valves.get(zid, 0)
            )
            for zid in zone_metrics
        }
        hungry_count = sum(1 for is_hungry in hungry_map.values() if is_hungry)
        boost_hungry = any(
            boost_active_map.get(zid)
            and not eff_window_map.get(zid)
            and hungry_map.get(zid)
            for zid in boost_active_map
        )
        freeze_hungry = any(anti_freeze_map.values())
        quorum_met = (
            hungry_count >= self.rooms_threshold or boost_hungry or freeze_hungry
        )

        desired_boiler_on = self._resolve_boiler_hold_decision(
            boiler_on=boiler_on, quorum_met=quorum_met, now_utc=now_utc
        )

        # Resolve per-apartment night window status
        group_ids: dict[str, str] = {}
        group_in_night: dict[str, bool] = {}
        group_hours: dict[str, float] = {}
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            gid = zone.get(CONF_APARTMENT_ID) or "__global__"
            group_ids[zid] = gid
            if gid not in group_in_night:
                _, _, start_m, end_m, dur_h = self.get_group_night_window(gid)
                group_in_night[gid] = is_minutes_in_window(
                    now_minutes, start_m, end_m
                )
                group_hours[gid] = dur_h

        active_night_groups = {
            gid for gid, active in group_in_night.items() if active
        }

        # Only execute physical boiler/TRV control when heating season is explicitly ON.
        if season_on is True:
            # Release groups whose night window has ended
            ended_groups = self._night_locked_groups - active_night_groups
            if ended_groups:
                self._night_locked_groups -= ended_groups
                for zone in zones:
                    if group_ids[zone[CONF_ZONE_ID]] in ended_groups:
                        zid = zone[CONF_ZONE_ID]
                        self._night_predicted_temps.pop(zid, None)
                        self._clear_zone_night_tracking(zid)

            if active_night_groups:
                if self._night_outdoor_factor is None:
                    (
                        self._night_avg_outdoor_temp,
                        self._night_outdoor_factor,
                    ) = await self._async_resolve_night_outdoor()
                avg_night_outdoor_temp = self._night_avg_outdoor_temp
                outdoor_factor = (
                    self._night_outdoor_factor
                    if self._night_outdoor_factor is not None
                    else 1.0
                )
            else:
                self._night_avg_outdoor_temp = None
                self._night_outdoor_factor = None

            planned_valves: dict[str, int] = {
                z[CONF_ZONE_ID]: self._current_zone_valve(z) for z in zones
            }
            if desired_boiler_on:
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    if (
                        eff_window_map.get(zid)
                        or eff_post_vent_map.get(zid)
                        or temp_failed_map.get(zid)
                    ):
                        continue
                    if (
                        hungry_map.get(zid)
                        or virtual_valves.get(zid, 0) > 0
                        or planned_valves.get(zid, 0) > 0
                    ):
                        self._active_cycle_zones.add(zid)
            else:
                self._active_cycle_zones.clear()

            night_unlock_map = {
                zid: bool(
                    boost_active_map.get(zid)
                    or anti_freeze_map.get(zid)
                    or holiday_map.get(zid)
                )
                for zid in zone_metrics
            }
            pre_cooldown_active, _ = self._resolve_boiler_cooldown(
                now_utc, boiler_on_now=boiler_on, desired_boiler_on=desired_boiler_on
            )
            await self._async_handle_mixed_schedule(
                zones=zones,
                group_ids=group_ids,
                group_in_night=group_in_night,
                group_hours=group_hours,
                zone_metrics=zone_metrics,
                diffs=diffs,
                virtual_valves=virtual_valves,
                planned_valves=planned_valves,
                window_open_map=eff_window_map,
                post_vent_map=eff_post_vent_map,
                temp_failed_map=temp_failed_map,
                boost_active_map=night_unlock_map,
                hungry_map=hungry_map,
                outdoor_factor=outdoor_factor,
                boiler_on=boiler_on,
                desired_boiler_on=desired_boiler_on,
                hungry_count=hungry_count,
                now_utc=now_utc,
                cooldown_active=pre_cooldown_active,
            )

            boiler_running_now = (
                self.simulated_boiler_on
                if self.dry_run
                else self._read_bool(data_cfg.get(CONF_BOILER_ENTITY)) is True
            )
            cooldown_active, cooldown_rem = self._resolve_boiler_cooldown(
                now_utc,
                boiler_on_now=boiler_running_now,
                desired_boiler_on=desired_boiler_on,
            )
            self._boiler_cooldown_active = cooldown_active
            self._boiler_cooldown_remaining_seconds = cooldown_rem
            if cooldown_active:
                self._schedule_boiler_cooldown(cooldown_rem)
            else:
                self._cancel_boiler_cooldown()

            circulation_active = (
                desired_boiler_on or boiler_running_now or cooldown_active
            )
            locked_zone_ids = {
                z[CONF_ZONE_ID]
                for z in zones
                if group_ids[z[CONF_ZONE_ID]] in self._night_locked_groups
                and z.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                and not night_unlock_map.get(z[CONF_ZONE_ID])
            }
            flow_active, total_open = await self._async_apply_flow_safeguard(
                zones=zones,
                planned_valves=planned_valves,
                zone_metrics=zone_metrics,
                window_open_map=eff_window_map,
                post_vent_map=eff_post_vent_map,
                temp_failed_map=temp_failed_map,
                desired_boiler_on=circulation_active,
                now_utc=now_utc,
                locked_zone_ids=locked_zone_ids,
            )
            self._flow_protection_active = flow_active
            self._total_valve_open_percent = total_open

            self._update_self_learning(
                zones=zones,
                zone_metrics=zone_metrics,
                planned_valves=planned_valves,
                vent_modes=vent_modes,
                window_open_map=window_open_map,
                post_vent_map=post_vent_map,
                temp_failed_map=temp_failed_map,
                boost_active_map=boost_active_map,
                anti_freeze_map=anti_freeze_map,
                hungry_map=hungry_map,
                locked_zone_ids=locked_zone_ids,
                boiler_on=boiler_running_now,
                outdoor_factor=outdoor_factor,
                now_utc=now_utc,
            )
            await self._async_update_failsafe_heartbeat(desired_boiler_on, now_utc)
        else:
            self._cancel_anti_short_cycle()
            self._cancel_boiler_cooldown()
            self._cancel_heartbeat()
            self._boiler_cooldown_active = False
            self._boiler_cooldown_remaining_seconds = 0
            self._flow_protection_active = False
            self._flow_boosted_zones.clear()
            self._total_valve_open_percent = sum(
                self._current_zone_valve(z) * (2 if z.get(CONF_SECONDARY_VALVE) else 1)
                for z in zones
            )

        boiler_running_final = (
            self.simulated_boiler_on
            if self.dry_run
            else self._read_bool(data_cfg.get(CONF_BOILER_ENTITY)) is True
        )
        final_planned_valves = (
            planned_valves
            if season_on is True
            else {z[CONF_ZONE_ID]: self._current_zone_valve(z) for z in zones}
        )

        # Build runtime state snapshot for entities
        zone_states = {}
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            gid = group_ids[zid]
            current_temp, _, _, target_temp, _, loss_rate = zone_metrics[zid]

            is_night_locked = (
                gid in self._night_locked_groups
                and bool(zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED))
                and not boost_active_map.get(zid)
                and not anti_freeze_map.get(zid)
                and not holiday_map.get(zid)
            )
            if is_night_locked and zid in self._night_predicted_temps:
                predicted_morning = self._night_predicted_temps[zid]
            elif current_temp is not None:
                predicted_morning = round(
                    current_temp
                    - (loss_rate * group_hours[gid] * outdoor_factor),
                    2,
                )
            else:
                predicted_morning = None
            zone_maint_pos = self.get_zone_maintenance_position(zone)
            zone_planned = final_planned_valves.get(zid, 0)
            is_maintaining = (
                season_on is True
                and zone_planned > 0
                and not is_night_locked
                and not temp_failed_map.get(zid)
                and not eff_window_map.get(zid)
                and not eff_post_vent_map.get(zid)
                and not anti_freeze_map.get(zid)
                and not boost_active_map.get(zid)
                and zid not in self._flow_boosted_zones
                and zid not in self._day_overheat_closed_zones
                and (
                    current_temp is None
                    or target_temp is None
                    or current_temp < target_temp + self.day_overheat_offset - 1e-9
                )
                and (
                    (
                        not boiler_running_final
                        and self._boiler_cooldown_active
                        and not hungry_map.get(zid)
                    )
                    or (
                        boiler_running_final
                        and (
                            not hungry_map.get(zid)
                            or (
                                zone_maint_pos > 0
                                and zone_planned <= zone_maint_pos
                                and current_temp is not None
                                and current_temp >= target_temp - self.delta_on - 1e-9
                                and not (
                                    self.delta_off < 0
                                    and current_temp < target_temp - self.delta_off - 1e-9
                                )
                            )
                        )
                    )
                )
            )

            want_heat = bool(
                anti_freeze_map.get(zid)
                or (
                    not temp_failed_map.get(zid)
                    and not eff_window_map.get(zid)
                    and not eff_post_vent_map.get(zid)
                    and not is_maintaining
                    and hungry_map.get(zid)
                    and (virtual_valves.get(zid, 0) > 0 or zone_planned > 0)
                )
            )
            maint_virtual = (
                zone_planned
                if (
                    season_on is True
                    and zone_maint_pos > 0
                    and 0 < zone_planned <= zone_maint_pos
                    and (
                        is_maintaining
                        or (
                            desired_boiler_on
                            and not hungry_map.get(zid)
                            and zone_planned == zone_maint_pos
                            and not is_night_locked
                            and not temp_failed_map.get(zid)
                            and not eff_window_map.get(zid)
                            and not eff_post_vent_map.get(zid)
                            and zid not in self._day_overheat_closed_zones
                        )
                    )
                )
                else 0
            )
            effective_virtual = (
                maint_virtual if maint_virtual > 0 else virtual_valves.get(zid, 0)
            )
            post_vent_until = post_vent_until_map[zid]
            boost_until = boost_until_map[zid]
            last_learned = self._last_learned_at.get(zid)
            zone_states[zid] = ZoneRuntimeState(
                zone_id=zid,
                name=zone[CONF_ZONE_NAME],
                virtual_valve=effective_virtual,
                hungry=hungry_map.get(zid, False),
                predicted_morning_temp=predicted_morning,
                current_temp=current_temp,
                target_temp=target_temp,
                night_lock_enabled=bool(
                    zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                ),
                night_lock_active=(season_on is True and is_night_locked),
                ventilation_mode=vent_modes[zid],
                window_open=window_open_map[zid],
                post_ventilation_active=post_vent_map[zid],
                post_ventilation_until=(
                    post_vent_until.isoformat() if post_vent_until is not None else None
                ),
                sensor_disconnected=temp_failed_map[zid],
                trv_unavailable=self._is_zone_trv_unavailable(zone),
                window_sensor_unavailable=self._is_zone_window_sensor_unavailable(
                    zone
                ),
                flow_protection_active=zid in self._flow_boosted_zones,
                maintaining_temp=is_maintaining,
                boost_active=boost_active_map[zid],
                boost_remaining_minutes=boost_remaining_map[zid],
                boost_until=(
                    boost_until.isoformat() if boost_until is not None else None
                ),
                boost_indefinite=zid in self._zone_boost_indefinite,
                anti_freeze_active=anti_freeze_map[zid],
                holiday_active=holiday_map[zid],
                holiday_scope=holiday_scope_map[zid],
                want_heat=want_heat,
                active_mode=(
                    MODE_ECO
                    if holiday_map[zid]
                    else zone_modes.get(zid, MODE_COMFORT)
                ),
                learning_samples_loss=self._learning_samples_loss.get(zid, 0),
                learning_samples_heat=self._learning_samples_heat.get(zid, 0),
                learning_samples_maint=self._learning_samples_maint.get(zid, 0),
                last_learned_at=(
                    last_learned.isoformat() if last_learned is not None else None
                ),
            )

        await self._async_dispatch_notifications(
            zone_states=zone_states,
            planned_valves=final_planned_valves,
            boiler_running_now=boiler_running_final,
            boiler_unavailable=self.boiler_unavailable,
            now_utc=now_utc,
        )
        return HeatingData(
            zones=zone_states,
            avg_night_outdoor_temp=avg_night_outdoor_temp,
            outdoor_factor=outdoor_factor,
            boiler_hold_reason=self._boiler_hold_reason,
            boiler_hold_remaining_seconds=self._boiler_hold_remaining_seconds,
            boiler_cooldown_active=self._boiler_cooldown_active,
            boiler_cooldown_remaining_seconds=self._boiler_cooldown_remaining_seconds,
            boiler_unavailable=self.boiler_unavailable,
            flow_protection_active=self._flow_protection_active,
            total_valve_open_percent=self._total_valve_open_percent,
            auto_learn_enabled=self.auto_learn_enabled,
            anti_freeze_active=any(anti_freeze_map.values()),
            house_mode=house_summary,
        )

    def _update_self_learning(
        self,
        *,
        zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        planned_valves: dict[str, int],
        vent_modes: dict[str, str],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        boost_active_map: dict[str, bool],
        anti_freeze_map: dict[str, bool],
        hungry_map: dict[str, bool],
        locked_zone_ids: set[str],
        boiler_on: bool,
        outdoor_factor: float,
        now_utc: datetime,
    ) -> None:
        """Run clean-sample thermal auto-calibration when enabled and not dry-run."""
        if boiler_on:
            self._boiler_off_since = None
        elif self._boiler_off_since is None:
            self._boiler_off_since = self.last_boiler_off_time or now_utc

        if not self.auto_learn_enabled or self.dry_run:
            self._loss_sample_start.clear()
            self._heat_sample_windows.clear()
            self._maint_sample_windows.clear()
            self._learning_prev_temps.clear()
            return

        temp_drop_vent_map: dict[str, bool] = {}
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            current_temp = zone_metrics[zid][0]
            if current_temp is None:
                temp_drop_vent_map[zid] = False
                self._learning_prev_temps.pop(zid, None)
                continue
            prev = self._learning_prev_temps.get(zid)
            temp_drop_vent = False
            if prev is not None:
                prev_time, prev_temp = prev
                step_minutes = (now_utc - prev_time).total_seconds() / 60.0
                if (
                    vent_modes[zid] == VENTILATION_MODE_TEMP_DROP
                    and 0.0 <= step_minutes <= 15.0
                    and (prev_temp - current_temp) >= self.ventilation_temp_drop - 1e-9
                ):
                    temp_drop_vent = True
            self._learning_prev_temps[zid] = (now_utc, current_temp)
            temp_drop_vent_map[zid] = temp_drop_vent

        if not boiler_on:
            self._heat_sample_windows.clear()
            self._maint_sample_windows.clear()
            self._learn_night_loss(
                zones=zones,
                zone_metrics=zone_metrics,
                window_open_map=window_open_map,
                post_vent_map=post_vent_map,
                temp_failed_map=temp_failed_map,
                boost_active_map=boost_active_map,
                temp_drop_vent_map=temp_drop_vent_map,
                outdoor_factor=outdoor_factor,
                now_utc=now_utc,
            )
        else:
            self._loss_sample_start.clear()
            self._learn_heating_coefficients(
                zones=zones,
                zone_metrics=zone_metrics,
                planned_valves=planned_valves,
                window_open_map=window_open_map,
                post_vent_map=post_vent_map,
                temp_failed_map=temp_failed_map,
                temp_drop_vent_map=temp_drop_vent_map,
                now_utc=now_utc,
            )
            self._learn_maintenance_positions(
                zones=zones,
                zone_metrics=zone_metrics,
                planned_valves=planned_valves,
                window_open_map=window_open_map,
                post_vent_map=post_vent_map,
                temp_failed_map=temp_failed_map,
                boost_active_map=boost_active_map,
                anti_freeze_map=anti_freeze_map,
                hungry_map=hungry_map,
                temp_drop_vent_map=temp_drop_vent_map,
                locked_zone_ids=locked_zone_ids,
                now_utc=now_utc,
            )

    def _apply_learned_maintenance_position(
        self,
        zid: str,
        new_pos: int,
        now_utc: datetime,
    ) -> None:
        """Persist a calibrated per-room maintenance valve position (0–40%)."""
        clamped = max(
            MIN_MAINTENANCE_VALVE_POSITION,
            min(MAX_MAINTENANCE_VALVE_POSITION, int(new_pos)),
        )
        self.zone_maintenance_positions[zid] = clamped
        self._learning_samples_maint[zid] = (
            self._learning_samples_maint.get(zid, 0) + 1
        )
        self._last_learned_at[zid] = now_utc
        self.persist_zone_parameter(zid, CONF_MAINTENANCE_VALVE_POSITION, clamped)

    def _learn_maintenance_positions(
        self,
        *,
        zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        planned_valves: dict[str, int],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        boost_active_map: dict[str, bool],
        anti_freeze_map: dict[str, bool],
        hungry_map: dict[str, bool],
        temp_drop_vent_map: dict[str, bool],
        locked_zone_ids: set[str],
        now_utc: datetime,
    ) -> None:
        """Calibrate per-room maintenance valve opening (0–40%) after settling."""
        settling_seconds = 15 * 60
        eval_seconds = 30 * 60

        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            current_temp, _, _, target_temp, _, _ = zone_metrics[zid]
            maint_pos = self.get_zone_maintenance_position(zone)
            valve_pct = planned_valves.get(zid, 0)

            invalid_env = (
                current_temp is None
                or zid in locked_zone_ids
                or temp_failed_map[zid]
                or window_open_map[zid]
                or post_vent_map[zid]
                or temp_drop_vent_map[zid]
                or boost_active_map[zid]
                or anti_freeze_map[zid]
                or zid in self._flow_boosted_zones
            )
            if invalid_env:
                self._maint_sample_windows.pop(zid, None)
                continue

            win = self._maint_sample_windows.get(zid)

            # Evaluate immediate triggers if we already have a settled measurement window
            if (
                win is not None
                and win["sample_start_at"] is not None
                and abs(win["target_temp"] - target_temp) < 1e-6
                and win["maint_pos"] == maint_pos
            ):
                if zid in self._day_overheat_closed_zones:
                    if maint_pos > MIN_MAINTENANCE_VALVE_POSITION:
                        self._apply_learned_maintenance_position(
                            zid, maint_pos - 2, now_utc
                        )
                    self._maint_sample_windows.pop(zid, None)
                    continue

                if hungry_map[zid]:
                    elapsed_s = (now_utc - win["sample_start_at"]).total_seconds()
                    if (
                        maint_pos < MAX_MAINTENANCE_VALVE_POSITION
                        and win["sample_start_temp"] <= target_temp + 0.25
                        and (maint_pos > 0 or elapsed_s <= 60 * 60)
                    ):
                        self._apply_learned_maintenance_position(
                            zid, maint_pos + 1, now_utc
                        )
                    self._maint_sample_windows.pop(zid, None)
                    continue

            in_clean_maint = (
                not hungry_map[zid]
                and zid not in self._day_overheat_closed_zones
                and valve_pct == maint_pos
            )
            if not in_clean_maint:
                self._maint_sample_windows.pop(zid, None)
                continue

            if (
                win is None
                or abs(win["target_temp"] - target_temp) >= 1e-6
                or win["maint_pos"] != maint_pos
            ):
                self._maint_sample_windows[zid] = {
                    "entered_at": now_utc,
                    "sample_start_at": None,
                    "sample_start_temp": None,
                    "target_temp": target_temp,
                    "maint_pos": maint_pos,
                }
                continue

            if win["sample_start_at"] is None:
                if (now_utc - win["entered_at"]).total_seconds() >= settling_seconds:
                    win["sample_start_at"] = now_utc
                    win["sample_start_temp"] = current_temp
                continue

            if (now_utc - win["sample_start_at"]).total_seconds() < eval_seconds:
                continue

            start_temp = win["sample_start_temp"]
            delta = current_temp - start_temp
            if (
                delta >= 0.15 - 1e-9
                and current_temp > target_temp + 0.15 - 1e-9
                and maint_pos > MIN_MAINTENANCE_VALVE_POSITION
            ):
                self._apply_learned_maintenance_position(
                    zid, maint_pos - 1, now_utc
                )
                self._maint_sample_windows.pop(zid, None)
            elif (
                delta <= -0.15 + 1e-9
                and current_temp <= target_temp - 0.1 + 1e-9
                and start_temp <= target_temp + 0.15 + 1e-9
                and maint_pos < MAX_MAINTENANCE_VALVE_POSITION
            ):
                self._apply_learned_maintenance_position(
                    zid, maint_pos + 1, now_utc
                )
                self._maint_sample_windows.pop(zid, None)
            else:
                win["sample_start_at"] = now_utc
                win["sample_start_temp"] = current_temp

    def _learn_night_loss(
        self,
        *,
        zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        boost_active_map: dict[str, bool],
        temp_drop_vent_map: dict[str, bool],
        outdoor_factor: float,
        now_utc: datetime,
    ) -> None:
        """Calibrate night_loss_rate (°C/h) from clean >=60m cooling windows after 60m cooldown."""
        off_since = self.last_boiler_off_time or self._boiler_off_since
        if off_since is None or (now_utc - off_since).total_seconds() < 60 * 60:
            self._loss_sample_start.clear()
            return

        safe_factor = max(0.1, float(outdoor_factor or 1.0))
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            current_temp = zone_metrics[zid][0]
            if (
                current_temp is None
                or temp_failed_map[zid]
                or window_open_map[zid]
                or post_vent_map[zid]
                or boost_active_map[zid]
                or temp_drop_vent_map[zid]
            ):
                self._loss_sample_start.pop(zid, None)
                continue

            sample = self._loss_sample_start.get(zid)
            if sample is None:
                self._loss_sample_start[zid] = (now_utc, current_temp)
                continue

            start_time, start_temp = sample
            duration_hours = (now_utc - start_time).total_seconds() / 3600.0
            if duration_hours < 1.0:
                continue

            raw_drop_per_hour = (start_temp - current_temp) / duration_hours
            if 0.01 <= raw_drop_per_hour <= 1.5:
                base_loss = raw_drop_per_hour / safe_factor
                old_loss = self.zone_night_loss_rates.get(
                    zid,
                    float(zone.get(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE)),
                )
                new_loss = max(
                    MIN_NIGHT_LOSS_RATE,
                    min(
                        MAX_NIGHT_LOSS_RATE,
                        round(0.85 * old_loss + 0.15 * base_loss, 3),
                    ),
                )
                self.zone_night_loss_rates[zid] = new_loss
                self._learning_samples_loss[zid] = (
                    self._learning_samples_loss.get(zid, 0) + 1
                )
                self._last_learned_at[zid] = now_utc
                self.persist_zone_parameter(zid, CONF_NIGHT_LOSS_RATE, new_loss)
            self._loss_sample_start[zid] = (now_utc, current_temp)

    def _learn_heating_coefficients(
        self,
        *,
        zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        planned_valves: dict[str, int],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        temp_drop_vent_map: dict[str, bool],
        now_utc: datetime,
    ) -> None:
        """Calibrate heating_coefficient relative across active rooms after 25m boiler warmup."""
        if (
            self.last_boiler_on_time is None
            or (now_utc - self.last_boiler_on_time).total_seconds() < 25 * 60
        ):
            self._heat_sample_windows.clear()
            return

        valid_rates: dict[str, float] = {}
        active_temps: dict[str, tuple[float, int]] = {}
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            current_temp = zone_metrics[zid][0]
            valve_pct = planned_valves.get(zid, 0)
            zone_maint_pos = self.get_zone_maintenance_position(zone)
            if (
                current_temp is None
                or temp_failed_map[zid]
                or window_open_map[zid]
                or post_vent_map[zid]
                or temp_drop_vent_map[zid]
                or valve_pct < MIN_VALVE_POSITION
                or (
                    zone_maint_pos > 0
                    and valve_pct <= zone_maint_pos
                )
            ):
                self._heat_sample_windows.pop(zid, None)
                continue

            active_temps[zid] = (current_temp, valve_pct)
            win = self._heat_sample_windows.get(zid)
            if win is None:
                self._heat_sample_windows[zid] = (now_utc, current_temp, [valve_pct])
                continue

            start_time, start_temp, valves = win
            valves.append(valve_pct)
            duration_hours = (now_utc - start_time).total_seconds() / 3600.0
            if duration_hours < (20.0 / 60.0):
                continue

            temp_rise = current_temp - start_temp
            if temp_rise < 0.0:
                self._heat_sample_windows[zid] = (now_utc, current_temp, [valve_pct])
                continue
            if temp_rise == 0.0:
                continue

            avg_valve_pct = sum(valves) / len(valves)
            if avg_valve_pct >= MIN_VALVE_POSITION:
                valid_rates[zid] = (temp_rise / duration_hours) / (
                    avg_valve_pct / 100.0
                )

        if len(valid_rates) >= 2:
            avg_rate = sum(valid_rates.values()) / len(valid_rates)
            for zid, rate in valid_rates.items():
                if rate <= 0.0:
                    continue
                target_coeff = avg_rate / rate
                old_coeff = self.zone_coefficients.get(
                    zid, DEFAULT_HEATING_COEFFICIENT
                )
                new_coeff = max(
                    MIN_COEFFICIENT,
                    min(
                        MAX_COEFFICIENT,
                        round(0.90 * old_coeff + 0.10 * target_coeff, 2),
                    ),
                )
                self.zone_coefficients[zid] = new_coeff
                self._learning_samples_heat[zid] = (
                    self._learning_samples_heat.get(zid, 0) + 1
                )
                self._last_learned_at[zid] = now_utc
                self.persist_zone_parameter(
                    zid, CONF_HEATING_COEFFICIENT, new_coeff
                )
                cur_temp, cur_valve = active_temps[zid]
                self._heat_sample_windows[zid] = (now_utc, cur_temp, [cur_valve])

    def _calculate_night_morning_valves(
        self,
        locked_zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        dur_h: float,
        outdoor_factor: float,
    ) -> dict[str, int]:
        """Compute proportional morning pre-warm TRV positions for locked night zones."""
        morning_demands: dict[str, float] = {}
        for zone in locked_zones:
            zid = zone[CONF_ZONE_ID]
            current_temp, comfort_temp, _, _, coeff, loss_rate = zone_metrics[zid]
            if current_temp is None:
                self._night_predicted_temps[zid] = None
                morning_demands[zid] = 0.0
                continue
            predicted = round(
                current_temp - (loss_rate * dur_h * outdoor_factor),
                2,
            )
            self._night_predicted_temps[zid] = predicted
            morning_diff = comfort_temp - predicted
            morning_demands[zid] = (
                (morning_diff * coeff) if morning_diff > 0.0 else 0.0
            )
        morning_valves = calculate_proportional_valves(
            morning_demands, self.full_open_demand
        )
        min_total = self.min_total_valve_open
        if min_total > 0 and any(v > 0 for v in morning_valves.values()):
            trv_counts = {
                z[CONF_ZONE_ID]: (2 if z.get(CONF_SECONDARY_VALVE) else 1)
                for z in locked_zones
            }
            total_open = sum(
                morning_valves.get(zid, 0) * cnt for zid, cnt in trv_counts.items()
            )
            if total_open < min_total:
                candidates: list[tuple[int, float, str]] = []
                for zone in locked_zones:
                    zid = zone[CONF_ZONE_ID]
                    current_temp, comfort_temp, _, _, _, _ = zone_metrics[zid]
                    if current_temp is None:
                        continue
                    cur_pos = morning_valves.get(zid, 0)
                    if cur_pos >= MAX_VALVE_POSITION:
                        continue
                    has_demand = 0 if cur_pos > 0 else 1
                    overshoot = current_temp - comfort_temp
                    candidates.append((has_demand, overshoot, zid))
                candidates.sort(key=lambda item: (item[0], round(item[1], 4), item[2]))
                while total_open < min_total:
                    progressed = False
                    for _, _, zid in candidates:
                        cur = morning_valves.get(zid, 0)
                        if cur >= MAX_VALVE_POSITION:
                            continue
                        nxt = min(MAX_VALVE_POSITION, cur + VALVE_STEP)
                        delta = (nxt - cur) * trv_counts[zid]
                        if delta > 0:
                            morning_valves[zid] = nxt
                            total_open += delta
                            progressed = True
                            if total_open >= min_total:
                                break
                    if not progressed:
                        break
        return morning_valves

    async def _async_apply_flow_safeguard(
        self,
        zones: list[dict[str, Any]],
        planned_valves: dict[str, int],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        desired_boiler_on: bool,
        now_utc: datetime | None = None,
        locked_zone_ids: set[str] | None = None,
    ) -> tuple[bool, int]:
        """Ensure total radiator valve opening >= min_total_valve_open when heating."""
        trv_counts = {
            z[CONF_ZONE_ID]: (2 if z.get(CONF_SECONDARY_VALVE) else 1)
            for z in zones
        }
        total_open = sum(
            planned_valves.get(z[CONF_ZONE_ID], 0) * trv_counts[z[CONF_ZONE_ID]]
            for z in zones
        )
        min_total = self.min_total_valve_open
        if not desired_boiler_on or min_total <= 0 or total_open >= min_total:
            self._flow_boosted_zones.clear()
            return False, total_open

        locked_ids = locked_zone_ids or set()
        eligible: list[tuple[int, float, int, str, dict[str, Any]]] = []
        for zone in zones:
            zid = zone[CONF_ZONE_ID]
            if (
                window_open_map.get(zid)
                or post_vent_map.get(zid)
                or temp_failed_map.get(zid)
            ):
                continue
            current_temp, _, _, target_temp, _, _ = zone_metrics[zid]
            if current_temp is None or target_temp is None:
                continue
            if planned_valves.get(zid, 0) >= MAX_VALVE_POSITION:
                continue
            is_locked = 1 if zid in locked_ids else 0
            overshoot = current_temp - target_temp
            was_active = 0 if zid in self._active_cycle_zones else 1
            eligible.append((is_locked, overshoot, was_active, zid, zone))

        eligible.sort(key=lambda item: (item[0], round(item[1], 4), item[2], item[3]))
        boosted = False
        boosted_zones: set[str] = set()
        for _, _, _, zid, zone in eligible:
            cnt = trv_counts[zid]
            cur = planned_valves.get(zid, 0)
            while cur < MAX_VALVE_POSITION and total_open < min_total:
                nxt = min(MAX_VALVE_POSITION, cur + VALVE_STEP)
                delta = (nxt - cur) * cnt
                if delta <= 0:
                    break
                cur = nxt
                total_open += delta
                boosted = True
            if cur != planned_valves.get(zid, 0):
                boosted_zones.add(zid)
                await self._async_write_zone_valve(
                    zone,
                    cur,
                    planned_valves,
                    now_utc=now_utc,
                    record_desired=False,
                )
            if total_open >= min_total:
                break

        self._flow_boosted_zones = boosted_zones
        return boosted, total_open

    async def _async_handle_mixed_schedule(
        self,
        zones: list[dict[str, Any]],
        group_ids: dict[str, str],
        group_in_night: dict[str, bool],
        group_hours: dict[str, float],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        diffs: dict[str, float | None],
        virtual_valves: dict[str, int],
        planned_valves: dict[str, int],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        boost_active_map: dict[str, bool],
        hungry_map: dict[str, bool],
        outdoor_factor: float,
        boiler_on: bool,
        desired_boiler_on: bool,
        hungry_count: int,
        now_utc: datetime,
        cooldown_active: bool = False,
    ) -> None:
        """Handle per-apartment night locks alongside unlocked/daytime zones."""
        heating_active = desired_boiler_on
        for gid, in_night in group_in_night.items():
            if not in_night:
                continue
            if gid not in self._night_locked_groups and cooldown_active:
                continue
            for z in zones:
                zid = z[CONF_ZONE_ID]
                if (
                    group_ids[zid] == gid
                    and z.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                    and boost_active_map.get(zid)
                ):
                    self._boost_unlocked_zones.add(zid)
                    self._clear_zone_night_tracking(zid)
            locked_zones = [
                z
                for z in zones
                if group_ids[z[CONF_ZONE_ID]] == gid
                and z.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                and not boost_active_map.get(z[CONF_ZONE_ID])
            ]
            if not locked_zones:
                self._night_locked_groups.discard(gid)
                continue
            dur_h = group_hours[gid]
            overheat_offset = self.night_overheat_offset
            for zone in locked_zones:
                self._day_overheat_closed_zones.discard(zone[CONF_ZONE_ID])
            if gid not in self._night_locked_groups:
                self._night_locked_groups.add(gid)
                self._cycle_peak_temps.clear()

                morning_valves = self._calculate_night_morning_valves(
                    locked_zones, zone_metrics, dur_h, outdoor_factor
                )
                for zone in locked_zones:
                    zid = zone[CONF_ZONE_ID]
                    current_temp, comfort_temp, _, _, _, _ = zone_metrics[zid]
                    overheat_limit = comfort_temp + overheat_offset
                    if temp_failed_map.get(zid):
                        self._outage_closed_zones.add(zid)
                        self._clear_zone_night_tracking(zid)
                        await self._async_write_zone_valve(
                            zone,
                            SENSOR_OUTAGE_VALVE_POSITION,
                            planned_valves,
                            now_utc=now_utc,
                        )
                    elif heating_active and (
                        window_open_map.get(zid) or post_vent_map.get(zid)
                    ):
                        self._window_open_zones.add(zid)
                        self._clear_zone_night_tracking(zid)
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now_utc
                        )
                    elif (
                        (boiler_on or heating_active)
                        and current_temp is not None
                        and current_temp > overheat_limit
                    ):
                        self._night_overheat_closed_zones.add(zid)
                        self._night_target_valves[zid] = morning_valves.get(zid, 0)
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now_utc
                        )
                    else:
                        self._window_open_zones.discard(zid)
                        self._outage_closed_zones.discard(zid)
                        self._boost_unlocked_zones.discard(zid)
                        self._night_overheat_closed_zones.discard(zid)
                        target_pos = morning_valves.get(zid, 0)
                        self._night_target_valves[zid] = target_pos
                        await self._async_write_zone_valve(
                            zone, target_pos, planned_valves, now_utc=now_utc
                        )
            else:
                reopen_zids = [
                    z[CONF_ZONE_ID]
                    for z in locked_zones
                    if not window_open_map.get(z[CONF_ZONE_ID])
                    and not post_vent_map.get(z[CONF_ZONE_ID])
                    and not temp_failed_map.get(z[CONF_ZONE_ID])
                    and (
                        z[CONF_ZONE_ID] in self._window_open_zones
                        or z[CONF_ZONE_ID] in self._outage_closed_zones
                        or z[CONF_ZONE_ID] in self._boost_unlocked_zones
                        or (
                            z[CONF_ZONE_ID] in self._night_overheat_closed_zones
                            and not (boiler_on or heating_active)
                            and (
                                zone_metrics[z[CONF_ZONE_ID]][0] is None
                                or zone_metrics[z[CONF_ZONE_ID]][0]
                                <= zone_metrics[z[CONF_ZONE_ID]][1] + overheat_offset
                            )
                        )
                    )
                ]
                recalc_valves = (
                    self._calculate_night_morning_valves(
                        locked_zones, zone_metrics, dur_h, outdoor_factor
                    )
                    if reopen_zids
                    else {}
                )
                for zone in locked_zones:
                    zid = zone[CONF_ZONE_ID]
                    current_temp, comfort_temp, _, _, _, _ = zone_metrics[zid]
                    overheat_limit = comfort_temp + overheat_offset
                    if temp_failed_map.get(zid):
                        self._outage_closed_zones.add(zid)
                        self._clear_zone_night_tracking(zid)
                        await self._async_write_zone_valve(
                            zone,
                            SENSOR_OUTAGE_VALVE_POSITION,
                            planned_valves,
                            now_utc=now_utc,
                        )
                        continue
                    if window_open_map.get(zid) or post_vent_map.get(zid):
                        # Only hold/close locked TRV when heating is active or already closed by window.
                        if heating_active or zid in self._window_open_zones:
                            self._window_open_zones.add(zid)
                            self._clear_zone_night_tracking(zid)
                            await self._async_write_zone_valve(
                                zone, 0, planned_valves, now_utc=now_utc
                            )
                        continue
                    if zid in reopen_zids:
                        self._window_open_zones.discard(zid)
                        self._outage_closed_zones.discard(zid)
                        self._boost_unlocked_zones.discard(zid)
                        self._night_overheat_closed_zones.discard(zid)
                        target_pos = recalc_valves.get(zid, 0)
                        self._night_target_valves[zid] = target_pos
                        await self._async_write_zone_valve(
                            zone, target_pos, planned_valves, now_utc=now_utc
                        )
                        continue
                    if (
                        (boiler_on or heating_active)
                        and current_temp is not None
                        and current_temp > overheat_limit
                    ):
                        self._night_overheat_closed_zones.add(zid)
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now_utc
                        )
                        continue
                    if zid in self._night_overheat_closed_zones:
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now_utc
                        )
                        continue
                    if zid not in self._flow_boosted_zones:
                        expected_pos = self._night_target_valves.get(zid)
                        if expected_pos is not None:
                            await self._async_write_zone_valve(
                                zone, expected_pos, planned_valves, now_utc=now_utc
                            )

        day_or_unlocked_zones = [
            z
            for z in zones
            if not (
                group_in_night[group_ids[z[CONF_ZONE_ID]]]
                and z.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                and not boost_active_map.get(z[CONF_ZONE_ID])
            )
        ]
        await self._async_apply_proportional_cycle(
            zones=day_or_unlocked_zones,
            zone_metrics=zone_metrics,
            diffs=diffs,
            virtual_valves=virtual_valves,
            planned_valves=planned_valves,
            window_open_map=window_open_map,
            post_vent_map=post_vent_map,
            temp_failed_map=temp_failed_map,
            boost_active_map=boost_active_map,
            hungry_map=hungry_map,
            boiler_on=boiler_on,
            desired_boiler_on=desired_boiler_on,
            now_utc=now_utc,
        )

    async def _async_apply_proportional_cycle(
        self,
        zones: list[dict[str, Any]],
        zone_metrics: dict[str, tuple[float | None, float, float, float, float, float]],
        diffs: dict[str, float | None],
        virtual_valves: dict[str, int],
        planned_valves: dict[str, int],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        boost_active_map: dict[str, bool],
        hungry_map: dict[str, bool],
        boiler_on: bool,
        desired_boiler_on: bool,
        now_utc: datetime | None = None,
    ) -> None:
        """Apply boiler start/stop and proportional TRV control across non-locked zones."""
        now = now_utc or dt_util.utcnow()
        if boiler_on:
            self._cancel_boiler_start()
            if not desired_boiler_on:
                await self._async_set_boiler(False)
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    if temp_failed_map.get(zid):
                        await self._async_write_zone_valve(
                            zone,
                            SENSOR_OUTAGE_VALVE_POSITION,
                            planned_valves,
                            now_utc=now,
                        )
                    elif (
                        zid in self._desired_zone_valves
                        and zid not in self._flow_boosted_zones
                    ):
                        await self._async_write_zone_valve(
                            zone,
                            self._desired_zone_valves[zid],
                            planned_valves,
                            now_utc=now,
                        )
                self._cycle_peak_temps.clear()
                return

            for zone in zones:
                zid = zone[CONF_ZONE_ID]
                if temp_failed_map.get(zid):
                    self._cycle_peak_temps.pop(zid, None)
                    await self._async_write_zone_valve(
                        zone,
                        SENSOR_OUTAGE_VALVE_POSITION,
                        planned_valves,
                        now_utc=now,
                    )
                    continue
                if window_open_map.get(zid) or post_vent_map.get(zid):
                    self._cycle_peak_temps.pop(zid, None)
                    await self._async_write_zone_valve(
                        zone, 0, planned_valves, now_utc=now
                    )
                    continue

                current_temp, _, _, target_temp, _, _ = zone_metrics[zid]
                new_virtual = virtual_valves.get(zid, 0)
                current_physical = (
                    float(self.simulated_valves.get(zid, 0))
                    if self.dry_run
                    else self._read_float(zone.get(CONF_PRIMARY_VALVE))
                )
                maint_pos = self.get_zone_maintenance_position(zone)
                overheat_limit = target_temp + self.day_overheat_offset

                peak: float | None = None
                if current_temp is not None:
                    prev_peak = self._cycle_peak_temps.get(zid)
                    peak = (
                        current_temp
                        if prev_peak is None
                        else max(prev_peak, current_temp)
                    )
                    self._cycle_peak_temps[zid] = peak

                if current_temp is not None and current_temp >= overheat_limit - 1e-9:
                    self._day_overheat_closed_zones.add(zid)
                    await self._async_write_zone_valve(
                        zone, 0, planned_valves, now_utc=now
                    )
                    continue

                if zid in self._day_overheat_closed_zones:
                    if (
                        not boost_active_map.get(zid)
                        and current_temp is not None
                        and current_temp >= target_temp - self.delta_on - 1e-9
                    ):
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now
                        )
                        continue
                    self._day_overheat_closed_zones.discard(zid)

                if (
                    not hungry_map.get(zid)
                    and current_temp is not None
                    and current_temp >= target_temp - self.delta_off - 1e-9
                ):
                    target_hold = (
                        maint_pos
                        if maint_pos > 0
                        and (
                            (current_physical is not None and round(current_physical) > 0)
                            or zid in self._active_cycle_zones
                        )
                        else 0
                    )
                    await self._async_write_zone_valve(
                        zone, target_hold, planned_valves, now_utc=now
                    )
                    continue

                if new_virtual > 0:
                    if current_temp is not None:
                        phys_round = (
                            round(current_physical)
                            if current_physical is not None
                            else 0
                        )
                        was_closed_or_holding = (
                            phys_round == 0
                            or (
                                maint_pos > 0
                                and phys_round <= maint_pos
                                and self._desired_zone_valves.get(zid, 0) <= maint_pos
                                and zid not in self._flow_boosted_zones
                            )
                        )
                        if was_closed_or_holding:
                            if (
                                boost_active_map.get(zid)
                                or current_temp < target_temp - self.delta_on - 1e-9
                                or (
                                    phys_round == 0
                                    and zid in self._active_cycle_zones
                                )
                            ):
                                await self._async_write_zone_valve(
                                    zone, new_virtual, planned_valves, now_utc=now
                                )
                                self._cycle_peak_temps[zid] = current_temp
                                continue
                    elif current_physical is not None and round(current_physical) == 0:
                        await self._async_write_zone_valve(
                            zone, new_virtual, planned_valves, now_utc=now
                        )
                        continue

                if (
                    boost_active_map.get(zid)
                    and new_virtual > 0
                    and round(current_physical or 0) != new_virtual
                ):
                    await self._async_write_zone_valve(
                        zone, new_virtual, planned_valves, now_utc=now
                    )
                    if current_temp is not None:
                        self._cycle_peak_temps[zid] = current_temp
                    continue

                if (
                    self._get_zone_ventilation_mode(zone) == VENTILATION_MODE_TEMP_DROP
                    and new_virtual > 0
                ):
                    temp_drop = (
                        (peak - current_temp)
                        if (peak is not None and current_temp is not None)
                        else 0.0
                    )
                    valve_increase = (
                        (new_virtual - current_physical)
                        if current_physical is not None
                        else 0.0
                    )
                    if (
                        temp_drop >= self.ventilation_temp_drop - 1e-9
                        or valve_increase >= VENTILATION_VALVE_INCREASE
                    ):
                        await self._async_write_zone_valve(
                            zone, new_virtual, planned_valves, now_utc=now
                        )
                        if current_temp is not None:
                            self._cycle_peak_temps[zid] = current_temp
                        continue

                if (
                    zid in self._desired_zone_valves
                    and zid not in self._flow_boosted_zones
                ):
                    await self._async_write_zone_valve(
                        zone,
                        self._desired_zone_valves[zid],
                        planned_valves,
                        now_utc=now,
                    )
        else:
            self._cycle_peak_temps.clear()
            if desired_boiler_on:
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    if temp_failed_map.get(zid):
                        await self._async_write_zone_valve(
                            zone,
                            SENSOR_OUTAGE_VALVE_POSITION,
                            planned_valves,
                            now_utc=now,
                        )
                        continue
                    if window_open_map.get(zid) or post_vent_map.get(zid):
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now
                        )
                        continue
                    current_temp, _, _, target_temp, _, _ = zone_metrics[zid]
                    overheat_limit = target_temp + self.day_overheat_offset
                    if (
                        current_temp is not None
                        and current_temp >= overheat_limit - 1e-9
                    ):
                        self._day_overheat_closed_zones.add(zid)
                        await self._async_write_zone_valve(
                            zone, 0, planned_valves, now_utc=now
                        )
                        continue
                    if zid in self._day_overheat_closed_zones:
                        if (
                            not boost_active_map.get(zid)
                            and current_temp is not None
                            and current_temp >= target_temp - self.delta_on - 1e-9
                        ):
                            await self._async_write_zone_valve(
                                zone, 0, planned_valves, now_utc=now
                            )
                            continue
                        self._day_overheat_closed_zones.discard(zid)
                    if hungry_map.get(zid) and virtual_valves.get(zid, 0) > 0:
                        await self._async_write_zone_valve(
                            zone,
                            virtual_valves[zid],
                            planned_valves,
                            now_utc=now,
                        )
                    else:
                        zone_maint_pos = self.get_zone_maintenance_position(zone)
                        hold_pos = (
                            zone_maint_pos
                            if zone_maint_pos > 0
                            and current_temp is not None
                            else 0
                        )
                        await self._async_write_zone_valve(
                            zone, hold_pos, planned_valves, now_utc=now
                        )
                self._schedule_boiler_start()
            else:
                self._cancel_boiler_start()
                for zone in zones:
                    zid = zone[CONF_ZONE_ID]
                    if temp_failed_map.get(zid):
                        await self._async_write_zone_valve(
                            zone,
                            SENSOR_OUTAGE_VALVE_POSITION,
                            planned_valves,
                            now_utc=now,
                        )
                    elif (
                        zid in self._desired_zone_valves
                        and zid not in self._flow_boosted_zones
                    ):
                        await self._async_write_zone_valve(
                            zone,
                            self._desired_zone_valves[zid],
                            planned_valves,
                            now_utc=now,
                        )
