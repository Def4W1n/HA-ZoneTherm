"""The ZoneTherm integration (Hub global entry + Apartment container entries)."""

from __future__ import annotations

from datetime import datetime, time as dt_time

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall
import voluptuous as vol
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    CONF_APARTMENT_ID,
    CONF_APARTMENTS,
    CONF_ENTRY_TYPE,
    CONF_ROOM_SCHEDULE_MODE,
    CONF_SEASON_MODE,
    CONF_TEMP_CONTROL_MODE,
    CONF_WEEKLY_SCHEDULE,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DEFAULT_BOOST_DURATION_MINUTES,
    DEFAULT_BOOST_TEMP_OFFSET,
    DOMAIN,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MAX_BOOST_DURATION_MINUTES,
    MAX_BOOST_TEMP_OFFSET,
    MIN_BOOST_TEMP_OFFSET,
    NIGHT_START_HOUR,
    NOTIF_CAT_CRITICAL,
    NOTIF_CAT_LIVE_HEATING,
    NOTIF_CAT_WARNINGS,
    PLATFORMS,
    ROOM_SCHEDULE_APARTMENT,
    ROOM_SCHEDULE_ROOM,
    SEASON_MODE_BUILTIN,
    SERVICE_BOOST_ZONE,
    SERVICE_SET_HOLIDAY,
    SERVICE_SET_WEEKLY_SCHEDULE,
    SERVICE_TEST_NOTIFICATION,
    SUBENTRY_TYPE_ROOM,
    TEMP_CONTROL_APARTMENT,
    TEMP_CONTROL_ROOM,
)
from .coordinator import ZoneThermCoordinator, get_entry_zones
from .frontend import async_register_frontend

type ZoneThermConfigEntry = ConfigEntry[ZoneThermCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_SET_SIMULATED_TIME = "set_simulated_time"
SET_SIMULATED_TIME_SCHEMA = vol.Schema(
    {
        vol.Optional("mode"): vol.In(["auto", "day", "night"]),
        vol.Optional("hour"): vol.All(vol.Coerce(int), vol.Range(min=0, max=23)),
    }
)
BOOST_ZONE_SCHEMA = vol.Schema(
    vol.All(
        {
            vol.Optional("entity_id"): cv.entity_ids,
            vol.Optional("zone_id"): cv.string,
            vol.Optional(
                "duration_minutes", default=DEFAULT_BOOST_DURATION_MINUTES
            ): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=MAX_BOOST_DURATION_MINUTES)
            ),
            vol.Optional("temp_offset", default=DEFAULT_BOOST_TEMP_OFFSET): vol.All(
                vol.Coerce(float),
                vol.Range(min=MIN_BOOST_TEMP_OFFSET, max=MAX_BOOST_TEMP_OFFSET),
            ),
            vol.Optional("indefinite", default=False): cv.boolean,
        },
        cv.has_at_least_one_key("entity_id", "zone_id"),
    )
)
SET_HOLIDAY_SCHEMA = vol.Schema(
    vol.All(
        {
            vol.Optional("entity_id"): cv.entity_ids,
            vol.Optional("apartment_id"): cv.string,
            vol.Optional("zone_id"): cv.string,
            vol.Optional("start"): cv.string,
            vol.Optional("end"): cv.string,
            vol.Optional("indefinite", default=False): cv.boolean,
            vol.Optional("clear", default=False): cv.boolean,
        },
        cv.has_at_least_one_key("entity_id", "apartment_id", "zone_id"),
    )
)
SET_WEEKLY_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional("scope", default="apartment"): vol.In(
            ["apartment", "room", "zone"]
        ),
        vol.Optional("apartment_id"): cv.string,
        vol.Optional("zone_id"): cv.string,
        vol.Required("schedule"): dict,
    }
)
TEST_NOTIFICATION_SCHEMA = vol.Schema(
    {
        vol.Required("target_id"): cv.string,
        vol.Optional("category", default=NOTIF_CAT_LIVE_HEATING): vol.In(
            [NOTIF_CAT_LIVE_HEATING, NOTIF_CAT_WARNINGS, NOTIF_CAT_CRITICAL]
        ),
        vol.Optional("dashboard_url"): cv.string,
    }
)


def _parse_holiday_dt(raw: str | None, *, is_end: bool) -> datetime | None:
    """Parse an ISO datetime or YYYY-MM-DD date string into an aware datetime."""
    if not raw:
        return None
    val = str(raw).strip()
    parsed_dt = dt_util.parse_datetime(val)
    if parsed_dt is not None:
        if parsed_dt.tzinfo is None:
            return parsed_dt.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return parsed_dt
    parsed_date = dt_util.parse_date(val)
    if parsed_date is not None:
        t = dt_time(23, 59, 59) if is_end else dt_time(0, 0, 0)
        return datetime.combine(parsed_date, t, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    raise vol.Invalid(f"Invalid holiday date/time: {raw}")


def _resolve_holiday_targets(
    hass: HomeAssistant,
    coordinator: ZoneThermCoordinator,
    call: ServiceCall,
) -> list[tuple[str, str]]:
    """Resolve (scope, id) holiday targets from entity_id, apartment_id, and/or zone_id."""
    targets: list[tuple[str, str]] = []
    known_apts = {a[CONF_APARTMENT_ID] for a in coordinator.apartments_config}
    known_zones = {z[CONF_ZONE_ID] for z in coordinator.zones_config}

    if raw_aid := call.data.get("apartment_id"):
        aid = str(raw_aid).strip()
        if aid and ("apartment", aid) not in targets:
            targets.append(("apartment", aid))
    if raw_zid := call.data.get("zone_id"):
        zid = str(raw_zid).strip()
        if zid and ("zone", zid) not in targets:
            targets.append(("zone", zid))

    if entity_ids := call.data.get("entity_id"):
        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        for eid in cv.ensure_list(entity_ids):
            matched: tuple[str, str] | None = None
            ent_entry = ent_reg.async_get(eid)
            if ent_entry is not None and ent_entry.device_id:
                dev_entry = dev_reg.async_get(ent_entry.device_id)
                if dev_entry is not None:
                    for ident_domain, ident_val in dev_entry.identifiers:
                        if ident_domain == DOMAIN and "_apt_" in ident_val:
                            aid = ident_val.split("_apt_", 1)[1]
                            if aid in known_apts:
                                matched = ("apartment", aid)
                                break
                        if ident_domain == DOMAIN and "_zone_" in ident_val:
                            zid = ident_val.split("_zone_", 1)[1]
                            if zid in known_zones:
                                matched = ("zone", zid)
                                break
            if matched is None:
                for zid in sorted(known_zones, key=len, reverse=True):
                    if f"zonetherm_{zid}_" in eid:
                        matched = ("zone", zid)
                        break
            if matched is None:
                for aid in sorted(known_apts, key=len, reverse=True):
                    if f"zonetherm_{aid}_" in eid:
                        matched = ("apartment", aid)
                        break
            if matched and matched not in targets:
                targets.append(matched)

    return targets


def _resolve_boost_zone_ids(
    hass: HomeAssistant,
    coordinator: ZoneThermCoordinator,
    call: ServiceCall,
) -> list[str]:
    """Resolve target zone IDs from service call entity_id and/or zone_id."""
    resolved: list[str] = []
    known_zones = {z[CONF_ZONE_ID] for z in coordinator.zones_config}

    if raw_zid := call.data.get("zone_id"):
        zid = str(raw_zid).strip()
        if zid and zid not in resolved:
            resolved.append(zid)

    if entity_ids := call.data.get("entity_id"):
        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        for eid in cv.ensure_list(entity_ids):
            matched_zid: str | None = None
            ent_entry = ent_reg.async_get(eid)
            if ent_entry is not None and ent_entry.device_id:
                dev_entry = dev_reg.async_get(ent_entry.device_id)
                if dev_entry is not None:
                    for ident_domain, ident_val in dev_entry.identifiers:
                        if ident_domain == DOMAIN and "_zone_" in ident_val:
                            candidate = ident_val.split("_zone_", 1)[1]
                            if candidate in known_zones:
                                matched_zid = candidate
                                break
            if matched_zid is None and eid.startswith(
                (
                    "sensor.zonetherm_",
                    "button.zonetherm_",
                    "binary_sensor.zonetherm_",
                    "number.zonetherm_",
                )
            ):
                for zid in sorted(known_zones, key=len, reverse=True):
                    if f"zonetherm_{zid}_" in eid:
                        matched_zid = zid
                        break
            if matched_zid and matched_zid not in resolved:
                resolved.append(matched_zid)

    return resolved


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the ZoneTherm component, services, and frontend cards."""
    await async_register_frontend(hass)

    if not hass.services.has_service(DOMAIN, SERVICE_SET_SIMULATED_TIME):

        async def _handle_set_simulated_time(call: ServiceCall) -> None:
            domain_data = hass.data.get(DOMAIN, {})
            coordinator: ZoneThermCoordinator | None = domain_data.get(
                "coordinator"
            )
            if coordinator is None:
                return
            mode = call.data.get("mode")
            hour = call.data.get("hour")
            if mode == "auto":
                coordinator.simulated_hour = None
            elif hour is not None:
                coordinator.simulated_hour = int(hour)
            elif mode == "night":
                coordinator.simulated_hour = NIGHT_START_HOUR
            elif mode == "day":
                coordinator.simulated_hour = 12
            else:
                coordinator.simulated_hour = None
            await coordinator.async_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_SIMULATED_TIME,
            _handle_set_simulated_time,
            schema=SET_SIMULATED_TIME_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_BOOST_ZONE):

        async def _handle_boost_zone(call: ServiceCall) -> None:
            domain_data = hass.data.get(DOMAIN, {})
            coordinator: ZoneThermCoordinator | None = domain_data.get(
                "coordinator"
            )
            if coordinator is None:
                return
            zone_ids = _resolve_boost_zone_ids(hass, coordinator, call)
            duration = int(call.data["duration_minutes"])
            offset = float(call.data["temp_offset"])
            indefinite = bool(call.data.get("indefinite", False))
            for zid in zone_ids:
                await coordinator.async_activate_boost(
                    zid,
                    duration_minutes=duration,
                    temp_offset=offset,
                    indefinite=indefinite,
                )

        hass.services.async_register(
            DOMAIN,
            SERVICE_BOOST_ZONE,
            _handle_boost_zone,
            schema=BOOST_ZONE_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SET_HOLIDAY):

        async def _handle_set_holiday(call: ServiceCall) -> None:
            domain_data = hass.data.get(DOMAIN, {})
            coordinator: ZoneThermCoordinator | None = domain_data.get(
                "coordinator"
            )
            if coordinator is None:
                return
            targets = _resolve_holiday_targets(hass, coordinator, call)
            clear = bool(call.data.get("clear", False))
            indefinite = bool(call.data.get("indefinite", False))
            start_dt = _parse_holiday_dt(call.data.get("start"), is_end=False)
            end_dt = _parse_holiday_dt(call.data.get("end"), is_end=True)

            for scope, target_id in targets:
                if clear:
                    await coordinator.async_set_holiday(
                        scope, target_id, clear=True
                    )
                elif indefinite:
                    await coordinator.async_set_holiday(
                        scope, target_id, active=True
                    )
                else:
                    await coordinator.async_set_holiday(
                        scope,
                        target_id,
                        active=True if (start_dt is None and end_dt is None) else None,
                        start=start_dt,
                        end=end_dt,
                    )

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_HOLIDAY,
            _handle_set_holiday,
            schema=SET_HOLIDAY_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SET_WEEKLY_SCHEDULE):

        async def _handle_set_weekly_schedule(call: ServiceCall) -> None:
            domain_data = hass.data.get(DOMAIN, {})
            coordinator: ZoneThermCoordinator | None = domain_data.get(
                "coordinator"
            )
            if coordinator is None:
                return
            scope = str(call.data.get("scope", "apartment"))
            target_id = call.data.get("zone_id") or call.data.get("apartment_id")
            if scope == "apartment" and not target_id:
                raise vol.Invalid("apartment_id is required for apartment scope")
            if scope in ("room", "zone") and not target_id:
                raise vol.Invalid("zone_id is required for room scope")
            try:
                await coordinator.async_set_weekly_schedule(
                    scope,
                    str(target_id) if target_id else None,
                    dict(call.data["schedule"]),
                )
            except ValueError as err:
                raise vol.Invalid(str(err)) from err

        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_WEEKLY_SCHEDULE,
            _handle_set_weekly_schedule,
            schema=SET_WEEKLY_SCHEDULE_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_TEST_NOTIFICATION):

        async def _handle_test_notification(call: ServiceCall) -> None:
            domain_data = hass.data.get(DOMAIN, {})
            coordinator: ZoneThermCoordinator | None = domain_data.get(
                "coordinator"
            )
            if coordinator is None:
                return
            await coordinator.async_send_test_notification(
                target_id=str(call.data["target_id"]),
                category=str(call.data.get("category", NOTIF_CAT_LIVE_HEATING)),
                dashboard_url=call.data.get("dashboard_url"),
            )

        hass.services.async_register(
            DOMAIN,
            SERVICE_TEST_NOTIFICATION,
            _handle_test_notification,
            schema=TEST_NOTIFICATION_SCHEMA,
        )

    return True


async def async_migrate_entry(
    hass: HomeAssistant, config_entry: ZoneThermConfigEntry
) -> bool:
    """Migrate v1->v2 (subentries) and v2->v3 (apartment-first schedules, no externals)."""
    if config_entry.version == 1:
        legacy_zones = list(config_entry.options.get(CONF_ZONES, []))
        existing_subentry_ids = {
            sub.data.get(CONF_ZONE_ID)
            for sub in config_entry.subentries.values()
            if sub.subentry_type == SUBENTRY_TYPE_ROOM
        }
        for zone in legacy_zones:
            zone_id = zone.get(CONF_ZONE_ID)
            if zone_id in existing_subentry_ids:
                continue
            hass.config_entries.async_add_subentry(
                config_entry,
                ConfigSubentry(
                    data=dict(zone),
                    subentry_type=SUBENTRY_TYPE_ROOM,
                    title=zone.get(CONF_ZONE_NAME, zone_id or "Room"),
                    unique_id=zone_id,
                ),
            )

        new_options = dict(config_entry.options)
        new_options.pop(CONF_ZONES, None)
        hass.config_entries.async_update_entry(
            config_entry, options=new_options, version=2
        )

    if config_entry.version == 2:
        entry_type = config_entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
        new_data = dict(config_entry.data)
        if entry_type == ENTRY_TYPE_GLOBAL:
            house_sched = (
                new_data[CONF_WEEKLY_SCHEDULE]
                if new_data.get("schedule_mode") == "house"
                and CONF_WEEKLY_SCHEDULE in new_data
                else None
            )
            if house_sched is not None:
                for other in hass.config_entries.async_entries(DOMAIN):
                    if (
                        other.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
                        and CONF_WEEKLY_SCHEDULE not in other.data
                    ):
                        other_data = dict(other.data)
                        other_data[CONF_WEEKLY_SCHEDULE] = house_sched
                        hass.config_entries.async_update_entry(other, data=other_data)
            apt_sched_was_room = False
            new_data.pop("schedule_mode", None)
            new_data.pop("mode_entity", None)
            new_data.pop(CONF_WEEKLY_SCHEDULE, None)
        elif entry_type == ENTRY_TYPE_APARTMENT:
            house_sched = None
            apt_sched_was_room = new_data.pop("apartment_schedule_mode", None) == "room"
        else:
            house_sched = None
            apt_sched_was_room = False

        for sub in list(config_entry.subentries.values()):
            if sub.subentry_type != SUBENTRY_TYPE_ROOM:
                continue
            sub_data = dict(sub.data)
            has_apt = entry_type == ENTRY_TYPE_APARTMENT or bool(
                sub_data.get(CONF_APARTMENT_ID)
            )
            old_tcm = sub_data.get(CONF_TEMP_CONTROL_MODE)
            if old_tcm == "custom" or (old_tcm is None and not has_apt):
                sub_data[CONF_TEMP_CONTROL_MODE] = TEMP_CONTROL_ROOM
            elif old_tcm is None:
                sub_data[CONF_TEMP_CONTROL_MODE] = TEMP_CONTROL_APARTMENT
            if CONF_ROOM_SCHEDULE_MODE not in sub_data:
                sub_data[CONF_ROOM_SCHEDULE_MODE] = (
                    ROOM_SCHEDULE_ROOM
                    if (not has_apt or apt_sched_was_room)
                    else ROOM_SCHEDULE_APARTMENT
                )
            if (
                house_sched is not None
                and entry_type == ENTRY_TYPE_GLOBAL
                and CONF_WEEKLY_SCHEDULE not in sub_data
            ):
                sub_data[CONF_WEEKLY_SCHEDULE] = house_sched
            sub_data.pop("external_schedule_entity", None)
            sub_data.pop("comfort_temp_entity", None)
            sub_data.pop("eco_temp_entity", None)
            hass.config_entries.async_update_subentry(
                config_entry, sub, data=sub_data
            )

        hass.config_entries.async_update_entry(
            config_entry, data=new_data, version=3
        )

    return True


def _cleanup_stale_registry_entries(
    hass: HomeAssistant, entry: ZoneThermConfigEntry
) -> None:
    """Remove entities and devices belonging to this entry that are no longer configured."""
    entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
    valid_unique_ids: set[str] = set()
    valid_device_identifiers: set[tuple[str, str]] = set()

    if entry_type == ENTRY_TYPE_APARTMENT:
        apt_id = entry.data[CONF_APARTMENT_ID]
        valid_unique_ids.update(
            {
                f"{entry.entry_id}_apt_{apt_id}_comfort_temp",
                f"{entry.entry_id}_apt_{apt_id}_eco_temp",
                f"{entry.entry_id}_apt_{apt_id}_holiday",
            }
        )
        valid_device_identifiers.add((DOMAIN, f"{entry.entry_id}_apt_{apt_id}"))
    else:
        valid_unique_ids.update(
            {
                f"{entry.entry_id}_dry_run",
                f"{entry.entry_id}_delta_on",
                f"{entry.entry_id}_delta_off",
                f"{entry.entry_id}_rooms_threshold",
            }
        )
        if entry.data.get(CONF_SEASON_MODE) == SEASON_MODE_BUILTIN:
            valid_unique_ids.add(f"{entry.entry_id}_heating_season")
        valid_device_identifiers.add((DOMAIN, entry.entry_id))

        for apt in entry.options.get(CONF_APARTMENTS, []):
            apt_id = apt[CONF_APARTMENT_ID]
            valid_unique_ids.update(
                {
                    f"{entry.entry_id}_apt_{apt_id}_comfort_temp",
                    f"{entry.entry_id}_apt_{apt_id}_eco_temp",
                    f"{entry.entry_id}_apt_{apt_id}_holiday",
                }
            )
            valid_device_identifiers.add(
                (DOMAIN, f"{entry.entry_id}_apt_{apt_id}")
            )

    for zone in get_entry_zones(entry):
        zone_id = zone[CONF_ZONE_ID]
        valid_unique_ids.update(
            {
                f"{entry.entry_id}_{zone_id}_virtual_valve",
                f"{entry.entry_id}_{zone_id}_predicted_morning_temp",
                f"{entry.entry_id}_{zone_id}_target_temp",
                f"{entry.entry_id}_{zone_id}_coefficient",
                f"{entry.entry_id}_{zone_id}_night_loss_rate",
                f"{entry.entry_id}_{zone_id}_maintenance_valve_position",
                f"{entry.entry_id}_{zone_id}_hungry",
                f"{entry.entry_id}_{zone_id}_boost",
                f"{entry.entry_id}_{zone_id}_holiday",
            }
        )
        if (
            zone.get(CONF_TEMP_CONTROL_MODE) == TEMP_CONTROL_ROOM
            or (
                not zone.get(CONF_APARTMENT_ID)
                and zone.get(CONF_TEMP_CONTROL_MODE) != TEMP_CONTROL_APARTMENT
            )
        ):
            valid_unique_ids.update(
                {
                    f"{entry.entry_id}_{zone_id}_comfort_temp",
                    f"{entry.entry_id}_{zone_id}_eco_temp",
                }
            )
        valid_device_identifiers.add((DOMAIN, f"{entry.entry_id}_zone_{zone_id}"))

    ent_reg = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(
        ent_reg, entry.entry_id
    ):
        if entity_entry.unique_id not in valid_unique_ids:
            ent_reg.async_remove(entity_entry.entity_id)

    dev_reg = dr.async_get(hass)
    for device_entry in dr.async_entries_for_config_entry(
        dev_reg, entry.entry_id
    ):
        if not (device_entry.identifiers & valid_device_identifiers):
            dev_reg.async_remove_device(device_entry.id)


async def async_setup_entry(
    hass: HomeAssistant, entry: ZoneThermConfigEntry
) -> bool:
    """Set up a global or apartment ZoneTherm config entry sharing one hub coordinator."""
    _cleanup_stale_registry_entries(hass, entry)

    domain_data = hass.data.setdefault(DOMAIN, {})
    active_entries: set[str] = domain_data.setdefault("active_entries", set())
    coordinator: ZoneThermCoordinator | None = domain_data.get("coordinator")

    if coordinator is None:
        coordinator = ZoneThermCoordinator(hass)
        domain_data["coordinator"] = coordinator
        await coordinator.async_setup()
        await coordinator.async_config_entry_first_refresh()
    else:
        coordinator.sync_config_defaults()
        await coordinator.async_reload_listeners()

    entry.runtime_data = coordinator
    active_entries.add(entry.entry_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.async_refresh()
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ZoneThermConfigEntry
) -> bool:
    """Unload a ZoneTherm config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        domain_data = hass.data.get(DOMAIN, {})
        active_entries: set[str] = domain_data.get("active_entries", set())
        active_entries.discard(entry.entry_id)
        coordinator: ZoneThermCoordinator | None = domain_data.get("coordinator")
        if coordinator is not None:
            if not active_entries:
                coordinator.async_shutdown()
                domain_data.pop("coordinator", None)
            else:
                coordinator.sync_config_defaults()
                await coordinator.async_reload_listeners()
                hass.async_create_task(coordinator.async_refresh())
    return unload_ok


async def async_reload_entry(
    hass: HomeAssistant, entry: ZoneThermConfigEntry
) -> None:
    """Reload config entry when its options, apartments, or room subentries change."""
    domain_data = hass.data.get(DOMAIN, {})
    suppress: dict[str, int] = domain_data.setdefault(
        "suppress_reload_entries", {}
    )
    count = suppress.get(entry.entry_id, 0)
    if count > 0:
        if count == 1:
            suppress.pop(entry.entry_id, None)
        else:
            suppress[entry.entry_id] = count - 1
        return
    await hass.config_entries.async_reload(entry.entry_id)
