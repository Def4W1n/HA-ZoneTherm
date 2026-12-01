"""Config flow, subentry flow, and options flow for ZoneTherm."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    IconSelector,
    IconSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)
from homeassistant.util import slugify

from .const import (
    APT_SCHEDULE_APARTMENT,
    APT_SCHEDULE_ROOM,
    BOILER_RELAY_FAILSAFE,
    BOILER_RELAY_STANDARD,
    CONF_ADD_ANOTHER,
    CONF_ANTI_FREEZE_ENABLED,
    CONF_ANTI_FREEZE_TEMP,
    CONF_ANTI_SEIZE_ENABLED,
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_APARTMENT_SCHEDULE_MODE,
    CONF_AUTO_LEARN_ENABLED,
    CONF_BATTERY_ENTITY,
    CONF_BATTERY_ENTITY_2,
    CONF_BOILER_COOLDOWN_MINUTES,
    CONF_BOILER_ENTITY,
    CONF_BOILER_HEARTBEAT_MINUTES,
    CONF_BOILER_RELAY_MODE,
    CONF_CHART_URL,
    CONF_COMFORT_TARGET,
    CONF_COMFORT_TEMP_ENTITY,
    CONF_DAY_OVERHEAT_OFFSET,
    CONF_DELTA_OFF,
    CONF_DELTA_ON,
    CONF_DRY_RUN,
    CONF_ECO_TARGET,
    CONF_ECO_TEMP_ENTITY,
    CONF_ENTRY_TYPE,
    CONF_EXTERNAL_SCHEDULE_ENTITY,
    CONF_FULL_OPEN_DEMAND,
    CONF_HEATING_COEFFICIENT,
    CONF_ICON,
    CONF_MAINTENANCE_VALVE_POSITION,
    CONF_MIN_BOILER_OFF_MINUTES,
    CONF_MIN_BOILER_RUN_MINUTES,
    CONF_MIN_TOTAL_VALVE_OPEN,
    CONF_MODE_ENTITY,
    CONF_NIGHT_END,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_LOSS_RATE,
    CONF_NIGHT_OVERHEAT_OFFSET,
    CONF_NIGHT_START,
    CONF_NOTIFICATION_SETTINGS,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_POST_VENTILATION_DELAY,
    CONF_PRIMARY_VALVE,
    CONF_ROOMS_THRESHOLD,
    CONF_SCHEDULE_MODE,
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
    DEFAULT_APARTMENT_ICON,
    DEFAULT_AUTO_LEARN_ENABLED,
    DEFAULT_BOILER_COOLDOWN_MINUTES,
    DEFAULT_BOILER_HEARTBEAT_MINUTES,
    DEFAULT_BOILER_RELAY_MODE,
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
    DEFAULT_NOTIFICATION_DASHBOARD_URL,
    DEFAULT_POST_VENTILATION_DELAY,
    DEFAULT_ROOM_ICON,
    DEFAULT_ROOMS_THRESHOLD,
    DEFAULT_SEASON_MODE,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VENTILATION_MODE,
    DEFAULT_VENTILATION_TEMP_DROP,
    DOMAIN,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MAX_ANTI_FREEZE_TEMP,
    MAX_BOILER_COOLDOWN_MINUTES,
    MAX_BOILER_HEARTBEAT_MINUTES,
    MAX_COEFFICIENT,
    MAX_DAY_OVERHEAT_OFFSET,
    MAX_DELTA,
    MAX_FULL_OPEN_DEMAND,
    MAX_MAINTENANCE_VALVE_POSITION,
    MAX_MIN_BOILER_OFF_MINUTES,
    MAX_MIN_BOILER_RUN_MINUTES,
    MAX_MIN_TOTAL_VALVE_OPEN,
    MAX_NIGHT_LOSS_RATE,
    MAX_NIGHT_OVERHEAT_OFFSET,
    MAX_POST_VENTILATION_DELAY,
    MAX_ROOMS_THRESHOLD,
    MAX_UPDATE_INTERVAL,
    MAX_VENTILATION_TEMP_DROP,
    MIN_ANTI_FREEZE_TEMP,
    MIN_BOILER_COOLDOWN_MINUTES,
    MIN_BOILER_HEARTBEAT_MINUTES,
    MIN_COEFFICIENT,
    MIN_DAY_OVERHEAT_OFFSET,
    MIN_DELTA,
    MIN_FULL_OPEN_DEMAND,
    MIN_MAINTENANCE_VALVE_POSITION,
    MIN_NIGHT_LOSS_RATE,
    MIN_NIGHT_OVERHEAT_OFFSET,
    MIN_POST_VENTILATION_DELAY,
    MIN_ROOMS_THRESHOLD,
    MIN_UPDATE_INTERVAL,
    MIN_VENTILATION_TEMP_DROP,
    NOTIF_CAT_CRITICAL,
    NOTIF_CAT_LIVE_HEATING,
    NOTIF_CAT_WARNINGS,
    NOTIF_SCOPE_APARTMENT,
    NOTIF_SCOPE_HOUSE,
    ROOM_PRESETS,
    SCHEDULE_MODE_APARTMENT,
    SCHEDULE_MODE_EXTERNAL,
    SCHEDULE_MODE_HOUSE,
    SEASON_MODE_BUILTIN,
    SEASON_MODE_EXTERNAL,
    SECTION_ANTI_SEIZE_FREEZE,
    SECTION_APARTMENT_GENERAL,
    SECTION_APARTMENT_SCHEDULE,
    SECTION_BOILER_CONTROL,
    SECTION_HARDWARE_PROTECTION,
    SECTION_HEATING_SEASON,
    SECTION_NIGHT_PROTECTION,
    SECTION_NOTIFICATIONS,
    SECTION_REGULATION_CYCLE,
    SECTION_ROOM_HARDWARE,
    SECTION_SCHEDULE_CONFIG,
    SECTION_SYSTEM_ENTITIES,
    SECTION_THERMAL_MODEL,
    SECTION_THERMAL_NIGHT,
    SECTION_VENTILATION_DEFAULTS,
    SECTION_VENTILATION_UI,
    SECTION_WEATHER_OUTDOOR,
    SECTION_WEEKLY_SCHEDULE,
    STEP_ANTI_FREEZE_TEMP,
    STEP_COEFFICIENT,
    STEP_DAY_OVERHEAT_OFFSET,
    STEP_DELTA,
    STEP_FULL_OPEN_DEMAND,
    STEP_MAINTENANCE_VALVE_POSITION,
    STEP_MIN_TOTAL_VALVE_OPEN,
    STEP_NIGHT_LOSS_RATE,
    STEP_NIGHT_OVERHEAT_OFFSET,
    STEP_POST_VENTILATION_DELAY,
    STEP_UPDATE_INTERVAL,
    STEP_VENTILATION_TEMP_DROP,
    SUBENTRY_TYPE_ROOM,
    TEMP_CONTROL_APARTMENT,
    TEMP_CONTROL_CUSTOM,
    TEMP_CONTROL_ROOM,
    VENTILATION_MODE_OFF,
    VENTILATION_MODE_TEMP_DROP,
    VENTILATION_MODE_WINDOW_SENSOR,
)
from .notifications import (
    discover_notification_targets,
    normalize_notification_settings,
)
from .schedule import (
    DEFAULT_WEEKLY_SCHEDULE,
    WEEKDAY_KEYS,
    default_weekly_schedule,
    format_day_ranges,
    normalize_weekly_schedule,
    parse_day_ranges,
)


_GLOBAL_SECTION_KEYS: dict[str, tuple[str, ...]] = {
    SECTION_SYSTEM_ENTITIES: (
        CONF_BOILER_ENTITY,
        CONF_BOILER_RELAY_MODE,
        CONF_BOILER_HEARTBEAT_MINUTES,
        CONF_DRY_RUN,
    ),
    SECTION_HEATING_SEASON: (
        CONF_SEASON_MODE,
        CONF_SEASON_ENTITY,
    ),
    SECTION_SCHEDULE_CONFIG: (
        CONF_SCHEDULE_MODE,
    ),
    SECTION_WEATHER_OUTDOOR: (
        CONF_WEATHER_ENTITY,
        CONF_OUTDOOR_TEMP_ENTITY,
    ),
    SECTION_REGULATION_CYCLE: (
        CONF_UPDATE_INTERVAL,
    ),
    SECTION_THERMAL_MODEL: (
        CONF_AUTO_LEARN_ENABLED,
        CONF_MAINTENANCE_VALVE_POSITION,
        CONF_DAY_OVERHEAT_OFFSET,
        CONF_FULL_OPEN_DEMAND,
    ),
    SECTION_VENTILATION_DEFAULTS: (
        CONF_VENTILATION_TEMP_DROP,
        CONF_POST_VENTILATION_DELAY,
    ),
    SECTION_BOILER_CONTROL: (
        CONF_DELTA_ON,
        CONF_DELTA_OFF,
        CONF_ROOMS_THRESHOLD,
    ),
    SECTION_HARDWARE_PROTECTION: (
        CONF_MIN_BOILER_RUN_MINUTES,
        CONF_MIN_BOILER_OFF_MINUTES,
        CONF_BOILER_COOLDOWN_MINUTES,
        CONF_MIN_TOTAL_VALVE_OPEN,
    ),
    SECTION_NIGHT_PROTECTION: (
        CONF_NIGHT_OVERHEAT_OFFSET,
    ),
    SECTION_ANTI_SEIZE_FREEZE: (
        CONF_ANTI_SEIZE_ENABLED,
        CONF_ANTI_FREEZE_ENABLED,
        CONF_ANTI_FREEZE_TEMP,
    ),
}

_APARTMENT_SECTION_KEYS: dict[str, tuple[str, ...]] = {
    SECTION_APARTMENT_GENERAL: (
        CONF_APARTMENT_NAME,
        CONF_ICON,
        CONF_COMFORT_TARGET,
        CONF_ECO_TARGET,
    ),
    SECTION_APARTMENT_SCHEDULE: (
        CONF_APARTMENT_SCHEDULE_MODE,
        CONF_NIGHT_START,
        CONF_NIGHT_END,
    ),
}

_ROOM_SECTION_KEYS: dict[str, tuple[str, ...]] = {
    SECTION_ROOM_HARDWARE: (
        CONF_ZONE_NAME,
        CONF_ICON,
        CONF_TEMP_ENTITY,
        CONF_TEMP_BATTERY_ENTITY,
        CONF_PRIMARY_VALVE,
        CONF_BATTERY_ENTITY,
        CONF_SECONDARY_VALVE,
        CONF_BATTERY_ENTITY_2,
        CONF_TEMP_CONTROL_MODE,
        CONF_EXTERNAL_SCHEDULE_ENTITY,
    ),
    SECTION_THERMAL_NIGHT: (
        CONF_HEATING_COEFFICIENT,
        CONF_NIGHT_LOSS_RATE,
        CONF_NIGHT_LOCK_ENABLED,
    ),
    SECTION_VENTILATION_UI: (
        CONF_VENTILATION_MODE,
        CONF_WINDOW_SENSORS,
        CONF_CHART_URL,
    ),
}


def _flatten_sections(
    user_input: Mapping[str, Any],
    section_map: Mapping[str, tuple[str, ...]],
) -> dict[str, Any]:
    """Flatten section dictionaries back into top-level flat config keys."""
    flat: dict[str, Any] = {}
    for key, value in user_input.items():
        if key in section_map and isinstance(value, Mapping):
            flat.update(value)
        else:
            flat[key] = value
    return flat


def _weekly_schedule_section(*, collapsed: bool = True) -> section:
    """Build collapsible weekly Comfort time-range section for mon..sun."""
    return section(
        vol.Schema(
            {
                vol.Optional(
                    day,
                    default=format_day_ranges(DEFAULT_WEEKLY_SCHEDULE[day]),
                ): TextSelector()
                for day in WEEKDAY_KEYS
            }
        ),
        SectionConfig(collapsed=collapsed),
    )


def _extract_weekly_schedule(
    section_input: Mapping[str, Any] | None,
) -> tuple[dict[str, list[str]] | None, dict[str, str]]:
    """Validate and normalize weekday ranges from SECTION_WEEKLY_SCHEDULE."""
    if not isinstance(section_input, Mapping):
        return None, {}
    parsed: dict[str, list[str]] = {}
    for day in WEEKDAY_KEYS:
        try:
            parsed[day] = parse_day_ranges(section_input.get(day))
        except ValueError:
            return None, {"base": "invalid_schedule_format"}
    return parsed, {}


def _to_section_values(
    data: Mapping[str, Any],
    section_map: Mapping[str, tuple[str, ...]],
    *,
    include_weekly_schedule: bool = False,
) -> dict[str, dict[str, Any]]:
    """Group stored flat config keys into flow sections for suggested values."""
    grouped = {
        section_key: {key: data[key] for key in keys if key in data}
        for section_key, keys in section_map.items()
    }
    if include_weekly_schedule:
        sched = normalize_weekly_schedule(data.get(CONF_WEEKLY_SCHEDULE))
        grouped[SECTION_WEEKLY_SCHEDULE] = {
            day: format_day_ranges(sched[day]) for day in WEEKDAY_KEYS
        }
    return grouped


def _needs_global_details(global_data: Mapping[str, Any]) -> bool:
    """Return True if conditional Step 1b (house weekly schedule or external mode_entity) is needed."""
    return bool(
        global_data.get(CONF_SCHEDULE_MODE)
        in (SCHEDULE_MODE_HOUSE, SCHEDULE_MODE_EXTERNAL)
    )


def _global_schema(*, include_notification_controls: bool = False) -> vol.Schema:
    """Build categorized Step 1 schema for global hub and options flow."""
    fields: dict[Any, Any] = {
        vol.Required(SECTION_SYSTEM_ENTITIES): section(
            vol.Schema(
                {
                    vol.Required(CONF_BOILER_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="switch")
                    ),
                    vol.Optional(
                        CONF_BOILER_RELAY_MODE,
                        default=DEFAULT_BOILER_RELAY_MODE,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                BOILER_RELAY_STANDARD,
                                BOILER_RELAY_FAILSAFE,
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="boiler_relay_mode",
                        )
                    ),
                    vol.Optional(
                        CONF_BOILER_HEARTBEAT_MINUTES,
                        default=DEFAULT_BOILER_HEARTBEAT_MINUTES,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_BOILER_HEARTBEAT_MINUTES,
                            max=MAX_BOILER_HEARTBEAT_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(CONF_DRY_RUN, default=DEFAULT_DRY_RUN): BooleanSelector(),
                }
            ),
            SectionConfig(collapsed=False),
        ),
        vol.Required(SECTION_HEATING_SEASON): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_SEASON_MODE, default=DEFAULT_SEASON_MODE
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SEASON_MODE_BUILTIN,
                                SEASON_MODE_EXTERNAL,
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="season_mode",
                        )
                    ),
                    vol.Optional(CONF_SEASON_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="input_boolean")
                    ),
                }
            ),
            SectionConfig(collapsed=False),
        ),
        vol.Required(SECTION_SCHEDULE_CONFIG): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_SCHEDULE_MODE, default=SCHEDULE_MODE_HOUSE
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SCHEDULE_MODE_HOUSE,
                                SCHEDULE_MODE_APARTMENT,
                                SCHEDULE_MODE_EXTERNAL,
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="schedule_mode",
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=False),
        ),
        vol.Required(SECTION_WEATHER_OUTDOOR): section(
            vol.Schema(
                {
                    vol.Optional(CONF_WEATHER_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="weather")
                    ),
                    vol.Optional(CONF_OUTDOOR_TEMP_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="sensor")
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Required(SECTION_REGULATION_CYCLE): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_UPDATE_INTERVAL,
                            max=MAX_UPDATE_INTERVAL,
                            step=STEP_UPDATE_INTERVAL,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Required(SECTION_THERMAL_MODEL): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_AUTO_LEARN_ENABLED,
                        default=DEFAULT_AUTO_LEARN_ENABLED,
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_MAINTENANCE_VALVE_POSITION,
                        default=DEFAULT_MAINTENANCE_VALVE_POSITION,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_MAINTENANCE_VALVE_POSITION,
                            max=MAX_MAINTENANCE_VALVE_POSITION,
                            step=STEP_MAINTENANCE_VALVE_POSITION,
                            unit_of_measurement="%",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_DAY_OVERHEAT_OFFSET,
                        default=DEFAULT_DAY_OVERHEAT_OFFSET,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_DAY_OVERHEAT_OFFSET,
                            max=MAX_DAY_OVERHEAT_OFFSET,
                            step=STEP_DAY_OVERHEAT_OFFSET,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_FULL_OPEN_DEMAND,
                        default=DEFAULT_FULL_OPEN_DEMAND,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_FULL_OPEN_DEMAND,
                            max=MAX_FULL_OPEN_DEMAND,
                            step=STEP_FULL_OPEN_DEMAND,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Required(SECTION_VENTILATION_DEFAULTS): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_VENTILATION_TEMP_DROP,
                        default=DEFAULT_VENTILATION_TEMP_DROP,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_VENTILATION_TEMP_DROP,
                            max=MAX_VENTILATION_TEMP_DROP,
                            step=STEP_VENTILATION_TEMP_DROP,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_POST_VENTILATION_DELAY,
                        default=DEFAULT_POST_VENTILATION_DELAY,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_POST_VENTILATION_DELAY,
                            max=MAX_POST_VENTILATION_DELAY,
                            step=STEP_POST_VENTILATION_DELAY,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Optional(SECTION_BOILER_CONTROL): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_DELTA_ON, default=DEFAULT_DELTA_ON
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_DELTA,
                            max=MAX_DELTA,
                            step=STEP_DELTA,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_DELTA_OFF, default=DEFAULT_DELTA_OFF
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_DELTA,
                            max=MAX_DELTA,
                            step=STEP_DELTA,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_ROOMS_THRESHOLD, default=DEFAULT_ROOMS_THRESHOLD
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_ROOMS_THRESHOLD,
                            max=MAX_ROOMS_THRESHOLD,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Required(SECTION_HARDWARE_PROTECTION): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_MIN_BOILER_RUN_MINUTES,
                        default=DEFAULT_MIN_BOILER_RUN_MINUTES,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=MAX_MIN_BOILER_RUN_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_MIN_BOILER_OFF_MINUTES,
                        default=DEFAULT_MIN_BOILER_OFF_MINUTES,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=MAX_MIN_BOILER_OFF_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_BOILER_COOLDOWN_MINUTES,
                        default=DEFAULT_BOILER_COOLDOWN_MINUTES,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_BOILER_COOLDOWN_MINUTES,
                            max=MAX_BOILER_COOLDOWN_MINUTES,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_MIN_TOTAL_VALVE_OPEN,
                        default=DEFAULT_MIN_TOTAL_VALVE_OPEN,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=MAX_MIN_TOTAL_VALVE_OPEN,
                            step=STEP_MIN_TOTAL_VALVE_OPEN,
                            unit_of_measurement="%",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Optional(SECTION_NIGHT_PROTECTION): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_NIGHT_OVERHEAT_OFFSET,
                        default=DEFAULT_NIGHT_OVERHEAT_OFFSET,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_NIGHT_OVERHEAT_OFFSET,
                            max=MAX_NIGHT_OVERHEAT_OFFSET,
                            step=STEP_NIGHT_OVERHEAT_OFFSET,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
        vol.Required(SECTION_ANTI_SEIZE_FREEZE): section(
            vol.Schema(
                {
                    vol.Optional(
                        CONF_ANTI_SEIZE_ENABLED,
                        default=DEFAULT_ANTI_SEIZE_ENABLED,
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_ANTI_FREEZE_ENABLED,
                        default=DEFAULT_ANTI_FREEZE_ENABLED,
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_ANTI_FREEZE_TEMP,
                        default=DEFAULT_ANTI_FREEZE_TEMP,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_ANTI_FREEZE_TEMP,
                            max=MAX_ANTI_FREEZE_TEMP,
                            step=STEP_ANTI_FREEZE_TEMP,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=True),
        ),
    }
    if include_notification_controls:
        fields[vol.Optional(SECTION_NOTIFICATIONS)] = section(
            vol.Schema(
                {
                    vol.Optional("notif_enabled", default=True): BooleanSelector(),
                    vol.Optional(
                        "notif_scope", default=NOTIF_SCOPE_HOUSE
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[NOTIF_SCOPE_HOUSE, NOTIF_SCOPE_APARTMENT],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="notif_scope",
                        )
                    ),
                    vol.Optional(
                        "notif_dashboard_url",
                        default=DEFAULT_NOTIFICATION_DASHBOARD_URL,
                    ): TextSelector(),
                    vol.Optional(
                        "notif_configure_recipients", default=False
                    ): BooleanSelector(),
                }
            ),
            SectionConfig(collapsed=True),
        )
    else:
        fields[vol.Optional(SECTION_NOTIFICATIONS)] = section(
            vol.Schema({}),
            SectionConfig(collapsed=True),
        )
    return vol.Schema(fields)


def _global_details_schema(global_data: Mapping[str, Any]) -> vol.Schema:
    """Build conditional Step 1b schema for selected schedule mode (house/external)."""
    fields: dict[Any, Any] = {}
    sched_mode = global_data.get(CONF_SCHEDULE_MODE)
    if sched_mode == SCHEDULE_MODE_HOUSE:
        fields[vol.Optional(SECTION_WEEKLY_SCHEDULE)] = _weekly_schedule_section(
            collapsed=False
        )
    elif sched_mode == SCHEDULE_MODE_EXTERNAL:
        fields[vol.Optional(CONF_MODE_ENTITY)] = EntitySelector(
            EntitySelectorConfig(domain="input_select")
        )
    return vol.Schema(fields)


def _normalize_global_data(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten sectioned input and normalize optional entities and numeric bounds."""
    filtered = {k: v for k, v in user_input.items() if k != SECTION_NOTIFICATIONS}
    flat = _flatten_sections(filtered, _GLOBAL_SECTION_KEYS)
    cleaned = _clean_optional_fields(flat)
    for int_key in (
        CONF_UPDATE_INTERVAL,
        CONF_POST_VENTILATION_DELAY,
        CONF_ROOMS_THRESHOLD,
        CONF_MIN_BOILER_RUN_MINUTES,
        CONF_MIN_BOILER_OFF_MINUTES,
        CONF_BOILER_COOLDOWN_MINUTES,
        CONF_MIN_TOTAL_VALVE_OPEN,
        CONF_MAINTENANCE_VALVE_POSITION,
        CONF_BOILER_HEARTBEAT_MINUTES,
    ):
        if int_key in cleaned:
            cleaned[int_key] = int(round(float(cleaned[int_key])))
    for float_key in (
        CONF_VENTILATION_TEMP_DROP,
        CONF_ANTI_FREEZE_TEMP,
        CONF_NIGHT_OVERHEAT_OFFSET,
        CONF_DAY_OVERHEAT_OFFSET,
        CONF_FULL_OPEN_DEMAND,
        CONF_DELTA_ON,
        CONF_DELTA_OFF,
    ):
        if float_key in cleaned:
            cleaned[float_key] = round(float(cleaned[float_key]), 1)
    cleaned[CONF_ENTRY_TYPE] = ENTRY_TYPE_GLOBAL
    return cleaned


def _global_schedule_mode(hass: HomeAssistant) -> str:
    """Read configured schedule_mode from the global config entry."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL) == ENTRY_TYPE_GLOBAL:
            mode = entry.data.get(CONF_SCHEDULE_MODE)
            if mode in (
                SCHEDULE_MODE_HOUSE,
                SCHEDULE_MODE_APARTMENT,
                SCHEDULE_MODE_EXTERNAL,
            ):
                return mode
            return SCHEDULE_MODE_EXTERNAL
    return SCHEDULE_MODE_HOUSE


def _apartment_schema(
    *,
    allow_skip: bool = False,
    schedule_mode: str = SCHEDULE_MODE_HOUSE,
) -> vol.Schema:
    """Build sectioned Step 1 schema for adding or editing an apartment."""
    name_key: Any = (
        vol.Optional(CONF_APARTMENT_NAME)
        if allow_skip
        else vol.Required(CONF_APARTMENT_NAME)
    )
    apt_sched_fields: dict[Any, Any] = {}
    if schedule_mode == SCHEDULE_MODE_APARTMENT:
        apt_sched_fields[
            vol.Required(
                CONF_APARTMENT_SCHEDULE_MODE, default=APT_SCHEDULE_APARTMENT
            )
        ] = SelectSelector(
            SelectSelectorConfig(
                options=[APT_SCHEDULE_APARTMENT, APT_SCHEDULE_ROOM],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="apartment_schedule_mode",
            )
        )
    apt_sched_fields[
        vol.Optional(CONF_NIGHT_START, default=DEFAULT_NIGHT_START)
    ] = TimeSelector()
    apt_sched_fields[
        vol.Optional(CONF_NIGHT_END, default=DEFAULT_NIGHT_END)
    ] = TimeSelector()

    fields: dict[Any, Any] = {
        vol.Required(SECTION_APARTMENT_GENERAL): section(
            vol.Schema(
                {
                    name_key: TextSelector(),
                    vol.Optional(
                        CONF_ICON, default=DEFAULT_APARTMENT_ICON
                    ): IconSelector(
                        IconSelectorConfig(placeholder=DEFAULT_APARTMENT_ICON)
                    ),
                    vol.Required(
                        CONF_COMFORT_TARGET, default=DEFAULT_COMFORT_TARGET
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=5.0,
                            max=35.0,
                            step=0.5,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_ECO_TARGET, default=DEFAULT_ECO_TARGET
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=5.0,
                            max=35.0,
                            step=0.5,
                            unit_of_measurement="°C",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            SectionConfig(collapsed=False),
        ),
        vol.Required(SECTION_APARTMENT_SCHEDULE): section(
            vol.Schema(apt_sched_fields),
            SectionConfig(collapsed=False),
        ),
    }
    if allow_skip:
        fields[vol.Optional(CONF_ADD_ANOTHER, default=False)] = BooleanSelector()
    return vol.Schema(fields)


def _apartment_weekly_schedule_schema() -> vol.Schema:
    """Build Step 2 weekly Comfort/Eco schedule schema for an apartment."""
    return vol.Schema(
        {
            vol.Optional(SECTION_WEEKLY_SCHEDULE): _weekly_schedule_section(
                collapsed=False
            )
        }
    )


def _notification_recipients_schema_and_defaults(
    hass: HomeAssistant,
    settings: Mapping[str, Any],
) -> tuple[vol.Schema, dict[str, list[str]]]:
    """Build multi-select recipient/category schema and defaults for OptionsFlow."""
    norm = normalize_notification_settings(settings)
    discovered = discover_notification_targets(hass)
    target_labels: dict[str, str] = {}
    for target in discovered:
        tid = target["id"]
        dev_names = ", ".join(d["name"] for d in target.get("devices", []))
        target_labels[tid] = (
            f"{target['name']} ({dev_names})" if dev_names else target["name"]
        )

    for rule in norm.get("house_rules", []):
        target_labels.setdefault(rule["target_id"], rule["target_id"])
    for rules in (norm.get("apartment_rules") or {}).values():
        for rule in rules:
            target_labels.setdefault(rule["target_id"], rule["target_id"])

    live_def: list[str] = []
    warn_def: list[str] = []
    crit_def: list[str] = []
    options: list[SelectOptionDict] = []

    if norm["scope"] == NOTIF_SCOPE_APARTMENT:
        apt_map: dict[str, str] = {
            e.data[CONF_APARTMENT_ID]: e.data.get(CONF_APARTMENT_NAME, e.title)
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
            and CONF_APARTMENT_ID in e.data
        }
        for aid in norm.get("apartment_rules") or {}:
            apt_map.setdefault(aid, aid)
        for aid, apt_name in apt_map.items():
            for tid, label in target_labels.items():
                options.append(
                    SelectOptionDict(value=f"{aid}::{tid}", label=f"{apt_name} → {label}")
                )
        for aid, rules in (norm.get("apartment_rules") or {}).items():
            for rule in rules:
                val = f"{aid}::{rule['target_id']}"
                if rule.get(NOTIF_CAT_LIVE_HEATING):
                    live_def.append(val)
                if rule.get(NOTIF_CAT_WARNINGS):
                    warn_def.append(val)
                if rule.get(NOTIF_CAT_CRITICAL):
                    crit_def.append(val)
    else:
        options = [
            SelectOptionDict(value=tid, label=label)
            for tid, label in target_labels.items()
        ]
        for rule in norm.get("house_rules", []):
            tid = rule["target_id"]
            if rule.get(NOTIF_CAT_LIVE_HEATING):
                live_def.append(tid)
            if rule.get(NOTIF_CAT_WARNINGS):
                warn_def.append(tid)
            if rule.get(NOTIF_CAT_CRITICAL):
                crit_def.append(tid)

    selector = SelectSelector(
        SelectSelectorConfig(
            options=options,
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )
    schema = vol.Schema(
        {
            vol.Optional("notif_live_targets", default=live_def): selector,
            vol.Optional("notif_warning_targets", default=warn_def): selector,
            vol.Optional("notif_critical_targets", default=crit_def): selector,
        }
    )
    defaults = {
        "notif_live_targets": live_def,
        "notif_warning_targets": warn_def,
        "notif_critical_targets": crit_def,
    }
    return schema, defaults


def _apply_notification_recipients(
    cur_settings: Mapping[str, Any],
    user_input: Mapping[str, Any],
) -> dict[str, Any]:
    """Merge multi-select recipient selections back into notification_settings."""
    updated = normalize_notification_settings(cur_settings)
    live_vals = set(user_input.get("notif_live_targets") or [])
    warn_vals = set(user_input.get("notif_warning_targets") or [])
    crit_vals = set(user_input.get("notif_critical_targets") or [])

    if updated["scope"] == NOTIF_SCOPE_APARTMENT:
        by_apt: dict[str, dict[str, dict[str, Any]]] = {}
        for cat_key, vals in (
            (NOTIF_CAT_LIVE_HEATING, live_vals),
            (NOTIF_CAT_WARNINGS, warn_vals),
            (NOTIF_CAT_CRITICAL, crit_vals),
        ):
            for val in vals:
                if "::" not in str(val):
                    continue
                aid, tid = str(val).split("::", 1)
                rule = by_apt.setdefault(aid, {}).setdefault(
                    tid,
                    {
                        "target_id": tid,
                        NOTIF_CAT_LIVE_HEATING: False,
                        NOTIF_CAT_WARNINGS: False,
                        NOTIF_CAT_CRITICAL: False,
                    },
                )
                rule[cat_key] = True
        updated["apartment_rules"] = {
            aid: list(rules_map.values()) for aid, rules_map in by_apt.items()
        }
    else:
        by_target: dict[str, dict[str, Any]] = {}
        for cat_key, vals in (
            (NOTIF_CAT_LIVE_HEATING, live_vals),
            (NOTIF_CAT_WARNINGS, warn_vals),
            (NOTIF_CAT_CRITICAL, crit_vals),
        ):
            for tid in vals:
                rule = by_target.setdefault(
                    str(tid),
                    {
                        "target_id": str(tid),
                        NOTIF_CAT_LIVE_HEATING: False,
                        NOTIF_CAT_WARNINGS: False,
                        NOTIF_CAT_CRITICAL: False,
                    },
                )
                rule[cat_key] = True
        updated["house_rules"] = list(by_target.values())

    return normalize_notification_settings(updated)


def _global_auto_learn(hass: Any) -> bool:
    """Read configured auto_learn_enabled from the global config entry."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL) == ENTRY_TYPE_GLOBAL:
            return bool(
                entry.data.get(CONF_AUTO_LEARN_ENABLED, DEFAULT_AUTO_LEARN_ENABLED)
            )
    return DEFAULT_AUTO_LEARN_ENABLED


def _room_base_schema(
    *,
    schedule_mode: str = SCHEDULE_MODE_HOUSE,
    apt_schedule_mode: str = APT_SCHEDULE_APARTMENT,
    apartment_choices: list[tuple[str, str]] | None = None,
    auto_learn: bool = False,
) -> vol.Schema:
    """Build categorized schema for adding or reconfiguring a room."""
    hardware_fields: dict[Any, Any] = {
        vol.Required(CONF_ZONE_NAME): SelectSelector(
            SelectSelectorConfig(
                options=list(ROOM_PRESETS.keys()),
                custom_value=True,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="room_preset",
            )
        ),
        vol.Optional(CONF_ICON): IconSelector(
            IconSelectorConfig(placeholder=DEFAULT_ROOM_ICON)
        ),
        vol.Required(CONF_TEMP_ENTITY): EntitySelector(
            EntitySelectorConfig(domain="sensor")
        ),
        vol.Optional(CONF_TEMP_BATTERY_ENTITY): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="battery")
        ),
        vol.Required(CONF_PRIMARY_VALVE): EntitySelector(
            EntitySelectorConfig(domain="number")
        ),
        vol.Optional(CONF_BATTERY_ENTITY): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="battery")
        ),
        vol.Optional(CONF_SECONDARY_VALVE): EntitySelector(
            EntitySelectorConfig(domain="number")
        ),
        vol.Optional(CONF_BATTERY_ENTITY_2): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="battery")
        ),
        vol.Required(
            CONF_TEMP_CONTROL_MODE,
            default=TEMP_CONTROL_APARTMENT,
        ): SelectSelector(
            SelectSelectorConfig(
                options=[
                    TEMP_CONTROL_APARTMENT,
                    TEMP_CONTROL_ROOM,
                    TEMP_CONTROL_CUSTOM,
                ],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="temp_control_mode",
            )
        ),
    }
    if schedule_mode == SCHEDULE_MODE_EXTERNAL:
        hardware_fields[vol.Optional(CONF_EXTERNAL_SCHEDULE_ENTITY)] = EntitySelector(
            EntitySelectorConfig(
                domain=[
                    "schedule",
                    "calendar",
                    "input_boolean",
                    "binary_sensor",
                    "switch",
                    "input_select",
                ]
            )
        )

    fields: dict[Any, Any] = {}
    if apartment_choices and len(apartment_choices) > 1:
        fields[
            vol.Required(CONF_APARTMENT_ID, default=apartment_choices[0][0])
        ] = SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=aid, label=name)
                    for aid, name in apartment_choices
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    fields[vol.Required(SECTION_ROOM_HARDWARE)] = section(
        vol.Schema(hardware_fields),
        SectionConfig(collapsed=False),
    )
    thermal_fields: dict[Any, Any] = {}
    if not auto_learn:
        thermal_fields[
            vol.Required(
                CONF_HEATING_COEFFICIENT,
                default=DEFAULT_HEATING_COEFFICIENT,
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=MIN_COEFFICIENT,
                max=MAX_COEFFICIENT,
                step=STEP_COEFFICIENT,
                mode=NumberSelectorMode.BOX,
            )
        )
        thermal_fields[
            vol.Required(
                CONF_NIGHT_LOSS_RATE,
                default=DEFAULT_NIGHT_LOSS_RATE,
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=MIN_NIGHT_LOSS_RATE,
                max=MAX_NIGHT_LOSS_RATE,
                step=STEP_NIGHT_LOSS_RATE,
                unit_of_measurement="°C/h",
                mode=NumberSelectorMode.BOX,
            )
        )
    thermal_fields[
        vol.Optional(
            CONF_NIGHT_LOCK_ENABLED,
            default=DEFAULT_NIGHT_LOCK_ENABLED,
        )
    ] = BooleanSelector()
    fields[vol.Required(SECTION_THERMAL_NIGHT)] = section(
        vol.Schema(thermal_fields),
        SectionConfig(collapsed=True),
    )
    fields[vol.Required(SECTION_VENTILATION_UI)] = section(
        vol.Schema(
            {
                vol.Optional(
                    CONF_VENTILATION_MODE,
                    default=DEFAULT_VENTILATION_MODE,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            VENTILATION_MODE_TEMP_DROP,
                            VENTILATION_MODE_WINDOW_SENSOR,
                            VENTILATION_MODE_OFF,
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="ventilation_mode",
                    )
                ),
                vol.Optional(CONF_WINDOW_SENSORS): EntitySelector(
                    EntitySelectorConfig(
                        domain="binary_sensor", multiple=True
                    )
                ),
                vol.Optional(CONF_CHART_URL): TextSelector(),
            }
        ),
        SectionConfig(collapsed=True),
    )
    if schedule_mode == SCHEDULE_MODE_APARTMENT and apt_schedule_mode == APT_SCHEDULE_ROOM:
        fields[vol.Optional(SECTION_WEEKLY_SCHEDULE)] = _weekly_schedule_section()
    return vol.Schema(fields)


def _parse_room_base_input(
    hass: Any,
    user_input: Mapping[str, Any],
    *,
    apt_id: str,
    existing_rooms: Iterable[Mapping[str, Any]],
    is_new: bool,
    existing: Mapping[str, Any],
    schedule_mode: str,
    apt_schedule_mode: str,
    auto_learn: bool,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Parse, validate, and normalize room base step input for subentry and setup wizard."""
    errors: dict[str, str] = {}
    flat = _flatten_sections(user_input, _ROOM_SECTION_KEYS)
    cleaned = _clean_optional_fields(flat)
    room_sched, sched_errors = _extract_weekly_schedule(
        user_input.get(SECTION_WEEKLY_SCHEDULE)
    )
    cleaned.pop(SECTION_WEEKLY_SCHEDULE, None)
    cleaned.pop(CONF_APARTMENT_ID, None)

    raw_zone_name = str(cleaned[CONF_ZONE_NAME]).strip()
    preset_info = ROOM_PRESETS.get(raw_zone_name)
    if preset_info is not None:
        lang = (hass.config.language or "en").lower()
        zone_name = preset_info[1] if lang.startswith("cs") else preset_info[0]
        default_icon = preset_info[2]
    else:
        zone_name = raw_zone_name
        default_icon = DEFAULT_ROOM_ICON

    zone_id = slugify(f"{apt_id}_{zone_name}") if is_new else existing[CONF_ZONE_ID]

    if sched_errors:
        return {}, sched_errors

    for other in existing_rooms:
        other_name = str(other.get(CONF_ZONE_NAME, "")).strip().lower()
        if (is_new and other.get(CONF_ZONE_ID) == zone_id) or (
            other_name == zone_name.lower()
        ):
            errors["base"] = "duplicate_zone_name"
            return {}, errors

    cleaned[CONF_ZONE_ID] = zone_id
    cleaned[CONF_ZONE_NAME] = zone_name
    cleaned[CONF_APARTMENT_ID] = apt_id
    cleaned.setdefault(CONF_ICON, default_icon)
    cleaned.setdefault(CONF_VENTILATION_MODE, DEFAULT_VENTILATION_MODE)
    cleaned.setdefault(CONF_WINDOW_SENSORS, [])
    if (
        schedule_mode != SCHEDULE_MODE_EXTERNAL
        and CONF_EXTERNAL_SCHEDULE_ENTITY in existing
    ):
        cleaned[CONF_EXTERNAL_SCHEDULE_ENTITY] = existing[
            CONF_EXTERNAL_SCHEDULE_ENTITY
        ]
    if (
        schedule_mode == SCHEDULE_MODE_APARTMENT
        and apt_schedule_mode == APT_SCHEDULE_ROOM
    ):
        cleaned[CONF_WEEKLY_SCHEDULE] = (
            room_sched
            if room_sched is not None
            else existing.get(CONF_WEEKLY_SCHEDULE, default_weekly_schedule())
        )
    elif CONF_WEEKLY_SCHEDULE in existing:
        cleaned[CONF_WEEKLY_SCHEDULE] = existing[CONF_WEEKLY_SCHEDULE]
    if auto_learn:
        if is_new:
            cleaned.setdefault(
                CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT
            )
            cleaned.setdefault(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE)
        else:
            cleaned[CONF_HEATING_COEFFICIENT] = existing.get(
                CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT
            )
            cleaned[CONF_NIGHT_LOSS_RATE] = existing.get(
                CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE
            )
    return cleaned, {}


def _zone_room_temps_schema() -> vol.Schema:
    """Build schema for built-in room comfort/eco target defaults."""
    return vol.Schema(
        {
            vol.Required(
                CONF_COMFORT_TARGET, default=DEFAULT_COMFORT_TARGET
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=35.0,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_ECO_TARGET, default=DEFAULT_ECO_TARGET
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=35.0,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _zone_custom_temps_schema() -> vol.Schema:
    """Build schema for custom external helper entities and fallback values."""
    return vol.Schema(
        {
            vol.Optional(CONF_COMFORT_TEMP_ENTITY): EntitySelector(
                EntitySelectorConfig(domain=["input_number", "number"])
            ),
            vol.Required(
                CONF_COMFORT_TARGET, default=DEFAULT_COMFORT_TARGET
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=35.0,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(CONF_ECO_TEMP_ENTITY): EntitySelector(
                EntitySelectorConfig(domain=["input_number", "number"])
            ),
            vol.Required(
                CONF_ECO_TARGET, default=DEFAULT_ECO_TARGET
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=35.0,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _clean_optional_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Remove empty optional string values from user input."""
    return {k: v for k, v in data.items() if v not in (None, "")}


class ZoneThermConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle global setup (first entry) and apartment creation (subsequent entries)."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialize config flow state."""
        self._global_data: dict[str, Any] = {}
        self._apartments: list[dict[str, Any]] = []
        self._apartment_rooms: dict[str, list[dict[str, Any]]] = {}
        self._pending_apartment: dict[str, Any] | None = None
        self._pending_add_another: bool = False
        self._pending_room: dict[str, Any] = {}
        self._single_apartment_mode: bool = False

    def _get_global_entry(self) -> ConfigEntry | None:
        """Return the singleton global ZoneTherm entry if already configured."""
        return next(
            (
                entry
                for entry in self._async_current_entries()
                if entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
                == ENTRY_TYPE_GLOBAL
            ),
            None,
        )

    def _existing_apartment_ids(self) -> set[str]:
        """Return existing apartment IDs across all apartment entries."""
        ids: set[str] = set()
        for entry in self._async_current_entries():
            if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT:
                if apt_id := entry.data.get(CONF_APARTMENT_ID):
                    ids.add(apt_id)
        return ids

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle Step 1 (global hub setup) or adding a new apartment container."""
        if self._get_global_entry() is not None:
            return await self.async_step_add_apartment(user_input)

        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            self._global_data = _normalize_global_data(user_input)
            self._apartments = []
            if _needs_global_details(self._global_data):
                return await self.async_step_global_details()
            return await self.async_step_apartments()

        return self.async_show_form(
            step_id="user",
            data_schema=_global_schema(include_notification_controls=False),
        )

    async def async_step_global_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle conditional Step 1b: house weekly schedule or external mode entity."""
        errors: dict[str, str] = {}
        if user_input is not None:
            sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                merged = dict(self._global_data)
                if val := user_input.get(CONF_MODE_ENTITY):
                    merged[CONF_MODE_ENTITY] = val
                if merged.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_HOUSE:
                    merged[CONF_WEEKLY_SCHEDULE] = (
                        sched if sched is not None else default_weekly_schedule()
                    )
                self._global_data = merged
                return await self.async_step_apartments()

        return self.async_show_form(
            step_id="global_details",
            data_schema=_global_details_schema(self._global_data),
            errors=errors,
        )

    async def async_step_apartments(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle Step 2 during initial setup: create initial apartment containers."""
        errors: dict[str, str] = {}

        schedule_mode = self._global_data.get(CONF_SCHEDULE_MODE, SCHEDULE_MODE_HOUSE)
        if user_input is not None:
            flat = _flatten_sections(user_input, _APARTMENT_SECTION_KEYS)
            add_another = bool(flat.get(CONF_ADD_ANOTHER, False))
            raw_name = str(flat.get(CONF_APARTMENT_NAME) or "").strip()

            if raw_name:
                apt_id = slugify(raw_name)
                if any(
                    a[CONF_APARTMENT_ID] == apt_id
                    or a[CONF_APARTMENT_NAME].strip().lower() == raw_name.lower()
                    for a in self._apartments
                ):
                    errors["base"] = "duplicate_apartment_name"
                else:
                    apt_dict: dict[str, Any] = {
                        CONF_APARTMENT_ID: apt_id,
                        CONF_APARTMENT_NAME: raw_name,
                        CONF_ICON: flat.get(CONF_ICON, DEFAULT_APARTMENT_ICON),
                        CONF_COMFORT_TARGET: flat[CONF_COMFORT_TARGET],
                        CONF_ECO_TARGET: flat[CONF_ECO_TARGET],
                        CONF_NIGHT_START: flat.get(
                            CONF_NIGHT_START, DEFAULT_NIGHT_START
                        ),
                        CONF_NIGHT_END: flat.get(CONF_NIGHT_END, DEFAULT_NIGHT_END),
                    }
                    if schedule_mode == SCHEDULE_MODE_APARTMENT:
                        apt_mode = flat.get(
                            CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
                        )
                        apt_dict[CONF_APARTMENT_SCHEDULE_MODE] = apt_mode
                        if apt_mode == APT_SCHEDULE_APARTMENT:
                            self._pending_apartment = apt_dict
                            self._pending_add_another = add_another
                            return await self.async_step_apartments_schedule()
                    self._apartments.append(apt_dict)
                    if not add_another:
                        return await self.async_step_setup_rooms()
            elif not add_another:
                if self._apartments:
                    return await self.async_step_setup_rooms()
                return self._finish_initial_setup()

        existing_names = (
            ", ".join(a[CONF_APARTMENT_NAME] for a in self._apartments)
            if self._apartments
            else "None"
        )
        return self.async_show_form(
            step_id="apartments",
            data_schema=_apartment_schema(
                allow_skip=True, schedule_mode=schedule_mode
            ),
            errors=errors,
            description_placeholders={"apartments": existing_names},
        )

    async def async_step_apartments_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2b during initial setup: weekly Comfort/Eco schedule for the pending apartment."""
        errors: dict[str, str] = {}
        apt_dict = self._pending_apartment or {}

        if user_input is not None:
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                apt_dict[CONF_WEEKLY_SCHEDULE] = (
                    apt_sched if apt_sched is not None else default_weekly_schedule()
                )
                self._apartments.append(apt_dict)
                self._pending_apartment = None
                add_another = self._pending_add_another
                self._pending_add_another = False
                if add_another:
                    return await self.async_step_apartments()
                return await self.async_step_setup_rooms()

        return self.async_show_form(
            step_id="apartments_schedule",
            data_schema=_apartment_weekly_schedule_schema(),
            errors=errors,
            description_placeholders={
                "apartment_name": apt_dict.get(CONF_APARTMENT_NAME, "")
            },
        )

    def _wizard_schedule_mode(self) -> str:
        """Return schedule_mode for initial wizard or existing global entry."""
        if self._global_data:
            return self._global_data.get(CONF_SCHEDULE_MODE, SCHEDULE_MODE_HOUSE)
        return _global_schedule_mode(self.hass)

    def _rooms_summary_text(self) -> str:
        """Format created apartments and their queued rooms for menu descriptions."""
        parts = []
        for apt in self._apartments:
            aid = apt[CONF_APARTMENT_ID]
            aname = apt[CONF_APARTMENT_NAME]
            rnames = [r[CONF_ZONE_NAME] for r in self._apartment_rooms.get(aid, [])]
            if rnames:
                parts.append(f"{aname} ({', '.join(rnames)})")
            else:
                parts.append(f"{aname} (0)")
        return ", ".join(parts)

    async def _after_wizard_room(self) -> ConfigFlowResult:
        """Return to the appropriate rooms menu after saving a room in the wizard."""
        if self._single_apartment_mode:
            return await self.async_step_add_apartment_rooms()
        return await self.async_step_setup_rooms()

    async def async_step_setup_rooms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 3 menu: add rooms into created apartments or finish initial setup."""
        return self.async_show_menu(
            step_id="setup_rooms",
            menu_options=["wizard_room", "wizard_finish"],
            description_placeholders={"summary": self._rooms_summary_text()},
        )

    async def async_step_wizard_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Finalize initial setup and create global + apartment entries with rooms."""
        return self._finish_initial_setup()

    async def async_step_wizard_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a room inside the initial setup or add-apartment wizard."""
        errors: dict[str, str] = {}
        schedule_mode = self._wizard_schedule_mode()
        apt_choices = [
            (apt[CONF_APARTMENT_ID], apt[CONF_APARTMENT_NAME])
            for apt in self._apartments
        ]
        apt_by_id = {apt[CONF_APARTMENT_ID]: apt for apt in self._apartments}
        any_apt_room_sched = any(
            apt.get(CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT)
            == APT_SCHEDULE_ROOM
            for apt in self._apartments
        )

        auto_learn = (
            bool(self._global_data.get(CONF_AUTO_LEARN_ENABLED, DEFAULT_AUTO_LEARN_ENABLED))
            if self._global_data
            else _global_auto_learn(self.hass)
        )

        if user_input is not None:
            apt_id = (
                user_input.get(CONF_APARTMENT_ID)
                if len(apt_choices) > 1
                else apt_choices[0][0]
            )
            if not apt_id or apt_id not in apt_by_id:
                apt_id = apt_choices[0][0]
            apt_sched_mode = apt_by_id[apt_id].get(
                CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
            )
            cleaned, errors = _parse_room_base_input(
                self.hass,
                user_input,
                apt_id=apt_id,
                existing_rooms=self._apartment_rooms.get(apt_id, []),
                is_new=True,
                existing={},
                schedule_mode=schedule_mode,
                apt_schedule_mode=apt_sched_mode,
                auto_learn=auto_learn,
            )
            if not errors:
                self._pending_room = cleaned
                mode = cleaned[CONF_TEMP_CONTROL_MODE]
                if mode == TEMP_CONTROL_APARTMENT:
                    self._apartment_rooms.setdefault(apt_id, []).append(cleaned)
                    self._pending_room = {}
                    return await self._after_wizard_room()
                if mode == TEMP_CONTROL_ROOM:
                    return await self.async_step_wizard_room_temps()
                return await self.async_step_wizard_custom_temps()

        schema = _room_base_schema(
            schedule_mode=schedule_mode,
            apt_schedule_mode=(
                APT_SCHEDULE_ROOM if any_apt_room_sched else APT_SCHEDULE_APARTMENT
            ),
            apartment_choices=apt_choices,
            auto_learn=auto_learn,
        )
        return self.async_show_form(
            step_id="wizard_room",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "apartment_name": (
                    apt_choices[0][1]
                    if len(apt_choices) == 1
                    else ", ".join(name for _, name in apt_choices)
                )
            },
        )

    async def async_step_wizard_room_temps(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure built-in Comfort/Eco defaults for a wizard room."""
        if user_input is not None:
            room_data = dict(self._pending_room)
            room_data[CONF_COMFORT_TARGET] = user_input[CONF_COMFORT_TARGET]
            room_data[CONF_ECO_TARGET] = user_input[CONF_ECO_TARGET]
            apt_id = room_data[CONF_APARTMENT_ID]
            self._apartment_rooms.setdefault(apt_id, []).append(room_data)
            self._pending_room = {}
            return await self._after_wizard_room()

        return self.async_show_form(
            step_id="wizard_room_temps",
            data_schema=_zone_room_temps_schema(),
        )

    async def async_step_wizard_custom_temps(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure custom helper entities/targets for a wizard room."""
        if user_input is not None:
            flat = _flatten_sections(user_input, _ROOM_SECTION_KEYS)
            cleaned = _clean_optional_fields(flat)
            room_data = dict(self._pending_room)
            room_data.update(cleaned)
            apt_id = room_data[CONF_APARTMENT_ID]
            self._apartment_rooms.setdefault(apt_id, []).append(room_data)
            self._pending_room = {}
            return await self._after_wizard_room()

        return self.async_show_form(
            step_id="wizard_custom_temps",
            data_schema=_zone_custom_temps_schema(),
        )

    def _finish_initial_setup(self) -> ConfigFlowResult:
        """Create global entry and schedule creation of initial apartment entries."""
        for apt in self._apartments:
            apt_id = apt[CONF_APARTMENT_ID]
            subentries_data = [
                ConfigSubentryData(
                    data=room,
                    subentry_type=SUBENTRY_TYPE_ROOM,
                    title=room[CONF_ZONE_NAME],
                    unique_id=f"{DOMAIN}_room_{room[CONF_ZONE_ID]}",
                )
                for room in self._apartment_rooms.get(apt_id, [])
            ]
            apt_entry = ConfigEntry(
                domain=DOMAIN,
                title=apt[CONF_APARTMENT_NAME],
                data={
                    CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
                    **apt,
                },
                options={},
                source=SOURCE_USER,
                unique_id=f"{DOMAIN}_apt_{apt_id}",
                version=self.VERSION,
                minor_version=1,
                discovery_keys=MappingProxyType({}),
                subentries_data=subentries_data or None,
            )
            self.hass.async_create_task(
                self.hass.config_entries.async_add(apt_entry)
            )

        return self.async_create_entry(
            title="ZoneTherm",
            data=self._global_data,
            options={CONF_ZONES: []},
        )

    async def async_step_add_apartment(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add an apartment container entry via 'Add entry'."""
        errors: dict[str, str] = {}
        schedule_mode = _global_schedule_mode(self.hass)

        if user_input is not None:
            flat = _flatten_sections(user_input, _APARTMENT_SECTION_KEYS)
            apt_name = str(flat[CONF_APARTMENT_NAME]).strip()
            apt_id = slugify(apt_name)
            existing_ids = self._existing_apartment_ids()
            existing_names = {
                e.title.strip().lower()
                for e in self._async_current_entries()
                if e.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
            }
            if apt_id in existing_ids or apt_name.lower() in existing_names:
                errors["base"] = "duplicate_apartment_name"
            else:
                await self.async_set_unique_id(f"{DOMAIN}_apt_{apt_id}")
                self._abort_if_unique_id_configured()
                apt_data: dict[str, Any] = {
                    CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
                    CONF_APARTMENT_ID: apt_id,
                    CONF_APARTMENT_NAME: apt_name,
                    CONF_ICON: flat.get(CONF_ICON, DEFAULT_APARTMENT_ICON),
                    CONF_COMFORT_TARGET: flat[CONF_COMFORT_TARGET],
                    CONF_ECO_TARGET: flat[CONF_ECO_TARGET],
                    CONF_NIGHT_START: flat.get(CONF_NIGHT_START, DEFAULT_NIGHT_START),
                    CONF_NIGHT_END: flat.get(CONF_NIGHT_END, DEFAULT_NIGHT_END),
                }
                self._single_apartment_mode = True
                self._apartments = [apt_data]
                self._apartment_rooms = {}
                if schedule_mode == SCHEDULE_MODE_APARTMENT:
                    apt_mode = flat.get(
                        CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
                    )
                    apt_data[CONF_APARTMENT_SCHEDULE_MODE] = apt_mode
                    if apt_mode == APT_SCHEDULE_APARTMENT:
                        self._pending_apartment = apt_data
                        return await self.async_step_add_apartment_schedule()
                return await self.async_step_add_apartment_rooms()

        return self.async_show_form(
            step_id="add_apartment",
            data_schema=_apartment_schema(
                allow_skip=False, schedule_mode=schedule_mode
            ),
            errors=errors,
        )

    async def async_step_add_apartment_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2 for adding an apartment when using a shared apartment schedule."""
        errors: dict[str, str] = {}
        apt_data = self._pending_apartment or {}

        if user_input is not None:
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                apt_data[CONF_WEEKLY_SCHEDULE] = (
                    apt_sched if apt_sched is not None else default_weekly_schedule()
                )
                self._pending_apartment = None
                self._apartments = [apt_data]
                return await self.async_step_add_apartment_rooms()

        return self.async_show_form(
            step_id="add_apartment_schedule",
            data_schema=_apartment_weekly_schedule_schema(),
            errors=errors,
            description_placeholders={
                "apartment_name": apt_data.get(CONF_APARTMENT_NAME, "")
            },
        )

    async def async_step_add_apartment_rooms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Menu after creating an apartment via 'Add entry': add rooms or save."""
        apt = self._apartments[0]
        return self.async_show_menu(
            step_id="add_apartment_rooms",
            menu_options=["wizard_room", "add_apartment_finish"],
            description_placeholders={
                "apartment_name": apt[CONF_APARTMENT_NAME],
                "summary": self._rooms_summary_text(),
            },
        )

    async def async_step_add_apartment_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the newly configured apartment entry along with any added rooms."""
        apt_data = self._apartments[0]
        apt_id = apt_data[CONF_APARTMENT_ID]
        subentries = [
            ConfigSubentryData(
                data=room,
                subentry_type=SUBENTRY_TYPE_ROOM,
                title=room[CONF_ZONE_NAME],
                unique_id=f"{DOMAIN}_room_{room[CONF_ZONE_ID]}",
            )
            for room in self._apartment_rooms.get(apt_id, [])
        ]
        return self.async_create_entry(
            title=apt_data[CONF_APARTMENT_NAME],
            data=apt_data,
            options={},
            subentries=subentries or None,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> ZoneThermOptionsFlow:
        """Create the options flow for either the global entry or an apartment entry."""
        return ZoneThermOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Allow adding room subentries directly inside apartment containers."""
        if config_entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT:
            return {SUBENTRY_TYPE_ROOM: RoomSubentryFlowHandler}
        return {}


class RoomSubentryFlowHandler(ConfigSubentryFlow):
    """Subentry flow for adding or configuring a room inside an apartment container."""

    def __init__(self) -> None:
        """Initialize room subentry flow state."""
        self._pending_room: dict[str, Any] = {}

    @property
    def _is_new(self) -> bool:
        """Return True when adding a new room."""
        return self.source == "user"

    def _save_room(self, room_data: dict[str, Any]) -> SubentryFlowResult:
        """Create or update the room subentry."""
        zone_name = room_data[CONF_ZONE_NAME]
        zone_id = room_data[CONF_ZONE_ID]
        if self._is_new:
            return self.async_create_entry(
                title=zone_name,
                data=room_data,
                unique_id=zone_id,
            )

        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        return self.async_update_and_abort(
            entry,
            subentry,
            title=zone_name,
            data=room_data,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new room subentry."""
        return await self.async_step_init()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing room subentry."""
        return await self.async_step_init()

    def _is_auto_learn_enabled(self) -> bool:
        """Return True when global auto-learn thermal calibration is active."""
        return _global_auto_learn(self.hass)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure room name, temperature control mode, sensors, and TRVs."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        errors: dict[str, str] = {}
        apt_id = entry.data[CONF_APARTMENT_ID]
        schedule_mode = _global_schedule_mode(self.hass)
        apt_schedule_mode = entry.data.get(
            CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
        )
        auto_learn = self._is_auto_learn_enabled()
        coordinator = self.hass.data.get(DOMAIN, {}).get("coordinator")
        existing = (
            {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        )
        if not self._is_new:
            if CONF_TEMP_CONTROL_MODE not in existing:
                existing[CONF_TEMP_CONTROL_MODE] = TEMP_CONTROL_CUSTOM
            zid_existing = existing.get(CONF_ZONE_ID)
            if coordinator is not None and zid_existing:
                if zid_existing in coordinator.zone_coefficients:
                    existing[CONF_HEATING_COEFFICIENT] = (
                        coordinator.zone_coefficients[zid_existing]
                    )
                if zid_existing in coordinator.zone_night_loss_rates:
                    existing[CONF_NIGHT_LOSS_RATE] = (
                        coordinator.zone_night_loss_rates[zid_existing]
                    )

        if user_input is not None:
            current_subentry_id = (
                None if self._is_new else self._reconfigure_subentry_id
            )
            other_rooms = [
                sub.data
                for sub_id, sub in entry.subentries.items()
                if sub.subentry_type == SUBENTRY_TYPE_ROOM
                and sub_id != current_subentry_id
            ]
            cleaned, errors = _parse_room_base_input(
                self.hass,
                user_input,
                apt_id=apt_id,
                existing_rooms=other_rooms,
                is_new=self._is_new,
                existing=existing,
                schedule_mode=schedule_mode,
                apt_schedule_mode=apt_schedule_mode,
                auto_learn=auto_learn,
            )
            if not errors:
                self._pending_room = cleaned
                mode = cleaned[CONF_TEMP_CONTROL_MODE]
                if mode == TEMP_CONTROL_APARTMENT:
                    return self._save_room(cleaned)
                if mode == TEMP_CONTROL_ROOM:
                    return await self.async_step_zone_room_temps()
                return await self.async_step_zone_custom_temps()

        show_room_sched = (
            schedule_mode == SCHEDULE_MODE_APARTMENT
            and apt_schedule_mode == APT_SCHEDULE_ROOM
        )
        schema = _room_base_schema(
            schedule_mode=schedule_mode,
            apt_schedule_mode=apt_schedule_mode,
            auto_learn=auto_learn,
        )
        if existing:
            schema = self.add_suggested_values_to_schema(
                schema,
                _to_section_values(
                    existing,
                    _ROOM_SECTION_KEYS,
                    include_weekly_schedule=show_room_sched,
                ),
            )

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "apartment_name": entry.data.get(
                    CONF_APARTMENT_NAME, entry.title
                )
            },
        )

    async def async_step_zone_room_temps(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure initial Comfort/Eco defaults for built-in room entities."""
        if user_input is not None:
            room_data = dict(self._pending_room)
            room_data[CONF_COMFORT_TARGET] = user_input[CONF_COMFORT_TARGET]
            room_data[CONF_ECO_TARGET] = user_input[CONF_ECO_TARGET]
            return self._save_room(room_data)

        existing = (
            {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        )
        schema = self.add_suggested_values_to_schema(
            _zone_room_temps_schema(), existing
        )
        return self.async_show_form(
            step_id="zone_room_temps",
            data_schema=schema,
        )

    async def async_step_zone_custom_temps(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure external helper entities or fixed values for custom mode."""
        if user_input is not None:
            flat = _flatten_sections(user_input, _ROOM_SECTION_KEYS)
            cleaned = _clean_optional_fields(flat)
            room_data = dict(self._pending_room)
            room_data.update(cleaned)
            return self._save_room(room_data)

        existing = (
            {} if self._is_new else dict(self._get_reconfigure_subentry().data)
        )
        schema = self.add_suggested_values_to_schema(
            _zone_custom_temps_schema(), existing
        )
        return self.async_show_form(
            step_id="zone_custom_temps",
            data_schema=schema,
        )


class ZoneThermOptionsFlow(OptionsFlow):
    """Handle options for either the global ZoneTherm entry or an apartment entry."""

    def __init__(self) -> None:
        """Initialize options flow pending state."""
        self._pending_global: dict[str, Any] = {}
        self._pending_apartment: dict[str, Any] = {}
        self._edit_notif_recipients: bool = False

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Dispatch to apartment settings or global settings."""
        if (
            self.config_entry.data.get(CONF_ENTRY_TYPE)
            == ENTRY_TYPE_APARTMENT
        ):
            return await self.async_step_edit_apartment(user_input)
        return await self.async_step_global_settings(user_input)

    async def async_step_edit_apartment(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: edit an apartment container's name, temps, schedule mode, and night window."""
        errors: dict[str, str] = {}
        existing = dict(self.config_entry.data)
        schedule_mode = _global_schedule_mode(self.hass)

        if user_input is not None:
            flat = _flatten_sections(user_input, _APARTMENT_SECTION_KEYS)
            apt_name = str(flat[CONF_APARTMENT_NAME]).strip()
            other_names = {
                e.title.strip().lower()
                for e in self.hass.config_entries.async_entries(DOMAIN)
                if e.entry_id != self.config_entry.entry_id
                and e.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
            }
            if apt_name.lower() in other_names:
                errors["base"] = "duplicate_apartment_name"
            else:
                new_data = dict(existing)
                new_data[CONF_APARTMENT_NAME] = apt_name
                new_data[CONF_ICON] = flat.get(
                    CONF_ICON, DEFAULT_APARTMENT_ICON
                )
                new_data[CONF_COMFORT_TARGET] = flat[CONF_COMFORT_TARGET]
                new_data[CONF_ECO_TARGET] = flat[CONF_ECO_TARGET]
                new_data[CONF_NIGHT_START] = flat.get(
                    CONF_NIGHT_START, DEFAULT_NIGHT_START
                )
                new_data[CONF_NIGHT_END] = flat.get(
                    CONF_NIGHT_END, DEFAULT_NIGHT_END
                )
                if schedule_mode == SCHEDULE_MODE_APARTMENT:
                    apt_mode = flat.get(
                        CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
                    )
                    new_data[CONF_APARTMENT_SCHEDULE_MODE] = apt_mode
                    if apt_mode == APT_SCHEDULE_APARTMENT:
                        self._pending_apartment = new_data
                        return await self.async_step_edit_apartment_schedule()
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    title=apt_name,
                    data=new_data,
                )
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )

        schema = self.add_suggested_values_to_schema(
            _apartment_schema(
                allow_skip=False,
                schedule_mode=schedule_mode,
            ),
            _to_section_values(
                existing,
                _APARTMENT_SECTION_KEYS,
            ),
        )
        return self.async_show_form(
            step_id="edit_apartment",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_edit_apartment_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2 for editing an apartment when using a shared apartment weekly schedule."""
        errors: dict[str, str] = {}
        pending = dict(self._pending_apartment or self.config_entry.data)

        if user_input is not None:
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                pending[CONF_WEEKLY_SCHEDULE] = (
                    apt_sched
                    if apt_sched is not None
                    else pending.get(
                        CONF_WEEKLY_SCHEDULE, default_weekly_schedule()
                    )
                )
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    title=pending[CONF_APARTMENT_NAME],
                    data=pending,
                )
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )

        sched_cur = normalize_weekly_schedule(pending.get(CONF_WEEKLY_SCHEDULE))
        schema = self.add_suggested_values_to_schema(
            _apartment_weekly_schedule_schema(),
            {
                SECTION_WEEKLY_SCHEDULE: {
                    day: format_day_ranges(sched_cur[day]) for day in WEEKDAY_KEYS
                }
            },
        )
        return self.async_show_form(
            step_id="edit_apartment_schedule",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "apartment_name": pending.get(CONF_APARTMENT_NAME, "")
            },
        )

    async def async_step_global_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit global system entities, cycle, ventilation, boiler control, and notifications."""
        existing = dict(self.config_entry.data)
        cur_schedule_mode = existing.get(CONF_SCHEDULE_MODE)
        if cur_schedule_mode not in (
            SCHEDULE_MODE_HOUSE,
            SCHEDULE_MODE_APARTMENT,
            SCHEDULE_MODE_EXTERNAL,
        ):
            cur_schedule_mode = SCHEDULE_MODE_EXTERNAL
        cur_season_mode = existing.get(CONF_SEASON_MODE)
        if cur_season_mode not in (SEASON_MODE_BUILTIN, SEASON_MODE_EXTERNAL):
            cur_season_mode = SEASON_MODE_EXTERNAL
        coordinator = self.hass.data.get(DOMAIN, {}).get("coordinator")

        if user_input is not None:
            cleaned = _normalize_global_data(user_input)
            for preserve_key in (
                CONF_NOTIFICATION_SETTINGS,
                CONF_WEEKLY_SCHEDULE,
            ):
                if preserve_key in existing:
                    cleaned[preserve_key] = existing[preserve_key]
            if (
                cleaned.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_EXTERNAL
                and CONF_MODE_ENTITY in existing
            ):
                cleaned[CONF_MODE_ENTITY] = existing[CONF_MODE_ENTITY]

            notif_section = user_input.get(SECTION_NOTIFICATIONS)
            self._edit_notif_recipients = False
            if isinstance(notif_section, Mapping) and notif_section:
                cur_notif = normalize_notification_settings(
                    cleaned.get(CONF_NOTIFICATION_SETTINGS)
                )
                if "notif_enabled" in notif_section:
                    cur_notif["enabled"] = bool(notif_section["notif_enabled"])
                if notif_section.get("notif_scope") in (
                    NOTIF_SCOPE_HOUSE,
                    NOTIF_SCOPE_APARTMENT,
                ):
                    cur_notif["scope"] = notif_section["notif_scope"]
                if "notif_dashboard_url" in notif_section:
                    cur_notif["dashboard_url"] = notif_section[
                        "notif_dashboard_url"
                    ]
                cleaned[CONF_NOTIFICATION_SETTINGS] = (
                    normalize_notification_settings(cur_notif)
                )
                self._edit_notif_recipients = bool(
                    notif_section.get("notif_configure_recipients", False)
                )

            self._pending_global = cleaned
            if _needs_global_details(cleaned):
                return await self.async_step_global_details()
            if self._edit_notif_recipients:
                return await self.async_step_notification_recipients()

            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data=cleaned,
            )
            return self.async_create_entry(
                title="", data=dict(self.config_entry.options)
            )

        suggested = dict(existing)
        if CONF_SCHEDULE_MODE not in suggested:
            suggested[CONF_SCHEDULE_MODE] = cur_schedule_mode
        if CONF_SEASON_MODE not in suggested:
            suggested[CONF_SEASON_MODE] = cur_season_mode
        if CONF_DRY_RUN not in suggested:
            suggested[CONF_DRY_RUN] = (
                coordinator.dry_run if coordinator is not None else DEFAULT_DRY_RUN
            )
        if coordinator is not None:
            suggested.setdefault(CONF_DELTA_ON, coordinator.delta_on)
            suggested.setdefault(CONF_DELTA_OFF, coordinator.delta_off)
            suggested.setdefault(CONF_ROOMS_THRESHOLD, coordinator.rooms_threshold)

        grouped_suggested = _to_section_values(suggested, _GLOBAL_SECTION_KEYS)
        cur_notif = normalize_notification_settings(
            existing.get(CONF_NOTIFICATION_SETTINGS)
        )
        grouped_suggested[SECTION_NOTIFICATIONS] = {
            "notif_enabled": cur_notif["enabled"],
            "notif_scope": cur_notif["scope"],
            "notif_dashboard_url": cur_notif["dashboard_url"],
            "notif_configure_recipients": False,
        }

        schema = self.add_suggested_values_to_schema(
            _global_schema(include_notification_controls=True),
            grouped_suggested,
        )
        return self.async_show_form(
            step_id="global_settings",
            data_schema=schema,
        )

    async def async_step_global_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit conditional global details (house weekly schedule or external mode entity)."""
        errors: dict[str, str] = {}
        existing = dict(self._pending_global or self.config_entry.data)

        if user_input is not None:
            sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                updated = dict(existing)
                if updated.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_EXTERNAL:
                    if mode_ent := user_input.get(CONF_MODE_ENTITY):
                        updated[CONF_MODE_ENTITY] = mode_ent
                    else:
                        updated.pop(CONF_MODE_ENTITY, None)
                if updated.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_HOUSE:
                    updated[CONF_WEEKLY_SCHEDULE] = (
                        sched
                        if sched is not None
                        else existing.get(
                            CONF_WEEKLY_SCHEDULE, default_weekly_schedule()
                        )
                    )
                self._pending_global = updated
                if self._edit_notif_recipients:
                    return await self.async_step_notification_recipients()
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data=updated,
                )
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )

        suggested_details: dict[str, Any] = {}
        if CONF_MODE_ENTITY in existing:
            suggested_details[CONF_MODE_ENTITY] = existing[CONF_MODE_ENTITY]
        if existing.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_HOUSE:
            sched_cur = normalize_weekly_schedule(existing.get(CONF_WEEKLY_SCHEDULE))
            suggested_details[SECTION_WEEKLY_SCHEDULE] = {
                day: format_day_ranges(sched_cur[day]) for day in WEEKDAY_KEYS
            }

        schema = self.add_suggested_values_to_schema(
            _global_details_schema(existing),
            suggested_details,
        )
        return self.async_show_form(
            step_id="global_details",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_notification_recipients(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure mobile notification recipients and categories per house or apartment."""
        existing = dict(self._pending_global or self.config_entry.data)
        cur_notif = normalize_notification_settings(
            existing.get(CONF_NOTIFICATION_SETTINGS)
        )

        if user_input is not None:
            updated = dict(existing)
            updated[CONF_NOTIFICATION_SETTINGS] = _apply_notification_recipients(
                cur_notif, user_input
            )
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data=updated,
            )
            return self.async_create_entry(
                title="", data=dict(self.config_entry.options)
            )

        schema, defaults = _notification_recipients_schema_and_defaults(
            self.hass, cur_notif
        )
        return self.async_show_form(
            step_id="notification_recipients",
            data_schema=self.add_suggested_values_to_schema(schema, defaults),
        )
