"""Constants for the ZoneTherm integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "zonetherm"
PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
]

# Global configuration keys
CONF_ENTRY_TYPE = "entry_type"
ENTRY_TYPE_GLOBAL = "global"
ENTRY_TYPE_APARTMENT = "apartment"

CONF_BOILER_ENTITY = "boiler_entity"
CONF_MODE_ENTITY = "mode_entity"
CONF_SEASON_MODE = "season_mode"
CONF_SEASON_ENTITY = "season_entity"
CONF_DRY_RUN = "dry_run"
CONF_DELTA_ON = "delta_on"
CONF_DELTA_OFF = "delta_off"
CONF_ROOMS_THRESHOLD = "rooms_threshold"
CONF_OUTDOOR_TEMP_ENTITY = "outdoor_temp_entity"
CONF_WEATHER_ENTITY = "weather_entity"

SEASON_MODE_BUILTIN = "builtin"
SEASON_MODE_EXTERNAL = "external"
DEFAULT_SEASON_MODE = SEASON_MODE_BUILTIN
ENTITY_HEATING_SEASON = "switch.zonetherm_heating_season"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_AUTO_LEARN_ENABLED = "auto_learn_enabled"
CONF_MAINTENANCE_VALVE_POSITION = "maintenance_valve_position"
CONF_DAY_OVERHEAT_OFFSET = "day_overheat_offset"
CONF_FULL_OPEN_DEMAND = "full_open_demand"
CONF_NIGHT_OVERHEAT_OFFSET = "night_overheat_offset"
CONF_VENTILATION_TEMP_DROP = "ventilation_temp_drop"
CONF_POST_VENTILATION_DELAY = "post_ventilation_delay"
CONF_ANTI_SEIZE_ENABLED = "anti_seize_enabled"
CONF_ANTI_FREEZE_ENABLED = "anti_freeze_enabled"
CONF_ANTI_FREEZE_TEMP = "anti_freeze_temp"
CONF_MIN_BOILER_RUN_MINUTES = "min_boiler_run_minutes"
CONF_MIN_BOILER_OFF_MINUTES = "min_boiler_off_minutes"
CONF_BOILER_COOLDOWN_MINUTES = "boiler_cooldown_minutes"
CONF_MIN_TOTAL_VALVE_OPEN = "min_total_valve_open"
CONF_BOILER_RELAY_MODE = "boiler_relay_mode"
CONF_BOILER_HEARTBEAT_MINUTES = "boiler_heartbeat_minutes"

BOILER_RELAY_STANDARD = "standard"
BOILER_RELAY_FAILSAFE = "failsafe"
DEFAULT_BOILER_RELAY_MODE = BOILER_RELAY_STANDARD

SECTION_SYSTEM_ENTITIES = "system_entities"
SECTION_HEATING_SEASON = "heating_season"
SECTION_SCHEDULE_CONFIG = "schedule_config"
SECTION_BOILER_CONTROL = "boiler_control"
SECTION_WEATHER_OUTDOOR = "weather_outdoor"
SECTION_REGULATION_CYCLE = "regulation_cycle"
SECTION_THERMAL_MODEL = "thermal_model"
SECTION_VENTILATION_DEFAULTS = "ventilation_defaults"
SECTION_HARDWARE_PROTECTION = "hardware_protection"
SECTION_NIGHT_PROTECTION = "night_protection"
SECTION_ANTI_SEIZE_FREEZE = "anti_seize_freeze"
SECTION_NOTIFICATIONS = "notifications"
SECTION_APARTMENT_GENERAL = "apartment_general"
SECTION_APARTMENT_SCHEDULE = "apartment_schedule"
SECTION_ROOM_HARDWARE = "room_hardware"
SECTION_THERMAL_NIGHT = "thermal_night"
SECTION_VENTILATION_UI = "ventilation_ui"
SECTION_WEEKLY_SCHEDULE = "weekly_schedule"

# Weekly Comfort/Eco scheduler configuration keys & modes
CONF_SCHEDULE_MODE = "schedule_mode"
CONF_APARTMENT_SCHEDULE_MODE = "apartment_schedule_mode"
CONF_WEEKLY_SCHEDULE = "weekly_schedule"
CONF_EXTERNAL_SCHEDULE_ENTITY = "external_schedule_entity"

SCHEDULE_MODE_HOUSE = "house"
SCHEDULE_MODE_APARTMENT = "apartment"
SCHEDULE_MODE_EXTERNAL = "external"

APT_SCHEDULE_APARTMENT = "apartment"
APT_SCHEDULE_ROOM = "room"

# Options & subentry keys
CONF_APARTMENTS = "apartments"
CONF_APARTMENT_ID = "apartment_id"
CONF_APARTMENT_NAME = "name"
CONF_ADD_ANOTHER = "add_another"
CONF_ZONES = "zones"
CONF_ZONE_ID = "zone_id"
CONF_ZONE_NAME = "zone_name"
CONF_ICON = "icon"
CONF_TEMP_CONTROL_MODE = "temp_control_mode"
CONF_TEMP_ENTITY = "temp_entity"
CONF_COMFORT_TEMP_ENTITY = "comfort_temp_entity"
CONF_COMFORT_TARGET = "comfort_target"
CONF_ECO_TEMP_ENTITY = "eco_temp_entity"
CONF_ECO_TARGET = "eco_target"
CONF_PRIMARY_VALVE = "primary_valve"
CONF_SECONDARY_VALVE = "secondary_valve"
CONF_BATTERY_ENTITY = "battery_entity"
CONF_BATTERY_ENTITY_2 = "battery_entity_2"
CONF_TEMP_BATTERY_ENTITY = "temp_battery_entity"


def find_device_battery_entity(ent_reg, source_entity_id: str | None) -> str | None:
    """Find an enabled battery sensor sharing the device of source_entity_id."""
    if not source_entity_id or ent_reg is None:
        return None
    source_entry = ent_reg.async_get(source_entity_id)
    if source_entry is None or not source_entry.device_id:
        return None

    from homeassistant.helpers import entity_registry as er

    for candidate in er.async_entries_for_device(ent_reg, source_entry.device_id):
        if candidate.domain != "sensor" or candidate.disabled_by is not None:
            continue
        dev_class = candidate.device_class or candidate.original_device_class
        if dev_class == "battery":
            return candidate.entity_id
    return None


def resolve_zone_battery_entities(hass, zone) -> tuple[list[str], list[str]]:
    """Return (trv_battery_entities, temp_battery_entities) with device auto-discovery."""
    if hass is None:
        return [], []
    from homeassistant.helpers import entity_registry as er

    ent_reg = er.async_get(hass)
    trv_batteries: list[str] = []
    for bat_key, valve_key in (
        (CONF_BATTERY_ENTITY, CONF_PRIMARY_VALVE),
        (CONF_BATTERY_ENTITY_2, CONF_SECONDARY_VALVE),
    ):
        ent = zone.get(bat_key) or find_device_battery_entity(
            ent_reg, zone.get(valve_key)
        )
        if ent and ent not in trv_batteries:
            trv_batteries.append(ent)

    temp_batteries: list[str] = []
    explicit_temp_bat = zone.get(CONF_TEMP_BATTERY_ENTITY)
    temp_bat = explicit_temp_bat or find_device_battery_entity(
        ent_reg, zone.get(CONF_TEMP_ENTITY)
    )
    if temp_bat and (explicit_temp_bat or temp_bat not in trv_batteries):
        temp_batteries.append(temp_bat)

    return trv_batteries, temp_batteries
CONF_HOLIDAY_ENTITY = "holiday_entity"
CONF_HEATING_COEFFICIENT = "heating_coefficient"
CONF_NIGHT_LOSS_RATE = "night_loss_rate"
CONF_NIGHT_LOCK_ENABLED = "night_lock_enabled"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_VENTILATION_MODE = "ventilation_mode"
CONF_WINDOW_SENSORS = "window_sensors"
CONF_CHART_URL = "chart_url"
SUBENTRY_TYPE_ROOM = "room"

# Room ventilation modes
VENTILATION_MODE_TEMP_DROP = "temp_drop"
VENTILATION_MODE_WINDOW_SENSOR = "window_sensor"
VENTILATION_MODE_OFF = "off"
DEFAULT_VENTILATION_MODE = VENTILATION_MODE_TEMP_DROP

# Room temperature control modes
TEMP_CONTROL_APARTMENT = "apartment"
TEMP_CONTROL_ROOM = "room"
TEMP_CONTROL_CUSTOM = "custom"

# Zone defaults & bounds
DEFAULT_COMFORT_TARGET = 21.0
DEFAULT_ECO_TARGET = 18.0
DEFAULT_HEATING_COEFFICIENT = 1.0
MIN_COEFFICIENT = 0.3
MAX_COEFFICIENT = 3.0
STEP_COEFFICIENT = 0.05

DEFAULT_NIGHT_LOSS_RATE = 0.15
MIN_NIGHT_LOSS_RATE = 0.01
MAX_NIGHT_LOSS_RATE = 1.0
STEP_NIGHT_LOSS_RATE = 0.01
DEFAULT_NIGHT_LOCK_ENABLED = True
DEFAULT_AUTO_LEARN_ENABLED = True

# Integration entity defaults & bounds
DEFAULT_DRY_RUN = True
DEFAULT_DELTA_ON = 0.2
MIN_DELTA = -2.0
MAX_DELTA = 5.0
STEP_DELTA = 0.1
DEFAULT_DELTA_OFF = 0.0
DEFAULT_ROOMS_THRESHOLD = 3
MIN_ROOMS_THRESHOLD = 1
MAX_ROOMS_THRESHOLD = 20

# Control loop timing & parameters
UPDATE_INTERVAL_MINUTES = 3
DEFAULT_UPDATE_INTERVAL = UPDATE_INTERVAL_MINUTES
MIN_UPDATE_INTERVAL = 1
MAX_UPDATE_INTERVAL = 60
STEP_UPDATE_INTERVAL = 1
BOILER_START_DELAY_SECONDS = 15

MIN_VALVE_POSITION = 25
MAX_VALVE_POSITION = 95
VALVE_STEP = 5
SUMMER_VALVE_POSITION = 100
SUMMER_EXERCISE_VALVE_POSITION = 0
TRV_COMMAND_DELAY_SECONDS = 0.25
TRV_POSITION_TOLERANCE = 2
DEFAULT_MAINTENANCE_VALVE_POSITION = 15
MIN_MAINTENANCE_VALVE_POSITION = 0
MAX_MAINTENANCE_VALVE_POSITION = 40
STEP_MAINTENANCE_VALVE_POSITION = 5
DEFAULT_DAY_OVERHEAT_OFFSET = 0.5
MIN_DAY_OVERHEAT_OFFSET = 0.2
MAX_DAY_OVERHEAT_OFFSET = 5.0
STEP_DAY_OVERHEAT_OFFSET = 0.1
DEFAULT_FULL_OPEN_DEMAND = 0.5
MIN_FULL_OPEN_DEMAND = 0.2
MAX_FULL_OPEN_DEMAND = 3.0
STEP_FULL_OPEN_DEMAND = 0.1

DEFAULT_ANTI_SEIZE_ENABLED = True
ANTI_SEIZE_WEEKDAY = 6  # Sunday (Monday=0 .. Sunday=6)
ANTI_SEIZE_HOUR = 10
ANTI_SEIZE_MINUTE = 0
ANTI_SEIZE_DURATION_SECONDS = 120

DEFAULT_ANTI_FREEZE_ENABLED = False
DEFAULT_ANTI_FREEZE_TEMP = 7.0
MIN_ANTI_FREEZE_TEMP = 3.0
MAX_ANTI_FREEZE_TEMP = 15.0
STEP_ANTI_FREEZE_TEMP = 0.5
ANTI_FREEZE_HYSTERESIS = 1.0

VENTILATION_TEMP_DROP = 0.3
DEFAULT_VENTILATION_TEMP_DROP = VENTILATION_TEMP_DROP
MIN_VENTILATION_TEMP_DROP = 0.1
MAX_VENTILATION_TEMP_DROP = 5.0
STEP_VENTILATION_TEMP_DROP = 0.1
VENTILATION_VALVE_INCREASE = 20

DEFAULT_POST_VENTILATION_DELAY = 3
MIN_POST_VENTILATION_DELAY = 0
MAX_POST_VENTILATION_DELAY = 15
STEP_POST_VENTILATION_DELAY = 1

SENSOR_OUTAGE_GRACE_SECONDS = 15 * 60
SENSOR_OUTAGE_VALVE_POSITION = 0

DEFAULT_MIN_BOILER_RUN_MINUTES = 0
MAX_MIN_BOILER_RUN_MINUTES = 60
DEFAULT_MIN_BOILER_OFF_MINUTES = 0
MAX_MIN_BOILER_OFF_MINUTES = 60
DEFAULT_BOILER_COOLDOWN_MINUTES = 3
MIN_BOILER_COOLDOWN_MINUTES = 0
MAX_BOILER_COOLDOWN_MINUTES = 15
DEFAULT_MIN_TOTAL_VALVE_OPEN = 100
MAX_MIN_TOTAL_VALVE_OPEN = 300
STEP_MIN_TOTAL_VALVE_OPEN = 10
DEFAULT_BOILER_HEARTBEAT_MINUTES = 3
MIN_BOILER_HEARTBEAT_MINUTES = 1
MAX_BOILER_HEARTBEAT_MINUTES = 30

DEFAULT_BOOST_DURATION_MINUTES = 60
MAX_BOOST_DURATION_MINUTES = 240
DEFAULT_BOOST_TEMP_OFFSET = 2.0
MIN_BOOST_TEMP_OFFSET = 0.5
MAX_BOOST_TEMP_OFFSET = 5.0
SERVICE_BOOST_ZONE = "boost_zone"
SERVICE_SET_HOLIDAY = "set_holiday"
SERVICE_SET_WEEKLY_SCHEDULE = "set_weekly_schedule"
SERVICE_TEST_NOTIFICATION = "send_test_notification"

# Notification settings keys, scopes, categories & thresholds
CONF_NOTIFICATION_SETTINGS = "notification_settings"
NOTIF_SCOPE_HOUSE = "house"
NOTIF_SCOPE_APARTMENT = "apartment"
NOTIF_CAT_LIVE_HEATING = "live_heating"
NOTIF_CAT_WARNINGS = "warnings"
NOTIF_CAT_CRITICAL = "critical"
LOW_BATTERY_ALERT_PERCENT = 20
LOW_BATTERY_CRITICAL_PERCENT = 10
LOW_BATTERY_CLEAR_PERCENT = 25
DEFAULT_NOTIFICATION_DASHBOARD_URL = "/lovelace/0"

NIGHT_START_HOUR = 21
NIGHT_END_HOUR = 7
DEFAULT_NIGHT_START = "21:00:00"
DEFAULT_NIGHT_END = "07:00:00"
NIGHT_HOURS = 10.0
NIGHT_INDOOR_REF_TEMP = 21.0
NIGHT_OUTDOOR_REF_TEMP = 3.0
NIGHT_MIN_OUTDOOR_FACTOR = 0.5
NIGHT_SAFETY_OVERHEAT_OFFSET = 0.5
DEFAULT_NIGHT_OVERHEAT_OFFSET = NIGHT_SAFETY_OVERHEAT_OFFSET
MIN_NIGHT_OVERHEAT_OFFSET = 0.2
MAX_NIGHT_OVERHEAT_OFFSET = 5.0
STEP_NIGHT_OVERHEAT_OFFSET = 0.1

MODE_COMFORT = "Comfort"
MODE_ECO = "Eco"

DEFAULT_APARTMENT_ICON = "mdi:home"
DEFAULT_ROOM_ICON = "mdi:radiator"

# Preset room keys -> (English name, Czech name, default mdi icon)
ROOM_PRESETS: dict[str, tuple[str, str, str]] = {
    "living_room": ("Living Room", "Obývací pokoj", "mdi:sofa"),
    "kitchen": ("Kitchen", "Kuchyně", "mdi:silverware-fork-knife"),
    "bedroom": ("Bedroom", "Ložnice", "mdi:bed"),
    "bathroom": ("Bathroom", "Koupelna", "mdi:shower"),
    "kids_room": ("Kids Room", "Dětský pokoj", "mdi:teddy-bear"),
    "office": ("Office", "Pracovna", "mdi:desk"),
    "hallway": ("Hallway", "Chodba", "mdi:door-open"),
    "dining_room": ("Dining Room", "Jídelna", "mdi:table-chair"),
    "guest_room": ("Guest Room", "Pokoj pro hosty", "mdi:bed-outline"),
    "basement": ("Basement", "Sklep", "mdi:stairs-down"),
    "attic": ("Attic", "Podkroví", "mdi:home-roof"),
    "utility_room": ("Utility Room", "Technická místnost", "mdi:washing-machine"),
}
