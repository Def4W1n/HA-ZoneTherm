"""Config flow, subentry flow, and options flow for ZoneTherm."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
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
    CONF_BOILER_ENTITY,
    CONF_BOILER_HEARTBEAT_MINUTES,
    CONF_BOILER_RELAY_MODE,
    CONF_CHART_URL,
    CONF_COMFORT_TARGET,
    CONF_COMFORT_TEMP_ENTITY,
    CONF_ECO_TARGET,
    CONF_ECO_TEMP_ENTITY,
    CONF_ENTRY_TYPE,
    CONF_EXTERNAL_SCHEDULE_ENTITY,
    CONF_HEATING_COEFFICIENT,
    CONF_HOLIDAY_ENTITY,
    CONF_ICON,
    CONF_MIN_BOILER_OFF_MINUTES,
    CONF_MIN_BOILER_RUN_MINUTES,
    CONF_MIN_TOTAL_VALVE_OPEN,
    CONF_MODE_ENTITY,
    CONF_NIGHT_END,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_LOSS_RATE,
    CONF_NIGHT_START,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_POST_VENTILATION_DELAY,
    CONF_PRIMARY_VALVE,
    CONF_SCHEDULE_MODE,
    CONF_SEASON_ENTITY,
    CONF_SECONDARY_VALVE,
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
    DEFAULT_BOILER_HEARTBEAT_MINUTES,
    DEFAULT_BOILER_RELAY_MODE,
    DEFAULT_COMFORT_TARGET,
    DEFAULT_ECO_TARGET,
    DEFAULT_HEATING_COEFFICIENT,
    DEFAULT_MIN_BOILER_OFF_MINUTES,
    DEFAULT_MIN_BOILER_RUN_MINUTES,
    DEFAULT_MIN_TOTAL_VALVE_OPEN,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_LOCK_ENABLED,
    DEFAULT_NIGHT_LOSS_RATE,
    DEFAULT_NIGHT_START,
    DEFAULT_POST_VENTILATION_DELAY,
    DEFAULT_ROOM_ICON,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VENTILATION_MODE,
    DEFAULT_VENTILATION_TEMP_DROP,
    DOMAIN,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MAX_ANTI_FREEZE_TEMP,
    MAX_BOILER_HEARTBEAT_MINUTES,
    MAX_COEFFICIENT,
    MAX_MIN_BOILER_OFF_MINUTES,
    MAX_MIN_BOILER_RUN_MINUTES,
    MAX_MIN_TOTAL_VALVE_OPEN,
    MAX_NIGHT_LOSS_RATE,
    MAX_POST_VENTILATION_DELAY,
    MAX_UPDATE_INTERVAL,
    MAX_VENTILATION_TEMP_DROP,
    MIN_ANTI_FREEZE_TEMP,
    MIN_BOILER_HEARTBEAT_MINUTES,
    MIN_COEFFICIENT,
    MIN_NIGHT_LOSS_RATE,
    MIN_POST_VENTILATION_DELAY,
    MIN_UPDATE_INTERVAL,
    MIN_VENTILATION_TEMP_DROP,
    ROOM_PRESETS,
    SCHEDULE_MODE_APARTMENT,
    SCHEDULE_MODE_EXTERNAL,
    SCHEDULE_MODE_HOUSE,
    SECTION_APARTMENT_GENERAL,
    SECTION_APARTMENT_SCHEDULE,
    SECTION_HARDWARE_PROTECTION,
    SECTION_REGULATION_CYCLE,
    SECTION_ROOM_HARDWARE,
    SECTION_SYSTEM_ENTITIES,
    SECTION_THERMAL_NIGHT,
    SECTION_VENTILATION_DEFAULTS,
    SECTION_VENTILATION_UI,
    SECTION_WEEKLY_SCHEDULE,
    STEP_ANTI_FREEZE_TEMP,
    STEP_COEFFICIENT,
    STEP_MIN_TOTAL_VALVE_OPEN,
    STEP_NIGHT_LOSS_RATE,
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
        CONF_SCHEDULE_MODE,
        CONF_BOILER_ENTITY,
        CONF_MODE_ENTITY,
        CONF_SEASON_ENTITY,
        CONF_WEATHER_ENTITY,
        CONF_OUTDOOR_TEMP_ENTITY,
    ),
    SECTION_REGULATION_CYCLE: (
        CONF_UPDATE_INTERVAL,
        CONF_AUTO_LEARN_ENABLED,
    ),
    SECTION_VENTILATION_DEFAULTS: (
        CONF_VENTILATION_TEMP_DROP,
        CONF_POST_VENTILATION_DELAY,
    ),
    SECTION_HARDWARE_PROTECTION: (
        CONF_MIN_BOILER_RUN_MINUTES,
        CONF_MIN_BOILER_OFF_MINUTES,
        CONF_MIN_TOTAL_VALVE_OPEN,
        CONF_BOILER_RELAY_MODE,
        CONF_BOILER_HEARTBEAT_MINUTES,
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
        CONF_HOLIDAY_ENTITY,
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


def _weekly_schedule_section() -> section:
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
        SectionConfig(collapsed=True),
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


def _global_schema(*, include_weekly_schedule: bool = True) -> vol.Schema:
    """Build categorized schema for global system, cycle, ventilation, and hardware protection."""
    fields: dict[Any, Any] = {
        vol.Required(SECTION_SYSTEM_ENTITIES): section(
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
                    vol.Required(CONF_BOILER_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="switch")
                    ),
                    vol.Optional(CONF_MODE_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="input_select")
                    ),
                    vol.Optional(CONF_SEASON_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="input_boolean")
                    ),
                    vol.Optional(CONF_WEATHER_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="weather")
                    ),
                    vol.Optional(CONF_OUTDOOR_TEMP_ENTITY): EntitySelector(
                        EntitySelectorConfig(domain="sensor")
                    ),
                }
            ),
            SectionConfig(collapsed=False),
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
                        vol.Optional(
                            CONF_AUTO_LEARN_ENABLED,
                            default=DEFAULT_AUTO_LEARN_ENABLED,
                        ): BooleanSelector(),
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
    if include_weekly_schedule:
        fields[vol.Optional(SECTION_WEEKLY_SCHEDULE)] = _weekly_schedule_section()
    return vol.Schema(fields)


def _normalize_global_data(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten sectioned input and normalize optional entities and numeric bounds."""
    flat = _flatten_sections(user_input, _GLOBAL_SECTION_KEYS)
    cleaned = _clean_optional_fields(flat)
    for int_key in (
        CONF_UPDATE_INTERVAL,
        CONF_POST_VENTILATION_DELAY,
        CONF_MIN_BOILER_RUN_MINUTES,
        CONF_MIN_BOILER_OFF_MINUTES,
        CONF_MIN_TOTAL_VALVE_OPEN,
        CONF_BOILER_HEARTBEAT_MINUTES,
    ):
        if int_key in cleaned:
            cleaned[int_key] = int(round(float(cleaned[int_key])))
    for float_key in (CONF_VENTILATION_TEMP_DROP, CONF_ANTI_FREEZE_TEMP):
        if float_key in cleaned:
            cleaned[float_key] = float(cleaned[float_key])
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
    include_weekly_schedule: bool = True,
) -> vol.Schema:
    """Build sectioned schema for adding or editing an apartment."""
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
    if schedule_mode == SCHEDULE_MODE_APARTMENT and include_weekly_schedule:
        fields[vol.Optional(SECTION_WEEKLY_SCHEDULE)] = _weekly_schedule_section()
    if allow_skip:
        fields[vol.Optional(CONF_ADD_ANOTHER, default=False)] = BooleanSelector()
    return vol.Schema(fields)


def _room_base_schema(
    *,
    schedule_mode: str = SCHEDULE_MODE_HOUSE,
    apt_schedule_mode: str = APT_SCHEDULE_APARTMENT,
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

    fields: dict[Any, Any] = {
        vol.Required(SECTION_ROOM_HARDWARE): section(
            vol.Schema(hardware_fields),
            SectionConfig(collapsed=False),
        ),
            vol.Required(SECTION_THERMAL_NIGHT): section(
                vol.Schema(
                    {
                        vol.Required(
                            CONF_HEATING_COEFFICIENT,
                            default=DEFAULT_HEATING_COEFFICIENT,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=MIN_COEFFICIENT,
                                max=MAX_COEFFICIENT,
                                step=STEP_COEFFICIENT,
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        vol.Required(
                            CONF_NIGHT_LOSS_RATE,
                            default=DEFAULT_NIGHT_LOSS_RATE,
                        ): NumberSelector(
                            NumberSelectorConfig(
                                min=MIN_NIGHT_LOSS_RATE,
                                max=MAX_NIGHT_LOSS_RATE,
                                step=STEP_NIGHT_LOSS_RATE,
                                unit_of_measurement="°C/h",
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        vol.Optional(
                            CONF_NIGHT_LOCK_ENABLED,
                            default=DEFAULT_NIGHT_LOCK_ENABLED,
                        ): BooleanSelector(),
                        vol.Optional(CONF_HOLIDAY_ENTITY): EntitySelector(
                            EntitySelectorConfig(domain="input_boolean")
                        ),
                    }
                ),
                SectionConfig(collapsed=True),
            ),
            vol.Required(SECTION_VENTILATION_UI): section(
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
            ),
    }
    if schedule_mode == SCHEDULE_MODE_APARTMENT and apt_schedule_mode == APT_SCHEDULE_ROOM:
        fields[vol.Optional(SECTION_WEEKLY_SCHEDULE)] = _weekly_schedule_section()
    return vol.Schema(fields)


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

        errors: dict[str, str] = {}
        if user_input is not None:
            sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                self._global_data = _normalize_global_data(user_input)
                if self._global_data.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_HOUSE:
                    self._global_data[CONF_WEEKLY_SCHEDULE] = (
                        sched if sched is not None else default_weekly_schedule()
                    )
                self._apartments = []
                return await self.async_step_apartments()

        return self.async_show_form(
            step_id="user",
            data_schema=_global_schema(include_weekly_schedule=True),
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
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )

            if sched_errors:
                errors = sched_errors
            elif raw_name:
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
                            apt_dict[CONF_WEEKLY_SCHEDULE] = (
                                apt_sched
                                if apt_sched is not None
                                else default_weekly_schedule()
                            )
                    self._apartments.append(apt_dict)
                    if not add_another:
                        return self._finish_initial_setup()
            elif not add_another:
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

    def _finish_initial_setup(self) -> ConfigFlowResult:
        """Create global entry and schedule creation of initial apartment entries."""
        for apt in self._apartments:
            apt_entry = ConfigEntry(
                domain=DOMAIN,
                title=apt[CONF_APARTMENT_NAME],
                data={
                    CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
                    **apt,
                },
                options={},
                source=SOURCE_USER,
                unique_id=f"{DOMAIN}_apt_{apt[CONF_APARTMENT_ID]}",
                version=self.VERSION,
                minor_version=1,
                discovery_keys=MappingProxyType({}),
                subentries_data=None,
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
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            existing_ids = self._existing_apartment_ids()
            existing_names = {
                e.title.strip().lower()
                for e in self._async_current_entries()
                if e.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
            }
            if sched_errors:
                errors = sched_errors
            elif apt_id in existing_ids or apt_name.lower() in existing_names:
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
                if schedule_mode == SCHEDULE_MODE_APARTMENT:
                    apt_mode = flat.get(
                        CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
                    )
                    apt_data[CONF_APARTMENT_SCHEDULE_MODE] = apt_mode
                    if apt_mode == APT_SCHEDULE_APARTMENT:
                        apt_data[CONF_WEEKLY_SCHEDULE] = (
                            apt_sched
                            if apt_sched is not None
                            else default_weekly_schedule()
                        )
                return self.async_create_entry(
                    title=apt_name,
                    data=apt_data,
                    options={},
                )

        return self.async_show_form(
            step_id="add_apartment",
            data_schema=_apartment_schema(
                allow_skip=False, schedule_mode=schedule_mode
            ),
            errors=errors,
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
        for e in self.hass.config_entries.async_entries(DOMAIN):
            if e.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL) == ENTRY_TYPE_GLOBAL:
                return bool(
                    e.data.get(CONF_AUTO_LEARN_ENABLED, DEFAULT_AUTO_LEARN_ENABLED)
                )
        return DEFAULT_AUTO_LEARN_ENABLED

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
            flat = _flatten_sections(user_input, _ROOM_SECTION_KEYS)
            cleaned = _clean_optional_fields(flat)
            room_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            cleaned.pop(SECTION_WEEKLY_SCHEDULE, None)
            raw_zone_name = str(cleaned[CONF_ZONE_NAME]).strip()
            preset_info = ROOM_PRESETS.get(raw_zone_name)
            if preset_info is not None:
                lang = (self.hass.config.language or "en").lower()
                zone_name = (
                    preset_info[1] if lang.startswith("cs") else preset_info[0]
                )
                default_icon = preset_info[2]
            else:
                zone_name = raw_zone_name
                default_icon = DEFAULT_ROOM_ICON

            zone_id = (
                slugify(f"{apt_id}_{zone_name}")
                if self._is_new
                else existing[CONF_ZONE_ID]
            )
            current_subentry_id = (
                None if self._is_new else self._reconfigure_subentry_id
            )

            if sched_errors:
                errors = sched_errors
            else:
                for sub_id, sub in entry.subentries.items():
                    if sub.subentry_type != SUBENTRY_TYPE_ROOM:
                        continue
                    if sub_id == current_subentry_id:
                        continue
                    other_name = (
                        str(sub.data.get(CONF_ZONE_NAME, "")).strip().lower()
                    )
                    if (
                        self._is_new and sub.data.get(CONF_ZONE_ID) == zone_id
                    ) or (other_name == zone_name.lower()):
                        errors["base"] = "duplicate_zone_name"
                        break

            if not errors:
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
                        else existing.get(
                            CONF_WEEKLY_SCHEDULE, default_weekly_schedule()
                        )
                    )
                elif CONF_WEEKLY_SCHEDULE in existing:
                    cleaned[CONF_WEEKLY_SCHEDULE] = existing[CONF_WEEKLY_SCHEDULE]
                if not self._is_new and auto_learn:
                    cleaned[CONF_HEATING_COEFFICIENT] = existing.get(
                        CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT
                    )
                    cleaned[CONF_NIGHT_LOSS_RATE] = existing.get(
                        CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE
                    )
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
            schedule_mode=schedule_mode, apt_schedule_mode=apt_schedule_mode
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
        """Edit an apartment container's name and default target temperatures."""
        errors: dict[str, str] = {}
        existing = dict(self.config_entry.data)
        schedule_mode = _global_schedule_mode(self.hass)
        cur_apt_sched_mode = existing.get(
            CONF_APARTMENT_SCHEDULE_MODE, APT_SCHEDULE_APARTMENT
        )
        show_apt_sched = (
            schedule_mode == SCHEDULE_MODE_APARTMENT
            and cur_apt_sched_mode == APT_SCHEDULE_APARTMENT
        )

        if user_input is not None:
            flat = _flatten_sections(user_input, _APARTMENT_SECTION_KEYS)
            apt_name = str(flat[CONF_APARTMENT_NAME]).strip()
            apt_sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            other_names = {
                e.title.strip().lower()
                for e in self.hass.config_entries.async_entries(DOMAIN)
                if e.entry_id != self.config_entry.entry_id
                and e.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_APARTMENT
            }
            if sched_errors:
                errors = sched_errors
            elif apt_name.lower() in other_names:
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
                        new_data[CONF_WEEKLY_SCHEDULE] = (
                            apt_sched
                            if apt_sched is not None
                            else existing.get(
                                CONF_WEEKLY_SCHEDULE, default_weekly_schedule()
                            )
                        )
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
                include_weekly_schedule=show_apt_sched,
            ),
            _to_section_values(
                existing,
                _APARTMENT_SECTION_KEYS,
                include_weekly_schedule=show_apt_sched,
            ),
        )
        return self.async_show_form(
            step_id="edit_apartment",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_global_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit global system entities, cycle, ventilation, and hardware protection."""
        errors: dict[str, str] = {}
        existing = dict(self.config_entry.data)
        cur_schedule_mode = existing.get(CONF_SCHEDULE_MODE)
        if cur_schedule_mode not in (
            SCHEDULE_MODE_HOUSE,
            SCHEDULE_MODE_APARTMENT,
            SCHEDULE_MODE_EXTERNAL,
        ):
            cur_schedule_mode = SCHEDULE_MODE_EXTERNAL
        show_house_sched = cur_schedule_mode == SCHEDULE_MODE_HOUSE

        if user_input is not None:
            sched, sched_errors = _extract_weekly_schedule(
                user_input.get(SECTION_WEEKLY_SCHEDULE)
            )
            if sched_errors:
                errors = sched_errors
            else:
                cleaned = _normalize_global_data(user_input)
                cleaned.pop(SECTION_WEEKLY_SCHEDULE, None)
                if cleaned.get(CONF_SCHEDULE_MODE) == SCHEDULE_MODE_HOUSE:
                    cleaned[CONF_WEEKLY_SCHEDULE] = (
                        sched
                        if sched is not None
                        else existing.get(
                            CONF_WEEKLY_SCHEDULE, default_weekly_schedule()
                        )
                    )
                elif CONF_WEEKLY_SCHEDULE in existing:
                    cleaned[CONF_WEEKLY_SCHEDULE] = existing[CONF_WEEKLY_SCHEDULE]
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
        schema = self.add_suggested_values_to_schema(
            _global_schema(include_weekly_schedule=show_house_sched),
            _to_section_values(
                suggested,
                _GLOBAL_SECTION_KEYS,
                include_weekly_schedule=show_house_sched,
            ),
        )
        return self.async_show_form(
            step_id="global_settings",
            data_schema=schema,
            errors=errors,
        )
