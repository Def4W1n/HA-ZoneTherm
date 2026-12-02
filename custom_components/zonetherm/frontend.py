"""Frontend static path, Lovelace resource registration, and dashboard layout API."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.const import DOMAIN as LOVELACE_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    APT_SCHEDULE_APARTMENT,
    APT_SCHEDULE_ROOM,
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_APARTMENTS,
    CONF_BATTERY_ENTITY,
    CONF_BATTERY_ENTITY_2,
    CONF_BOILER_ENTITY,
    CONF_CHART_URL,
    CONF_COMFORT_TARGET,
    CONF_COMFORT_TEMP_ENTITY,
    CONF_ECO_TARGET,
    CONF_ECO_TEMP_ENTITY,
    CONF_ENTRY_TYPE,
    CONF_EXTERNAL_SCHEDULE_ENTITY,
    CONF_HOLIDAY_ENTITY,
    CONF_ICON,
    CONF_MODE_ENTITY,
    CONF_NIGHT_END,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_START,
    CONF_PRIMARY_VALVE,
    CONF_SEASON_ENTITY,
    CONF_SEASON_MODE,
    CONF_SECONDARY_VALVE,
    CONF_TEMP_BATTERY_ENTITY,
    CONF_TEMP_CONTROL_MODE,
    CONF_TEMP_ENTITY,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_APARTMENT_ICON,
    DEFAULT_COMFORT_TARGET,
    DEFAULT_ECO_TARGET,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_LOCK_ENABLED,
    DEFAULT_NIGHT_START,
    DEFAULT_ROOM_ICON,
    DOMAIN,
    ENTITY_HEATING_SEASON,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    NOTIF_CAT_CRITICAL,
    NOTIF_CAT_LIVE_HEATING,
    NOTIF_CAT_WARNINGS,
    SCHEDULE_MODE_APARTMENT,
    SCHEDULE_MODE_EXTERNAL,
    SCHEDULE_MODE_HOUSE,
    SEASON_MODE_BUILTIN,
    TEMP_CONTROL_APARTMENT,
    TEMP_CONTROL_CUSTOM,
    TEMP_CONTROL_ROOM,
    find_device_battery_entity,
)
from .coordinator import get_entry_zones, parse_time_hhmm
from .notifications import (
    DEFAULT_NOTIFICATION_SETTINGS,
    discover_notification_targets,
)
import voluptuous as vol

_LOGGER = logging.getLogger(__name__)

FRONTEND_SCRIPT_URL = "/zonetherm/zonetherm-cards.js"
FRONTEND_VERSION = "0.34.9"
LOVELACE_RESOURCE_URL = f"{FRONTEND_SCRIPT_URL}?v={FRONTEND_VERSION}"


def _build_room_card_config(
    zone: dict[str, Any],
    global_data: dict[str, Any],
    apt_names: dict[str, str],
    ent_reg: er.EntityRegistry,
    apt_schedules: dict[str, tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Build a pre-filled HeatingPillCard config dict for a configured room."""
    zone_id = zone[CONF_ZONE_ID]
    apt_id = zone.get(CONF_APARTMENT_ID)
    mode = zone.get(CONF_TEMP_CONTROL_MODE) or TEMP_CONTROL_CUSTOM
    sh, sm = parse_time_hhmm(DEFAULT_NIGHT_START, DEFAULT_NIGHT_START)
    eh, em = parse_time_hhmm(DEFAULT_NIGHT_END, DEFAULT_NIGHT_END)
    default_start, default_end = f"{sh:02d}:{sm:02d}", f"{eh:02d}:{em:02d}"
    night_start, night_end = (
        apt_schedules[apt_id]
        if apt_schedules and apt_id and apt_id in apt_schedules
        else (default_start, default_end)
    )

    card: dict[str, Any] = {
        "type": "custom:zonetherm-pill-card",
        "zone_id": zone_id,
        "room_name": zone.get(CONF_ZONE_NAME, zone_id),
        "icon": zone.get(CONF_ICON) or DEFAULT_ROOM_ICON,
        "temp_control_mode": mode,
        "night_lock_enabled": bool(
            zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
        ),
        "night_start": night_start,
        "night_end": night_end,
        "temp_entity": zone.get(CONF_TEMP_ENTITY, ""),
        "valve_entity": zone.get(CONF_PRIMARY_VALVE, ""),
        "virtual_valve_entity": f"sensor.zonetherm_{zone_id}_virtual_valve",
        "boost_entity": f"button.zonetherm_{zone_id}_boost",
        "coefficient_entity": f"number.zonetherm_{zone_id}_coefficient",
        "night_loss_rate_entity": f"number.zonetherm_{zone_id}_night_loss_rate",
        "predicted_morning_entity": (
            f"sensor.zonetherm_{zone_id}_predicted_morning_temp"
        ),
        "delta_on_entity": "number.zonetherm_delta_on",
        "delta_off_entity": "number.zonetherm_delta_off",
    }

    if apt_id and apt_id in apt_names:
        card["apartment_id"] = apt_id
        card["apartment_name"] = apt_names[apt_id]

    if chart_url := zone.get(CONF_CHART_URL):
        card["chart_url"] = chart_url

    if secondary_valve := zone.get(CONF_SECONDARY_VALVE):
        card["valve_entity_2"] = secondary_valve

    if bat1 := (
        zone.get(CONF_BATTERY_ENTITY)
        or find_device_battery_entity(ent_reg, zone.get(CONF_PRIMARY_VALVE))
    ):
        card["battery_entity"] = bat1
    if bat2 := (
        zone.get(CONF_BATTERY_ENTITY_2)
        or find_device_battery_entity(ent_reg, zone.get(CONF_SECONDARY_VALVE))
    ):
        card["battery_entity_2"] = bat2
    if temp_bat := (
        zone.get(CONF_TEMP_BATTERY_ENTITY)
        or find_device_battery_entity(ent_reg, zone.get(CONF_TEMP_ENTITY))
    ):
        if zone.get(CONF_TEMP_BATTERY_ENTITY) or (
            temp_bat != card.get("battery_entity")
            and temp_bat != card.get("battery_entity_2")
        ):
            card["temp_battery_entity"] = temp_bat

    if boiler := global_data.get(CONF_BOILER_ENTITY):
        card["boiler_entity"] = boiler
    if mode_entity := global_data.get(CONF_MODE_ENTITY):
        card["mode_entity"] = mode_entity

    if mode == TEMP_CONTROL_APARTMENT and apt_id and apt_id in apt_names:
        card["comfort_entity"] = f"number.zonetherm_{apt_id}_comfort_temp"
        card["eco_entity"] = f"number.zonetherm_{apt_id}_eco_temp"
    elif mode == TEMP_CONTROL_ROOM:
        card["comfort_entity"] = f"number.zonetherm_{zone_id}_comfort_temp"
        card["eco_entity"] = f"number.zonetherm_{zone_id}_eco_temp"
    else:
        if comfort_ent := zone.get(CONF_COMFORT_TEMP_ENTITY):
            card["comfort_entity"] = comfort_ent
        else:
            card["comfort_target"] = float(
                zone.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET)
            )
        if eco_ent := zone.get(CONF_ECO_TEMP_ENTITY):
            card["eco_entity"] = eco_ent
        else:
            card["eco_target"] = float(
                zone.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET)
            )

    card["holiday_entity"] = f"switch.zonetherm_{zone_id}_holiday_mode"
    if holiday_ent := zone.get(CONF_HOLIDAY_ENTITY):
        card["external_holiday_entity"] = holiday_ent
    if apt_id and apt_id in apt_names:
        card["apt_holiday_entity"] = f"switch.zonetherm_{apt_id}_holiday_mode"

    return card


def build_dashboard_layout(hass: HomeAssistant) -> dict[str, Any]:
    """Assemble live ZoneTherm header, apartment groups, and pre-filled room cards."""
    entries = hass.config_entries.async_entries(DOMAIN)
    global_data: dict[str, Any] = {}
    apartments_raw: list[dict[str, Any]] = []
    seen_apt_ids: set[str] = set()
    all_zones: list[dict[str, Any]] = []

    for entry in entries:
        entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
        if entry_type == ENTRY_TYPE_APARTMENT:
            apt = dict(entry.data)
            if aid := apt.get(CONF_APARTMENT_ID):
                seen_apt_ids.add(aid)
            apartments_raw.append(apt)
        else:
            global_data = dict(entry.data)
            for apt in entry.options.get(CONF_APARTMENTS, []):
                if apt.get(CONF_APARTMENT_ID) not in seen_apt_ids:
                    seen_apt_ids.add(apt[CONF_APARTMENT_ID])
                    apartments_raw.append(dict(apt))
        all_zones.extend(get_entry_zones(entry))

    lang = (getattr(hass.config, "language", None) or "").lower()
    title = "Vytápění" if lang.startswith("cs") else "Heating"

    header_config: dict[str, Any] = {
        "type": "custom:zonetherm-header-card",
        "title": title,
        "dry_run_entity": "switch.zonetherm_dry_run",
        "rooms_threshold_entity": "number.zonetherm_rooms_threshold",
        "delta_on_entity": "number.zonetherm_delta_on",
        "delta_off_entity": "number.zonetherm_delta_off",
    }
    if boiler := global_data.get(CONF_BOILER_ENTITY):
        header_config["boiler_entity"] = boiler
    if mode_entity := global_data.get(CONF_MODE_ENTITY):
        header_config["mode_entity"] = mode_entity
    coordinator = hass.data.get(DOMAIN, {}).get("coordinator")
    if coordinator is not None:
        if season_entity := coordinator.effective_season_entity:
            header_config["season_entity"] = season_entity
    elif global_data.get(CONF_SEASON_MODE) == SEASON_MODE_BUILTIN:
        header_config["season_entity"] = ENTITY_HEATING_SEASON
    elif season_entity := global_data.get(CONF_SEASON_ENTITY):
        header_config["season_entity"] = season_entity

    ent_reg = er.async_get(hass)
    apt_names = {
        apt[CONF_APARTMENT_ID]: apt.get(CONF_APARTMENT_NAME, apt[CONF_APARTMENT_ID])
        for apt in apartments_raw
        if CONF_APARTMENT_ID in apt
    }
    sh, sm = parse_time_hhmm(DEFAULT_NIGHT_START, DEFAULT_NIGHT_START)
    eh, em = parse_time_hhmm(DEFAULT_NIGHT_END, DEFAULT_NIGHT_END)
    default_night_start = f"{sh:02d}:{sm:02d}"
    default_night_end = f"{eh:02d}:{em:02d}"
    apt_schedules: dict[str, tuple[str, str]] = {}
    for apt in apartments_raw:
        if aid := apt.get(CONF_APARTMENT_ID):
            ah_s, am_s = parse_time_hhmm(apt.get(CONF_NIGHT_START), default_night_start)
            ah_e, am_e = parse_time_hhmm(apt.get(CONF_NIGHT_END), default_night_end)
            apt_schedules[aid] = (f"{ah_s:02d}:{am_s:02d}", f"{ah_e:02d}:{am_e:02d}")

    auto_learn_enabled = (
        coordinator.auto_learn_enabled if coordinator else True
    )
    boiler_hold_reason = coordinator.boiler_hold_reason if coordinator else None
    boiler_hold_remaining = (
        coordinator.boiler_hold_remaining_seconds if coordinator else 0
    )
    boiler_cooldown_active = (
        coordinator.boiler_cooldown_active if coordinator else False
    )
    boiler_cooldown_remaining = (
        coordinator.boiler_cooldown_remaining_seconds if coordinator else 0
    )
    boiler_unavailable = coordinator.boiler_unavailable if coordinator else False
    flow_protection_active = (
        coordinator.flow_protection_active if coordinator else False
    )
    total_valve_open_percent = (
        coordinator.total_valve_open_percent if coordinator else 0
    )
    schedule_mode = (
        coordinator.schedule_mode if coordinator else SCHEDULE_MODE_EXTERNAL
    )
    house_weekly_schedule = (
        coordinator.get_weekly_schedule("house")
        if (coordinator and schedule_mode == SCHEDULE_MODE_HOUSE)
        else None
    )

    apt_rooms: dict[str, list[dict[str, Any]]] = {aid: [] for aid in apt_names}
    unassigned_rooms: list[dict[str, Any]] = []

    for zone in all_zones:
        zid = zone[CONF_ZONE_ID]
        zone_state = (
            coordinator.data.zones.get(zid)
            if (coordinator and coordinator.data)
            else None
        )
        boost_active = bool(zone_state.boost_active) if zone_state else False
        boost_remaining = (
            int(zone_state.boost_remaining_minutes) if zone_state else 0
        )
        loss_samples = (
            int(zone_state.learning_samples_loss) if zone_state else 0
        )
        heat_samples = (
            int(zone_state.learning_samples_heat) if zone_state else 0
        )
        last_learned = zone_state.last_learned_at if zone_state else None
        card_cfg = _build_room_card_config(
            zone, global_data, apt_names, ent_reg, apt_schedules
        )
        card_cfg["boost_active"] = boost_active
        card_cfg["boost_remaining_minutes"] = boost_remaining
        card_cfg["auto_learn_enabled"] = auto_learn_enabled
        card_cfg["schedule_mode"] = schedule_mode
        if ext_sched := zone.get(CONF_EXTERNAL_SCHEDULE_ENTITY):
            card_cfg["external_schedule_entity"] = ext_sched
        aid = zone.get(CONF_APARTMENT_ID)
        if schedule_mode == SCHEDULE_MODE_HOUSE:
            room_sched_mode = SCHEDULE_MODE_HOUSE
        elif schedule_mode == SCHEDULE_MODE_APARTMENT:
            apt_sched_mode = (
                coordinator.get_apartment_schedule_mode(aid)
                if (coordinator and aid)
                else APT_SCHEDULE_ROOM
            )
            room_sched_mode = (
                APT_SCHEDULE_ROOM
                if (not aid or apt_sched_mode == APT_SCHEDULE_ROOM)
                else APT_SCHEDULE_APARTMENT
            )
        else:
            room_sched_mode = SCHEDULE_MODE_EXTERNAL
        card_cfg["room_schedule_mode"] = room_sched_mode
        if room_sched_mode == APT_SCHEDULE_ROOM and coordinator:
            card_cfg["weekly_schedule"] = coordinator.get_weekly_schedule(
                "room", zid
            )
        room_payload = {
            "zone_id": zid,
            "zone_name": zone.get(CONF_ZONE_NAME, zid),
            "icon": zone.get(CONF_ICON) or DEFAULT_ROOM_ICON,
            "boost_active": boost_active,
            "boost_remaining_minutes": boost_remaining,
            "auto_learn_enabled": auto_learn_enabled,
            "learning_samples_loss": loss_samples,
            "learning_samples_heat": heat_samples,
            "last_learned_at": last_learned,
            "room_schedule_mode": room_sched_mode,
            "card": card_cfg,
        }
        if aid and aid in apt_rooms:
            apt_rooms[aid].append(room_payload)
        else:
            unassigned_rooms.append(room_payload)

    apartments_payload: list[dict[str, Any]] = []
    for apt in apartments_raw:
        aid = apt[CONF_APARTMENT_ID]
        ns, ne = apt_schedules.get(aid, (default_night_start, default_night_end))
        apt_sched_mode = (
            coordinator.get_apartment_schedule_mode(aid)
            if coordinator
            else APT_SCHEDULE_APARTMENT
        )
        apt_entry_payload: dict[str, Any] = {
            "apartment_id": aid,
            "name": apt.get(CONF_APARTMENT_NAME, aid),
            "icon": apt.get(CONF_ICON) or DEFAULT_APARTMENT_ICON,
            "holiday_entity": f"switch.zonetherm_{aid}_holiday_mode",
            "comfort_entity": f"number.zonetherm_{aid}_comfort_temp",
            "eco_entity": f"number.zonetherm_{aid}_eco_temp",
            "night_start": ns,
            "night_end": ne,
            "apartment_schedule_mode": apt_sched_mode,
            "rooms": apt_rooms.get(aid, []),
        }
        if (
            schedule_mode == SCHEDULE_MODE_APARTMENT
            and apt_sched_mode == APT_SCHEDULE_APARTMENT
            and coordinator
        ):
            apt_entry_payload["weekly_schedule"] = coordinator.get_weekly_schedule(
                "apartment", aid
            )
        apartments_payload.append(apt_entry_payload)

    header_config["apartments"] = [
        {
            "apartment_id": apt["apartment_id"],
            "name": apt["name"],
            "icon": apt["icon"],
            "holiday_entity": apt["holiday_entity"],
            "apartment_schedule_mode": apt["apartment_schedule_mode"],
            **(
                {"weekly_schedule": apt["weekly_schedule"]}
                if "weekly_schedule" in apt
                else {}
            ),
        }
        for apt in apartments_payload
    ]
    header_config["boiler_hold_reason"] = boiler_hold_reason
    header_config["boiler_hold_remaining_seconds"] = boiler_hold_remaining
    header_config["boiler_cooldown_active"] = boiler_cooldown_active
    header_config["boiler_cooldown_remaining_seconds"] = boiler_cooldown_remaining
    header_config["boiler_unavailable"] = boiler_unavailable
    header_config["flow_protection_active"] = flow_protection_active
    header_config["total_valve_open_percent"] = total_valve_open_percent
    header_config["auto_learn_enabled"] = auto_learn_enabled
    header_config["schedule_mode"] = schedule_mode
    if house_weekly_schedule is not None:
        header_config["weekly_schedule"] = house_weekly_schedule

    notif_settings = (
        coordinator.notification_settings
        if coordinator
        else dict(DEFAULT_NOTIFICATION_SETTINGS)
    )
    notif_payload = {
        "settings": notif_settings,
        "targets": discover_notification_targets(hass),
    }

    return {
        "title": title,
        "header": header_config,
        "apartments": apartments_payload,
        "unassigned_rooms": unassigned_rooms,
        "boiler_hold_reason": boiler_hold_reason,
        "boiler_hold_remaining_seconds": boiler_hold_remaining,
        "boiler_cooldown_active": boiler_cooldown_active,
        "boiler_cooldown_remaining_seconds": boiler_cooldown_remaining,
        "boiler_unavailable": boiler_unavailable,
        "flow_protection_active": flow_protection_active,
        "total_valve_open_percent": total_valve_open_percent,
        "auto_learn_enabled": auto_learn_enabled,
        "schedule_mode": schedule_mode,
        "weekly_schedule": house_weekly_schedule,
        "notifications": notif_payload,
    }


@websocket_api.websocket_command({"type": "zonetherm/dashboard_config"})
@websocket_api.async_response
async def websocket_zonetherm_dashboard_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return pre-filled dashboard configuration for all ZoneTherm apartments and rooms."""
    connection.send_result(msg["id"], build_dashboard_layout(hass))


@websocket_api.websocket_command(
    {
        "type": "zonetherm/set_weekly_schedule",
        vol.Required("scope"): vol.In(["house", "apartment", "room", "zone"]),
        vol.Optional("target_id"): vol.Any(str, None),
        vol.Required("schedule"): dict,
    }
)
@websocket_api.async_response
async def websocket_zonetherm_set_weekly_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save a 30-min weekly Comfort/Eco schedule from frontend UI and refresh evaluation."""
    coordinator = hass.data.get(DOMAIN, {}).get("coordinator")
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "ZoneTherm coordinator unavailable")
        return
    scope = str(msg["scope"])
    target_id = msg.get("target_id")
    if scope == "apartment" and not target_id:
        connection.send_error(msg["id"], "invalid_target", "target_id is required for apartment")
        return
    if scope in ("room", "zone") and not target_id:
        connection.send_error(msg["id"], "invalid_target", "target_id is required for room")
        return
    try:
        saved = await coordinator.async_set_weekly_schedule(
            scope,
            str(target_id) if target_id else None,
            dict(msg["schedule"]),
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_schedule", str(err))
        return
    connection.send_result(
        msg["id"],
        {"schedule": saved, "layout": build_dashboard_layout(hass)},
    )


@websocket_api.websocket_command(
    {
        "type": "zonetherm/set_notification_settings",
        vol.Required("settings"): dict,
    }
)
@websocket_api.async_response
async def websocket_zonetherm_set_notification_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save House/Apartment notification rules from frontend UI."""
    coordinator = hass.data.get(DOMAIN, {}).get("coordinator")
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "ZoneTherm coordinator unavailable")
        return
    saved = await coordinator.async_set_notification_settings(dict(msg["settings"]))
    connection.send_result(
        msg["id"],
        {"settings": saved, "layout": build_dashboard_layout(hass)},
    )


@websocket_api.websocket_command(
    {
        "type": "zonetherm/test_notification",
        vol.Required("target_id"): str,
        vol.Optional("category", default=NOTIF_CAT_LIVE_HEATING): vol.In(
            [NOTIF_CAT_LIVE_HEATING, NOTIF_CAT_WARNINGS, NOTIF_CAT_CRITICAL]
        ),
        vol.Optional("dashboard_url"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def websocket_zonetherm_test_notification(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send an immediate test mobile notification to target_id."""
    coordinator = hass.data.get(DOMAIN, {}).get("coordinator")
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "ZoneTherm coordinator unavailable")
        return
    sent_to = await coordinator.async_send_test_notification(
        target_id=str(msg["target_id"]),
        category=str(msg["category"]),
        dashboard_url=msg.get("dashboard_url"),
    )
    connection.send_result(msg["id"], {"sent_to": sent_to})


async def async_register_frontend(hass: HomeAssistant) -> None:
    """Register the bundled ZoneTherm Lovelace cards, resource, and WS layout API."""
    js_path = Path(__file__).parent / "frontend" / "zonetherm-cards.js"
    domain_data = hass.data.setdefault(DOMAIN, {})

    if not domain_data.get("ws_registered"):
        websocket_api.async_register_command(hass, websocket_zonetherm_dashboard_config)
        websocket_api.async_register_command(
            hass, websocket_zonetherm_set_weekly_schedule
        )
        websocket_api.async_register_command(
            hass, websocket_zonetherm_set_notification_settings
        )
        websocket_api.async_register_command(hass, websocket_zonetherm_test_notification)
        domain_data["ws_registered"] = True

    if getattr(hass, "http", None) is not None and not domain_data.get(
        "static_path_registered"
    ):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_SCRIPT_URL, str(js_path), cache_headers=True)]
        )
        domain_data["static_path_registered"] = True

    lovelace_data = hass.data.get(LOVELACE_DOMAIN)
    if lovelace_data is None:
        return

    resources = getattr(lovelace_data, "resources", None)
    if resources is None:
        return

    try:
        if not getattr(resources, "loaded", True):
            await resources.async_get_info()

        existing_items = resources.async_items() or []
        if any(item.get("url") == LOVELACE_RESOURCE_URL for item in existing_items):
            return

        if not hasattr(resources, "async_create_item"):
            _LOGGER.debug(
                "Lovelace is in YAML mode; add '%s' (type: module) to resources if needed",
                LOVELACE_RESOURCE_URL,
            )
            return

        for item in existing_items:
            if str(item.get("url", "")).startswith(FRONTEND_SCRIPT_URL):
                await resources.async_update_item(
                    item["id"],
                    {"res_type": "module", "url": LOVELACE_RESOURCE_URL},
                )
                return

        await resources.async_create_item(
            {"res_type": "module", "url": LOVELACE_RESOURCE_URL}
        )
    except Exception:  # noqa: BLE001
        _LOGGER.warning(
            "Unable to automatically register Lovelace resource '%s'",
            LOVELACE_RESOURCE_URL,
            exc_info=True,
        )
