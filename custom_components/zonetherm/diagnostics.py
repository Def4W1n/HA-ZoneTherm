"""Diagnostics support for ZoneTherm (config, Auto-Learn state, and 48h Recorder history)."""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
import logging
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.components.recorder import history as recorder_history
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.recorder import DATA_INSTANCE, get_instance
from homeassistant.util import dt as dt_util

from . import ZoneThermConfigEntry
from .const import (
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_BOILER_ENTITY,
    CONF_COMFORT_TARGET,
    CONF_ECO_TARGET,
    CONF_ENTRY_TYPE,
    CONF_HEATING_COEFFICIENT,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_LOSS_RATE,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_PRIMARY_VALVE,
    CONF_SECONDARY_VALVE,
    CONF_TEMP_CONTROL_MODE,
    CONF_TEMP_ENTITY,
    CONF_VENTILATION_MODE,
    CONF_WEATHER_ENTITY,
    CONF_WINDOW_SENSORS,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_COMFORT_TARGET,
    DEFAULT_ECO_TARGET,
    DEFAULT_HEATING_COEFFICIENT,
    DEFAULT_NIGHT_LOCK_ENABLED,
    DEFAULT_NIGHT_LOSS_RATE,
    DEFAULT_VENTILATION_MODE,
    DOMAIN,
    ENTRY_TYPE_GLOBAL,
    SCHEDULE_MODE_HOUSE,
)
from .coordinator import ZoneThermCoordinator

_LOGGER = logging.getLogger(__name__)

HISTORY_HOURS = 48
MAX_HISTORY_POINTS_PER_ENTITY = 1500

TO_REDACT: set[str] = {
    "apartment_rules",
    "chart_url",
    "dashboard_url",
    "house_rules",
    "latitude",
    "longitude",
    "notif_dashboard_url",
    "target_id",
}

_HISTORY_ATTR_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "virtual_valve": (
        "current_temp",
        "target_temp",
        "simulated_valve",
        "active_mode",
        "window_open",
        "post_ventilation_active",
        "boost_active",
        "anti_freeze_active",
        "flow_protection_active",
        "night_lock_active",
        "learning_samples_loss",
        "learning_samples_heat",
    ),
    "dry_run": (
        "simulated_boiler_on",
        "house_mode",
        "total_valve_open_percent",
        "boiler_hold_reason",
        "flow_protection_active",
        "night_lock_active",
        "anti_freeze_active",
    ),
    "weather": ("temperature", "humidity"),
}


def _iso_or_none(value: datetime | None) -> str | None:
    """Format a datetime as ISO-8601 or return None."""
    return value.isoformat() if value is not None else None


def _collect_history_entity_ids(coordinator: ZoneThermCoordinator) -> list[str]:
    """Collect deduplicated entity IDs relevant for replaying ZoneTherm heating cycles."""
    candidates: list[str] = [
        "switch.zonetherm_dry_run",
        "number.zonetherm_delta_on",
        "number.zonetherm_delta_off",
        "number.zonetherm_rooms_threshold",
    ]
    global_data = coordinator.global_data
    for key in (CONF_BOILER_ENTITY, CONF_WEATHER_ENTITY, CONF_OUTDOOR_TEMP_ENTITY):
        if ent := global_data.get(key):
            candidates.append(str(ent))
    if season_ent := coordinator.effective_season_entity:
        candidates.append(season_ent)

    for apt in coordinator.apartments_config:
        if aid := apt.get(CONF_APARTMENT_ID):
            candidates.append(f"switch.zonetherm_{aid}_holiday_mode")

    for zone in coordinator.zones_config:
        zid = zone.get(CONF_ZONE_ID)
        for key in (CONF_TEMP_ENTITY, CONF_PRIMARY_VALVE, CONF_SECONDARY_VALVE):
            if ent := zone.get(key):
                candidates.append(str(ent))
        for win_ent in zone.get(CONF_WINDOW_SENSORS) or []:
            if win_ent:
                candidates.append(str(win_ent))
        if zid:
            candidates.extend(
                (
                    f"sensor.zonetherm_{zid}_virtual_valve",
                    f"sensor.zonetherm_{zid}_predicted_morning_temp",
                    f"binary_sensor.zonetherm_{zid}_hungry",
                    f"number.zonetherm_{zid}_coefficient",
                    f"number.zonetherm_{zid}_night_loss_rate",
                    f"switch.zonetherm_{zid}_holiday_mode",
                )
            )

    seen: set[str] = set()
    ordered: list[str] = []
    for eid in candidates:
        cleaned = str(eid).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def _filtered_history_attrs(entity_id: str, raw_attrs: dict[str, Any]) -> dict[str, Any]:
    """Extract only relevant thermal/control attributes for compact Recorder history."""
    if not raw_attrs:
        return {}
    if entity_id.startswith("sensor.zonetherm_") and entity_id.endswith("_virtual_valve"):
        keys = _HISTORY_ATTR_ALLOWLIST["virtual_valve"]
    elif entity_id == "switch.zonetherm_dry_run":
        keys = _HISTORY_ATTR_ALLOWLIST["dry_run"]
    elif entity_id.startswith("weather."):
        keys = _HISTORY_ATTR_ALLOWLIST["weather"]
    else:
        return {}
    return {key: raw_attrs[key] for key in keys if key in raw_attrs}


def _compact_state_entry(entity_id: str, item: State | dict[str, Any]) -> dict[str, Any]:
    """Convert a Recorder State or dict into a compact timestamp/state/attrs dict."""
    if isinstance(item, State):
        ts = item.last_updated.isoformat() if item.last_updated else None
        state_val = item.state
        attrs = _filtered_history_attrs(entity_id, dict(item.attributes or {}))
    else:
        ts = item.get("lu") or item.get("last_updated") or item.get("lc")
        if isinstance(ts, (int, float)):
            ts = dt_util.utc_from_timestamp(ts).isoformat()
        elif isinstance(ts, datetime):
            ts = ts.isoformat()
        state_val = item.get("s", item.get("state"))
        raw_attrs = item.get("a") if "a" in item else item.get("attributes")
        attrs = _filtered_history_attrs(
            entity_id, dict(raw_attrs) if isinstance(raw_attrs, dict) else {}
        )

    entry: dict[str, Any] = {"t": ts, "s": state_val}
    if attrs:
        entry["a"] = attrs
    return entry


async def _async_collect_history(
    hass: HomeAssistant, coordinator: ZoneThermCoordinator
) -> dict[str, Any]:
    """Query the past 48h of Recorder states for ZoneTherm entities if Recorder is active."""
    if DATA_INSTANCE not in hass.data:
        return {
            "available": False,
            "hours": HISTORY_HOURS,
            "reason": "recorder_not_loaded",
        }

    entity_ids = _collect_history_entity_ids(coordinator)
    if not entity_ids:
        return {
            "available": True,
            "hours": HISTORY_HOURS,
            "entities": {},
        }

    end_time = dt_util.utcnow()
    start_time = end_time - timedelta(hours=HISTORY_HOURS)
    try:
        recorder = get_instance(hass)
        raw_history = await recorder.async_add_executor_job(
            partial(
                recorder_history.get_significant_states,
                hass,
                start_time,
                end_time,
                entity_ids=entity_ids,
                filters=None,
                include_start_time_state=True,
                significant_changes_only=False,
                minimal_response=False,
                no_attributes=False,
                compressed_state_format=False,
            )
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to collect ZoneTherm Recorder history: %s", err)
        return {
            "available": False,
            "hours": HISTORY_HOURS,
            "reason": "query_failed",
            "error": str(err),
        }

    entities_out: dict[str, Any] = {}
    for eid in entity_ids:
        states = raw_history.get(eid) or []
        truncated = len(states) > MAX_HISTORY_POINTS_PER_ENTITY
        sliced = states[-MAX_HISTORY_POINTS_PER_ENTITY:] if truncated else states
        points = [_compact_state_entry(eid, st) for st in sliced]
        entities_out[eid] = {
            "count": len(points),
            "truncated": truncated,
            "points": points,
        }

    return {
        "available": True,
        "hours": HISTORY_HOURS,
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "entities": entities_out,
    }


def _build_coordinator_snapshot(coordinator: ZoneThermCoordinator) -> dict[str, Any]:
    """Build a structured runtime snapshot of boiler, apartments, zones, and Auto-Learn."""
    data = coordinator.data
    boiler_entity = coordinator.global_data.get(CONF_BOILER_ENTITY)
    real_boiler_on = coordinator._read_bool(boiler_entity) if boiler_entity else None

    apartments_out: list[dict[str, Any]] = []
    for apt in coordinator.apartments_config:
        aid = str(apt.get(CONF_APARTMENT_ID) or "")
        night_start, night_end, _, _, dur_h = coordinator.get_group_night_window(
            aid or "__global__"
        )
        hol_start, hol_end = coordinator.apartment_holiday_schedules.get(
            aid, (None, None)
        )
        apartments_out.append(
            {
                "apartment_id": aid,
                "name": apt.get(CONF_APARTMENT_NAME, aid),
                "apartment_schedule_mode": coordinator.get_apartment_schedule_mode(aid),
                "comfort_temp": coordinator.apartment_comfort_temps.get(
                    aid, float(apt.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET))
                ),
                "eco_temp": coordinator.apartment_eco_temps.get(
                    aid, float(apt.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET))
                ),
                "night_start": night_start,
                "night_end": night_end,
                "night_duration_hours": dur_h,
                "night_locked": aid in coordinator._night_locked_groups,
                "holiday_active": bool(coordinator.apartment_holidays.get(aid, False)),
                "holiday_schedule": {
                    "start": _iso_or_none(hol_start),
                    "end": _iso_or_none(hol_end),
                },
                "weekly_schedule": coordinator.get_weekly_schedule("apartment", aid),
            }
        )

    zones_out: dict[str, dict[str, Any]] = {}
    for zone in coordinator.zones_config:
        zid = str(zone[CONF_ZONE_ID])
        zstate = data.zones.get(zid) if data else None
        hol_start, hol_end = coordinator.zone_holiday_schedules.get(zid, (None, None))
        primary_valve = zone.get(CONF_PRIMARY_VALVE)
        secondary_valve = zone.get(CONF_SECONDARY_VALVE)
        zones_out[zid] = {
            "zone_id": zid,
            "zone_name": zone.get(CONF_ZONE_NAME, zid),
            "apartment_id": zone.get(CONF_APARTMENT_ID),
            "temp_entity": zone.get(CONF_TEMP_ENTITY),
            "primary_valve": primary_valve,
            "secondary_valve": secondary_valve,
            "temp_control_mode": zone.get(CONF_TEMP_CONTROL_MODE),
            "ventilation_mode": zone.get(CONF_VENTILATION_MODE, DEFAULT_VENTILATION_MODE),
            "window_sensors": list(zone.get(CONF_WINDOW_SENSORS) or []),
            "heating_coefficient": coordinator.zone_coefficients.get(
                zid, float(zone.get(CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT))
            ),
            "night_loss_rate": coordinator.zone_night_loss_rates.get(
                zid, float(zone.get(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE))
            ),
            "night_lock_enabled": bool(
                zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
            ),
            "night_lock_active": coordinator.is_zone_night_locked(zone),
            "holiday_active": bool(coordinator.zone_holidays.get(zid, False)),
            "holiday_schedule": {
                "start": _iso_or_none(hol_start),
                "end": _iso_or_none(hol_end),
            },
            "real_primary_valve": coordinator._read_float(primary_valve),
            "real_secondary_valve": (
                coordinator._read_float(secondary_valve) if secondary_valve else None
            ),
            "simulated_valve": (
                coordinator.simulated_valves.get(zid) if coordinator.dry_run else None
            ),
            "weekly_schedule": (
                coordinator.get_weekly_schedule("room", zid)
                if "weekly_schedule" in zone
                else None
            ),
            "runtime": (
                {
                    "current_temp": zstate.current_temp,
                    "target_temp": zstate.target_temp,
                    "virtual_valve": zstate.virtual_valve,
                    "hungry": zstate.hungry,
                    "predicted_morning_temp": zstate.predicted_morning_temp,
                    "active_mode": zstate.active_mode,
                    "window_open": zstate.window_open,
                    "post_ventilation_active": zstate.post_ventilation_active,
                    "post_ventilation_until": zstate.post_ventilation_until,
                    "sensor_disconnected": zstate.sensor_disconnected,
                    "trv_unavailable": zstate.trv_unavailable,
                    "window_sensor_unavailable": zstate.window_sensor_unavailable,
                    "flow_protection_active": zstate.flow_protection_active,
                    "maintaining_temp": zstate.maintaining_temp,
                    "want_heat": zstate.want_heat,
                    "holiday_active": zstate.holiday_active,
                    "holiday_scope": zstate.holiday_scope,
                    "boost_active": zstate.boost_active,
                    "boost_remaining_minutes": zstate.boost_remaining_minutes,
                    "boost_until": zstate.boost_until,
                    "boost_indefinite": zstate.boost_indefinite,
                    "anti_freeze_active": zstate.anti_freeze_active,
                    "learning_samples_loss": zstate.learning_samples_loss,
                    "learning_samples_heat": zstate.learning_samples_heat,
                    "last_learned_at": zstate.last_learned_at,
                }
                if zstate is not None
                else None
            ),
        }

    return {
        "runtime_flags": {
            "dry_run": coordinator.dry_run,
            "season_on": coordinator._resolve_season_on(),
            "schedule_mode": coordinator.schedule_mode,
            "house_mode": data.house_mode if data else None,
            "auto_learn_enabled": coordinator.auto_learn_enabled,
            "boiler_relay_mode": coordinator.boiler_relay_mode,
            "boiler_heartbeat_minutes": coordinator.boiler_heartbeat_minutes,
            "boiler_on": (
                coordinator.simulated_boiler_on if coordinator.dry_run else real_boiler_on
            ),
            "real_boiler_on": real_boiler_on,
            "simulated_boiler_on": coordinator.simulated_boiler_on,
            "simulated_hour": coordinator.simulated_hour,
            "delta_on": coordinator.delta_on,
            "delta_off": coordinator.delta_off,
            "rooms_threshold": coordinator.rooms_threshold,
            "min_boiler_run_minutes": coordinator.min_boiler_run_minutes,
            "min_boiler_off_minutes": coordinator.min_boiler_off_minutes,
            "min_total_valve_open": coordinator.min_total_valve_open,
            "boiler_hold_reason": coordinator.boiler_hold_reason,
            "boiler_hold_remaining_seconds": coordinator.boiler_hold_remaining_seconds,
            "boiler_unavailable": coordinator.boiler_unavailable,
            "flow_protection_active": coordinator.flow_protection_active,
            "total_valve_open_percent": coordinator.total_valve_open_percent,
            "night_lock_active": coordinator.night_lock_active,
            "night_locked_groups": sorted(coordinator._night_locked_groups),
            "night_avg_outdoor_temp": coordinator._night_avg_outdoor_temp,
            "night_outdoor_factor": coordinator._night_outdoor_factor,
            "anti_seize_enabled": coordinator.anti_seize_enabled,
            "anti_seize_active": coordinator.anti_seize_active,
            "anti_freeze_enabled": coordinator.anti_freeze_enabled,
            "anti_freeze_active": coordinator.anti_freeze_active,
            "anti_freeze_temp": coordinator.anti_freeze_temp,
        },
        "timestamps": {
            "last_boiler_on_time": _iso_or_none(coordinator.last_boiler_on_time),
            "last_boiler_off_time": _iso_or_none(coordinator.last_boiler_off_time),
            "last_boiler_command_time": _iso_or_none(
                coordinator.last_boiler_command_time
            ),
            "last_heartbeat_sent": _iso_or_none(coordinator.last_heartbeat_sent),
            "simulated_boiler_last_changed": _iso_or_none(
                coordinator.simulated_boiler_last_changed
            ),
        },
        "house_weekly_schedule": (
            coordinator.get_weekly_schedule("house")
            if coordinator.schedule_mode == SCHEDULE_MODE_HOUSE
            else None
        ),
        "apartments": apartments_out,
        "zones": zones_out,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, config_entry: ZoneThermConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a ZoneTherm hub or apartment config entry."""
    subentries = [
        {
            "subentry_id": sub.subentry_id,
            "subentry_type": sub.subentry_type,
            "title": sub.title,
            "unique_id": sub.unique_id,
            "data": dict(sub.data),
        }
        for sub in config_entry.subentries.values()
    ]

    coordinator: ZoneThermCoordinator | None = hass.data.get(DOMAIN, {}).get(
        "coordinator"
    )
    snapshot = (
        _build_coordinator_snapshot(coordinator)
        if coordinator is not None
        else None
    )
    history = (
        await _async_collect_history(hass, coordinator)
        if coordinator is not None
        else {"available": False, "hours": HISTORY_HOURS, "reason": "no_coordinator"}
    )

    payload: dict[str, Any] = {
        "generated_at": dt_util.utcnow().isoformat(),
        "config_entry": {
            "entry_id": config_entry.entry_id,
            "entry_type": config_entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL),
            "title": config_entry.title,
            "version": config_entry.version,
            "data": dict(config_entry.data),
            "options": dict(config_entry.options),
            "subentries": subentries,
        },
        "coordinator_snapshot": snapshot,
        "history_48h": history,
    }
    return async_redact_data(payload, TO_REDACT)
