"""Automated tests for ZoneTherm heating logic, config flow, and frontend."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.zonetherm.const import (
    BOILER_RELAY_FAILSAFE,
    CONF_ADD_ANOTHER,
    CONF_ANTI_FREEZE_ENABLED,
    CONF_ANTI_FREEZE_TEMP,
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_APARTMENTS,
    CONF_AUTO_LEARN_ENABLED,
    CONF_BOILER_ENTITY,
    CONF_BOILER_HEARTBEAT_MINUTES,
    CONF_BOILER_RELAY_MODE,
    CONF_CHART_URL,
    CONF_COMFORT_TARGET,
    CONF_DELTA_OFF,
    CONF_DELTA_ON,
    CONF_DRY_RUN,
    CONF_ECO_TARGET,
    CONF_ENTRY_TYPE,
    CONF_HEATING_COEFFICIENT,
    CONF_ICON,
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
    CONF_TEMP_BATTERY_ENTITY,
    CONF_TEMP_CONTROL_MODE,
    CONF_TEMP_ENTITY,
    CONF_UPDATE_INTERVAL,
    CONF_VENTILATION_MODE,
    CONF_VENTILATION_TEMP_DROP,
    CONF_WEEKLY_SCHEDULE,
    CONF_WINDOW_SENSORS,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_VENTILATION_TEMP_DROP,
    DOMAIN,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MODE_COMFORT,
    MODE_ECO,
    ROOM_SCHEDULE_APARTMENT,
    ROOM_SCHEDULE_ROOM,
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
    SECTION_SYSTEM_ENTITIES,
    SECTION_THERMAL_MODEL,
    SECTION_THERMAL_NIGHT,
    SECTION_VENTILATION_DEFAULTS,
    SECTION_VENTILATION_UI,
    SECTION_WEATHER_OUTDOOR,
    SECTION_WEEKLY_SCHEDULE,
    SERVICE_SET_WEEKLY_SCHEDULE,
    SUBENTRY_TYPE_ROOM,
    TEMP_CONTROL_APARTMENT,
    TEMP_CONTROL_ROOM,
    VENTILATION_MODE_OFF,
    VENTILATION_MODE_TEMP_DROP,
    VENTILATION_MODE_WINDOW_SENSOR,
)

from .conftest import (
    ALL_COMFORT_SCHEDULE,
    ALL_ECO_SCHEDULE,
    TEST_BOILER_ENTITY,
    TEST_OUTDOOR_TEMP_ENTITY,
    TEST_SEASON_ENTITY,
    ServiceRecorder,
    async_set_zone_mode,
    create_mock_entry,
    make_zone,
    setup_initial_states,
)

PRAGUE_TZ = ZoneInfo("Europe/Prague")


async def _setup_integration(
    hass: HomeAssistant,
    zones: list[dict],
    *,
    dry_run: bool = False,
    boiler_on: bool = False,
    mode: str = "Comfort",
    initial_temp: float = 21.0,
    initial_valve: int = 0,
    outdoor_temp: float = 3.0,
    season_on: bool = True,
    weather_entity: str | None = None,
    global_extra: dict | None = None,
):
    """Set up ZoneTherm with initial states and optionally disable dry run."""
    setup_initial_states(
        hass,
        zones,
        boiler_on=boiler_on,
        mode=mode,
        initial_temp=initial_temp,
        initial_valve=initial_valve,
        outdoor_temp=outdoor_temp,
        season_on=season_on,
    )
    entry = create_mock_entry(zones, weather_entity=weather_entity, mode=mode)
    entry.add_to_hass(hass)
    if global_extra:
        hass.config_entries.async_update_entry(entry, data={**entry.data, **global_extra})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    if not dry_run:
        await hass.services.async_call(
            "switch",
            "turn_off",
            {"entity_id": "switch.zonetherm_dry_run"},
            blocking=True,
        )
        await hass.async_block_till_done()

    return entry


async def test_proportional_calculation_with_coefficients(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test proportional valve calculation with coefficients 1.7, 1.5, 0.9, 1.0, 0.8."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(hass, default_zones, dry_run=True, initial_temp=21.0)

    # Verify standardized entity names & IDs
    assert (
        hass.states.get("switch.zonetherm_dry_run").name
        == "ZoneTherm Simulation Mode (Dry Run)"
    )
    assert (
        hass.states.get("number.zonetherm_delta_on").name
        == "ZoneTherm Boiler Start Hysteresis"
    )
    assert (
        hass.states.get("number.zonetherm_delta_off").name
        == "ZoneTherm Boiler Stop Hysteresis"
    )
    assert (
        hass.states.get("number.zonetherm_rooms_threshold").name
        == "ZoneTherm Minimum Active Zones"
    )

    # All 5 zones have 1.0°C deficit (21.0 target - 20.0 current)
    for zone in default_zones:
        hass.states.async_set(zone[CONF_TEMP_ENTITY], "20.0")
    await hass.async_block_till_done()

    kitchen_valve = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kitchen_valve.state == "95"
    assert kitchen_valve.name == "Kitchen Virtual Valve Demand"
    assert (
        hass.states.get("number.zonetherm_kitchen_coefficient").name
        == "Kitchen Heating Demand Factor"
    )
    assert (
        hass.states.get("sensor.zonetherm_kitchen_predicted_morning_temp").name
        == "Kitchen Predicted Morning Temperature"
    )
    assert (
        hass.states.get("binary_sensor.zonetherm_kitchen_hungry").name
        == "Kitchen Heat Demand"
    )

    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").state
        == "85"
    )
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "50"
    )
    assert (
        hass.states.get("sensor.zonetherm_moms_bedroom_virtual_valve").state
        == "55"
    )
    assert (
        hass.states.get("sensor.zonetherm_moms_living_room_virtual_valve").state
        == "45"
    )

    # Verify clamping to minimum 25% for small hungry deficit, 15% maintenance hold at target, and 0% on overheat
    hass.states.async_set("sensor.moms_living_room_temp", "20.7")
    hass.states.async_set("sensor.moms_bedroom_temp", "21.0")
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.zonetherm_moms_living_room_virtual_valve").state
        == "25"
    )
    assert (
        hass.states.get("sensor.zonetherm_moms_bedroom_virtual_valve").state
        == "15"
    )
    hass.states.async_set("sensor.moms_bedroom_temp", "21.5")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_moms_bedroom_virtual_valve").state
        == "0"
    )


async def test_boiler_start_threshold_small_deficit_and_15s_delay(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test boiler starts only at threshold=3, holds near-target zones at maintenance, and waits 15s."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(hass, default_zones, dry_run=False, initial_temp=21.0)
    service_recorder.clear()

    # 2 zones hungry (< 20.8°C) + 1 zone with small deficit 0.1°C (20.9°C, not hungry yet)
    hass.states.async_set("sensor.kitchen_temp", "20.0")
    hass.states.async_set("sensor.living_room_temp", "20.0")
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"
    assert (
        hass.states.get("binary_sensor.zonetherm_living_room_hungry").state
        == "on"
    )
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "off"
    assert len(service_recorder.number_set_calls) == 0
    assert len(service_recorder.switch_on_calls) == 0
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # Make 3rd zone hungry (< 20.8°C), leaving moms_bedroom with small deficit 0.1°C
    hass.states.async_set("sensor.bedroom_temp", "20.5")
    hass.states.async_set("sensor.moms_bedroom_temp", "20.9")
    await hass.async_block_till_done()

    assert hass.states.get("number.kitchen_valve_position").state == "95"
    assert hass.states.get("number.living_room_valve_position").state == "85"
    assert hass.states.get("number.living_room_valve_position_2").state == "85"
    assert hass.states.get("number.bedroom_valve_position").state == "25"
    assert hass.states.get("number.moms_bedroom_valve_position").state == "15"
    assert hass.states.get("number.moms_living_room_valve_position").state == "15"

    # Boiler must NOT be on yet before 15 seconds pass
    assert len(service_recorder.switch_on_calls) == 0
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    freezer.tick(timedelta(seconds=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(service_recorder.switch_on_calls) == 0

    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(service_recorder.switch_on_calls) == 1
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"


async def test_valve_lock_while_boiler_running(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test open valves stay locked while boiler runs even if one zone finishes."""
    freezer.move_to(datetime(2026, 11, 28, 13, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(hass, default_zones, dry_run=False, initial_temp=21.0)

    hass.states.async_set("sensor.kitchen_temp", "20.0")
    hass.states.async_set("sensor.living_room_temp", "20.0")
    hass.states.async_set("sensor.bedroom_temp", "20.0")
    hass.states.async_set("sensor.moms_bedroom_temp", "20.0")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    service_recorder.clear()

    # Kitchen finishes heating -> Kitchen drops to maintenance hold (15%), other open valves stay locked
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").state
        == "95"
    )
    assert hass.states.get("number.kitchen_valve_position").state == "15"
    assert hass.states.get("number.living_room_valve_position").state == "85"
    assert hass.states.get("number.living_room_valve_position_2").state == "85"
    assert hass.states.get("number.bedroom_valve_position").state == "50"
    assert hass.states.get("number.moms_bedroom_valve_position").state == "55"

    assert [c.data["entity_id"] for c in service_recorder.number_set_calls] == [
        "number.kitchen_valve_position"
    ]
    assert service_recorder.number_set_calls[0].data["value"] == 15


async def test_ventilation_unlocks_and_opens_valve(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test sudden 0.4°C drop during active boiler run unlocks and opens the valve."""
    freezer.move_to(datetime(2026, 11, 28, 14, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(hass, default_zones, dry_run=False, initial_temp=21.0)

    hass.states.async_set("sensor.kitchen_temp", "20.0")
    hass.states.async_set("sensor.living_room_temp", "20.0")
    hass.states.async_set("sensor.bedroom_temp", "20.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert hass.states.get("number.bedroom_valve_position").state == "25"
    service_recorder.clear()

    # Window opens in bedroom: temp drops by 0.4°C (20.5 -> 20.1)
    hass.states.async_set("sensor.bedroom_temp", "20.1")
    await hass.async_block_till_done()

    assert hass.states.get("number.bedroom_valve_position").state == "45"
    assert any(
        c.data["entity_id"] == "number.bedroom_valve_position"
        and c.data["value"] == 45
        for c in service_recorder.number_set_calls
    )

    # Cooling kitchen raises H_max; bedroom drop >= 0.3°C with < 20% valve delta still unlocks
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    await hass.async_block_till_done()
    service_recorder.clear()

    hass.states.async_set("sensor.bedroom_temp", "19.4")
    await hass.async_block_till_done()

    assert hass.states.get("number.bedroom_valve_position").state == "55"
    assert any(
        c.data["entity_id"] == "number.bedroom_valve_position"
        and c.data["value"] == 55
        for c in service_recorder.number_set_calls
    )


async def test_night_predictive_positioning_and_silent_lock(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test 21:00 predictive morning positioning with outdoor temp and overnight valve lock."""
    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        default_zones,
        dry_run=False,
        mode=MODE_ECO,
        initial_temp=21.0,
        outdoor_temp=-3.0,
    )
    await hass.async_block_till_done()
    service_recorder.clear()

    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        float(
            hass.states.get(
                "sensor.zonetherm_kitchen_predicted_morning_temp"
            ).state
        )
        == 19.0
    )
    assert (
        float(
            hass.states.get(
                "sensor.zonetherm_bedroom_predicted_morning_temp"
            ).state
        )
        == 18.33
    )
    assert hass.states.get("number.kitchen_valve_position").state == "95"
    assert hass.states.get("number.living_room_valve_position").state == "85"
    assert hass.states.get("number.living_room_valve_position_2").state == "85"
    assert hass.states.get("number.bedroom_valve_position").state == "65"
    assert hass.states.get("number.moms_bedroom_valve_position").state == "55"
    assert hass.states.get("number.moms_living_room_valve_position").state == "30"

    service_recorder.clear()

    # Overnight at 23:00: rooms cool slightly, ZERO valve movements allowed
    freezer.move_to(datetime(2026, 11, 28, 23, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.bedroom_temp", "19.0")
    await hass.async_block_till_done()

    assert len(service_recorder.number_set_calls) == 0
    assert hass.states.get("number.kitchen_valve_position").state == "95"

    # Safety override: 3 rooms drop below Eco - 0.2 (17.8°C),
    # moms_living_room at 19.0°C (> Eco+0.5, <= Comfort+0.5=21.5) stays open at 30%;
    # only when it exceeds Comfort + 0.5 (21.8°C) does it close to 0%
    hass.states.async_set("sensor.kitchen_temp", "17.5")
    hass.states.async_set("sensor.living_room_temp", "17.5")
    hass.states.async_set("sensor.bedroom_temp", "17.5")
    hass.states.async_set("sensor.moms_living_room_temp", "19.0")
    await hass.async_block_till_done()

    assert hass.states.get("number.moms_living_room_valve_position").state == "30"
    assert hass.states.get("number.kitchen_valve_position").state == "95"

    hass.states.async_set("sensor.moms_living_room_temp", "21.8")
    await hass.async_block_till_done()

    assert hass.states.get("number.moms_living_room_valve_position").state == "0"
    assert hass.states.get("number.kitchen_valve_position").state == "95"

    # Release night lock at 07:00
    freezer.move_to(datetime(2026, 11, 29, 7, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.runtime_data._night_lock_active is False


async def test_dry_run_makes_zero_service_calls(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test dry_run=True (default on install) makes zero physical service calls."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(hass, default_zones, dry_run=True, initial_temp=21.0)

    assert hass.states.get("switch.zonetherm_dry_run").state == "on"

    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.living_room_temp", "19.5")
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    hass.states.async_set("sensor.moms_bedroom_temp", "19.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "95"
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "simulated_valve"
        ]
        == 95
    )
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"
    assert hass.states.get("switch.zonetherm_dry_run").attributes["simulated_boiler_on"] is True
    assert len(service_recorder.number_set_calls) == 0
    assert len(service_recorder.switch_on_calls) == 0
    assert len(service_recorder.switch_off_calls) == 0

    hass.states.async_set(TEST_SEASON_ENTITY, "off")
    await hass.async_block_till_done()
    assert len(service_recorder.number_set_calls) == 0
    assert len(service_recorder.switch_off_calls) == 0


async def test_summer_mode_and_holiday_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test summer mode opens TRVs to 100% and holiday toggle forces Eco target."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone(
            "kitchen",
            "Kitchen",
            comfort_target=21.0,
            eco_target=18.0,
            holiday_entity="input_boolean.kitchen_holiday",
            secondary_valve="number.kitchen_valve_2",
        )
    ]
    await _setup_integration(
        hass, zones, dry_run=False, boiler_on=True, initial_temp=19.5
    )
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "95"

    hass.states.async_set("input_boolean.kitchen_holiday", "on")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "off"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "0"

    # Built-in per-room holiday switch also enforces Eco independently of external helper
    hass.states.async_set("input_boolean.kitchen_holiday", "off")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.zonetherm_kitchen_holiday_mode"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_kitchen_holiday_mode").state == "on"
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "off"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "0"

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_kitchen_holiday_mode"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_kitchen_holiday_mode").state == "off"
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    hass.states.async_set(TEST_SEASON_ENTITY, "off")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.kitchen_valve_2").state == "100"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"


async def test_config_and_options_flow(hass: HomeAssistant) -> None:
    """Test 2-step initial config flow (with apartments), room subentries, and options."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Step 1 -> directly opens apartments when builtin season + anti-freeze off
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {CONF_SEASON_MODE: SEASON_MODE_BUILTIN},
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_BOILER_CONTROL: {
                CONF_DELTA_ON: 0.4,
                CONF_DELTA_OFF: 0.1,
                CONF_ROOMS_THRESHOLD: 2,
            },
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "apartments"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Main Apartment",
                CONF_COMFORT_TARGET: 21.5,
                CONF_ECO_TARGET: 18.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: True,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "apartments_schedule"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "apartments"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Second Floor",
                CONF_COMFORT_TARGET: 22.0,
                CONF_ECO_TARGET: 19.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: False,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "apartments_schedule"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "setup_rooms"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "wizard_finish"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    global_entry = result["result"]
    await hass.async_block_till_done()

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 3
    main_apt_entry = next(e for e in entries if e.title == "Main Apartment")
    second_apt_entry = next(e for e in entries if e.title == "Second Floor")

    assert (
        hass.states.get("number.zonetherm_main_apartment_comfort_temp").state
        == "21.5"
    )
    assert (
        hass.states.get("switch.zonetherm_second_floor_holiday_mode").state
        == "off"
    )

    # Subsequent Add Entry opens Add Apartment -> Step 2 add_apartment_schedule -> add_apartment_rooms menu -> add room directly
    add_apt_result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert add_apt_result["step_id"] == "add_apartment"
    add_apt_result = await hass.config_entries.flow.async_configure(
        add_apt_result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Guest Suite",
                CONF_COMFORT_TARGET: 20.5,
                CONF_ECO_TARGET: 17.5,
            },
            SECTION_APARTMENT_SCHEDULE: {},
        },
    )
    assert add_apt_result["step_id"] == "add_apartment_schedule"
    add_apt_result = await hass.config_entries.flow.async_configure(
        add_apt_result["flow_id"], {}
    )
    assert add_apt_result["type"] is FlowResultType.MENU
    assert add_apt_result["step_id"] == "add_apartment_rooms"
    add_apt_result = await hass.config_entries.flow.async_configure(
        add_apt_result["flow_id"], {"next_step_id": "wizard_room"}
    )
    assert add_apt_result["step_id"] == "wizard_room"
    add_apt_result = await hass.config_entries.flow.async_configure(
        add_apt_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Study",
                CONF_TEMP_ENTITY: "sensor.study_temp",
                CONF_PRIMARY_VALVE: "number.study_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    assert add_apt_result["step_id"] == "add_apartment_rooms"
    add_apt_result = await hass.config_entries.flow.async_configure(
        add_apt_result["flow_id"], {"next_step_id": "add_apartment_finish"}
    )
    assert add_apt_result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    guest_entry = next(
        e for e in hass.config_entries.async_entries(DOMAIN) if e.title == "Guest Suite"
    )
    assert len(guest_entry.subentries) == 1
    assert hass.states.get("sensor.zonetherm_guest_suite_study_virtual_valve") is not None
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 4

    # 2. Add a room as a subentry INSIDE Main Apartment container in "room" mode
    sub_result = await hass.config_entries.subentries.async_init(
        (main_apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    assert sub_result["type"] is FlowResultType.FORM
    assert sub_result["step_id"] == "init"
    thermal_schema_keys = set(
        sub_result["data_schema"].schema[SECTION_THERMAL_NIGHT].schema.schema
    )
    assert CONF_HEATING_COEFFICIENT not in thermal_schema_keys
    assert CONF_NIGHT_LOSS_RATE not in thermal_schema_keys

    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Kitchen",
                CONF_TEMP_ENTITY: "sensor.kitchen_temp",
                CONF_PRIMARY_VALVE: "number.kitchen_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    assert sub_result["step_id"] == "zone_room_temps"
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {CONF_COMFORT_TARGET: 21.5, CONF_ECO_TARGET: 18.5},
    )
    assert sub_result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert len(main_apt_entry.subentries) == 1
    subentry = next(iter(main_apt_entry.subentries.values()))
    assert subentry.title == "Kitchen"
    assert subentry.data[CONF_ZONE_ID] == "main_apartment_kitchen"
    assert (
        hass.states.get(
            "number.zonetherm_main_apartment_kitchen_comfort_temp"
        ).state
        == "21.5"
    )

    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, main_apt_entry.entry_id)
    kitchen_dev = next(
        (
            d
            for d in devices
            if (
                DOMAIN,
                f"{main_apt_entry.entry_id}_zone_main_apartment_kitchen",
            )
            in d.identifiers
        ),
        None,
    )
    assert kitchen_dev is not None
    assert kitchen_dev.name == "Kitchen"

    # 3. Reconfigure Kitchen subentry to follow apartment ("apartment" mode)
    sub_result = await hass.config_entries.subentries.async_init(
        (main_apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={
            "source": SOURCE_RECONFIGURE,
            "subentry_id": subentry.subentry_id,
        },
    )
    assert sub_result["step_id"] == "init"
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Kitchen",
                CONF_TEMP_ENTITY: "sensor.kitchen_temp",
                CONF_PRIMARY_VALVE: "number.kitchen_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    assert sub_result["type"] is FlowResultType.ABORT
    assert sub_result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    updated_sub = main_apt_entry.subentries[subentry.subentry_id]
    assert updated_sub.data[CONF_TEMP_CONTROL_MODE] == TEMP_CONTROL_APARTMENT
    assert (
        hass.states.get("number.zonetherm_main_apartment_kitchen_comfort_temp")
        is None
    )

    # 4. Reconfigure Kitchen back to "room" temps and per-room weekly schedule override
    sub_result = await hass.config_entries.subentries.async_init(
        (main_apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={
            "source": SOURCE_RECONFIGURE,
            "subentry_id": subentry.subentry_id,
        },
    )
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Kitchen",
                CONF_TEMP_ENTITY: "sensor.kitchen_temp",
                CONF_PRIMARY_VALVE: "number.kitchen_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_ROOM,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
            SECTION_WEEKLY_SCHEDULE: {"mon": "07:00-10:00"},
        },
    )
    assert sub_result["step_id"] == "zone_room_temps"
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {CONF_COMFORT_TARGET: 22.0, CONF_ECO_TARGET: 18.0},
    )
    assert sub_result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    assert (
        main_apt_entry.subentries[subentry.subentry_id].data[
            CONF_COMFORT_TARGET
        ]
        == 22.0
    )
    assert (
        main_apt_entry.subentries[subentry.subentry_id].data[
            CONF_ROOM_SCHEDULE_MODE
        ]
        == ROOM_SCHEDULE_ROOM
    )
    assert (
        main_apt_entry.subentries[subentry.subentry_id].data[
            CONF_WEEKLY_SCHEDULE
        ]["mon"]
        == ["07:00-10:00"]
    )

    # 5. Edit apartment settings (always proceeds to edit_apartment_schedule)
    apt_opt = await hass.config_entries.options.async_init(
        second_apt_entry.entry_id
    )
    assert apt_opt["step_id"] == "edit_apartment"
    apt_schema = apt_opt["data_schema"].schema
    assert apt_schema[SECTION_APARTMENT_GENERAL].options["collapsed"] is False
    assert apt_schema[SECTION_APARTMENT_SCHEDULE].options["collapsed"] is False
    apt_opt = await hass.config_entries.options.async_configure(
        apt_opt["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Upper Floor",
                CONF_COMFORT_TARGET: 22.5,
                CONF_ECO_TARGET: 19.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
        },
    )
    assert apt_opt["step_id"] == "edit_apartment_schedule"
    apt_opt = await hass.config_entries.options.async_configure(
        apt_opt["flow_id"],
        {SECTION_WEEKLY_SCHEDULE: {"mon": "06:30-09:00"}},
    )
    assert apt_opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert second_apt_entry.title == "Upper Floor"
    assert second_apt_entry.data[CONF_WEEKLY_SCHEDULE]["mon"] == ["06:30-09:00"]

    hub_opt = await hass.config_entries.options.async_init(global_entry.entry_id)
    assert hub_opt["step_id"] == "global_settings"
    hub_schema = hub_opt["data_schema"].schema
    assert hub_schema[SECTION_SYSTEM_ENTITIES].options["collapsed"] is False
    assert hub_schema[SECTION_HEATING_SEASON].options["collapsed"] is False
    assert "schedule_config" not in hub_schema
    assert hub_schema[SECTION_WEATHER_OUTDOOR].options["collapsed"] is True
    assert hub_schema[SECTION_REGULATION_CYCLE].options["collapsed"] is True
    assert hub_schema[SECTION_THERMAL_MODEL].options["collapsed"] is True
    assert hub_schema[SECTION_VENTILATION_DEFAULTS].options["collapsed"] is True
    assert hub_schema[SECTION_BOILER_CONTROL].options["collapsed"] is True
    assert hub_schema[SECTION_HARDWARE_PROTECTION].options["collapsed"] is True
    assert hub_schema[SECTION_NIGHT_PROTECTION].options["collapsed"] is True
    assert hub_schema[SECTION_ANTI_SEIZE_FREEZE].options["collapsed"] is True
    assert hub_schema[SECTION_NOTIFICATIONS].options["collapsed"] is True
    hub_opt = await hass.config_entries.options.async_configure(
        hub_opt["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {
                CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            },
            SECTION_HEATING_SEASON: {CONF_SEASON_MODE: SEASON_MODE_BUILTIN},
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {CONF_UPDATE_INTERVAL: 4},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {CONF_POST_VENTILATION_DELAY: 5},
            SECTION_HARDWARE_PROTECTION: {"min_boiler_run_minutes": 8},
            SECTION_NIGHT_PROTECTION: {CONF_NIGHT_OVERHEAT_OFFSET: 1.2},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
        },
    )
    assert hub_opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert global_entry.data[CONF_UPDATE_INTERVAL] == 4
    assert global_entry.data["post_ventilation_delay"] == 5
    assert global_entry.data["min_boiler_run_minutes"] == 8
    assert global_entry.data[CONF_NIGHT_OVERHEAT_OFFSET] == 1.2

    # 6. Remove room subentry cleanly
    hass.config_entries.async_remove_subentry(main_apt_entry, subentry.subentry_id)
    await hass.async_block_till_done()
    assert len(main_apt_entry.subentries) == 0


async def test_boiler_stop_new_demand_live_entities_and_input_number(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test boiler stop, closed valve reopening, and live number entities."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone(
            "kitchen",
            "Kitchen",
            coefficient=1.0,
            comfort_target=22.0,
            eco_target=18.0,
            weekly_schedule=ALL_COMFORT_SCHEDULE,
        ),
        make_zone(
            "bedroom",
            "Bedroom",
            coefficient=1.0,
            weekly_schedule=ALL_COMFORT_SCHEDULE,
        ),
    ]

    setup_initial_states(hass, zones, initial_temp=21.0)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
            CONF_AUTO_LEARN_ENABLED: False,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()
    hass.states.async_set(TEST_OUTDOOR_TEMP_ENTITY, "unavailable")

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_kitchen_coefficient", "value": 2.0},
        blocking=True,
    )
    await hass.async_block_till_done()

    hass.states.async_set("sensor.bedroom_temp", "20.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # Minor dip within delta_on (20.9°C >= 20.8°C) keeps maintenance hold at 15% without cycling
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"

    # Bedroom drops below target - delta_on (20.5°C < 20.8°C) -> reopens to new virtual
    hass.states.async_set("sensor.bedroom_temp", "20.5")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25

    # Raise threshold to 2 and satisfy kitchen -> boiler stops without closing valves to 0%
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    service_recorder.clear()
    hass.states.async_set("sensor.kitchen_temp", "22.0")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    assert service_recorder.number_set_calls == []
    assert int(hass.states.get("number.kitchen_valve_position").state) > 0
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25

    assert (
        float(
            hass.states.get(
                "sensor.zonetherm_kitchen_predicted_morning_temp"
            ).state
        )
        == 20.5
    )


async def test_frontend_registration_storage_and_yaml_modes(
    hass: HomeAssistant,
    default_zones: list[dict],
) -> None:
    """Test automatic static path and Lovelace resource registration."""
    from homeassistant.components.lovelace.const import DOMAIN as LOVELACE_DOMAIN
    from homeassistant.components.lovelace.resources import ResourceYAMLCollection
    from custom_components.zonetherm.frontend import (
        LOVELACE_RESOURCE_URL,
        async_register_frontend,
    )

    await _setup_integration(hass, default_zones, dry_run=True)

    lovelace_data = hass.data[LOVELACE_DOMAIN]
    items = lovelace_data.resources.async_items()
    matching = [item for item in items if item.get("url") == LOVELACE_RESOURCE_URL]
    assert len(matching) == 1
    assert matching[0]["type"] == "module"
    assert LOVELACE_RESOURCE_URL == "/zonetherm/zonetherm-cards.js?v=0.34.9"

    from pathlib import Path

    js_source = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "zonetherm"
        / "frontend"
        / "zonetherm-cards.js"
    ).read_text(encoding="utf-8")
    tail = js_source[js_source.rfind("window.customCards =") :]
    assert "function escapeHtml(" in js_source
    assert "window.customCards = window.customCards || [];" in tail
    assert ".filter(" not in tail
    assert '"zonetherm-overview-card"' in tail
    assert '"heating-schedule-card"' in tail
    assert 'type: "custom:zonetherm-overview-card",' in js_source
    assert 'type: "custom:zonetherm-header-card",' in js_source
    assert 'type: "custom:zonetherm-pill-card",' in js_source
    assert 'type: "custom:heating-schedule-card",' in js_source
    assert "const realValveEnt = this._config.valve_entity;" in js_source
    assert 'ptAttr(pt, "simulated_valve")' in js_source
    assert "secondValveLineD" in js_source
    assert "_openExpandedChart" in js_source
    assert "chart-modal-backdrop" in js_source
    assert "MDI_RADIATOR_PATH" in js_source
    assert 'icon="mdi:radiator"' in js_source
    assert ".status-circle.maintaining svg.status-svg" in js_source
    assert "thermometer-check" not in js_source
    assert "room-mode-badge" not in js_source
    assert "apt-pill" in js_source
    assert "room-diff-badge" in js_source
    assert "mode-pill" not in js_source
    assert "season-bubble" not in js_source
    assert "outdoor-pill" in js_source
    assert ".header-card.summer" in js_source
    assert "Letní režim" in js_source
    assert "return cs ? `${mins} min` : `${mins} m`;" in js_source
    assert "_buildMultiRoomChartModel" in js_source
    assert "_panExpandedChart" in js_source
    assert "chart-room-chip" in js_source
    assert "data-chart-hours" in js_source
    assert "data-chart-view" in js_source
    assert "data-chart-metric" in js_source
    assert "chart-stack-list" in js_source

    await async_register_frontend(hass)
    items_after = lovelace_data.resources.async_items()
    assert (
        len([i for i in items_after if i.get("url") == LOVELACE_RESOURCE_URL]) == 1
    )

    lovelace_data.resources = ResourceYAMLCollection([])
    await async_register_frontend(hass)


async def test_night_predictive_uses_weather_hourly_forecast(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test 21:00 night predictive mode averages 10h forecast from weather.get_forecasts."""
    weather_entity = "weather.met_no_home"
    forecast_calls: list[dict] = []

    hourly_entries = [
        {
            "datetime": (
                f"2026-11-28T{21 + i:02d}:00:00+01:00"
                if i < 3
                else f"2026-11-29T{i - 3:02d}:00:00+01:00"
            ),
            "temperature": -4.0 if i % 2 == 0 else 0.0,
        }
        for i in range(10)
    ] + [
        {"datetime": "2026-11-29T07:00:00+01:00", "temperature": 10.0},
        {"datetime": "2026-11-29T08:00:00+01:00", "temperature": 10.0},
    ]

    async def handle_get_forecasts(call: ServiceCall) -> dict:
        forecast_calls.append(dict(call.data))
        return {weather_entity: {"forecast": hourly_entries}}

    hass.services.async_register(
        "weather",
        "get_forecasts",
        handle_get_forecasts,
        supports_response=SupportsResponse.ONLY,
    )
    hass.states.async_set(weather_entity, "cloudy")

    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        default_zones,
        dry_run=False,
        mode=MODE_ECO,
        initial_temp=21.0,
        outdoor_temp=6.0,
        weather_entity=weather_entity,
    )
    await hass.async_block_till_done()
    service_recorder.clear()

    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert len(forecast_calls) == 1
    assert forecast_calls[0] == {"entity_id": weather_entity, "type": "hourly"}

    kitchen_pred = hass.states.get(
        "sensor.zonetherm_kitchen_predicted_morning_temp"
    )
    assert float(kitchen_pred.state) == 19.08
    assert kitchen_pred.attributes["avg_night_outdoor_temp"] == -2.0
    assert kitchen_pred.attributes["outdoor_factor"] == round(23.0 / 18.0, 3)

    assert (
        float(
            hass.states.get(
                "sensor.zonetherm_bedroom_predicted_morning_temp"
            ).state
        )
        == 18.44
    )
    assert hass.states.get("number.kitchen_valve_position").state == "95"
    assert hass.states.get("number.living_room_valve_position").state == "85"
    assert hass.states.get("number.bedroom_valve_position").state == "65"
    assert hass.states.get("number.moms_bedroom_valve_position").state == "55"
    assert hass.states.get("number.moms_living_room_valve_position").state == "30"

    freezer.move_to(datetime(2026, 11, 28, 22, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set("sensor.kitchen_temp", "19.8")
    await hass.async_block_till_done()
    assert len(forecast_calls) == 1
    assert (
        float(
            hass.states.get(
                "sensor.zonetherm_kitchen_predicted_morning_temp"
            ).state
        )
        == 19.08
    )


async def test_night_predictive_weather_fallback_to_outdoor_sensor(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Test fallback to outdoor sensor when weather.get_forecasts returns empty."""
    weather_entity = "weather.met_no_home"

    async def handle_empty_forecasts(call: ServiceCall) -> dict:
        return {weather_entity: {"forecast": []}}

    hass.services.async_register(
        "weather",
        "get_forecasts",
        handle_empty_forecasts,
        supports_response=SupportsResponse.ONLY,
    )
    hass.states.async_set(weather_entity, "cloudy")

    freezer.move_to(datetime(2026, 11, 28, 21, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        default_zones,
        dry_run=True,
        initial_temp=21.0,
        outdoor_temp=-3.0,
        weather_entity=weather_entity,
    )

    kitchen_pred = hass.states.get(
        "sensor.zonetherm_kitchen_predicted_morning_temp"
    )
    assert float(kitchen_pred.state) == 19.0
    assert kitchen_pred.attributes["avg_night_outdoor_temp"] == -3.0
    assert kitchen_pred.attributes["outdoor_factor"] == round(24.0 / 18.0, 3)


async def test_apartment_and_room_modes_live_control(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test Apartment and per-Room temperature modes together with apartment holiday."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    apartments = [
        {
            CONF_APARTMENT_ID: "main_apartment",
            CONF_APARTMENT_NAME: "Main Apartment",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 18.0,
            CONF_WEEKLY_SCHEDULE: ALL_COMFORT_SCHEDULE,
        }
    ]
    zones = [
        {
            **make_zone("living_room", "Living Room", coefficient=1.0),
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_APARTMENT_ID: "main_apartment",
        },
        {
            **make_zone(
                "bedroom",
                "Bedroom",
                coefficient=1.0,
                comfort_target=19.5,
                eco_target=17.0,
            ),
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
            CONF_APARTMENT_ID: "main_apartment",
        },
        {
            **make_zone(
                "kitchen",
                "Kitchen",
                coefficient=1.0,
                comfort_target=22.0,
                eco_target=18.0,
                weekly_schedule=ALL_COMFORT_SCHEDULE,
            ),
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
        },
    ]

    setup_initial_states(hass, zones, initial_temp=20.5)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        version=3,
        data={
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
        },
        options={CONF_APARTMENTS: apartments, CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "on"
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "off"
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    await hass.services.async_call(
        "number",
        "set_value",
        {
            "entity_id": "number.zonetherm_main_apartment_comfort_temp",
            "value": 23.0,
        },
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {
            "entity_id": "number.zonetherm_bedroom_comfort_temp",
            "value": 21.5,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "on"

    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.zonetherm_main_apartment_holiday_mode"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "off"
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "off"
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"


async def test_optional_mode_and_season_defaults(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test ZoneTherm defaults to Comfort mode and heating season ON when omitted."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [make_zone("kitchen", "Kitchen", comfort_target=21.0)]
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set("sensor.kitchen_temp", "20.0")
    hass.states.async_set("number.kitchen_valve_position", "0")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "95"


async def test_multi_apartment_containers_share_single_boiler_quorum(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test two separate apartment ConfigEntries share one coordinator & boiler quorum."""
    from custom_components.zonetherm.const import (
        CONF_ENTRY_TYPE,
        ENTRY_TYPE_APARTMENT,
        ENTRY_TYPE_GLOBAL,
    )

    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set("sensor.apt_alpha_obyvak_temp", "20.0")
    hass.states.async_set("sensor.apt_alpha_loznice_temp", "20.0")
    hass.states.async_set("sensor.apt_beta_obyvak_temp", "20.0")
    hass.states.async_set("number.apt_alpha_obyvak_valve", "0")
    hass.states.async_set("number.apt_alpha_loznice_valve", "0")
    hass.states.async_set("number.apt_beta_obyvak_valve", "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
        },
    )
    apt_alpha = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Alpha",
        unique_id=f"{DOMAIN}_apt_alpha",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_alpha",
            CONF_APARTMENT_NAME: "Apt Alpha",
            CONF_COMFORT_TARGET: 21.5,
            CONF_ECO_TARGET: 18.0,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_alpha_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.apt_alpha_obyvak_temp",
                    CONF_PRIMARY_VALVE: "number.apt_alpha_obyvak_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Ložnice",
                "unique_id": "apt_alpha_loznice",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_loznice",
                    CONF_ZONE_NAME: "Ložnice",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.apt_alpha_loznice_temp",
                    CONF_PRIMARY_VALVE: "number.apt_alpha_loznice_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )
    apt_beta = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Beta",
        unique_id=f"{DOMAIN}_apt_beta",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_beta",
            CONF_APARTMENT_NAME: "Apt Beta",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 18.5,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_beta_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_beta_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.apt_beta_obyvak_temp",
                    CONF_PRIMARY_VALVE: "number.apt_beta_obyvak_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            }
        ],
    )

    for entry in (global_entry, apt_alpha, apt_beta):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Verify both apartments can have their own "Obývák" with unique entity IDs
    assert hass.states.get("binary_sensor.zonetherm_apt_alpha_obyvak_hungry").state == "on"
    assert hass.states.get("binary_sensor.zonetherm_apt_beta_obyvak_hungry").state == "on"

    # Cross-apartment proportional balancing: Apt Beta Obývák has 2.0°C deficit (95%),
    # Apt Alpha rooms have 1.5°C deficit -> round((1.5/2.0)*95/5)*5 = 70%
    assert hass.states.get("sensor.zonetherm_apt_beta_obyvak_virtual_valve").state == "95"
    assert hass.states.get("sensor.zonetherm_apt_alpha_obyvak_virtual_valve").state == "70"

    # Disable dry_run -> 2 hungry rooms in Apt Alpha + 1 in Apt Beta = 3 >= threshold -> starts boiler
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # Holiday on Apt Alpha drops both Apt Alpha rooms to Eco (18.0 -> not hungry),
    # leaving only 1 hungry room in Apt Beta -> boiler stops!
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.zonetherm_apt_alpha_holiday_mode"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"


async def test_room_presets_and_icons(hass: HomeAssistant) -> None:
    """Test preset room names (with localized resolution), custom names, and icons."""
    hass.config.language = "cs"

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {},
            SECTION_WEATHER_OUTDOOR: {},
            SECTION_REGULATION_CYCLE: {},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {},
        },
    )
    assert result["step_id"] == "apartments"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Apt Alpha",
                CONF_ICON: "mdi:home-floor-1",
                CONF_COMFORT_TARGET: 21.5,
                CONF_ECO_TARGET: 18.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: False,
        },
    )
    assert result["step_id"] == "apartments_schedule"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "setup_rooms"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "wizard_finish"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    apt_entry = next(
        e for e in hass.config_entries.async_entries(DOMAIN) if e.title == "Apt Alpha"
    )
    assert (
        hass.states.get("number.zonetherm_apt_alpha_comfort_temp").attributes[
            "icon"
        ]
        == "mdi:home-floor-1"
    )

    # 1. Pick preset "living_room" in Czech HA without overriding icon -> "Obývací pokoj" + mdi:sofa
    sub_result = await hass.config_entries.subentries.async_init(
        (apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "living_room",
                CONF_TEMP_ENTITY: "sensor.living_temp",
                CONF_PRIMARY_VALVE: "number.living_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    assert sub_result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    preset_sub = next(iter(apt_entry.subentries.values()))
    assert preset_sub.title == "Obývací pokoj"
    assert preset_sub.data[CONF_ICON] == "mdi:sofa"
    assert (
        hass.states.get(
            "sensor.zonetherm_apt_alpha_obyvaci_pokoj_virtual_valve"
        ).attributes["icon"]
        == "mdi:sofa"
    )

    # 2. Enter custom room name + custom icon
    sub_result = await hass.config_entries.subentries.async_init(
        (apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Zimní zahrada",
                CONF_ICON: "mdi:flower",
                CONF_TEMP_ENTITY: "sensor.garden_temp",
                CONF_PRIMARY_VALVE: "number.garden_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    assert sub_result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert (
        hass.states.get(
            "sensor.zonetherm_apt_alpha_zimni_zahrada_virtual_valve"
        ).attributes["icon"]
        == "mdi:flower"
    )


async def test_dashboard_layout_prefill_and_battery_discovery(
    hass: HomeAssistant,
) -> None:
    """Test dashboard layout API auto-fills apartments, rooms, and TRV battery sensors."""
    from homeassistant.components.websocket_api.const import DOMAIN as WS_DOMAIN
    from homeassistant.helpers import entity_registry as er

    from custom_components.zonetherm.frontend import build_dashboard_layout

    hass.config.language = "cs"

    # Register a TRV valve and matching battery sensor on the same device
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    dummy_entry = MockConfigEntry(domain="zigbee_test", data={})
    dummy_entry.add_to_hass(hass)
    trv_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("zigbee_test", "trv_1")},
        name="Living Room TRV",
    )
    valve_reg = ent_reg.async_get_or_create(
        "number",
        "zigbee_test",
        "trv_1_valve",
        config_entry=dummy_entry,
        device_id=trv_dev.id,
        suggested_object_id="obyvak_valve",
    )
    bat_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "trv_1_battery",
        config_entry=dummy_entry,
        device_id=trv_dev.id,
        suggested_object_id="obyvak_trv_battery",
        original_device_class="battery",
    )
    temp_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("zigbee_test", "therm_1")},
        name="Living Room Thermometer",
    )
    temp_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "therm_1_temp",
        config_entry=dummy_entry,
        device_id=temp_dev.id,
        suggested_object_id="obyvak_temp",
    )
    temp_bat_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "therm_1_battery",
        config_entry=dummy_entry,
        device_id=temp_dev.id,
        suggested_object_id="obyvak_therm_battery",
        original_device_class="battery",
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {
                CONF_SEASON_MODE: SEASON_MODE_EXTERNAL,
                CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            },
            SECTION_WEATHER_OUTDOOR: {},
            SECTION_REGULATION_CYCLE: {},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {},
        },
    )
    assert result["step_id"] == "apartments"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Apt Beta",
                CONF_ICON: "mdi:home-account",
                CONF_COMFORT_TARGET: 22.0,
                CONF_ECO_TARGET: 18.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: True,
        },
    )
    assert result["step_id"] == "apartments_schedule"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "apartments"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Wing C",
                CONF_ICON: "mdi:home",
                CONF_COMFORT_TARGET: 20.0,
                CONF_ECO_TARGET: 17.5,
            },
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: False,
        },
    )
    assert result["step_id"] == "apartments_schedule"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "setup_rooms"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "wizard_finish"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    entries = hass.config_entries.async_entries(DOMAIN)
    apt_beta_entry = next(e for e in entries if e.title == "Apt Beta")
    wing_c_entry = next(e for e in entries if e.title == "Wing C")

    sub1 = await hass.config_entries.subentries.async_init(
        (apt_beta_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    await hass.config_entries.subentries.async_configure(
        sub1["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "living_room",
                CONF_TEMP_ENTITY: temp_reg.entity_id,
                CONF_PRIMARY_VALVE: valve_reg.entity_id,
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {},
        },
    )
    sub2 = await hass.config_entries.subentries.async_init(
        (wing_c_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    sub2 = await hass.config_entries.subentries.async_configure(
        sub2["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "bedroom",
                CONF_TEMP_ENTITY: "sensor.loznice_temp",
                CONF_TEMP_BATTERY_ENTITY: "sensor.loznice_teplomer_baterie",
                CONF_PRIMARY_VALVE: "number.loznice_valve",
                "battery_entity": "sensor.loznice_baterie_1",
                "battery_entity_2": "sensor.loznice_baterie_2",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {
                CONF_CHART_URL: "https://grafana.local/d/bedroom",
            },
        },
    )
    assert sub2["step_id"] == "zone_room_temps"
    sub2 = await hass.config_entries.subentries.async_configure(
        sub2["flow_id"],
        {
            CONF_COMFORT_TARGET: 20.5,
            CONF_ECO_TARGET: 17.0,
        },
    )
    assert sub2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert "zonetherm/dashboard_config" in hass.data[WS_DOMAIN]
    dry_run_state = hass.states.get("switch.zonetherm_dry_run")
    assert dry_run_state.attributes["boiler_entity"] == TEST_BOILER_ENTITY
    assert "mode_entity" not in dry_run_state.attributes
    assert dry_run_state.attributes["season_entity"] == TEST_SEASON_ENTITY

    layout = build_dashboard_layout(hass)
    assert layout["title"] == "Vytápění"
    assert layout["header"]["boiler_entity"] == TEST_BOILER_ENTITY
    assert "mode_entity" not in layout["header"]
    assert layout["header"]["season_entity"] == TEST_SEASON_ENTITY
    assert layout["header"]["rooms_threshold_entity"] == "number.zonetherm_rooms_threshold"
    assert len(layout["header"]["apartments"]) == 2
    assert len(layout["apartments"]) == 2

    apt_beta_layout = next(
        a for a in layout["apartments"] if a["name"] == "Apt Beta"
    )
    assert apt_beta_layout["icon"] == "mdi:home-account"
    assert len(apt_beta_layout["rooms"]) == 1
    room1_card = apt_beta_layout["rooms"][0]["card"]
    assert room1_card["type"] == "custom:zonetherm-pill-card"
    assert room1_card["room_name"] == "Obývací pokoj"
    assert room1_card["temp_control_mode"] == TEMP_CONTROL_APARTMENT
    assert room1_card["apartment_name"] == "Apt Beta"
    assert room1_card["comfort_entity"] == "number.zonetherm_apt_beta_comfort_temp"
    assert room1_card["eco_entity"] == "number.zonetherm_apt_beta_eco_temp"
    assert room1_card["apt_holiday_entity"] == "switch.zonetherm_apt_beta_holiday_mode"
    assert (
        room1_card["holiday_entity"]
        == "switch.zonetherm_apt_beta_obyvaci_pokoj_holiday_mode"
    )
    assert room1_card["battery_entity"] == bat_reg.entity_id
    assert room1_card["temp_battery_entity"] == temp_bat_reg.entity_id
    assert (
        room1_card["virtual_valve_entity"]
        == "sensor.zonetherm_apt_beta_obyvaci_pokoj_virtual_valve"
    )

    wing_c_layout = next(
        a for a in layout["apartments"] if a["name"] == "Wing C"
    )
    assert len(wing_c_layout["rooms"]) == 1
    room2_card = wing_c_layout["rooms"][0]["card"]
    assert room2_card["room_name"] == "Ložnice"
    assert room2_card["temp_control_mode"] == TEMP_CONTROL_ROOM
    assert room2_card["apartment_name"] == "Wing C"
    assert room2_card["chart_url"] == "https://grafana.local/d/bedroom"
    assert room2_card["battery_entity"] == "sensor.loznice_baterie_1"
    assert room2_card["battery_entity_2"] == "sensor.loznice_baterie_2"
    assert room2_card["temp_battery_entity"] == "sensor.loznice_teplomer_baterie"
    assert (
        room2_card["comfort_entity"]
        == "number.zonetherm_wing_c_loznice_comfort_temp"
    )
    assert (
        room2_card["holiday_entity"]
        == "switch.zonetherm_wing_c_loznice_holiday_mode"
    )
    assert (
        room2_card["eco_entity"]
        == "number.zonetherm_wing_c_loznice_eco_temp"
    )
    assert (
        hass.states.get("switch.zonetherm_apt_beta_obyvaci_pokoj_holiday_mode").state
        == "off"
    )
    assert (
        hass.states.get("switch.zonetherm_wing_c_loznice_holiday_mode").state
        == "off"
    )
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.zonetherm_wing_c_loznice_holiday_mode"},
        blocking=True,
    )
    assert (
        hass.states.get("switch.zonetherm_wing_c_loznice_holiday_mode").state
        == "on"
    )


async def test_simulated_time_service_triggers_night_mode_and_resets(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    default_zones: list[dict],
) -> None:
    """Test zonetherm.set_simulated_time toggles night mode live and resets on dry_run off."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        default_zones,
        dry_run=True,
        initial_temp=21.0,
        outdoor_temp=-3.0,
    )

    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is False
    )

    # Simulate 21:00 night mode while real clock is still 12:00
    await hass.services.async_call(
        DOMAIN,
        "set_simulated_time",
        {"mode": "night"},
        blocking=True,
    )
    await hass.async_block_till_done()

    dry_attrs = hass.states.get("switch.zonetherm_dry_run").attributes
    assert dry_attrs["simulated_hour"] == 21
    assert dry_attrs["night_lock_active"] is True
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "simulated_valve"
        ]
        == 95
    )

    # Switch back to simulated day (12:00) -> unlocks night mode
    await hass.services.async_call(
        DOMAIN,
        "set_simulated_time",
        {"mode": "day"},
        blocking=True,
    )
    await hass.async_block_till_done()
    dry_attrs = hass.states.get("switch.zonetherm_dry_run").attributes
    assert dry_attrs["simulated_hour"] == 12
    assert dry_attrs["night_lock_active"] is False

    # Back to night, then turning off dry_run must reset simulated_hour to None
    await hass.services.async_call(
        DOMAIN,
        "set_simulated_time",
        {"hour": 22},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["simulated_hour"] == 22

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()
    dry_attrs = hass.states.get("switch.zonetherm_dry_run").attributes
    assert dry_attrs["simulated_hour"] is None
    assert dry_attrs["night_lock_active"] is False


async def test_daytime_30min_thermal_cycle_simulation(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
    default_zones: list[dict],
) -> None:
    """Simulate a full 30-minute accelerated daytime cool-down -> boiler ON -> heat-up -> OFF cycle."""
    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        default_zones,
        dry_run=False,
        boiler_on=False,
        initial_temp=21.02,
        outdoor_temp=3.0,
    )

    temps = {
        "kitchen": ("sensor.kitchen_temp", 1.7, 1.15),
        "living_room": ("sensor.living_room_temp", 1.0, 1.0),
        "bedroom": ("sensor.bedroom_temp", 0.8, 1.2),
        "moms_bedroom": ("sensor.moms_bedroom_temp", 1.0, 1.1),
        "moms_living_room": ("sensor.moms_living_room_temp", 1.2, 0.95),
    }
    valve_entities = {
        "kitchen": "number.kitchen_valve_position",
        "living_room": "number.living_room_valve_position",
        "bedroom": "number.bedroom_valve_position",
        "moms_bedroom": "number.moms_bedroom_valve_position",
        "moms_living_room": "number.moms_living_room_valve_position",
    }

    saw_cooldown = False
    saw_boiler_on = False
    saw_boiler_off_after_heating = False
    dt_hours = 1.0 / 60.0  # 1 simulated minute per step (30 steps = 30 min)

    for step in range(90):
        # Advance 1 simulated minute (first step +20s covers the 15s boiler delay)
        freezer.tick(timedelta(seconds=60))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        boiler_on = hass.states.get(TEST_BOILER_ENTITY).state == "on"
        if boiler_on:
            saw_boiler_on = True
        elif saw_boiler_on:
            saw_boiler_off_after_heating = True
            break

        for zid, (temp_ent, coeff, loss_mult) in temps.items():
            cur_t = float(hass.states.get(temp_ent).state)
            valve_pct = float(hass.states.get(valve_entities[zid]).state)
            cool_rate = ((cur_t - 3.0) / 18.0) * 1.1 * loss_mult / max(coeff, 0.3)
            heat_rate = (4.2 * coeff * (valve_pct / 100.0)) if (boiler_on and valve_pct > 0) else 0.0
            next_t = round(max(10.0, min(30.0, cur_t + (heat_rate - cool_rate) * dt_hours)), 2)
            if not boiler_on and next_t < cur_t:
                saw_cooldown = True
            hass.states.async_set(temp_ent, str(next_t))

        await hass.async_block_till_done()

    assert saw_cooldown is True
    assert saw_boiler_on is True
    assert saw_boiler_off_after_heating is True
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"


async def test_night_thermal_cycle_dual_trv_overheat_and_unlock(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test multi-apartment night cycle: 21:00 lock, silent Eco heating, dual-TRV overheat -> 0%, 07:00 unlock."""
    from custom_components.zonetherm.const import (
        CONF_ENTRY_TYPE,
        CONF_SECONDARY_VALVE,
        ENTRY_TYPE_APARTMENT,
        ENTRY_TYPE_GLOBAL,
    )

    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set(TEST_SEASON_ENTITY, "on")
    hass.states.async_set(TEST_OUTDOOR_TEMP_ENTITY, "-3.0")

    room_temps = {
        "sensor.k_obyvak_t": "20.1",
        "sensor.k_kuchyne_t": "20.0",
        "sensor.k_loznice_t": "20.0",
        "sensor.b_obyvak_t": "18.6",
        "sensor.b_loznice_t": "19.1",
    }
    for eid, val in room_temps.items():
        hass.states.async_set(eid, val)
    for vid in (
        "number.k_obyvak_v1",
        "number.k_obyvak_v2",
        "number.k_kuchyne_v",
        "number.k_loznice_v",
        "number.b_obyvak_v",
        "number.b_loznice_v",
    ):
        hass.states.async_set(vid, "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
        },
    )
    apt_beta = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Beta",
        unique_id=f"{DOMAIN}_apt_beta",
        version=3,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_beta",
            CONF_APARTMENT_NAME: "Apt Beta",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 20.0,
            CONF_WEEKLY_SCHEDULE: ALL_ECO_SCHEDULE,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_beta_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_beta_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.k_obyvak_t",
                    CONF_PRIMARY_VALVE: "number.k_obyvak_v1",
                    CONF_SECONDARY_VALVE: "number.k_obyvak_v2",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Kuchyně",
                "unique_id": "apt_beta_kuchyne",
                "data": {
                    CONF_ZONE_ID: "apt_beta_kuchyne",
                    CONF_ZONE_NAME: "Kuchyně",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.k_kuchyne_t",
                    CONF_PRIMARY_VALVE: "number.k_kuchyne_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Ložnice",
                "unique_id": "apt_beta_loznice",
                "data": {
                    CONF_ZONE_ID: "apt_beta_loznice",
                    CONF_ZONE_NAME: "Ložnice",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.k_loznice_t",
                    CONF_PRIMARY_VALVE: "number.k_loznice_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )
    apt_alpha = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Alpha",
        unique_id=f"{DOMAIN}_apt_alpha",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_alpha",
            CONF_APARTMENT_NAME: "Apt Alpha",
            CONF_COMFORT_TARGET: 20.0,
            CONF_ECO_TARGET: 19.0,
            CONF_WEEKLY_SCHEDULE: ALL_ECO_SCHEDULE,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_alpha_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_COMFORT_TARGET: 19.5,
                    CONF_ECO_TARGET: 18.5,
                    CONF_TEMP_ENTITY: "sensor.b_obyvak_t",
                    CONF_PRIMARY_VALVE: "number.b_obyvak_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Ložnice",
                "unique_id": "apt_alpha_loznice",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_loznice",
                    CONF_ZONE_NAME: "Ložnice",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_COMFORT_TARGET: 20.0,
                    CONF_ECO_TARGET: 19.0,
                    CONF_TEMP_ENTITY: "sensor.b_loznice_t",
                    CONF_PRIMARY_VALVE: "number.b_loznice_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )

    for entry in (global_entry, apt_beta, apt_alpha):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()
    service_recorder.clear()

    # 1. Trigger 21:00 predictive morning positioning & silent night lock
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is True
    )
    locked_v1 = int(hass.states.get("number.k_obyvak_v1").state)
    locked_v2 = int(hass.states.get("number.k_obyvak_v2").state)
    locked_kitchen = int(hass.states.get("number.k_kuchyne_v").state)
    assert locked_v1 > 0 and locked_v1 == locked_v2
    assert locked_kitchen == 95

    service_recorder.clear()

    # 2. Rooms cool below Eco threshold -> boiler starts after 15s delay with ZERO valve moves
    hass.states.async_set("sensor.k_kuchyne_t", "19.5")
    hass.states.async_set("sensor.k_loznice_t", "19.5")
    hass.states.async_set("sensor.b_obyvak_t", "18.1")
    hass.states.async_set("sensor.b_loznice_t", "18.6")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert len(service_recorder.number_set_calls) == 0

    # 3. Overheat ONLY dual-TRV room Beta Obývák (> Comfort 22.0 + 0.5 = 22.5°C) -> both TRVs close to 0%
    # (20.8°C > Eco 20.0 + 0.5 must NOT close it prematurely)
    hass.states.async_set("sensor.k_obyvak_t", "20.8")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.k_obyvak_v1").state) == locked_v1
    assert int(hass.states.get("number.k_obyvak_v2").state) == locked_v2

    hass.states.async_set("sensor.k_obyvak_t", "22.8")
    await hass.async_block_till_done()

    assert hass.states.get("number.k_obyvak_v1").state == "0"
    assert hass.states.get("number.k_obyvak_v2").state == "0"
    assert int(hass.states.get("number.k_kuchyne_v").state) == locked_kitchen

    # 4. Rooms heat above Eco -> boiler turns off; once k_obyvak cools <= 22.5°C, TRVs restore morning position
    hass.states.async_set("sensor.k_kuchyne_t", "20.1")
    hass.states.async_set("sensor.k_loznice_t", "20.1")
    hass.states.async_set("sensor.b_obyvak_t", "18.6")
    hass.states.async_set("sensor.k_obyvak_t", "20.2")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert int(hass.states.get("number.k_obyvak_v1").state) > 0
    assert (
        hass.states.get("number.k_obyvak_v1").state
        == hass.states.get("number.k_obyvak_v2").state
    )

    freezer.move_to(datetime(2026, 11, 29, 7, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is False
    )


async def test_night_lock_morning_comfort_transition_does_not_close_valves(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test Comfort start at 07:00 during active night lock (until 07:30) keeps pre-opened TRVs open."""
    from custom_components.zonetherm.const import (
        CONF_ENTRY_TYPE,
        ENTRY_TYPE_APARTMENT,
        ENTRY_TYPE_GLOBAL,
    )

    freezer.move_to(datetime(2026, 11, 28, 21, 29, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set(TEST_SEASON_ENTITY, "on")
    hass.states.async_set(TEST_OUTDOOR_TEMP_ENTITY, "-3.0")
    hass.states.async_set("sensor.living_t", "21.5")
    hass.states.async_set("number.living_v", "0")

    weekly = {
        day: ["07:00-21:30"]
        for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    }
    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
        },
    )
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Kadlecovi",
        unique_id=f"{DOMAIN}_apt_k",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_k",
            CONF_APARTMENT_NAME: "Kadlecovi",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 18.0,
            CONF_NIGHT_START: "21:30",
            CONF_NIGHT_END: "07:30",
            CONF_WEEKLY_SCHEDULE: weekly,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_k_living",
                "data": {
                    CONF_ZONE_ID: "apt_k_living",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_k",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.living_t",
                    CONF_PRIMARY_VALVE: "number.living_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )

    for entry in (global_entry, apt_entry):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()

    # 21:30 triggers night lock (until 07:30) and pre-opens TRV based on morning prediction
    freezer.move_to(datetime(2026, 11, 28, 21, 30, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is True
    )
    preopened = int(hass.states.get("number.living_v").state)
    assert preopened > 0

    # Overnight room cools to 19.2 °C (above Eco+0.5=18.5, below Comfort=22.0)
    hass.states.async_set("sensor.living_t", "19.2")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # 07:00 Comfort starts while night lock stays active until 07:30
    service_recorder.clear()
    freezer.move_to(datetime(2026, 11, 29, 7, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is True
    )
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.living_v").state) == preopened
    assert len(service_recorder.number_set_calls) == 0

    # Overheating above Comfort+0.5 (22.5 °C) still triggers safety close
    hass.states.async_set("sensor.living_t", "22.8")
    await hass.async_block_till_done()
    assert hass.states.get("number.living_v").state == "0"


async def test_mixed_night_mode_locked_and_unlocked_zones(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test mixed night mode: locked bedroom holds 21:00 valve while unlocked living room tracks demand."""
    zones = [
        make_zone(
            "bedroom",
            "Bedroom",
            coefficient=1.0,
            night_loss_rate=0.20,
            comfort_target=21.0,
            eco_target=18.0,
            night_lock_enabled=True,
        ),
        make_zone(
            "living_room",
            "Living Room",
            coefficient=1.2,
            night_loss_rate=0.15,
            comfort_target=21.0,
            eco_target=20.0,
            night_lock_enabled=False,
        ),
        make_zone(
            "office",
            "Office",
            coefficient=1.0,
            night_loss_rate=0.15,
            comfort_target=21.0,
            eco_target=19.0,
            night_lock_enabled=False,
        ),
        make_zone(
            "hallway",
            "Hallway",
            coefficient=1.0,
            night_loss_rate=0.15,
            comfort_target=21.0,
            eco_target=19.0,
            night_lock_enabled=False,
        ),
    ]

    # Start just before 21:00 in Eco mode with comfortable temperatures (no demand yet)
    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=21.2,
        outdoor_temp=-3.0,
    )
    hass.states.async_set("sensor.bedroom_temp", "18.3")
    await hass.async_block_till_done()
    service_recorder.clear()

    # Check virtual valve night_lock_enabled attribute exposed for frontend cards
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "night_lock_enabled"
        ]
        is True
    )
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes[
            "night_lock_enabled"
        ]
        is False
    )

    # 1. Cross 21:00 -> ONLY locked bedroom pre-positions (to 95%), unlocked zones stay at 0%
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("number.bedroom_valve_position").state == "95"
    assert hass.states.get("number.living_room_valve_position").state == "0"
    assert hass.states.get("number.office_valve_position").state == "0"
    assert hass.states.get("number.hallway_valve_position").state == "0"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # Verify bedroom's pre-warm valve alone did NOT trigger boiler when hungry < 3
    service_recorder.clear()

    # 2. At 21:30, unlocked zones become hungry (< Eco - 0.2) -> unlocked valves open, boiler starts,
    # while locked bedroom's valve NEVER moves!
    freezer.move_to(datetime(2026, 11, 28, 21, 30, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set("sensor.living_room_temp", "19.0")
    hass.states.async_set("sensor.office_temp", "18.5")
    hass.states.async_set("sensor.hallway_temp", "18.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25
    assert int(hass.states.get("number.office_valve_position").state) >= 25
    assert int(hass.states.get("number.hallway_valve_position").state) >= 25
    assert hass.states.get("number.bedroom_valve_position").state == "95"
    assert not any(
        c.data.get("entity_id") == "number.bedroom_valve_position"
        for c in service_recorder.number_set_calls
    )

    # 3. Unlocked zones reach target -> boiler stops without slamming unlocked valves to 0%,
    # while locked bedroom PRESERVES its 95% night position silently!
    service_recorder.clear()
    hass.states.async_set("sensor.living_room_temp", "20.2")
    hass.states.async_set("sensor.office_temp", "19.2")
    hass.states.async_set("sensor.hallway_temp", "19.2")
    await hass.async_block_till_done()

    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert service_recorder.number_set_calls == []
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25
    assert int(hass.states.get("number.office_valve_position").state) >= 25
    assert int(hass.states.get("number.hallway_valve_position").state) >= 25
    assert hass.states.get("number.bedroom_valve_position").state == "95"
    assert not any(
        c.data.get("entity_id") == "number.bedroom_valve_position"
        for c in service_recorder.number_set_calls
    )

    # 4. At 07:00, night lock releases and all zones resume daytime control
    freezer.move_to(datetime(2026, 11, 29, 7, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes[
            "night_lock_active"
        ]
        is False
    )


async def test_per_apartment_custom_night_schedules(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test per-apartment custom night_start/night_end schedules across apartments & cards."""
    from custom_components.zonetherm.frontend import build_dashboard_layout

    apartments = [
        {
            CONF_APARTMENT_ID: "apt_early",
            CONF_APARTMENT_NAME: "Early Apartment",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 19.0,
            CONF_NIGHT_START: "20:30:00",
            CONF_NIGHT_END: "06:00:00",
            CONF_WEEKLY_SCHEDULE: ALL_ECO_SCHEDULE,
        },
        {
            CONF_APARTMENT_ID: "apt_late",
            CONF_APARTMENT_NAME: "Late Apartment",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 19.0,
            CONF_NIGHT_START: "22:30:00",
            CONF_NIGHT_END: "08:00:00",
            CONF_WEEKLY_SCHEDULE: ALL_ECO_SCHEDULE,
        },
    ]
    zones = [
        {
            **make_zone("early_bed", "Early Bedroom", coefficient=1.2, night_loss_rate=0.25),
            CONF_APARTMENT_ID: "apt_early",
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_NIGHT_LOCK_ENABLED: True,
        },
        {
            **make_zone("late_bed", "Late Bedroom", coefficient=1.2, night_loss_rate=0.25),
            CONF_APARTMENT_ID: "apt_late",
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_NIGHT_LOCK_ENABLED: True,
        },
        {
            **make_zone("late_living", "Late Living", coefficient=1.0, night_loss_rate=0.15),
            CONF_APARTMENT_ID: "apt_late",
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_NIGHT_LOCK_ENABLED: True,
        },
    ]

    freezer.move_to(datetime(2026, 11, 28, 20, 29, 0, tzinfo=PRAGUE_TZ))
    setup_initial_states(
        hass,
        zones,
        boiler_on=False,
        initial_temp=21.2,
        outdoor_temp=-3.0,
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
        },
        options={CONF_APARTMENTS: apartments, CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    hass.states.async_set("sensor.early_bed_temp", "18.3")
    hass.states.async_set("sensor.late_bed_temp", "19.5")
    hass.states.async_set("sensor.late_living_temp", "19.5")
    await hass.async_block_till_done()
    service_recorder.clear()

    # Check per-room virtual valve attributes and dashboard API layout metadata
    early_attrs = hass.states.get("sensor.zonetherm_early_bed_virtual_valve").attributes
    late_attrs = hass.states.get("sensor.zonetherm_late_bed_virtual_valve").attributes
    assert early_attrs["night_start"] == "20:30"
    assert early_attrs["night_end"] == "06:00"
    assert early_attrs["night_lock_active"] is False
    assert late_attrs["night_start"] == "22:30"
    assert late_attrs["night_end"] == "08:00"
    assert late_attrs["night_lock_active"] is False

    layout = build_dashboard_layout(hass)
    apt_early_layout = next(
        a for a in layout["apartments"] if a["apartment_id"] == "apt_early"
    )
    apt_late_layout = next(
        a for a in layout["apartments"] if a["apartment_id"] == "apt_late"
    )
    assert apt_early_layout["night_start"] == "20:30"
    assert apt_early_layout["night_end"] == "06:00"
    assert apt_early_layout["rooms"][0]["card"]["night_start"] == "20:30"
    assert apt_late_layout["night_start"] == "22:30"
    assert apt_late_layout["night_end"] == "08:00"
    assert apt_late_layout["rooms"][0]["card"]["night_end"] == "08:00"

    # 1. Cross 20:30 -> apt_early locks and pre-warms; apt_late stays in daytime mode
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.zonetherm_early_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is True
    )
    assert (
        hass.states.get("sensor.zonetherm_late_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is False
    )
    assert hass.states.get("number.early_bed_valve_position").state == "95"
    assert hass.states.get("number.late_bed_valve_position").state == "0"

    # Make late_bed & late_living hungry during 20:35 (still daytime for apt_late!) -> valves open dynamically
    hass.states.async_set("sensor.late_bed_temp", "18.0")
    hass.states.async_set("sensor.late_living_temp", "18.0")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.late_bed_valve_position").state) >= 25
    assert int(hass.states.get("number.late_living_valve_position").state) >= 25
    assert hass.states.get("number.early_bed_valve_position").state == "95"

    # 2. Cross 22:30 -> apt_late enters night lock too
    freezer.move_to(datetime(2026, 11, 28, 22, 30, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_late_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is True
    )

    # 3. At 06:00 -> apt_early unlocks while apt_late stays locked until 08:00
    freezer.move_to(datetime(2026, 11, 29, 6, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_early_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is False
    )
    assert (
        hass.states.get("sensor.zonetherm_late_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is True
    )

    # 4. At 08:00 -> apt_late unlocks as well
    freezer.move_to(datetime(2026, 11, 29, 8, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_late_bed_virtual_valve").attributes[
            "night_lock_active"
        ]
        is False
    )

    # 5. Verify OptionsFlow edit_apartment saves custom night_start and night_end
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Schedule Test Apt",
        unique_id="sched_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "sched_apt",
            CONF_APARTMENT_NAME: "Schedule Test Apt",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 18.0,
            CONF_NIGHT_START: "21:00:00",
            CONF_NIGHT_END: "07:00:00",
        },
    )
    apt_entry.add_to_hass(hass)
    opt_res = await hass.config_entries.options.async_init(apt_entry.entry_id)
    assert opt_res["step_id"] == "edit_apartment"
    opt_res = await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Schedule Test Apt",
                CONF_COMFORT_TARGET: 21.5,
                CONF_ECO_TARGET: 18.5,
            },
            SECTION_APARTMENT_SCHEDULE: {
                CONF_NIGHT_START: "23:15:00",
                CONF_NIGHT_END: "06:45:00",
            },
        },
    )
    assert opt_res["step_id"] == "edit_apartment_schedule"
    opt_res = await hass.config_entries.options.async_configure(opt_res["flow_id"], {})
    assert opt_res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert apt_entry.data[CONF_NIGHT_START] == "23:15:00"
    assert apt_entry.data[CONF_NIGHT_END] == "06:45:00"


async def test_configurable_cycle_interval_and_ventilation_drop(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test global update_interval and ventilation_temp_drop settings & options flow."""
    freezer.move_to(datetime(2026, 11, 28, 13, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=2.0),
        make_zone("living_room", "Living Room", coefficient=1.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0),
    ]
    setup_initial_states(hass, zones, boiler_on=False, initial_temp=21.0)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_UPDATE_INTERVAL: 5,
            CONF_VENTILATION_TEMP_DROP: 0.6,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()

    coord = entry.runtime_data
    assert coord.update_interval == timedelta(minutes=5)
    assert coord.ventilation_temp_drop == 0.6

    # Start boiler with kitchen at 19.5 (H_max = 3.0) so bedroom 20.5 -> 20.1 -> 19.8
    # tests the 0.6°C ventilation threshold specifically (< 20% valve delta)
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.living_room_temp", "20.0")
    hass.states.async_set("sensor.bedroom_temp", "20.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert hass.states.get("number.bedroom_valve_position").state == "25"
    service_recorder.clear()

    # 0.4°C drop (< configured 0.6°C threshold) does NOT unlock bedroom
    hass.states.async_set("sensor.bedroom_temp", "20.1")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "25"

    # Further drop to 19.8°C (0.7°C drop >= 0.6°C) DOES unlock and recalculate
    hass.states.async_set("sensor.bedroom_temp", "19.8")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) > 25

    # Update global settings via OptionsFlow -> verify new interval (2 min) & drop (0.4°C)
    opt_res = await hass.config_entries.options.async_init(entry.entry_id)
    assert opt_res["step_id"] == "global_settings"
    opt_res = await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {
                CONF_SEASON_MODE: SEASON_MODE_EXTERNAL,
                CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            },
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {
                CONF_UPDATE_INTERVAL: 2,
            },
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {
                CONF_VENTILATION_TEMP_DROP: 0.4,
            },
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {},
        },
    )
    assert opt_res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data[CONF_UPDATE_INTERVAL] == 2
    assert entry.data[CONF_VENTILATION_TEMP_DROP] == 0.4
    assert entry.runtime_data.update_interval == timedelta(minutes=2)
    assert entry.runtime_data.ventilation_temp_drop == 0.4


async def test_room_ventilation_modes_window_sensors_and_off(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test 3 ventilation modes: window_sensor (0..N), temp_drop, and off, daytime & night."""
    freezer.move_to(datetime(2026, 11, 28, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("living_room", "Living Room", coefficient=1.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: [
                "binary_sensor.living_win_1",
                "binary_sensor.living_win_2",
            ],
            CONF_NIGHT_LOCK_ENABLED: False,
        },
        {
            **make_zone("office", "Office", coefficient=1.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_OFF,
            CONF_NIGHT_LOCK_ENABLED: False,
        },
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: [],  # 0 sensors allowed
            CONF_NIGHT_LOCK_ENABLED: True,
        },
    ]
    hass.states.async_set("binary_sensor.living_win_1", "off")
    hass.states.async_set("binary_sensor.living_win_2", "off")
    await _setup_integration(hass, zones, dry_run=False, initial_temp=21.0)

    # Reduce threshold to 2 so boiler runs even when 1 of 3 rooms opens a window
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    hass.states.async_set("sensor.living_room_temp", "20.0")
    hass.states.async_set("sensor.office_temp", "20.4")
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25
    assert hass.states.get("number.office_valve_position").state == "40"
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes[
            "ventilation_mode"
        ]
        == VENTILATION_MODE_WINDOW_SENSOR
    )
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes[
            "window_open"
        ]
        is False
    )

    # 1. Open window #1 in Living Room -> valve immediately closes to 0%, hungry off
    service_recorder.clear()
    hass.states.async_set("binary_sensor.living_win_1", "on")
    await hass.async_block_till_done()

    assert hass.states.get("number.living_room_valve_position").state == "0"
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "off"
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes[
            "window_open"
        ]
        is True
    )

    # 2. Office is in OFF ventilation mode -> sharp 0.6°C temp drop keeps valve locked at 40%
    hass.states.async_set("sensor.office_temp", "19.8")
    await hass.async_block_till_done()
    assert hass.states.get("number.office_valve_position").state == "40"

    # 3. Open window #2 while #1 is open, then close #1 -> #2 still holds valve at 0%
    hass.states.async_set("binary_sensor.living_win_2", "on")
    hass.states.async_set("binary_sensor.living_win_1", "off")
    await hass.async_block_till_done()
    assert hass.states.get("number.living_room_valve_position").state == "0"

    # 4. Close window #2 -> window_open flips False, post_ventilation delay (default 3 min) holds valve at 0%
    hass.states.async_set("binary_sensor.living_win_2", "off")
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["window_open"] is False
    assert living_attrs["post_ventilation_active"] is True
    assert living_attrs["post_ventilation_until"] is not None
    assert hass.states.get("number.living_room_valve_position").state == "0"

    # After 3 minutes delay expires -> Living Room recalculates & reopens TRV!
    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["post_ventilation_active"] is False
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "on"
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25

    # 5. Test room subentry config flow saves ventilation_mode & multiple window sensors
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vent Apt",
        unique_id="vent_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "vent_apt",
            CONF_APARTMENT_NAME: "Vent Apt",
        },
    )
    apt_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(apt_entry.entry_id)
    await hass.async_block_till_done()

    sub_flow = await hass.config_entries.subentries.async_init(
        (apt_entry.entry_id, SUBENTRY_TYPE_ROOM),
        context={"source": SOURCE_USER},
    )
    sub_res = await hass.config_entries.subentries.async_configure(
        sub_flow["flow_id"],
        {
            SECTION_ROOM_HARDWARE: {
                CONF_ZONE_NAME: "Guest Room",
                CONF_TEMP_ENTITY: "sensor.guest_temp",
                CONF_PRIMARY_VALVE: "number.guest_valve",
                CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            },
            SECTION_THERMAL_NIGHT: {},
            SECTION_VENTILATION_UI: {
                CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
                CONF_WINDOW_SENSORS: [
                    "binary_sensor.guest_win_a",
                    "binary_sensor.guest_win_b",
                    "binary_sensor.guest_door",
                ],
            },
        },
    )
    assert sub_res["type"] is FlowResultType.CREATE_ENTRY
    saved_sub = next(iter(apt_entry.subentries.values()))
    assert saved_sub.data[CONF_VENTILATION_MODE] == VENTILATION_MODE_WINDOW_SENSOR
    assert saved_sub.data[CONF_WINDOW_SENSORS] == [
        "binary_sensor.guest_win_a",
        "binary_sensor.guest_win_b",
        "binary_sensor.guest_door",
    ]


async def test_window_ventilation_ignored_when_not_heating_at_night(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """When boiler is off in night mode, opening/closing a window does not move locked TRVs."""
    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0, night_loss_rate=0.25),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.bedroom_win"],
            CONF_NIGHT_LOCK_ENABLED: True,
        },
        {
            **make_zone("living_room", "Living Room", coefficient=1.0, night_loss_rate=0.15),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: [],
            CONF_NIGHT_LOCK_ENABLED: False,
        },
    ]
    hass.states.async_set("binary_sensor.bedroom_win", "off")
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=21.2,
        outdoor_temp=-3.0,
    )
    hass.states.async_set("sensor.living_room_temp", "19.5")
    await hass.async_block_till_done()

    # Cross 21:00 -> bedroom locks at its morning pre-warm position (95%), boiler is OFF
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    locked_pos = hass.states.get("number.bedroom_valve_position").state
    assert int(locked_pos) >= 25
    service_recorder.clear()

    # 1. Open bedroom window while boiler is OFF (and drop temp below Eco) ->
    # motor must NOT move (stays silently at locked_pos), and airing room stays non-hungry!
    hass.states.async_set("binary_sensor.bedroom_win", "on")
    hass.states.async_set("sensor.bedroom_temp", "17.0")
    await hass.async_block_till_done()

    assert hass.states.get("number.bedroom_valve_position").state == locked_pos
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "off"
    assert service_recorder.number_set_calls == []
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # 2. Close window while boiler is still OFF -> zero motor movement (even after 3m delay)
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    hass.states.async_set("binary_sensor.bedroom_win", "off")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == locked_pos
    assert service_recorder.number_set_calls == []

    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == locked_pos
    assert service_recorder.number_set_calls == []

    # 3. Now start heating (quorum=2, both rooms hungry) and open window while HEATING ->
    # bedroom valve MUST close to 0% while heating, then restore when window closes!
    hass.states.async_set("sensor.bedroom_temp", "17.5")
    hass.states.async_set("sensor.living_room_temp", "17.5")
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # Wait for window open during active boiler -> closes to 0% (note quorum drops to 1 so keep threshold=1)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    await hass.async_block_till_done()

    hass.states.async_set("binary_sensor.bedroom_win", "on")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "0"

    hass.states.async_set("binary_sensor.bedroom_win", "off")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "post_ventilation_active"
        ]
        is True
    )
    assert hass.states.get("number.bedroom_valve_position").state == "0"

    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25


async def test_off_season_anti_seize_weekly_exercise(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test Sunday 10:00 off-season valve anti-seize exercise (0% for 2 min -> 100%)."""
    # Saturday 10:00 off-season: valves must remain at 100% (no exercise)
    freezer.move_to(datetime(2026, 11, 28, 9, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        season_on=False,
        initial_temp=21.0,
    )
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.bedroom_valve_position").state == "100"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is False
    )

    # Cross Saturday 10:00 -> still 100%, anti-seize does not run on Saturday
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is False
    )

    # Sunday 09:59:00 -> still 100%
    freezer.move_to(datetime(2026, 11, 29, 9, 59, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.bedroom_valve_position").state == "100"

    # Cross Sunday 10:00:00 -> closes all valves to 0%, boiler remains off
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "0"
    assert hass.states.get("number.bedroom_valve_position").state == "0"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is True
    )

    # 1 minute later (10:01:00): periodic or state refresh keeps them closed at 0%
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set("sensor.kitchen_temp", "21.5")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "0"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is True
    )

    # After 2 minutes (10:02:00): exercise completes and valves return to 100%
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.bedroom_valve_position").state == "100"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is False
    )

    # Turning anti_seize_enabled=False prevents exercise even on another Sunday 10:00
    entry = next(iter(hass.config_entries.async_entries(DOMAIN)))
    hass.config_entries.async_update_entry(
        entry,
        data={**entry.data, "anti_seize_enabled": False},
    )
    await hass.async_block_till_done()
    freezer.move_to(datetime(2026, 12, 6, 10, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["anti_seize_active"]
        is False
    )


async def test_temperature_sensor_outage_hold_and_safe_fallback(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Hold last valid temp for 15 min on unavailable/unknown, then isolate zone and set 0%."""
    freezer.move_to(datetime(2026, 11, 28, 13, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0),
        make_zone("living_room", "Living Room", coefficient=1.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0),
    ]
    await _setup_integration(hass, zones, dry_run=False, initial_temp=21.2)

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.living_room_temp", "20.0")
    await hass.async_block_till_done()

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25

    # 1. Sensor becomes unavailable -> holds 20.0°C for up to 15 minutes
    hass.states.async_set("sensor.living_room_temp", "unavailable")
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["sensor_disconnected"] is False
    assert living_attrs["current_temp"] == 20.0
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "on"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # At +10 minutes (< 15 min) -> STILL holds 20.0°C and keeps running
    freezer.tick(timedelta(minutes=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["sensor_disconnected"] is False
    assert living_attrs["current_temp"] == 20.0
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "on"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 2. Cross > 15 minutes outage (10 + 6 = 16 min):
    # Zone excluded from boiler quorum -> boiler stops (1 < threshold=2) & valve closes to 0%
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["sensor_disconnected"] is True
    assert living_attrs["current_temp"] is None
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "off"
    assert hass.states.get("number.living_room_valve_position").state == "0"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # 3. Even when boiler starts again for kitchen (threshold=1), living room stays safe at 0%
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert hass.states.get("number.living_room_valve_position").state == "0"

    # 4. Sensor recovers with "19.8" -> disconnected clears, demand resumes, valve reopens
    hass.states.async_set("sensor.living_room_temp", "19.8")
    await hass.async_block_till_done()
    living_attrs = hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes
    assert living_attrs["sensor_disconnected"] is False
    assert living_attrs["current_temp"] == 19.8
    assert hass.states.get("binary_sensor.zonetherm_living_room_hungry").state == "on"
    assert int(hass.states.get("number.living_room_valve_position").state) >= 25


async def test_post_ventilation_delay_and_reopen_interrupt(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test post_ventilation_delay keeps TRV closed, exposes countdown, and resets on re-open."""
    freezer.move_to(datetime(2026, 11, 28, 15, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("kitchen", "Kitchen", coefficient=1.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.kitchen_win"],
        },
        make_zone("living_room", "Living Room", coefficient=1.0),
    ]
    hass.states.async_set("binary_sensor.kitchen_win", "off")
    setup_initial_states(hass, zones, boiler_on=False, initial_temp=21.2)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            "post_ventilation_delay": 4,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.living_room_temp", "19.5")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.kitchen_valve_position").state) >= 25

    # Open window -> closes to 0%
    hass.states.async_set("binary_sensor.kitchen_win", "on")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "0"

    # Close window -> stays closed for 4 min with post_ventilation_until countdown target
    hass.states.async_set("binary_sensor.kitchen_win", "off")
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes
    assert attrs["post_ventilation_active"] is True
    assert attrs["post_ventilation_until"] is not None
    assert hass.states.get("number.kitchen_valve_position").state == "0"

    # At +2 min (< 4 min): still waiting
    freezer.tick(timedelta(minutes=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "0"
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "post_ventilation_active"
        ]
        is True
    )

    # Re-open mid-countdown -> cancels countdown cleanly; close again starts fresh 4 min
    hass.states.async_set("binary_sensor.kitchen_win", "on")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "post_ventilation_active"
        ]
        is False
    )
    hass.states.async_set("binary_sensor.kitchen_win", "off")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "post_ventilation_active"
        ]
        is True
    )

    # After 4 minutes -> countdown ends, valve recalculates & opens
    freezer.tick(timedelta(minutes=4))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes
    assert attrs["post_ventilation_active"] is False
    assert attrs["post_ventilation_until"] is None
    assert int(hass.states.get("number.kitchen_valve_position").state) >= 25

    # Disable delay (0 min) -> immediate reopen on close
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "post_ventilation_delay": 0}
    )
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.kitchen_win", "on")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.kitchen_win", "off")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "post_ventilation_active"
        ]
        is False
    )
    assert int(hass.states.get("number.kitchen_valve_position").state) >= 25


async def test_boiler_anti_short_cycling_and_flow_protection(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test min_boiler_run_minutes, min_boiler_off_minutes, and min_total_valve_open."""
    from custom_components.zonetherm.frontend import build_dashboard_layout

    freezer.move_to(datetime(2026, 11, 28, 13, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("kitchen", "Kitchen", coefficient=1.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.kitchen_win"],
        },
        make_zone("living_room", "Living Room", coefficient=1.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0),
    ]
    hass.states.async_set("binary_sensor.kitchen_win", "on")
    setup_initial_states(hass, zones, boiler_on=False, initial_temp=21.5)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            "min_boiler_run_minutes": 10,
            "min_boiler_off_minutes": 5,
            "min_total_valve_open": 100,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    # 1. Start boiler with living_room + bedroom hungry (kitchen has window OPEN)
    hass.states.async_set("sensor.living_room_temp", "19.5")
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 2. Raise all room temps above target so demand -> 0%, while min_run=10m holds boiler ON.
    # Hydraulic flow safeguard must boost eligible rooms >= 100%, keeping window_open kitchen at 0%!
    freezer.tick(timedelta(minutes=2))
    hass.states.async_set("sensor.kitchen_temp", "18.0")  # window is open -> MUST stay 0%
    hass.states.async_set("sensor.living_room_temp", "21.1")
    hass.states.async_set("sensor.bedroom_temp", "21.4")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert hass.states.get("number.kitchen_valve_position").state == "0"
    living_pos = int(hass.states.get("number.living_room_valve_position").state)
    bedroom_pos = int(hass.states.get("number.bedroom_valve_position").state)
    assert living_pos + bedroom_pos >= 100
    assert living_pos >= bedroom_pos  # lower overshoot boosted first

    dry_attrs = hass.states.get("switch.zonetherm_dry_run").attributes
    assert dry_attrs["boiler_hold_reason"] == "min_run_active"
    assert dry_attrs["boiler_hold_remaining_seconds"] > 0
    assert dry_attrs["flow_protection_active"] is True
    assert dry_attrs["total_valve_open_percent"] >= 100

    layout = build_dashboard_layout(hass)
    assert layout["boiler_hold_reason"] == "min_run_active"
    assert layout["flow_protection_active"] is True

    # 3. Advance past remaining min_boiler_run_minutes (2 + 8 = 10 min) -> boiler stops,
    # valves remain open for 3-min boiler cooldown overrun (>= 100% flow protected)
    freezer.tick(timedelta(minutes=8))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert int(hass.states.get("number.living_room_valve_position").state) + int(
        hass.states.get("number.bedroom_valve_position").state
    ) >= 100
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["boiler_cooldown_active"]
        is True
    )

    # 4. Immediately drop room temperatures -> min_off_active blocks restart for 5 minutes
    service_recorder.clear()
    hass.states.async_set("sensor.living_room_temp", "19.5")
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["boiler_hold_reason"]
        == "min_off_active"
    )
    assert service_recorder.switch_on_calls == []

    # At +3 min (< 5 min): still blocked
    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert service_recorder.switch_on_calls == []

    # After 5 min cooldown (+2 min) + 15s valve pre-open -> boiler starts again!
    freezer.tick(timedelta(minutes=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["boiler_hold_reason"]
        is None
    )


async def test_boiler_failsafe_heartbeat(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test failsafe relay mode sends keep-alive turn_on every heartbeat interval independently of update_interval."""
    freezer.move_to(datetime(2026, 11, 28, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0),
        make_zone("living_room", "Living Room", coefficient=1.0),
    ]
    setup_initial_states(hass, zones, boiler_on=False, initial_temp=21.2)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_UPDATE_INTERVAL: 10,
            "boiler_relay_mode": "failsafe",
            "boiler_heartbeat_minutes": 2,
            "min_total_valve_open": 100,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    hass.states.async_set("sensor.living_room_temp", "19.5")
    await hass.async_block_till_done()

    # Start boiler at 14:00:15 -> initial turn_on #1
    service_recorder.clear()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert len(service_recorder.switch_on_calls) == 1

    # Advance 2 minutes (14:02:15, still < update_interval=10m) -> heartbeat turn_on #2
    freezer.tick(timedelta(minutes=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(service_recorder.switch_on_calls) == 2

    # Advance another 2 minutes (14:04:15) -> heartbeat turn_on #3
    freezer.tick(timedelta(minutes=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(service_recorder.switch_on_calls) == 3

    # Satisfy rooms -> boiler stops and heartbeat cancels (no more turn_on calls after +4 min)
    hass.states.async_set("sensor.kitchen_temp", "21.5")
    hass.states.async_set("sensor.living_room_temp", "21.5")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    service_recorder.clear()
    freezer.tick(timedelta(minutes=4))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert service_recorder.switch_on_calls == []


async def test_zone_boost_quorum_bypass_and_night_unlock(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test Zone Boost button/service, night lock unlock, quorum bypass, and expiry."""
    freezer.move_to(datetime(2026, 11, 29, 22, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone(
            "kitchen",
            "Kitchen",
            coefficient=1.0,
            comfort_target=21.0,
            eco_target=18.0,
            night_lock_enabled=True,
            weekly_schedule=ALL_ECO_SCHEDULE,
        ),
        make_zone(
            "living_room",
            "Living Room",
            coefficient=1.0,
            comfort_target=21.0,
            eco_target=18.0,
            night_lock_enabled=True,
            weekly_schedule=ALL_ECO_SCHEDULE,
        ),
        make_zone(
            "bedroom",
            "Bedroom",
            coefficient=1.0,
            comfort_target=21.0,
            eco_target=18.0,
            night_lock_enabled=True,
            weekly_schedule=ALL_ECO_SCHEDULE,
        ),
    ]
    setup_initial_states(
        hass,
        zones,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=20.0,
        outdoor_temp=3.0,
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            "min_boiler_run_minutes": 0,
            "min_total_valve_open": 100,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 3},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Before boost: Eco mode (18.0), night lock engaged, boiler off
    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kitchen_vv.attributes["night_lock_active"] is True
    assert kitchen_vv.attributes["boost_active"] is False
    assert kitchen_vv.attributes["target_temp"] == 18.0
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # 1. Press Room 1 boost button -> 60 min +2.0°C above Comfort (21 + 2 = 23°C)
    boost_btn = hass.states.get("button.zonetherm_kitchen_boost")
    assert boost_btn is not None
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.zonetherm_kitchen_boost"},
        blocking=True,
    )
    await hass.async_block_till_done()

    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kitchen_vv.attributes["boost_active"] is True
    assert kitchen_vv.attributes["boost_remaining_minutes"] == 60
    assert kitchen_vv.attributes["target_temp"] == 23.0
    assert kitchen_vv.attributes["night_lock_active"] is False
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").attributes[
            "night_lock_active"
        ]
        is True
    )
    assert int(hass.states.get("number.kitchen_valve_position").state) == 95
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    from custom_components.zonetherm.frontend import build_dashboard_layout

    layout = build_dashboard_layout(hass)
    kitchen_payload = next(
        r for r in layout["unassigned_rooms"] if r["zone_id"] == "kitchen"
    )
    assert kitchen_payload["boost_active"] is True
    assert kitchen_payload["boost_remaining_minutes"] == 60
    assert kitchen_payload["card"]["boost_entity"] == "button.zonetherm_kitchen_boost"

    # After 15s valve pre-open delay -> boiler starts despite rooms_threshold=3
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 2. Advance 61 minutes -> boost expires automatically, target reverts to Eco (18°C),
    # night lock re-engages, and boiler turns off
    freezer.tick(timedelta(minutes=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kitchen_vv.attributes["boost_active"] is False
    assert kitchen_vv.attributes["boost_remaining_minutes"] == 0
    assert kitchen_vv.attributes["target_temp"] == 18.0
    assert kitchen_vv.attributes["night_lock_active"] is True
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # 3. Also test custom service parameters & immediate duration_minutes=0 cancellation
    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_bedroom_virtual_valve",
            "duration_minutes": 30,
            "temp_offset": 3.0,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    bedroom_vv = hass.states.get("sensor.zonetherm_bedroom_virtual_valve")
    assert bedroom_vv.attributes["boost_active"] is True
    assert bedroom_vv.attributes["boost_remaining_minutes"] == 30
    assert bedroom_vv.attributes["target_temp"] == 24.0

    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_bedroom_virtual_valve",
            "duration_minutes": 0,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    bedroom_vv = hass.states.get("sensor.zonetherm_bedroom_virtual_valve")
    assert bedroom_vv.attributes["boost_active"] is False
    assert bedroom_vv.attributes["target_temp"] == 18.0
    assert bedroom_vv.attributes["night_lock_active"] is True

    # 4. Verify Boost does NOT distort proportional valve percentages of other normal rooms:
    # Daytime Comfort=21.0, living_room=19.8 (normal diff 1.2, boost diff 3.2), bedroom=20.2 (normal diff 0.8)
    # -> bedroom stays 0.8 / 1.2 * 95 = 65% instead of being throttled to 0.8 / 3.2 * 95 = 25%
    freezer.move_to(datetime(2026, 11, 30, 14, 0, 0, tzinfo=PRAGUE_TZ))
    await async_set_zone_mode(hass, entry, MODE_COMFORT)
    hass.states.async_set("sensor.kitchen_temp", "22.0")
    hass.states.async_set("sensor.living_room_temp", "19.8")
    hass.states.async_set("sensor.bedroom_temp", "20.2")
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.zonetherm_living_room_boost"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_living_room_virtual_valve").state == "95"
    )
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "65"


async def test_auto_learn_locking_and_manual_override(
    hass: HomeAssistant,
    service_recorder: ServiceRecorder,
) -> None:
    """Test auto_learn_enabled locks coefficient & night_loss_rate and unlocks when disabled."""
    zones = [make_zone("kitchen", "Kitchen", coefficient=1.0, night_loss_rate=0.15)]
    entry = await _setup_integration(hass, zones, dry_run=True, initial_temp=21.0)

    coef_state = hass.states.get("number.zonetherm_kitchen_coefficient")
    loss_state = hass.states.get("number.zonetherm_kitchen_night_loss_rate")
    maint_state = hass.states.get("number.zonetherm_kitchen_maintenance_valve_position")
    assert coef_state.attributes["editable"] is False
    assert coef_state.attributes["auto_learned"] is True
    assert loss_state.attributes["editable"] is False
    assert loss_state.attributes["auto_learned"] is True
    assert maint_state.attributes["editable"] is False
    assert maint_state.attributes["auto_learned"] is True

    with pytest.raises(
        HomeAssistantError,
        match="Cannot manually edit thermal parameters while Auto-Learn is enabled",
    ):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.zonetherm_kitchen_coefficient", "value": 1.5},
            blocking=True,
        )

    with pytest.raises(
        HomeAssistantError,
        match="Cannot manually edit thermal parameters while Auto-Learn is enabled",
    ):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.zonetherm_kitchen_night_loss_rate", "value": 0.25},
            blocking=True,
        )

    with pytest.raises(
        HomeAssistantError,
        match="Cannot manually edit thermal parameters while Auto-Learn is enabled",
    ):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.zonetherm_kitchen_maintenance_valve_position", "value": 9},
            blocking=True,
        )

    # Disable auto_learn_enabled via OptionsFlow -> manual edits unlock and persist
    opt_res = await hass.config_entries.options.async_init(entry.entry_id)
    opt_res = await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {
                CONF_SEASON_MODE: SEASON_MODE_EXTERNAL,
                CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            },
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {CONF_UPDATE_INTERVAL: 3},
            SECTION_THERMAL_MODEL: {CONF_AUTO_LEARN_ENABLED: False},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
        },
    )
    assert opt_res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    coef_state = hass.states.get("number.zonetherm_kitchen_coefficient")
    loss_state = hass.states.get("number.zonetherm_kitchen_night_loss_rate")
    maint_state = hass.states.get("number.zonetherm_kitchen_maintenance_valve_position")
    assert coef_state.attributes["editable"] is True
    assert coef_state.attributes["auto_learned"] is False
    assert loss_state.attributes["editable"] is True
    assert loss_state.attributes["auto_learned"] is False
    assert maint_state.attributes["editable"] is True
    assert maint_state.attributes["auto_learned"] is False

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_kitchen_coefficient", "value": 1.35},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_kitchen_night_loss_rate", "value": 0.22},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert float(hass.states.get("number.zonetherm_kitchen_coefficient").state) == 1.35
    assert (
        float(hass.states.get("number.zonetherm_kitchen_night_loss_rate").state)
        == 0.22
    )
    # When Auto-Learn is disabled, room subentry form exposes manual thermal fields
    from custom_components.zonetherm.config_flow import _room_base_schema, _global_auto_learn
    from custom_components.zonetherm.const import CONF_MAINTENANCE_VALVE_POSITION

    assert _global_auto_learn(hass) is False
    manual_schema = _room_base_schema(auto_learn=False).schema[SECTION_THERMAL_NIGHT].schema.schema
    assert {
        CONF_HEATING_COEFFICIENT,
        CONF_NIGHT_LOSS_RATE,
        CONF_MAINTENANCE_VALVE_POSITION,
    }.issubset(set(manual_schema))
    auto_schema = _room_base_schema(auto_learn=True).schema[SECTION_THERMAL_NIGHT].schema.schema
    assert CONF_HEATING_COEFFICIENT not in set(auto_schema)
    assert CONF_NIGHT_LOSS_RATE not in set(auto_schema)
    assert CONF_MAINTENANCE_VALVE_POSITION not in set(auto_schema)

    saved_zone = next(
        s.data
        for s in entry.subentries.values()
        if s.data.get(CONF_ZONE_ID) == "kitchen"
    )
    assert saved_zone[CONF_HEATING_COEFFICIENT] == 1.35
    assert saved_zone[CONF_NIGHT_LOSS_RATE] == 0.22


async def test_auto_learn_night_loss_and_heating_coefficient(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test self-learning calibration of night_loss_rate and heating_coefficient."""
    freezer.move_to(datetime(2026, 11, 29, 22, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone(
            "fast_room",
            "Fast Room",
            coefficient=1.0,
            night_loss_rate=0.15,
            weekly_schedule=ALL_COMFORT_SCHEDULE,
        ),
        make_zone(
            "slow_room",
            "Slow Room",
            coefficient=1.0,
            night_loss_rate=0.15,
            weekly_schedule=ALL_COMFORT_SCHEDULE,
        ),
    ]
    setup_initial_states(
        hass,
        zones,
        boiler_on=True,
        initial_temp=21.0,
        initial_valve=50,
        outdoor_temp=-5.0,
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_AUTO_LEARN_ENABLED: True,
            "min_total_valve_open": 0,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    await hass.async_block_till_done()

    # 1. Boiler turns OFF at 22:00 (temp=21.0, night-locked valves remain open at 50%)
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"

    # Advance 60m cooldown (23:00): still 0 loss samples, clean sample window starts
    freezer.tick(timedelta(minutes=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_slow_room_virtual_valve").attributes[
            "learning_samples_loss"
        ]
        == 0
    )

    # Advance 60m clean cooling (00:00), slow_room cools by 0.32°C
    # outdoor=-5°C -> outdoor_factor = (21 - (-5)) / (21 - 3) = 26/18 = 1.4444
    # base_loss = 0.32 / 1.4444 = 0.2215 -> EMA = round(0.85 * 0.15 + 0.15 * 0.2215, 3) = 0.161
    freezer.tick(timedelta(minutes=60))
    hass.states.async_set("sensor.slow_room_temp", "20.68")
    hass.states.async_set("sensor.fast_room_temp", "20.80")
    await hass.async_block_till_done()

    slow_loss = float(
        hass.states.get("number.zonetherm_slow_room_night_loss_rate").state
    )
    assert slow_loss == pytest.approx(0.161, abs=0.002)
    slow_vv = hass.states.get("sensor.zonetherm_slow_room_virtual_valve")
    assert slow_vv.attributes["learning_samples_loss"] == 1
    assert slow_vv.attributes["last_learned_at"] is not None

    # 2. Switch to daytime heating cycle and calibrate coefficients across fast vs slow rooms
    freezer.move_to(datetime(2026, 11, 30, 12, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set("sensor.fast_room_temp", "18.0")
    hass.states.async_set("sensor.slow_room_temp", "18.0")
    await hass.async_block_till_done()

    # 15s valve pre-open -> boiler starts ON at 12:00:15 (both valves open at 95%)
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # Wait 25 min boiler warmup -> heating sample window begins at 12:25:15
    freezer.tick(timedelta(minutes=25))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_slow_room_virtual_valve").attributes[
            "learning_samples_heat"
        ]
        == 0
    )

    # Advance 30 min (12:55:15): fast_room warms +1.8°C, slow_room warms +0.6°C
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("sensor.fast_room_temp", "19.8")
    hass.states.async_set("sensor.slow_room_temp", "18.6")
    await hass.async_block_till_done()

    fast_coef = float(
        hass.states.get("number.zonetherm_fast_room_coefficient").state
    )
    slow_coef = float(
        hass.states.get("number.zonetherm_slow_room_coefficient").state
    )
    assert slow_coef > 1.0
    assert fast_coef < 1.0
    assert (
        hass.states.get("sensor.zonetherm_slow_room_virtual_valve").attributes[
            "learning_samples_heat"
        ]
        == 1
    )

    from custom_components.zonetherm.frontend import build_dashboard_layout

    layout = build_dashboard_layout(hass)
    assert layout["auto_learn_enabled"] is True
    slow_payload = next(
        r for r in layout["unassigned_rooms"] if r["zone_id"] == "slow_room"
    )
    assert slow_payload["learning_samples_loss"] == 1
    assert slow_payload["learning_samples_heat"] == 1
    assert slow_payload["last_learned_at"] is not None


async def test_holiday_date_range_scheduling_and_auto_expiry(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test zonetherm.set_holiday schedules future start/end, activates Eco, and expires."""
    freezer.move_to(datetime(2026, 11, 29, 10, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", comfort_target=21.0, eco_target=18.0),
        make_zone("living", "Living Room", comfort_target=22.0, eco_target=18.0),
    ]
    await _setup_integration(
        hass, zones, dry_run=False, boiler_on=True, initial_temp=19.5
    )

    assert hass.states.get("switch.zonetherm_kitchen_holiday_mode").state == "off"
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    # 1. Schedule future room holiday: tomorrow 00:00 -> Dec 2 15:00
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_kitchen_holiday_mode",
            "start": datetime(2026, 11, 30, 0, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
            "end": datetime(2026, 12, 2, 15, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    sw = hass.states.get("switch.zonetherm_kitchen_holiday_mode")
    assert sw.state == "off"
    assert sw.attributes["holiday_scheduled"] is True
    assert sw.attributes["holiday_start"] is not None
    assert sw.attributes["holiday_end"] is not None
    # Still Comfort before start time; living room untouched
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    # 2. Advance past start -> automatically activates Eco on kitchen only
    freezer.move_to(datetime(2026, 11, 30, 0, 0, 1, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    sw = hass.states.get("switch.zonetherm_kitchen_holiday_mode")
    assert sw.state == "on"
    assert sw.attributes["holiday_scheduled"] is False
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "off"
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "target_temp"
        ]
        == 18.0
    )
    assert hass.states.get("binary_sensor.zonetherm_living_hungry").state == "on"

    # 3. Advance past end -> automatically expires and returns to Comfort
    freezer.move_to(datetime(2026, 12, 2, 15, 0, 1, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    sw = hass.states.get("switch.zonetherm_kitchen_holiday_mode")
    assert sw.state == "off"
    assert sw.attributes["holiday_start"] is None
    assert sw.attributes["holiday_end"] is None
    assert sw.attributes["holiday_scheduled"] is False
    assert hass.states.get("binary_sensor.zonetherm_kitchen_hungry").state == "on"

    # 4. Immediate indefinite holiday + manual clear
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_kitchen_holiday_mode",
            "indefinite": True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    sw = hass.states.get("switch.zonetherm_kitchen_holiday_mode")
    assert sw.state == "on"
    assert sw.attributes["holiday_end"] is None

    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_kitchen_holiday_mode",
            "clear": True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_kitchen_holiday_mode").state == "off"


async def test_holiday_overlapping_apartments_and_rooms(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test overlapping Od-Do holiday schedules across 2 apartments and multiple rooms."""
    from custom_components.zonetherm.const import (
        CONF_ENTRY_TYPE,
        ENTRY_TYPE_APARTMENT,
        ENTRY_TYPE_GLOBAL,
    )

    freezer.move_to(datetime(2026, 11, 29, 12, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set(TEST_SEASON_ENTITY, "on")
    for name in (
        "apt_beta_obyvak",
        "apt_beta_loznice",
        "apt_alpha_obyvak",
        "apt_alpha_loznice",
    ):
        hass.states.async_set(f"sensor.{name}_temp", "20.0")
        hass.states.async_set(f"number.{name}_valve", "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
        },
    )
    apt_beta = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Beta",
        unique_id=f"{DOMAIN}_apt_beta",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_beta",
            CONF_APARTMENT_NAME: "Apt Beta",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 18.0,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_beta_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_beta_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.apt_beta_obyvak_temp",
                    CONF_PRIMARY_VALVE: "number.apt_beta_obyvak_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Ložnice",
                "unique_id": "apt_beta_loznice",
                "data": {
                    CONF_ZONE_ID: "apt_beta_loznice",
                    CONF_ZONE_NAME: "Ložnice",
                    CONF_APARTMENT_ID: "apt_beta",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_COMFORT_TARGET: 21.0,
                    CONF_ECO_TARGET: 17.5,
                    CONF_TEMP_ENTITY: "sensor.apt_beta_loznice_temp",
                    CONF_PRIMARY_VALVE: "number.apt_beta_loznice_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )
    apt_alpha = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Alpha",
        unique_id=f"{DOMAIN}_apt_alpha",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_alpha",
            CONF_APARTMENT_NAME: "Apt Alpha",
            CONF_COMFORT_TARGET: 21.5,
            CONF_ECO_TARGET: 18.5,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_alpha_obyvak",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_obyvak",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.apt_alpha_obyvak_temp",
                    CONF_PRIMARY_VALVE: "number.apt_alpha_obyvak_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Ložnice",
                "unique_id": "apt_alpha_loznice",
                "data": {
                    CONF_ZONE_ID: "apt_alpha_loznice",
                    CONF_ZONE_NAME: "Ložnice",
                    CONF_APARTMENT_ID: "apt_alpha",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_COMFORT_TARGET: 20.5,
                    CONF_ECO_TARGET: 17.0,
                    CONF_TEMP_ENTITY: "sensor.apt_alpha_loznice_temp",
                    CONF_PRIMARY_VALVE: "number.apt_alpha_loznice_valve",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )

    for entry in (global_entry, apt_beta, apt_alpha):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def _target(zid: str) -> float:
        return float(
            hass.states.get(f"sensor.zonetherm_{zid}_virtual_valve").attributes[
                "target_temp"
            ]
        )

    # Overlapping schedules:
    # - Apt Beta Ložnice (room-mode): Dec 1 00:00 -> Dec 5 15:00
    # - Apt Beta (apartment):         Dec 2 00:00 -> Dec 4 15:00
    # - Apt Beta Obývák:              Dec 3 00:00 -> Dec 6 10:00
    # - Apt Alpha (apartment):           Dec 1 12:00 -> Dec 2 18:00
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_apt_beta_loznice_holiday_mode",
            "start": datetime(2026, 12, 1, 0, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
            "end": datetime(2026, 12, 5, 15, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_apt_beta_holiday_mode",
            "start": datetime(2026, 12, 2, 0, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
            "end": datetime(2026, 12, 4, 15, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_apt_beta_obyvak_holiday_mode",
            "start": datetime(2026, 12, 3, 0, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
            "end": datetime(2026, 12, 6, 10, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {
            "entity_id": "switch.zonetherm_apt_alpha_holiday_mode",
            "start": datetime(2026, 12, 1, 12, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
            "end": datetime(2026, 12, 2, 18, 0, 0, tzinfo=PRAGUE_TZ).isoformat(),
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # Before all starts: every zone uses its Comfort target
    assert _target("apt_beta_obyvak") == 22.0
    assert _target("apt_beta_loznice") == 21.0
    assert _target("apt_alpha_obyvak") == 21.5
    assert _target("apt_alpha_loznice") == 20.5

    # Dec 1 06:00: only Apt Beta Ložnice active (room Eco=17.5)
    freezer.move_to(datetime(2026, 12, 1, 6, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_apt_beta_loznice_holiday_mode").state == "on"
    assert hass.states.get("switch.zonetherm_apt_beta_holiday_mode").state == "off"
    assert _target("apt_beta_loznice") == 17.5
    assert _target("apt_beta_obyvak") == 22.0
    assert _target("apt_alpha_obyvak") == 21.5

    # Dec 2 10:00: Apt Beta & Apt Alpha apartments BOTH active -> all 4 rooms in Eco
    freezer.move_to(datetime(2026, 12, 2, 10, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_apt_beta_holiday_mode").state == "on"
    assert hass.states.get("switch.zonetherm_apt_alpha_holiday_mode").state == "on"
    assert _target("apt_beta_obyvak") == 18.0
    assert _target("apt_beta_loznice") == 17.5
    assert _target("apt_alpha_obyvak") == 18.5
    assert _target("apt_alpha_loznice") == 17.0  # Apt holiday applies even to TEMP_CONTROL_ROOM

    # Dec 2 19:00: Apt Alpha expired -> both Apt Alpha rooms back to Comfort; Apt Beta stays Eco
    freezer.move_to(datetime(2026, 12, 2, 19, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_apt_alpha_holiday_mode").state == "off"
    assert _target("apt_alpha_obyvak") == 21.5
    assert _target("apt_alpha_loznice") == 20.5
    assert _target("apt_beta_obyvak") == 18.0
    assert _target("apt_beta_loznice") == 17.5

    # Dec 4 16:00: Apt Beta apartment holiday expired, BUT BOTH rooms stay Eco on their own overlapping schedules
    freezer.move_to(datetime(2026, 12, 4, 16, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_apt_beta_holiday_mode").state == "off"
    assert hass.states.get("switch.zonetherm_apt_beta_obyvak_holiday_mode").state == "on"
    assert hass.states.get("switch.zonetherm_apt_beta_loznice_holiday_mode").state == "on"
    assert _target("apt_beta_obyvak") == 18.0
    assert _target("apt_beta_loznice") == 17.5

    # Manual clear of Apt Beta Obývák restores Obývák immediately without touching Ložnice
    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {"entity_id": "switch.zonetherm_apt_beta_obyvak_holiday_mode", "clear": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _target("apt_beta_obyvak") == 22.0
    assert _target("apt_beta_loznice") == 17.5

    # Dec 5 16:00: Apt Beta Ložnice expires too -> all back to Comfort
    freezer.move_to(datetime(2026, 12, 5, 16, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_apt_beta_loznice_holiday_mode").state == "off"
    assert _target("apt_beta_loznice") == 21.0


async def test_boost_duration_presets_and_indefinite_manual_mode(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test 30m, 120m, and manual (indefinite) Boost durations and cancellation."""
    freezer.move_to(datetime(2026, 11, 29, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [make_zone("kitchen", "Kitchen", comfort_target=21.0, eco_target=18.0)]
    await _setup_integration(
        hass, zones, dry_run=False, boiler_on=False, initial_temp=21.2
    )

    # 1. 30-minute boost -> active, expires after 30 min
    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_kitchen_virtual_valve",
            "duration_minutes": 30,
            "temp_offset": 2.0,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is True
    assert vv.attributes["boost_indefinite"] is False
    assert vv.attributes["boost_remaining_minutes"] == 30
    assert vv.attributes["target_temp"] == 23.0

    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is False
    assert vv.attributes["target_temp"] == 21.0

    # 2. Manual (indefinite) boost with +3.0°C -> stays active after 6 hours
    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_kitchen_virtual_valve",
            "temp_offset": 3.0,
            "indefinite": True,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is True
    assert vv.attributes["boost_indefinite"] is True
    assert vv.attributes["boost_until"] is None
    assert vv.attributes["target_temp"] == 24.0

    freezer.tick(timedelta(hours=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is True
    assert vv.attributes["boost_indefinite"] is True
    assert vv.attributes["target_temp"] == 24.0

    # 3. Switching to 120-min timed boost clears indefinite flag, then manual cancel works
    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_kitchen_virtual_valve",
            "duration_minutes": 120,
            "temp_offset": 2.0,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is True
    assert vv.attributes["boost_indefinite"] is False
    assert vv.attributes["boost_remaining_minutes"] == 120

    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {
            "entity_id": "sensor.zonetherm_kitchen_virtual_valve",
            "duration_minutes": 0,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert vv.attributes["boost_active"] is False
    assert vv.attributes["boost_indefinite"] is False


async def test_anti_freeze_off_season_and_window_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test Anti-Freeze protection off-season (with hysteresis) and in-season window override."""
    freezer.move_to(datetime(2026, 11, 29, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.bedroom_win"],
            CONF_NIGHT_LOCK_ENABLED: True,
        },
    ]
    hass.states.async_set("binary_sensor.bedroom_win", "off")
    entry = await _setup_integration(
        hass,
        zones,
        dry_run=False,
        season_on=False,
        boiler_on=False,
        initial_temp=18.0,
    )

    # 1. Disabled by default: dropping kitchen below 7 °C off-season does NOT heat
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_enabled"] is False
    hass.states.async_set("sensor.kitchen_temp", "6.0")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.bedroom_valve_position").state == "100"
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_active"] is False

    # 2. Enable Anti-Freeze (default 7.0 °C) -> kitchen (6.0 °C) triggers freeze protection
    hass.states.async_set("sensor.kitchen_temp", "6.5")
    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            "anti_freeze_enabled": True,
            "anti_freeze_temp": 7.0,
        },
    )
    await hass.async_block_till_done()

    # Warm bedroom stays minimally cracked (5%) only to meet default min_total_valve_open=100%
    # while cold kitchen opens to 95%
    assert hass.states.get("number.kitchen_valve_position").state == "95"
    assert hass.states.get("number.bedroom_valve_position").state == "5"
    assert hass.states.get("switch.zonetherm_dry_run").attributes["flow_protection_active"] is True
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_active"] is True
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_temp"] == 7.0
    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    bedroom_vv = hass.states.get("sensor.zonetherm_bedroom_virtual_valve")
    assert kitchen_vv.attributes["anti_freeze_active"] is True
    assert kitchen_vv.attributes["target_temp"] == 8.0
    assert bedroom_vv.attributes["anti_freeze_active"] is False

    # After 15s pre-open delay, boiler starts even though heating season is OFF
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 3. Hysteresis (+1.0 °C): at 7.5 °C (< 8.0 °C), Anti-Freeze stays active and boiler stays ON
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("sensor.kitchen_temp", "7.5")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_active"] is True
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 4. Reaching 8.0 °C (>= 7.0 + 1.0 °C) ends Anti-Freeze, stops boiler, returns summer valves to 100%
    hass.states.async_set("sensor.kitchen_temp", "8.0")
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["anti_freeze_active"] is False
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert hass.states.get("number.kitchen_valve_position").state == "100"
    assert hass.states.get("number.bedroom_valve_position").state == "100"

    # 5. In-season: window open + night lock (22:00) + Eco + rooms_threshold=2 still heats freezing room
    freezer.move_to(datetime(2026, 11, 29, 22, 0, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_SEASON_ENTITY, "on")
    await async_set_zone_mode(hass, entry, MODE_ECO)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 2},
        blocking=True,
    )
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    hass.states.async_set("binary_sensor.bedroom_win", "on")
    hass.states.async_set("sensor.bedroom_temp", "6.0")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    bedroom_vv = hass.states.get("sensor.zonetherm_bedroom_virtual_valve")
    assert bedroom_vv.attributes["anti_freeze_active"] is True
    assert bedroom_vv.attributes["window_open"] is True
    assert bedroom_vv.attributes["want_heat"] is True
    assert int(bedroom_vv.state) > 0
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "on"

    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert int(hass.states.get("number.bedroom_valve_position").state) > 0


async def test_trv_and_window_sensor_unavailability_and_zone_flow_diagnostics(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test TRV/window sensor unavailability flags and per-zone flow_protection_active."""
    freezer.move_to(datetime(2026, 11, 29, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0),
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.bedroom_win"],
        },
    ]
    hass.states.async_set("binary_sensor.bedroom_win", "off")
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        season_on=True,
        boiler_on=False,
        initial_temp=21.2,
        global_extra={CONF_MIN_TOTAL_VALVE_OPEN: 120},
    )

    # 1. Initially all hardware/sensors are healthy
    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    bedroom_vv = hass.states.get("sensor.zonetherm_bedroom_virtual_valve")
    assert kitchen_vv.attributes["trv_unavailable"] is False
    assert bedroom_vv.attributes["window_sensor_unavailable"] is False
    assert kitchen_vv.attributes["flow_protection_active"] is False

    # 2. Heat only kitchen (95%): with threshold=1 and min_total_valve_open=120%,
    # bedroom starts in 15% maintenance (95+15=110%) and flow protection cracks bedroom to 25%
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) == 25
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "flow_protection_active"
        ]
        is True
    )
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "flow_protection_active"
        ]
        is False
    )

    # 3. Dropping TRV valve or window sensor to 'unavailable' raises per-zone flags
    hass.states.async_set("number.kitchen_valve_position", "unavailable")
    hass.states.async_set("binary_sensor.bedroom_win", "unavailable")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "trv_unavailable"
        ]
        is True
    )
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "window_sensor_unavailable"
        ]
        is True
    )

    # 4. Recovering both clears the flags
    hass.states.async_set("number.kitchen_valve_position", "95")
    hass.states.async_set("binary_sensor.bedroom_win", "off")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes[
            "trv_unavailable"
        ]
        is False
    )
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "window_sensor_unavailable"
        ]
        is False
    )


async def test_weekly_schedule_apartment_30min_transitions_and_overrides(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test apartment-level 30-min weekly calendar transitions and Boost/Holiday precedence."""
    from custom_components.zonetherm.schedule import DEFAULT_WEEKLY_SCHEDULE

    # Monday 2026-11-30 06:15 Prague time (inside 06:00-06:30 Comfort slot)
    freezer.move_to(datetime(2026, 11, 30, 6, 15, 0, tzinfo=PRAGUE_TZ))
    schedule = {
        **DEFAULT_WEEKLY_SCHEDULE,
        "mon": ["06:00-06:30", "18:00-18:30"],
    }
    setup_initial_states(hass, [], season_on=True, initial_temp=19.0)
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    hass.states.async_set("number.kitchen_valve_position", "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Global",
        version=3,
        unique_id="zonetherm_global_ws_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_DRY_RUN: True,
        },
    )
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Home Apt",
        version=3,
        unique_id="zonetherm_apt_ws_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "home_apt",
            CONF_APARTMENT_NAME: "Home Apt",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 17.0,
            CONF_WEEKLY_SCHEDULE: schedule,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Kitchen",
                "unique_id": "home_apt_kitchen",
                "data": {
                    CONF_ZONE_ID: "kitchen",
                    CONF_ZONE_NAME: "Kitchen",
                    CONF_APARTMENT_ID: "home_apt",
                    CONF_TEMP_ENTITY: "sensor.kitchen_temp",
                    CONF_PRIMARY_VALVE: "number.kitchen_valve_position",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_APARTMENT,
                    CONF_HEATING_COEFFICIENT: 1.0,
                },
            }
        ],
    )
    for e in (global_entry, apt_entry):
        e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    kv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kv.attributes["active_mode"] == MODE_COMFORT
    assert float(kv.attributes["target_temp"]) == 22.0
    dry_run = hass.states.get("switch.zonetherm_dry_run")
    assert dry_run.attributes["house_mode"] == MODE_COMFORT

    # Advance to 06:30 -> half-hour boundary switches directly to Eco
    freezer.move_to(datetime(2026, 11, 30, 6, 30, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    kv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kv.attributes["active_mode"] == MODE_ECO
    assert float(kv.attributes["target_temp"]) == 17.0
    assert hass.states.get("switch.zonetherm_dry_run").attributes["house_mode"] == MODE_ECO

    # Room Boost overrides Eco window with Comfort + offset
    await hass.services.async_call(
        DOMAIN,
        "boost_zone",
        {"zone_id": "kitchen", "duration_minutes": 30, "temp_offset": 1.5},
        blocking=True,
    )
    await hass.async_block_till_done()
    kv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kv.attributes["boost_active"] is True
    assert float(kv.attributes["target_temp"]) == 23.5

    # Advance back to 18:10 (Comfort slot) + turn on Holiday -> Holiday forces Eco
    await hass.services.async_call(
        DOMAIN, "boost_zone", {"zone_id": "kitchen", "duration_minutes": 0}, blocking=True
    )
    freezer.move_to(datetime(2026, 11, 30, 18, 10, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )

    await hass.services.async_call(
        DOMAIN,
        "set_holiday",
        {"entity_id": "switch.zonetherm_kitchen_holiday_mode"},
        blocking=True,
    )
    await hass.async_block_till_done()
    kv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert hass.states.get("switch.zonetherm_kitchen_holiday_mode").state == "on"
    assert kv.attributes["holiday_active"] is True
    assert kv.attributes["active_mode"] == MODE_ECO
    assert float(kv.attributes["target_temp"]) == 17.0


async def test_weekly_schedule_apartment_and_room_levels(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test apartment-level shared schedule vs per-room overrides in the same house."""
    from custom_components.zonetherm.frontend import build_dashboard_layout

    # Monday 2026-11-30 08:00 Prague time
    freezer.move_to(datetime(2026, 11, 30, 8, 0, 0, tzinfo=PRAGUE_TZ))
    setup_initial_states(hass, [], season_on=True, initial_temp=19.0)

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Global Heating Setup",
        version=3,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_AUTO_LEARN_ENABLED: False,
        },
        unique_id="zonetherm_global_apt_test",
    )
    global_entry.add_to_hass(hass)

    apt1_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    apt1_sched["mon"] = ["07:00-09:00"]
    apt1_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Apt A",
        version=3,
        unique_id="zonetherm_apt_a",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_a",
            CONF_APARTMENT_NAME: "Apt A",
            CONF_WEEKLY_SCHEDULE: apt1_sched,
            CONF_COMFORT_TARGET: 21.5,
            CONF_ECO_TARGET: 17.5,
            CONF_NIGHT_LOCK_ENABLED: False,
        },
        subentries_data=[
            {
                "data": {
                    CONF_ZONE_ID: "apt_a_living",
                    CONF_ZONE_NAME: "Living",
                    CONF_APARTMENT_ID: "apt_a",
                    CONF_TEMP_ENTITY: "sensor.apt_a_living_temp",
                    CONF_PRIMARY_VALVE: "number.apt_a_living_valve",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_APARTMENT,
                },
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Living",
                "unique_id": "apt_a_living",
            }
        ],
    )

    kitchen_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    kitchen_sched["mon"] = ["07:30-08:30"]
    bedroom_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    bedroom_sched["mon"] = ["20:00-22:00"]
    apt2_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Apt B",
        version=3,
        unique_id="zonetherm_apt_b",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_b",
            CONF_APARTMENT_NAME: "Apt B",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 17.0,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_WEEKLY_SCHEDULE: ALL_COMFORT_SCHEDULE,
        },
        subentries_data=[
            {
                "data": {
                    CONF_ZONE_ID: "apt_b_kitchen",
                    CONF_ZONE_NAME: "Kitchen",
                    CONF_APARTMENT_ID: "apt_b",
                    CONF_TEMP_ENTITY: "sensor.apt_b_kitchen_temp",
                    CONF_PRIMARY_VALVE: "number.apt_b_kitchen_valve",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_ROOM,
                    CONF_COMFORT_TARGET: 22.0,
                    CONF_ECO_TARGET: 18.0,
                    CONF_WEEKLY_SCHEDULE: kitchen_sched,
                },
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Kitchen",
                "unique_id": "apt_b_kitchen",
            },
            {
                "data": {
                    CONF_ZONE_ID: "apt_b_bedroom",
                    CONF_ZONE_NAME: "Bedroom",
                    CONF_APARTMENT_ID: "apt_b",
                    CONF_TEMP_ENTITY: "sensor.apt_b_bedroom_temp",
                    CONF_PRIMARY_VALVE: "number.apt_b_bedroom_valve",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_ROOM,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_ROOM,
                    CONF_COMFORT_TARGET: 20.5,
                    CONF_ECO_TARGET: 16.5,
                    CONF_WEEKLY_SCHEDULE: bedroom_sched,
                },
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Bedroom",
                "unique_id": "apt_b_bedroom",
            },
        ],
    )

    for ent in ("apt_a_living", "apt_b_kitchen", "apt_b_bedroom"):
        hass.states.async_set(f"sensor.{ent}_temp", "19.0")
        hass.states.async_set(f"number.{ent}_valve", "0")

    for e in (global_entry, apt1_entry, apt2_entry):
        e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.zonetherm_apt_a_living_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )
    assert (
        hass.states.get("sensor.zonetherm_apt_b_kitchen_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )
    assert (
        hass.states.get("sensor.zonetherm_apt_b_bedroom_virtual_valve").attributes["active_mode"]
        == MODE_ECO
    )
    assert hass.states.get("switch.zonetherm_dry_run").attributes["house_mode"] == "Mixed"

    layout = build_dashboard_layout(hass)
    assert "schedule_mode" not in layout
    byt_a_l = next(a for a in layout["apartments"] if a["name"] == "Apt A")
    byt_b_l = next(a for a in layout["apartments"] if a["name"] == "Apt B")
    assert byt_a_l["active_mode"] == MODE_COMFORT
    assert byt_a_l["rooms"][0]["card"]["room_schedule_mode"] == ROOM_SCHEDULE_APARTMENT
    assert byt_b_l["rooms"][0]["card"]["room_schedule_mode"] == ROOM_SCHEDULE_ROOM
    assert byt_b_l["rooms"][0]["card"]["weekly_schedule"]["mon"] == ["07:30-08:30"]


async def test_v2_to_v3_migration_and_mixed_room_schedule_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test v2->v3 migration (removes external fields) and per-room schedule override inside an apartment."""
    # Monday 2026-11-30 08:00 Prague time
    freezer.move_to(datetime(2026, 11, 30, 8, 0, 0, tzinfo=PRAGUE_TZ))
    setup_initial_states(hass, [], season_on=True, initial_temp=19.0)
    hass.states.async_set("sensor.mig_living_temp", "19.0")
    hass.states.async_set("number.mig_living_valve", "0")
    hass.states.async_set("sensor.mig_study_temp", "19.0")
    hass.states.async_set("number.mig_study_valve", "0")

    house_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    house_sched["mon"] = ["07:00-09:00"]
    study_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    study_sched["mon"] = ["10:00-12:00"]

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Global Heating Setup",
        version=2,
        unique_id="zonetherm_mig_global",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            "schedule_mode": "house",
            "mode_entity": "input_select.legacy_mode",
            CONF_WEEKLY_SCHEDULE: house_sched,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_AUTO_LEARN_ENABLED: False,
        },
    )
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Migrated Apt",
        version=2,
        unique_id="zonetherm_mig_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "mig_apt",
            CONF_APARTMENT_NAME: "Migrated Apt",
            "apartment_schedule_mode": "apartment",
            CONF_COMFORT_TARGET: 21.5,
            CONF_ECO_TARGET: 17.5,
            CONF_NIGHT_LOCK_ENABLED: False,
        },
        subentries_data=[
            {
                "data": {
                    CONF_ZONE_ID: "mig_living",
                    CONF_ZONE_NAME: "Living",
                    CONF_APARTMENT_ID: "mig_apt",
                    CONF_TEMP_ENTITY: "sensor.mig_living_temp",
                    CONF_PRIMARY_VALVE: "number.mig_living_valve",
                    CONF_TEMP_CONTROL_MODE: "custom",
                    "external_schedule_entity": "input_boolean.legacy_ext",
                    "comfort_temp_entity": "input_number.legacy_comfort",
                    "eco_temp_entity": "input_number.legacy_eco",
                    CONF_COMFORT_TARGET: 22.0,
                    CONF_ECO_TARGET: 18.0,
                },
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Living",
                "unique_id": "mig_living",
            },
            {
                "data": {
                    CONF_ZONE_ID: "mig_study",
                    CONF_ZONE_NAME: "Study",
                    CONF_APARTMENT_ID: "mig_apt",
                    CONF_TEMP_ENTITY: "sensor.mig_study_temp",
                    CONF_PRIMARY_VALVE: "number.mig_study_valve",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_ROOM,
                    CONF_WEEKLY_SCHEDULE: study_sched,
                },
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Study",
                "unique_id": "mig_study",
            },
        ],
    )
    apt_entry.add_to_hass(hass)
    global_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(global_entry.entry_id)
    await hass.async_block_till_done()

    assert global_entry.version == 3
    assert "schedule_mode" not in global_entry.data
    assert "mode_entity" not in global_entry.data
    assert CONF_WEEKLY_SCHEDULE not in global_entry.data

    assert apt_entry.version == 3
    assert "apartment_schedule_mode" not in apt_entry.data
    assert apt_entry.data[CONF_WEEKLY_SCHEDULE]["mon"] == ["07:00-09:00"]

    living_sub = next(
        s for s in apt_entry.subentries.values() if s.data[CONF_ZONE_ID] == "mig_living"
    )
    assert living_sub.data[CONF_TEMP_CONTROL_MODE] == TEMP_CONTROL_ROOM
    assert living_sub.data[CONF_ROOM_SCHEDULE_MODE] == ROOM_SCHEDULE_APARTMENT
    assert "external_schedule_entity" not in living_sub.data
    assert "comfort_temp_entity" not in living_sub.data
    assert "eco_temp_entity" not in living_sub.data

    # At 08:00 Monday: Living follows apt schedule (07:00-09:00 Comfort), Study overrides (10:00-12:00 -> Eco)
    assert (
        hass.states.get("sensor.zonetherm_mig_living_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )
    assert (
        hass.states.get("sensor.zonetherm_mig_study_virtual_valve").attributes["active_mode"]
        == MODE_ECO
    )

    # At 10:30 Monday: Living is Eco, Study is Comfort
    freezer.move_to(datetime(2026, 11, 30, 10, 30, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_mig_living_virtual_valve").attributes["active_mode"]
        == MODE_ECO
    )
    assert (
        hass.states.get("sensor.zonetherm_mig_study_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )


async def test_weekly_schedule_service_websocket_and_config_flow_validation(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test set_weekly_schedule service (apartment & room), house rejection, WS API, and format validation."""
    import voluptuous as vol

    freezer.move_to(datetime(2026, 11, 30, 10, 15, 0, tzinfo=PRAGUE_TZ))
    empty_sched = {d: [] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    setup_initial_states(hass, [], season_on=True, initial_temp=19.0)
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    hass.states.async_set("number.kitchen_valve_position", "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Global",
        version=3,
        unique_id="zonetherm_ws_svc_global",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_DRY_RUN: True,
        },
    )
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Apt Svc",
        version=3,
        unique_id="zonetherm_ws_svc_apt",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_svc",
            CONF_APARTMENT_NAME: "Apt Svc",
            CONF_COMFORT_TARGET: 21.5,
            CONF_ECO_TARGET: 17.0,
            CONF_WEEKLY_SCHEDULE: empty_sched,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Kitchen",
                "unique_id": "apt_svc_kitchen",
                "data": {
                    CONF_ZONE_ID: "kitchen",
                    CONF_ZONE_NAME: "Kitchen",
                    CONF_APARTMENT_ID: "apt_svc",
                    CONF_TEMP_ENTITY: "sensor.kitchen_temp",
                    CONF_PRIMARY_VALVE: "number.kitchen_valve_position",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_ROOM_SCHEDULE_MODE: ROOM_SCHEDULE_APARTMENT,
                },
            }
        ],
    )
    for e in (global_entry, apt_entry):
        e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    # Initially 10:15 Monday is Eco
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["active_mode"]
        == MODE_ECO
    )

    # 'house' scope is no longer supported
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_WEEKLY_SCHEDULE,
            {
                "scope": "house",
                "schedule": {**empty_sched, "mon": ["10:00-11:00"]},
            },
            blocking=True,
        )

    # Calling zonetherm.set_weekly_schedule on apartment flips 10:00-11:00 to Comfort and persists
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_WEEKLY_SCHEDULE,
        {
            "scope": "apartment",
            "apartment_id": "apt_svc",
            "schedule": {**empty_sched, "mon": ["10:00-11:00"]},
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["active_mode"]
        == MODE_COMFORT
    )
    assert apt_entry.data[CONF_WEEKLY_SCHEDULE]["mon"] == ["10:00-11:00"]

    from homeassistant.components.websocket_api import DOMAIN as WS_DOMAIN

    assert "zonetherm/set_weekly_schedule" in hass.data[WS_DOMAIN]

    # Validate invalid_schedule_format in OptionsFlow for edit_apartment_schedule
    opt = await hass.config_entries.options.async_init(apt_entry.entry_id)
    assert opt["step_id"] == "edit_apartment"
    opt = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {
                CONF_APARTMENT_NAME: "Apt Svc",
                CONF_COMFORT_TARGET: 21.5,
                CONF_ECO_TARGET: 17.0,
            },
            SECTION_APARTMENT_SCHEDULE: {},
        },
    )
    assert opt["step_id"] == "edit_apartment_schedule"
    bad = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {
            SECTION_WEEKLY_SCHEDULE: {"mon": "06:15-08:00"},  # invalid non-30-min boundary
        },
    )
    assert bad["type"] is FlowResultType.FORM
    assert bad["errors"]["base"] == "invalid_schedule_format"


async def test_notifications_person_discovery_house_live_and_clear(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test person->mobile_app resolution, house live heating timer, auto-clear, and test API."""
    from homeassistant.components.websocket_api import DOMAIN as WS_DOMAIN
    from homeassistant.helpers import entity_registry as er
    from custom_components.zonetherm.const import SERVICE_TEST_NOTIFICATION
    from custom_components.zonetherm.frontend import build_dashboard_layout

    freezer.move_to(datetime(2026, 11, 30, 12, 0, 0, tzinfo=PRAGUE_TZ))
    notify_calls: list[tuple[str, dict]] = []

    async def _record_notify(call: ServiceCall) -> None:
        notify_calls.append((call.service, dict(call.data)))

    hass.services.async_register("notify", "mobile_app_user_a_iphone", _record_notify)
    hass.services.async_register("notify", "mobile_app_wall_tablet", _record_notify)

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    dummy_entry = MockConfigEntry(domain="mobile_app", title="Mobile App")
    dummy_entry.add_to_hass(hass)

    iphone_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("mobile_app", "user_a_iphone_uuid")},
        manufacturer="Apple",
        model="iPhone 15",
        name="User A iPhone",
    )
    ent_reg.async_get_or_create(
        "device_tracker",
        "mobile_app",
        "user_a_iphone_uid",
        suggested_object_id="user_a_iphone",
        config_entry=dummy_entry,
        device_id=iphone_dev.id,
    )
    hass.states.async_set(
        "person.user_a",
        "home",
        {"friendly_name": "User A", "device_trackers": ["device_tracker.user_a_iphone"]},
    )

    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=22.0, eco_target=17.0),
    ]
    await _setup_integration(hass, zones, dry_run=True, season_on=True, initial_temp=23.0)

    assert "zonetherm/set_notification_settings" in hass.data[WS_DOMAIN]
    assert "zonetherm/test_notification" in hass.data[WS_DOMAIN]

    layout = build_dashboard_layout(hass)
    targets = {t["id"]: t for t in layout["notifications"]["targets"]}
    assert targets["person:person.user_a"]["devices"][0]["service"] == "mobile_app_user_a_iphone"
    assert targets["person:person.user_a"]["devices"][0]["platform"] == "ios"
    assert "service:mobile_app_wall_tablet" in targets

    coordinator = hass.data[DOMAIN]["coordinator"]
    await coordinator.async_set_notification_settings(
        {
            "enabled": True,
            "scope": "house",
            "dashboard_url": "/lovelace/topeni",
            "house_rules": [
                {
                    "target_id": "person:person.user_a",
                    "live_heating": True,
                    "warnings": True,
                    "critical": True,
                }
            ],
            "apartment_rules": {},
        }
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(notify_calls) == 0

    # Cooling below target starts boiler after 15s delay -> sends live notification once
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert len(notify_calls) == 1
    svc, data = notify_calls[0]
    assert svc == "mobile_app_user_a_iphone"
    assert data["data"]["tag"] == "zonetherm_live_house"
    assert data["data"]["chronometer"] is True
    assert data["data"]["live_update"] is True
    assert data["data"]["url"] == "/lovelace/topeni"

    # Subsequent temp change while boiler still runs must NOT re-spam
    hass.states.async_set("sensor.kitchen_temp", "19.5")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    # Heating finishes -> automatic clear_notification
    hass.states.async_set("sensor.kitchen_temp", "23.0")
    await hass.async_block_till_done()
    assert len(notify_calls) == 2
    assert notify_calls[1][1]["message"] == "clear_notification"
    assert notify_calls[1][1]["data"]["tag"] == "zonetherm_live_house"

    # Manual test service reaches user_a's resolved iPhone
    await hass.services.async_call(
        DOMAIN,
        SERVICE_TEST_NOTIFICATION,
        {"target_id": "person:person.user_a", "category": "critical"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(notify_calls) == 3
    assert notify_calls[2][1]["data"]["push"]["sound"]["critical"] == 1


async def test_notifications_apartment_scope_live_warnings_and_critical_antifreeze(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test per-apartment live gating, bundled warnings, and critical anti-freeze alerts."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.zonetherm.const import (
        CONF_ANTI_FREEZE_ENABLED,
        CONF_ANTI_FREEZE_TEMP,
        CONF_BATTERY_ENTITY,
    )

    freezer.move_to(datetime(2026, 11, 30, 12, 0, 0, tzinfo=PRAGUE_TZ))
    notify_calls: list[tuple[str, dict]] = []

    async def _record_notify(call: ServiceCall) -> None:
        notify_calls.append((call.service, dict(call.data)))

    hass.services.async_register("notify", "mobile_app_user_a_iphone", _record_notify)
    hass.services.async_register("notify", "mobile_app_user_b_pixel", _record_notify)

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    dummy_entry = MockConfigEntry(domain="mobile_app", title="Mobile App")
    dummy_entry.add_to_hass(hass)

    user_a_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("mobile_app", "user_a_ios")},
        manufacturer="Apple",
        model="iPhone 16",
        name="User A iPhone",
    )
    user_b_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("mobile_app", "user_b_android")},
        manufacturer="Google",
        model="Pixel 9",
        name="User B Pixel",
    )
    ent_reg.async_get_or_create(
        "device_tracker", "mobile_app", "user_a_ios",
        suggested_object_id="user_a_iphone", config_entry=dummy_entry, device_id=user_a_dev.id,
    )
    ent_reg.async_get_or_create(
        "device_tracker", "mobile_app", "user_b_android",
        suggested_object_id="user_b_pixel", config_entry=dummy_entry, device_id=user_b_dev.id,
    )
    hass.states.async_set(
        "person.user_a", "home",
        {"friendly_name": "User A", "device_trackers": ["device_tracker.user_a_iphone"]},
    )
    hass.states.async_set(
        "person.user_b", "home",
        {"friendly_name": "User B", "device_trackers": ["device_tracker.user_b_pixel"]},
    )

    setup_initial_states(hass, [], season_on=True, initial_temp=22.0)
    hass.states.async_set("sensor.apt_a_room_temp", "19.0")
    hass.states.async_set("number.apt_a_room_valve", "0")
    hass.states.async_set("sensor.apt_a_battery", "80")
    hass.states.async_set("sensor.apt_b_room_temp", "22.5")
    hass.states.async_set("number.apt_b_room_valve", "0")

    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Global Heating Setup",
        unique_id="zonetherm_global_notif_test",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
            CONF_ANTI_FREEZE_ENABLED: True,
            CONF_ANTI_FREEZE_TEMP: 7.0,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_AUTO_LEARN_ENABLED: False,
        },
    )
    apt_a = MockConfigEntry(
        domain=DOMAIN,
        title="Apt A",
        unique_id="zonetherm_apt_a_notif",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_a",
            CONF_APARTMENT_NAME: "Apt A",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 17.0,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_WEEKLY_SCHEDULE: ALL_COMFORT_SCHEDULE,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Room A",
                "unique_id": "apt_a_room",
                "data": {
                    CONF_ZONE_ID: "apt_a_room",
                    CONF_ZONE_NAME: "Room A",
                    CONF_APARTMENT_ID: "apt_a",
                    CONF_TEMP_ENTITY: "sensor.apt_a_room_temp",
                    CONF_PRIMARY_VALVE: "number.apt_a_room_valve",
                    CONF_BATTERY_ENTITY: "sensor.apt_a_battery",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                },
            }
        ],
    )
    apt_b = MockConfigEntry(
        domain=DOMAIN,
        title="Apt B",
        unique_id="zonetherm_apt_b_notif",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_b",
            CONF_APARTMENT_NAME: "Apt B",
            CONF_COMFORT_TARGET: 21.0,
            CONF_ECO_TARGET: 17.0,
            CONF_NIGHT_LOCK_ENABLED: False,
            CONF_WEEKLY_SCHEDULE: ALL_COMFORT_SCHEDULE,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Room B",
                "unique_id": "apt_b_room",
                "data": {
                    CONF_ZONE_ID: "apt_b_room",
                    CONF_ZONE_NAME: "Room B",
                    CONF_APARTMENT_ID: "apt_b",
                    CONF_TEMP_ENTITY: "sensor.apt_b_room_temp",
                    CONF_PRIMARY_VALVE: "number.apt_b_room_valve",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                },
            }
        ],
    )
    for e in (global_entry, apt_a, apt_b):
        e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN]["coordinator"]
    await coordinator.async_set_notification_settings(
        {
            "enabled": True,
            "scope": "apartment",
            "dashboard_url": "/lovelace/byty",
            "house_rules": [],
            "apartment_rules": {
                "apt_a": [
                    {
                        "target_id": "person:person.user_a",
                        "live_heating": True,
                        "warnings": True,
                        "critical": True,
                    }
                ],
                "apt_b": [
                    {
                        "target_id": "person:person.user_b",
                        "live_heating": True,
                        "warnings": True,
                        "critical": True,
                    }
                ],
            },
        }
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_rooms_threshold", "value": 1},
        blocking=True,
    )
    await hass.async_block_till_done()
    notify_calls.clear()

    # Wait 15s for boiler to turn ON while ONLY Apt A heats -> ONLY User A notified
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert [(s, d["data"]["tag"]) for s, d in notify_calls] == [
        ("mobile_app_user_a_iphone", "zonetherm_live_apt_apt_a")
    ]

    # Now Apt B starts heating while Apt A finishes -> boiler stays ON,
    # User A's Apt A notification MUST clear immediately, User B gets Apt B live timer!
    notify_calls.clear()
    hass.states.async_set("sensor.apt_b_room_temp", "18.0")
    hass.states.async_set("sensor.apt_a_room_temp", "22.5")
    await hass.async_block_till_done()

    cleared_user_a = [
        d for s, d in notify_calls
        if s == "mobile_app_user_a_iphone" and d["message"] == "clear_notification"
    ]
    started_user_b = [
        d for s, d in notify_calls
        if s == "mobile_app_user_b_pixel" and d["data"]["tag"] == "zonetherm_live_apt_apt_b"
    ]
    assert len(cleared_user_a) == 1
    assert started_user_b[0]["data"]["clickAction"] == "/lovelace/byty"

    # Battery drop on Apt A -> bundled warning only to User A; slight further drop does not spam;
    # recovering above 25% clears the warning
    notify_calls.clear()
    hass.states.async_set("sensor.apt_a_battery", "15")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1
    assert notify_calls[0][0] == "mobile_app_user_a_iphone"
    assert notify_calls[0][1]["data"]["tag"] == "zonetherm_warn_apt_apt_a"

    hass.states.async_set("sensor.apt_a_battery", "14")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    hass.states.async_set("sensor.apt_a_battery", "90")
    await hass.async_block_till_done()
    assert notify_calls[-1][1]["message"] == "clear_notification"

    # Freezing temperature in Apt B -> Critical alert sent only to User B with Android high-priority channel
    notify_calls.clear()
    hass.states.async_set("sensor.apt_b_room_temp", "5.5")
    await hass.async_block_till_done()
    crit = [
        d for s, d in notify_calls
        if s == "mobile_app_user_b_pixel" and d["data"]["tag"] == "zonetherm_critical_apt_apt_b"
    ]
    assert len(crit) == 1
    assert crit[0]["data"]["importance"] == "high"
    assert crit[0]["data"]["channel"] == "ZoneTherm Critical"


async def test_dry_run_setup_builtin_season_and_direct_apartments(
    hass: HomeAssistant,
    service_recorder: ServiceRecorder,
) -> None:
    """Test CONF_DRY_RUN in setup, built-in heating season switch, and direct apartment step."""
    from custom_components.zonetherm.const import ENTITY_HEATING_SEASON

    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set("sensor.room_temp", "19.0")
    hass.states.async_set("climate.trv_room", "heat", {"temperature": 21.0})
    hass.services.async_register("notify", "mobile_app_phone_one", lambda call: None)

    # 1. Step 1 places heartbeat, season_entity, anti_freeze_temp directly under their sections
    # and skips removed schedule_config / global_details straight to apartments
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    top_schema = flow["data_schema"].schema
    assert len(top_schema[SECTION_NOTIFICATIONS].schema.schema) == 0
    assert "schedule_config" not in top_schema
    assert CONF_BOILER_HEARTBEAT_MINUTES in top_schema[SECTION_SYSTEM_ENTITIES].schema.schema
    assert CONF_SEASON_ENTITY in top_schema[SECTION_HEATING_SEASON].schema.schema
    assert CONF_ANTI_FREEZE_TEMP in top_schema[SECTION_ANTI_SEIZE_FREEZE].schema.schema

    apt_step = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {
                CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
                CONF_DRY_RUN: False,
            },
            SECTION_HEATING_SEASON: {CONF_SEASON_MODE: SEASON_MODE_BUILTIN},
            SECTION_WEATHER_OUTDOOR: {},
            SECTION_REGULATION_CYCLE: {},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_BOILER_CONTROL: {
                CONF_DELTA_ON: 0.4,
                CONF_DELTA_OFF: 0.1,
                CONF_ROOMS_THRESHOLD: 2,
            },
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {
                CONF_ANTI_FREEZE_ENABLED: True,
                CONF_ANTI_FREEZE_TEMP: 6.5,
            },
        },
    )
    assert apt_step["type"] is FlowResultType.FORM
    assert apt_step["step_id"] == "apartments"
    done = await hass.config_entries.flow.async_configure(
        apt_step["flow_id"],
        {
            SECTION_APARTMENT_GENERAL: {CONF_APARTMENT_NAME: ""},
            SECTION_APARTMENT_SCHEDULE: {},
            CONF_ADD_ANOTHER: False,
        },
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    global_entry = done["result"]
    await hass.async_block_till_done()

    # Live mode honored on startup and built-in season switch created ON by default
    coordinator = global_entry.runtime_data
    assert coordinator.dry_run is False
    assert hass.states.get("switch.zonetherm_dry_run").state == "off"
    season_state = hass.states.get(ENTITY_HEATING_SEASON)
    assert season_state is not None
    assert season_state.state == "on"
    assert coordinator.builtin_season_on is True
    assert coordinator._resolve_season_on() is True
    assert coordinator.effective_season_entity == ENTITY_HEATING_SEASON

    # Toggling built-in season switch updates coordinator state & dry-run attribute
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": ENTITY_HEATING_SEASON}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_HEATING_SEASON).state == "off"
    assert coordinator.builtin_season_on is False
    assert coordinator._resolve_season_on() is False
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["season_entity"]
        == ENTITY_HEATING_SEASON
    )

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": ENTITY_HEATING_SEASON}, blocking=True
    )
    await hass.async_block_till_done()
    assert coordinator.builtin_season_on is True
    assert coordinator._resolve_season_on() is True

    # Boiler control values from wizard apply to number entities & persist two-way
    assert coordinator.delta_on == 0.4
    assert coordinator.delta_off == 0.1
    assert coordinator.rooms_threshold == 2
    assert hass.states.get("number.zonetherm_delta_on").state == "0.4"
    assert hass.states.get("number.zonetherm_rooms_threshold").state == "2"

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_delta_on", "value": 0.6},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert coordinator.delta_on == 0.6
    assert global_entry.data[CONF_DELTA_ON] == 0.6

    # OptionsFlow notification settings & recipient step
    notif_opt = await hass.config_entries.options.async_init(global_entry.entry_id)
    notif_opt = await hass.config_entries.options.async_configure(
        notif_opt["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {CONF_BOILER_ENTITY: TEST_BOILER_ENTITY},
            SECTION_HEATING_SEASON: {CONF_SEASON_MODE: SEASON_MODE_BUILTIN},
            SECTION_WEATHER_OUTDOOR: {},
            SECTION_REGULATION_CYCLE: {},
            SECTION_THERMAL_MODEL: {},
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_BOILER_CONTROL: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
            SECTION_NOTIFICATIONS: {
                "notif_enabled": True,
                "notif_scope": "house",
                "notif_dashboard_url": "/lovelace/heating",
                "notif_configure_recipients": True,
            },
        },
    )
    assert notif_opt["step_id"] == "notification_recipients"
    notif_opt = await hass.config_entries.options.async_configure(
        notif_opt["flow_id"],
        {
            "notif_live_targets": ["service:mobile_app_phone_one"],
            "notif_warning_targets": ["service:mobile_app_phone_one"],
            "notif_critical_targets": ["service:mobile_app_phone_one"],
        },
    )
    assert notif_opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    saved_notif = global_entry.data[CONF_NOTIFICATION_SETTINGS]
    assert saved_notif["dashboard_url"] == "/lovelace/heating"
    assert saved_notif["house_rules"][0]["target_id"] == "service:mobile_app_phone_one"
    assert saved_notif["house_rules"][0]["live_heating"] is True
    assert saved_notif["house_rules"][0]["warnings"] is True
    assert saved_notif["house_rules"][0]["critical"] is True


async def test_diagnostics_snapshot_redaction_and_recorder_history(
    hass: HomeAssistant,
    default_zones: list[dict],
) -> None:
    """Test diagnostics bundle structure, sensitive field redaction, and 48h history export."""
    from unittest.mock import AsyncMock, MagicMock, patch
    from homeassistant.components.diagnostics import REDACTED
    from homeassistant.core import State
    from homeassistant.helpers.recorder import DATA_INSTANCE
    from custom_components.zonetherm.const import (
        CONF_CHART_URL,
        CONF_NOTIFICATION_SETTINGS,
        CONF_PRIMARY_VALVE,
        CONF_TEMP_ENTITY,
    )
    from custom_components.zonetherm.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    zones_with_chart = [dict(z) for z in default_zones]
    zones_with_chart[0][CONF_CHART_URL] = "https://grafana.local/d/secret-panel"
    entry = await _setup_integration(
        hass,
        zones_with_chart,
        dry_run=True,
        global_extra={
            CONF_NOTIFICATION_SETTINGS: {
                "enabled": True,
                "scope": "house",
                "dashboard_url": "/lovelace/private-dash",
                "house_rules": [
                    {
                        "target_id": "person:person.alice",
                        "live_heating": True,
                        "warnings": True,
                        "critical": True,
                    }
                ],
                "apartment_rules": {},
            }
        },
    )

    # 1. Without Recorder loaded, diagnostics still succeeds cleanly
    diag_no_rec = await async_get_config_entry_diagnostics(hass, entry)
    assert diag_no_rec["history_48h"]["available"] is False
    assert diag_no_rec["history_48h"]["reason"] == "recorder_not_loaded"

    # Sensitive fields redacted; diagnostic heating fields preserved
    notif_cfg = diag_no_rec["config_entry"]["data"][CONF_NOTIFICATION_SETTINGS]
    assert notif_cfg["enabled"] is True
    assert notif_cfg["scope"] == "house"
    assert notif_cfg["dashboard_url"] == REDACTED
    assert notif_cfg["house_rules"] == REDACTED

    sub_data = diag_no_rec["config_entry"]["subentries"][0]["data"]
    assert sub_data[CONF_CHART_URL] == REDACTED

    snap = diag_no_rec["coordinator_snapshot"]
    assert snap["runtime_flags"]["dry_run"] is True
    z0_id = zones_with_chart[0][CONF_ZONE_ID]
    assert z0_id in snap["zones"]
    assert snap["zones"][z0_id]["heating_coefficient"] == 1.7
    assert snap["zones"][z0_id]["runtime"]["virtual_valve"] is not None

    # 2. With Recorder active, 48h history is compacted with filtered thermal attributes
    vv_entity = f"sensor.zonetherm_{z0_id}_virtual_valve"
    temp_entity = zones_with_chart[0][CONF_TEMP_ENTITY]
    valve_entity = zones_with_chart[0][CONF_PRIMARY_VALVE]
    fake_history = {
        temp_entity: [
            State(
                temp_entity,
                "20.3",
                {"friendly_name": "Temp Kitchen", "unit_of_measurement": "°C"},
            )
        ],
        valve_entity: [
            State(valve_entity, "45", {"friendly_name": "TRV Kitchen"})
        ],
        vv_entity: [
            State(
                vv_entity,
                "45",
                {
                    "current_temp": 20.3,
                    "target_temp": 21.0,
                    "simulated_valve": 45,
                    "active_mode": "Comfort",
                    "friendly_name": "Should Not Be Stored",
                    "icon": "mdi:valve",
                },
            )
        ],
    }

    fake_recorder = MagicMock()
    fake_recorder.async_add_executor_job = AsyncMock(return_value=fake_history)

    hass.data[DATA_INSTANCE] = fake_recorder
    try:
        diag_with_rec = await async_get_config_entry_diagnostics(hass, entry)
    finally:
        hass.data.pop(DATA_INSTANCE, None)

    hist = diag_with_rec["history_48h"]
    assert hist["available"] is True
    assert hist["hours"] == 48
    assert hist["entities"][temp_entity]["count"] == 1
    assert hist["entities"][temp_entity]["points"][0]["s"] == "20.3"
    assert "a" not in hist["entities"][temp_entity]["points"][0]

    vv_point = hist["entities"][vv_entity]["points"][0]
    assert vv_point["s"] == "45"
    assert vv_point["a"]["current_temp"] == 20.3
    assert vv_point["a"]["target_temp"] == 21.0
    assert vv_point["a"]["simulated_valve"] == 45
    assert "friendly_name" not in vv_point["a"]
    assert "icon" not in vv_point["a"]

    # Validate manifest hassfest ordering and recorder after_dependencies
    import json
    from pathlib import Path

    manifest_path = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "zonetherm"
        / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])
    assert "recorder" in manifest["after_dependencies"]
    assert manifest["categories"] == ["climate.thermostats_heating"]


async def test_boiler_unavailability_diagnostics_and_notifications(
    hass: HomeAssistant,
    service_recorder: ServiceRecorder,
) -> None:
    """Test boiler unavailable detection, diagnostics/UI exposure, and warning notification lifecycle."""
    from custom_components.zonetherm.diagnostics import (
        async_get_config_entry_diagnostics,
    )
    from custom_components.zonetherm.frontend import build_dashboard_layout

    hass.config.language = "cs"
    notify_calls: list[tuple[str, dict]] = []

    async def _record_notify(call: ServiceCall) -> None:
        notify_calls.append((call.service, dict(call.data)))

    hass.services.async_register("notify", "mobile_app_home_tablet", _record_notify)

    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
    ]
    entry = await _setup_integration(
        hass, zones, dry_run=False, season_on=True, initial_temp=22.0
    )
    coordinator = hass.data[DOMAIN]["coordinator"]

    await coordinator.async_set_notification_settings(
        {
            "enabled": True,
            "scope": "house",
            "dashboard_url": "/lovelace/topeni",
            "house_rules": [
                {
                    "target_id": "service:mobile_app_home_tablet",
                    "live_heating": False,
                    "warnings": True,
                    "critical": True,
                }
            ],
            "apartment_rules": {},
        }
    )
    await hass.async_block_till_done()
    notify_calls.clear()

    # Healthy boiler starts False everywhere
    assert coordinator.boiler_unavailable is False
    assert coordinator.data.boiler_unavailable is False
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["boiler_unavailable"]
        is False
    )
    assert build_dashboard_layout(hass)["header"]["boiler_unavailable"] is False

    # Boiler goes unavailable -> raises diagnostic flag, layout, and house warning notification
    hass.states.async_set(TEST_BOILER_ENTITY, "unavailable")
    await hass.async_block_till_done()

    assert coordinator.boiler_unavailable is True
    assert coordinator.data.boiler_unavailable is True
    assert (
        hass.states.get("switch.zonetherm_dry_run").attributes["boiler_unavailable"]
        is True
    )
    layout = build_dashboard_layout(hass)
    assert layout["boiler_unavailable"] is True
    assert layout["header"]["boiler_unavailable"] is True
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["coordinator_snapshot"]["runtime_flags"]["boiler_unavailable"] is True

    assert len(notify_calls) == 1
    svc, payload = notify_calls[0]
    assert svc == "mobile_app_home_tablet"
    assert payload["data"]["tag"] == "zonetherm_warn_house"
    assert "Kotel nedostupný" in payload["message"]

    # Transitioning unavailable -> unknown keeps signature active without duplicate spam
    hass.states.async_set(TEST_BOILER_ENTITY, "unknown")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    # Boiler recovers -> flag resets and warning notification clears
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    await hass.async_block_till_done()

    assert coordinator.boiler_unavailable is False
    assert coordinator.data.boiler_unavailable is False
    assert build_dashboard_layout(hass)["boiler_unavailable"] is False
    assert notify_calls[-1][1]["message"] == "clear_notification"
    assert notify_calls[-1][1]["data"]["tag"] == "zonetherm_warn_house"


async def test_thermometer_battery_auto_discovery_notifications_and_dedup(
    hass: HomeAssistant,
    service_recorder: ServiceRecorder,
) -> None:
    """Test thermometer battery auto-discovery, distinct warnings, hysteresis, and TRV dedup."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.zonetherm.const import resolve_zone_battery_entities

    hass.config.language = "en"
    notify_calls: list[tuple[str, dict]] = []

    async def _record_notify(call: ServiceCall) -> None:
        notify_calls.append((call.service, dict(call.data)))

    hass.services.async_register("notify", "mobile_app_home_phone", _record_notify)

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    dummy_entry = MockConfigEntry(domain="zigbee_test", data={})
    dummy_entry.add_to_hass(hass)

    trv_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("zigbee_test", "trv_study")},
        name="Study TRV",
    )
    valve_reg = ent_reg.async_get_or_create(
        "number",
        "zigbee_test",
        "trv_study_valve",
        config_entry=dummy_entry,
        device_id=trv_dev.id,
        suggested_object_id="study_valve",
    )
    trv_bat_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "trv_study_bat",
        config_entry=dummy_entry,
        device_id=trv_dev.id,
        suggested_object_id="study_trv_battery",
        original_device_class="battery",
    )
    # Same-device temp sensor (for dedup test)
    same_dev_temp = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "trv_study_temp",
        config_entry=dummy_entry,
        device_id=trv_dev.id,
        suggested_object_id="study_trv_internal_temp",
    )

    therm_dev = dev_reg.async_get_or_create(
        config_entry_id=dummy_entry.entry_id,
        identifiers={("zigbee_test", "therm_study")},
        name="Study Thermometer",
    )
    therm_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "therm_study_temp",
        config_entry=dummy_entry,
        device_id=therm_dev.id,
        suggested_object_id="study_temp",
    )
    therm_bat_reg = ent_reg.async_get_or_create(
        "sensor",
        "zigbee_test",
        "therm_study_bat",
        config_entry=dummy_entry,
        device_id=therm_dev.id,
        suggested_object_id="study_therm_battery",
        original_device_class="battery",
    )

    # Deduplication check: if temp_entity shares the TRV device and no temp_battery_entity
    # is explicitly set, TRV battery is not duplicated into temp_batteries.
    dedup_trv, dedup_temp = resolve_zone_battery_entities(
        hass,
        {
            CONF_PRIMARY_VALVE: valve_reg.entity_id,
            CONF_TEMP_ENTITY: same_dev_temp.entity_id,
        },
    )
    assert dedup_trv == [trv_bat_reg.entity_id]
    assert dedup_temp == []

    # Separate devices without manual battery fields -> both auto-discovered
    zone = make_zone("study", "Study", coefficient=1.0, comfort_target=21.0, eco_target=18.0)
    zone[CONF_TEMP_ENTITY] = therm_reg.entity_id
    zone[CONF_PRIMARY_VALVE] = valve_reg.entity_id
    trv_bats, temp_bats = resolve_zone_battery_entities(hass, zone)
    assert trv_bats == [trv_bat_reg.entity_id]
    assert temp_bats == [therm_bat_reg.entity_id]

    hass.states.async_set(trv_bat_reg.entity_id, "85")
    hass.states.async_set(therm_bat_reg.entity_id, "75")
    hass.states.async_set(therm_reg.entity_id, "21.5")
    hass.states.async_set(valve_reg.entity_id, "0")

    await _setup_integration(
        hass, [zone], dry_run=True, season_on=True, initial_temp=21.5
    )
    coordinator = hass.data[DOMAIN]["coordinator"]

    tracked = coordinator._collect_tracked_entities()
    assert trv_bat_reg.entity_id in tracked
    assert therm_bat_reg.entity_id in tracked

    await coordinator.async_set_notification_settings(
        {
            "enabled": True,
            "scope": "house",
            "dashboard_url": "/lovelace/heating",
            "house_rules": [
                {
                    "target_id": "service:mobile_app_home_phone",
                    "live_heating": False,
                    "warnings": True,
                    "critical": False,
                }
            ],
            "apartment_rules": {},
        }
    )
    await hass.async_block_till_done()
    notify_calls.clear()

    # Thermometer battery drops to 18% -> Low thermometer battery alert (distinct from TRV)
    hass.states.async_set(therm_bat_reg.entity_id, "18")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1
    assert "Low thermometer battery (18 %)" in notify_calls[0][1]["message"]

    # Hysteresis deadband (22%) keeps alert without spamming
    hass.states.async_set(therm_bat_reg.entity_id, "22")
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    # Drops to critical 8% -> escalates cleanly
    hass.states.async_set(therm_bat_reg.entity_id, "8")
    await hass.async_block_till_done()
    assert len(notify_calls) == 2
    assert "Critically low thermometer battery (8 %)" in notify_calls[1][1]["message"]

    # Simultaneously TRV battery drops to 16% -> bundled warning shows BOTH TRV and thermometer
    hass.states.async_set(trv_bat_reg.entity_id, "16")
    await hass.async_block_till_done()
    assert len(notify_calls) == 3
    bundled = notify_calls[2][1]["message"]
    assert "Low TRV battery (16 %)" in bundled
    assert "Critically low thermometer battery (8 %)" in bundled

    # Recovering thermometer only leaves TRV battery warning; recovering TRV clears tag
    hass.states.async_set(therm_bat_reg.entity_id, "50")
    await hass.async_block_till_done()
    assert len(notify_calls) == 3  # remaining issue subset doesn't re-notify

    hass.states.async_set(trv_bat_reg.entity_id, "60")
    await hass.async_block_till_done()
    assert notify_calls[-1][1]["message"] == "clear_notification"


async def test_night_lock_dropped_zigbee_trvs_verified_and_retried(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Dropped TRV commands at night_start must be retried on each 3-min control cycle without spamming confirmed TRVs."""
    from homeassistant.core import Context, ServiceRegistry

    freezer.move_to(datetime(2026, 11, 30, 20, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("living", "Living", coefficient=1.0, comfort_target=22.0, eco_target=20.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=22.0, eco_target=20.0),
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=22.0, eco_target=20.0),
    ]
    setup_initial_states(
        hass,
        zones,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=22.0,
        outdoor_temp=-3.0,
    )
    entry = create_mock_entry(zones)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.zonetherm_dry_run"},
        blocking=True,
    )
    await hass.async_block_till_done()

    sent_calls: list[tuple[str, int]] = []
    orig_async_call = ServiceRegistry.async_call

    async def fake_async_call(
        self: ServiceRegistry,
        domain: str,
        service: str,
        service_data: dict | None = None,
        blocking: bool = False,
        context: Context | None = None,
        target: dict | None = None,
        return_response: bool = False,
    ):
        data = service_data or {}
        entity_id = data.get("entity_id")
        if (
            domain == "number"
            and service == "set_value"
            and isinstance(entity_id, str)
            and not entity_id.startswith("number.zonetherm_")
        ):
            sent_calls.append((entity_id, int(data["value"])))
            return None
        return await orig_async_call(
            self,
            domain,
            service,
            service_data,
            blocking=blocking,
            context=context,
            target=target,
            return_response=return_response,
        )

    with patch.object(ServiceRegistry, "async_call", fake_async_call):
        # 1. Cross 21:00 -> initial burst sent for all 3 zones, none have reported back yet
        freezer.move_to(datetime(2026, 11, 30, 21, 0, 0, tzinfo=PRAGUE_TZ))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        assert len(sent_calls) == 3
        expected_targets = {eid: val for eid, val in sent_calls}
        assert all(v > 0 for v in expected_targets.values())
        assert hass.states.get("switch.zonetherm_dry_run").attributes["total_valve_open_percent"] == sum(expected_targets.values())

        # 2. Within the 3-min cycle (+15s/+45s): living reports within ±2% tolerance;
        # bedroom & kitchen dropped command -> must NOT retry before next 3-min cycle
        sent_calls.clear()
        freezer.tick(timedelta(seconds=15))
        hass.states.async_set("number.living_valve_position", str(expected_targets["number.living_valve_position"] - 1))
        await hass.async_block_till_done()

        freezer.tick(timedelta(seconds=30))
        hass.states.async_set("sensor.kitchen_temp", "21.9")
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        assert sent_calls == []
        assert hass.states.get("switch.zonetherm_dry_run").attributes["total_valve_open_percent"] == sum(expected_targets.values())

        # 3. Advance 3 min from last refresh -> 3-min control cycle retries ONLY bedroom & kitchen (living within ±2% tolerance)
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        assert sorted(sent_calls) == sorted([
            ("number.bedroom_valve_position", expected_targets["number.bedroom_valve_position"]),
            ("number.kitchen_valve_position", expected_targets["number.kitchen_valve_position"]),
        ])

        # 4. Bedroom confirms; kitchen stays at 0 -> keeps retrying on subsequent 3-min cycles until confirmed
        sent_calls.clear()
        hass.states.async_set("number.bedroom_valve_position", str(expected_targets["number.bedroom_valve_position"]))
        await hass.async_block_till_done()

        for _ in range(3):
            sent_calls.clear()
            freezer.tick(timedelta(minutes=3))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
            assert sent_calls == [("number.kitchen_valve_position", expected_targets["number.kitchen_valve_position"])]

        # Kitchen confirms -> next 3-min cycle makes zero calls
        sent_calls.clear()
        hass.states.async_set("number.kitchen_valve_position", str(expected_targets["number.kitchen_valve_position"]))
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert sent_calls == []


async def test_half_hour_night_boundary_does_not_double_trigger(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Apartment night_start='21:30' in apartment schedule mode must evaluate only once at 21:30:00."""
    from custom_components.zonetherm.const import (
        CONF_ENTRY_TYPE,
        ENTRY_TYPE_APARTMENT,
        ENTRY_TYPE_GLOBAL,
    )

    freezer.move_to(datetime(2026, 11, 30, 21, 29, 0, tzinfo=PRAGUE_TZ))
    hass.states.async_set(TEST_BOILER_ENTITY, "off")
    hass.states.async_set(TEST_SEASON_ENTITY, "on")
    hass.states.async_set(TEST_OUTDOOR_TEMP_ENTITY, "-3.0")
    hass.states.async_set("sensor.living_t", "22.0")
    hass.states.async_set("number.living_v", "0")

    weekly = {day: ["07:00-21:30"] for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    global_entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_GLOBAL,
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
        },
    )
    apt_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Kadlecovi",
        unique_id=f"{DOMAIN}_apt_k",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_APARTMENT,
            CONF_APARTMENT_ID: "apt_k",
            CONF_APARTMENT_NAME: "Kadlecovi",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 20.0,
            CONF_NIGHT_START: "21:30",
            CONF_NIGHT_END: "07:30",
            CONF_WEEKLY_SCHEDULE: weekly,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_ROOM,
                "title": "Obývák",
                "unique_id": "apt_k_living",
                "data": {
                    CONF_ZONE_ID: "apt_k_living",
                    CONF_ZONE_NAME: "Obývák",
                    CONF_APARTMENT_ID: "apt_k",
                    CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
                    CONF_TEMP_ENTITY: "sensor.living_t",
                    CONF_PRIMARY_VALVE: "number.living_v",
                    CONF_HEATING_COEFFICIENT: 1.0,
                    CONF_NIGHT_LOSS_RATE: 0.15,
                },
            },
        ],
    )
    for entry in (global_entry, apt_entry):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN]["coordinator"]
    eval_count = 0
    orig_evaluate = coordinator._async_evaluate

    async def counting_evaluate():
        nonlocal eval_count
        eval_count += 1
        return await orig_evaluate()

    with patch.object(coordinator, "_async_evaluate", side_effect=counting_evaluate):
        freezer.move_to(datetime(2026, 11, 30, 21, 30, 0, tzinfo=PRAGUE_TZ))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert eval_count == 1


async def test_trv_command_pacing_delays_consecutive_calls(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Consecutive physical TRV number.set_value calls must be paced by TRV_COMMAND_DELAY_SECONDS."""
    import asyncio

    freezer.move_to(datetime(2026, 11, 30, 20, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("living", "Living", coefficient=1.0, comfort_target=22.0, eco_target=20.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=22.0, eco_target=20.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=22.0,
        outdoor_temp=-3.0,
    )
    service_recorder.clear()

    sleep_delays: list[float] = []
    orig_sleep = asyncio.sleep

    async def spy_sleep(delay: float, *args, **kwargs):
        sleep_delays.append(delay)
        return await orig_sleep(0, *args, **kwargs)

    with (
        patch("custom_components.zonetherm.coordinator.TRV_COMMAND_DELAY_SECONDS", 0.25),
        patch("custom_components.zonetherm.coordinator.asyncio.sleep", side_effect=spy_sleep),
    ):
        freezer.move_to(datetime(2026, 11, 30, 21, 0, 0, tzinfo=PRAGUE_TZ))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert len(service_recorder.number_set_calls) == 2
    assert any(0.0 < d <= 0.25 for d in sleep_delays)


async def test_daytime_trv_cycle_reconciliation_and_tolerance(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Daytime TRV commands dropped or overridden must reconcile on the 3-min cycle with ±2% tolerance."""
    from homeassistant.core import Context, ServiceRegistry

    freezer.move_to(datetime(2026, 11, 30, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("living", "Living", coefficient=1.0, weekly_schedule=ALL_COMFORT_SCHEDULE),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
        },
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0, weekly_schedule=ALL_COMFORT_SCHEDULE),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
        },
    ]
    setup_initial_states(hass, zones, boiler_on=False, mode=MODE_COMFORT, initial_temp=19.0)
    hass.states.async_set("sensor.bedroom_temp", "20.0")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
        },
        options={CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    sent_calls: list[tuple[str, int]] = []
    orig_async_call = ServiceRegistry.async_call

    async def fake_async_call(
        self: ServiceRegistry,
        domain: str,
        service: str,
        service_data: dict | None = None,
        blocking: bool = False,
        context: Context | None = None,
        target: dict | None = None,
        return_response: bool = False,
    ):
        data = service_data or {}
        entity_id = data.get("entity_id")
        if (
            domain == "number"
            and service == "set_value"
            and isinstance(entity_id, str)
            and not entity_id.startswith("number.zonetherm_")
        ):
            sent_calls.append((entity_id, int(data["value"])))
            return None
        if domain == "switch" and service in ("turn_on", "turn_off") and entity_id == TEST_BOILER_ENTITY:
            hass.states.async_set(TEST_BOILER_ENTITY, "on" if service == "turn_on" else "off")
            return None
        return await orig_async_call(
            self,
            domain,
            service,
            service_data,
            blocking=blocking,
            context=context,
            target=target,
            return_response=return_response,
        )

    with patch.object(ServiceRegistry, "async_call", fake_async_call):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.zonetherm_dry_run"}, blocking=True
        )
        await hass.async_block_till_done()

        # Boiler starts after 15s; living gets 95%, bedroom gets 50%
        # Simulate living confirming within tolerance (93%), bedroom dropping command (stayed at 20%)
        hass.states.async_set("number.living_valve_position", "93")
        hass.states.async_set("number.bedroom_valve_position", "20")
        freezer.tick(timedelta(seconds=20))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

        # Immediately after boiler start (< 3 min), neither should be spammed
        sent_calls.clear()
        hass.states.async_set("sensor.bedroom_temp", "20.1")
        await hass.async_block_till_done()
        assert sent_calls == []

        # Next 3-min cycle -> bedroom (20% vs desired 50%) is retried; living (93% vs 95% within ±2%) is untouched
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert sent_calls == [("number.bedroom_valve_position", 50)]

        # Bedroom confirms 50%, then gets manually overridden to 10% -> corrected on next 3-min cycle
        sent_calls.clear()
        hass.states.async_set("number.bedroom_valve_position", "50")
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert sent_calls == []

        hass.states.async_set("number.bedroom_valve_position", "10")
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert sent_calls == [("number.bedroom_valve_position", 50)]


async def test_night_overheat_custom_offset_and_boiler_stop_restore(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Night overheat uses configurable offset above Comfort and restores morning pre-warm after heating stops."""
    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("living", "Living", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=21.0,
        outdoor_temp=-3.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
            CONF_NIGHT_OVERHEAT_OFFSET: 1.5,
        },
    )
    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_overheat_offset"] == 1.5

    # Enter night lock at 21:00 -> both rooms pre-open to 95%
    freezer.move_to(datetime(2026, 11, 28, 21, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    preopened = int(hass.states.get("number.living_valve_position").state)
    assert preopened == 95

    # Bedroom demands heat -> boiler turns on
    hass.states.async_set("sensor.bedroom_temp", "17.5")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # Living at 22.4°C (<= Comfort 21.0 + 1.5 = 22.5°C) must NOT close
    hass.states.async_set("sensor.living_temp", "22.4")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.living_valve_position").state) == preopened

    # Living at 22.6°C (> 22.5°C) closes to 0%
    hass.states.async_set("sensor.living_temp", "22.6")
    await hass.async_block_till_done()
    assert hass.states.get("number.living_valve_position").state == "0"

    # Living drops slightly to 22.3°C while boiler is STILL running -> stays 0% (no oscillation)
    hass.states.async_set("sensor.living_temp", "22.3")
    await hass.async_block_till_done()
    assert hass.states.get("number.living_valve_position").state == "0"

    # Boiler turns off (bedroom reaches Eco) and living is 20.5°C (<= 22.5°C) -> restores morning pre-warm
    hass.states.async_set("sensor.living_temp", "20.5")
    hass.states.async_set("sensor.bedroom_temp", "18.5")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert int(hass.states.get("number.living_valve_position").state) > 0


async def test_daytime_maintenance_hold_overheat_shutoff_and_deficit_cap(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test 4a: deficit scaling cap, maintenance hold instead of 0%, overheat shutoff, and hysteresis."""
    from custom_components.zonetherm.const import (
        CONF_DAY_OVERHEAT_OFFSET,
        CONF_FULL_OPEN_DEMAND,
        CONF_MAINTENANCE_VALVE_POSITION,
    )

    freezer.move_to(datetime(2026, 11, 30, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_COMFORT,
        initial_temp=21.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
            CONF_DAY_OVERHEAT_OFFSET: 0.5,
            CONF_FULL_OPEN_DEMAND: 0.5,
        },
    )

    # 1. Lone small deficit (0.1°C) must NOT jump to 95% thanks to full_open_demand=0.5
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "25"

    # 2. Kitchen (19.0) and Bedroom (20.5) start boiler
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    hass.states.async_set("sensor.bedroom_temp", "20.5")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 3. Bedroom reaches 21.0°C -> settles to 15% maintenance hold (NOT 0%) and reports 15% virtual demand
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "15"

    # 4. Small dip to 20.9°C (>= 21.0 - 0.2 = 20.8°C) keeps maintenance hold without cycling
    service_recorder.clear()
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert service_recorder.number_set_calls == []

    # 5. Overheat to 21.5°C (>= target + 0.5) closes bedroom strictly to 0%
    hass.states.async_set("sensor.bedroom_temp", "21.5")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "0"
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "0"

    # 6. Cools to 20.9°C (>= 20.8°C) -> remains at 0% (hysteresis)
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "0"

    # 7. Drops below 20.8°C (20.7°C) -> reopens proportionally (>= 25%)
    hass.states.async_set("sensor.bedroom_temp", "20.7")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25


async def test_boiler_cooldown_overrun_maintaining_status_and_window_off_boiler(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Test 4b: valves stay open on boiler stop, 3-min cooldown defers night closing, maintaining_temp flag, and window ignored when boiler off."""
    from custom_components.zonetherm.const import (
        CONF_BOILER_COOLDOWN_MINUTES,
        CONF_MAINTENANCE_VALVE_POSITION,
    )
    from custom_components.zonetherm.frontend import build_dashboard_layout

    freezer.move_to(datetime(2026, 11, 30, 20, 55, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {
            **make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0, eco_target=21.0),
            CONF_VENTILATION_MODE: VENTILATION_MODE_WINDOW_SENSOR,
            CONF_WINDOW_SENSORS: ["binary_sensor.kitchen_win"],
        },
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0, eco_target=21.0),
    ]
    hass.states.async_set("binary_sensor.kitchen_win", "off")
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_COMFORT,
        initial_temp=21.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 100,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
            CONF_BOILER_COOLDOWN_MINUTES: 3,
        },
    )

    # 1. Start boiler: bedroom heats at 95%, kitchen joins then hits target -> kitchen maintaining_temp=True
    hass.states.async_set("sensor.bedroom_temp", "19.5")
    hass.states.async_set("sensor.kitchen_temp", "20.0")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is False
    )
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "15"
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["maintaining_temp"]
        is True
    )

    # 2. Bedroom finishes at 20:59 -> boiler stops, valves stay open (no 0% close), cooldown active for 3 min
    freezer.move_to(datetime(2026, 11, 30, 20, 59, 0, tzinfo=PRAGUE_TZ))
    service_recorder.clear()
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "off"
    assert service_recorder.number_set_calls == []
    assert hass.states.get("number.kitchen_valve_position").state == "15"
    assert hass.states.get("number.bedroom_valve_position").state == "95"
    dry_attrs = hass.states.get("switch.zonetherm_dry_run").attributes
    assert dry_attrs["boiler_cooldown_active"] is True
    assert dry_attrs["boiler_cooldown_remaining_seconds"] == 180
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is True
    )
    layout = build_dashboard_layout(hass)
    assert layout["boiler_cooldown_active"] is True

    # Warming past day_overheat_offset while boiler is off clears maintaining_temp without closing TRV
    hass.states.async_set("sensor.kitchen_temp", "21.6")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "15"
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["maintaining_temp"]
        is False
    )
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    await hass.async_block_till_done()

    # 3. Crossing 21:00 during active cooldown defers night-lock closing to protect pump flow
    freezer.move_to(datetime(2026, 11, 30, 21, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["boiler_cooldown_active"] is True
    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_lock_active"] is False
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["night_lock_active"]
        is False
    )
    assert int(hass.states.get("number.kitchen_valve_position").state) + int(
        hass.states.get("number.bedroom_valve_position").state
    ) >= 100

    # 4. At 21:02:00 (3 min after 20:59:00), cooldown finishes and night lock engages cleanly
    freezer.move_to(datetime(2026, 11, 30, 21, 2, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["boiler_cooldown_active"] is False
    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_lock_active"] is True
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["night_lock_active"]
        is True
    )

    # 5. Daytime boiler completely off (after cooldown) -> opening window is ignored
    freezer.move_to(datetime(2026, 12, 1, 12, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    await hass.async_block_till_done()
    assert (
        hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["maintaining_temp"]
        is False
    )
    prev_kitchen = hass.states.get("number.kitchen_valve_position").state
    service_recorder.clear()
    hass.states.async_set("binary_sensor.kitchen_win", "on")
    await hass.async_block_till_done()
    assert service_recorder.number_set_calls == []
    assert hass.states.get("number.kitchen_valve_position").state == prev_kitchen


async def test_night_lock_skipped_on_holiday_and_synced_on_sensor(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify holiday bypasses night lock and virtual_valve night_lock_active matches coordinator."""
    apartments = [
        {
            CONF_APARTMENT_ID: "apt_a",
            CONF_APARTMENT_NAME: "Apt A",
            CONF_COMFORT_TARGET: 22.0,
            CONF_ECO_TARGET: 18.0,
            CONF_NIGHT_START: "21:00:00",
            CONF_NIGHT_END: "07:00:00",
        }
    ]
    zones = [
        {
            **make_zone("kitchen", "Kitchen", coefficient=1.0, night_loss_rate=0.25),
            CONF_APARTMENT_ID: "apt_a",
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_NIGHT_LOCK_ENABLED: True,
        },
        {
            **make_zone("bedroom", "Bedroom", coefficient=1.0, night_loss_rate=0.25),
            CONF_APARTMENT_ID: "apt_a",
            CONF_TEMP_CONTROL_MODE: TEMP_CONTROL_APARTMENT,
            CONF_NIGHT_LOCK_ENABLED: True,
        },
    ]

    freezer.move_to(datetime(2026, 11, 28, 20, 58, 0, tzinfo=PRAGUE_TZ))
    setup_initial_states(hass, zones, boiler_on=False, initial_temp=19.0, outdoor_temp=-3.0)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data={
            CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
            CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
        },
        options={CONF_APARTMENTS: apartments, CONF_ZONES: zones},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.zonetherm_dry_run"}, blocking=True
    )
    # Turn ON apartment holiday before 21:00 -> target is Eco (18.0), so 19.0°C needs no heat
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.zonetherm_apt_a_holiday_mode"}, blocking=True
    )
    await hass.async_block_till_done()

    # Cross 21:00 -> holiday must skip night lock completely (valves stay 0%, not pre-warmed for Comfort)
    freezer.move_to(datetime(2026, 11, 28, 21, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_lock_active"] is False
    kitchen_vv = hass.states.get("sensor.zonetherm_kitchen_virtual_valve")
    assert kitchen_vv.attributes["night_lock_active"] is False
    assert kitchen_vv.attributes["holiday_active"] is True
    assert kitchen_vv.attributes["holiday_scope"] == "apartment"
    assert kitchen_vv.attributes["active_mode"] == MODE_ECO
    assert kitchen_vv.attributes["want_heat"] is False
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["night_lock_active"] is False
    assert hass.states.get("number.kitchen_valve_position").state == "0"
    assert hass.states.get("number.bedroom_valve_position").state == "0"

    # Turn OFF apartment holiday mid-night -> night lock engages & pre-warms
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.zonetherm_apt_a_holiday_mode"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_lock_active"] is True
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["night_lock_active"] is True
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["night_lock_active"] is True
    assert int(hass.states.get("number.kitchen_valve_position").state) >= 25

    # Room-level holiday on bedroom unlocks only bedroom
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.zonetherm_bedroom_holiday_mode"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["night_lock_active"] is False
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["holiday_active"] is True
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["holiday_scope"] == "room"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["night_lock_active"] is True
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").attributes["holiday_active"] is False
    assert hass.states.get("switch.zonetherm_dry_run").attributes["night_lock_active"] is True


async def test_boiler_start_near_target_maintenance_and_delta_off_maintaining(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify near-target zones enter maintenance at boiler start and delta_off drives maintaining_temp."""
    from custom_components.zonetherm.const import CONF_MAINTENANCE_VALVE_POSITION

    freezer.move_to(datetime(2026, 11, 30, 14, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0),
        make_zone("office", "Office", coefficient=1.0, comfort_target=21.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_COMFORT,
        initial_temp=21.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
        },
    )

    # Kitchen (19.0) triggers boiler start; Bedroom (20.9, in delta_on band) and Office (21.2)
    # both go straight to 15% maintenance instead of 25% or staying 0%.
    hass.states.async_set("sensor.kitchen_temp", "19.0")
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    hass.states.async_set("sensor.office_temp", "21.2")
    await hass.async_block_till_done()
    assert hass.states.get("number.kitchen_valve_position").state == "95"
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert hass.states.get("number.office_valve_position").state == "15"
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "15"
    assert hass.states.get("sensor.zonetherm_office_virtual_valve").state == "15"

    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is True
    )

    # Positive delta_off (+0.2 -> stop at 20.8): Bedroom cools to 20.7 (opens >=25), then warms to 20.9 -> drops to 15% & maintaining
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.zonetherm_delta_off", "value": 0.2}, blocking=True
    )
    hass.states.async_set("sensor.bedroom_temp", "20.7")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25
    hass.states.async_set("sensor.bedroom_temp", "20.9")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is True
    )

    # Negative delta_off (-0.2 -> stop at 21.2): heating to 21.1 must NOT show maintaining_temp yet
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.zonetherm_delta_off", "value": -0.2}, blocking=True
    )
    hass.states.async_set("sensor.bedroom_temp", "20.7")
    await hass.async_block_till_done()
    assert int(hass.states.get("number.bedroom_valve_position").state) >= 25
    hass.states.async_set("sensor.bedroom_temp", "21.1")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.zonetherm_bedroom_hungry").state == "on"
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is False
    )
    hass.states.async_set("sensor.bedroom_temp", "21.2")
    await hass.async_block_till_done()
    assert hass.states.get("number.bedroom_valve_position").state == "15"
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes["maintaining_temp"]
        is True
    )


async def test_flow_safeguard_preserves_desired_and_respects_night_lock(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify flow safeguard prefers unlocked zones, preserves desired valve, and pre-accounts night min flow."""
    from custom_components.zonetherm.const import CONF_MAINTENANCE_VALVE_POSITION

    freezer.move_to(datetime(2026, 11, 28, 20, 59, 0, tzinfo=PRAGUE_TZ))
    zones = [
        {**make_zone("locked_a", "Locked A", coefficient=1.0, night_loss_rate=0.05, comfort_target=21.0, eco_target=18.0), CONF_NIGHT_LOCK_ENABLED: True},
        {**make_zone("locked_b", "Locked B", coefficient=1.0, night_loss_rate=0.05, comfort_target=21.0, eco_target=18.0), CONF_NIGHT_LOCK_ENABLED: True},
        {**make_zone("day_room", "Day Room", coefficient=1.0, night_loss_rate=0.05, comfort_target=21.0, eco_target=18.0), CONF_NIGHT_LOCK_ENABLED: False},
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=False,
        mode=MODE_ECO,
        initial_temp=20.9,
        outdoor_temp=3.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_MIN_TOTAL_VALVE_OPEN: 130,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
        },
    )
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coord = entry.runtime_data

    # 1. Enter night lock at 21:00 -> locked_a + locked_b pre-position to >= 130% (accounting for min_total_valve_open)
    freezer.move_to(datetime(2026, 11, 28, 21, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    locked_sum = int(hass.states.get("number.locked_a_valve_position").state) + int(
        hass.states.get("number.locked_b_valve_position").state
    )
    assert locked_sum >= 130

    # 2. Daytime with min_total_valve_open=130: locked_a heats (95%), locked_b=15%, day_room=15% -> total 125 < 130
    # Flow safeguard boosts one maintenance zone to 20%, WITHOUT overwriting _desired_zone_valves (still 15)
    freezer.move_to(datetime(2026, 11, 29, 12, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await async_set_zone_mode(hass, coord, MODE_COMFORT)
    hass.states.async_set("sensor.locked_a_temp", "19.0")
    hass.states.async_set("sensor.locked_b_temp", "21.0")
    hass.states.async_set("sensor.day_room_temp", "21.0")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"
    assert len(coord._flow_boosted_zones) == 1
    boosted_zid = next(iter(coord._flow_boosted_zones))
    assert coord._desired_zone_valves[boosted_zid] == 15

    # 3. Night lock priority: at 21:00 (locked_a/b locked around 40% each = 80%, day_room unlocked at 15%)
    # Make day_room warmer (19.0 Eco -> day_room 20.5) while locked_a is colder (19.5) and day_room triggers boost/heat
    await async_set_zone_mode(hass, coord, MODE_ECO)
    hass.states.async_set("sensor.locked_a_temp", "20.9")
    hass.states.async_set("sensor.locked_b_temp", "20.9")
    hass.states.async_set("sensor.day_room_temp", "17.5")
    freezer.move_to(datetime(2026, 11, 29, 21, 0, 0, tzinfo=PRAGUE_TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    # Even if we lower locked_a/locked_b valves manually in night target to 25% each (sum=50%)
    # and day_room is unlocked at 25% (sum=75% < 130%), flow safeguard must boost unlocked day_room up to 95% first!
    coord._night_target_valves["locked_a"] = 25
    coord._night_target_valves["locked_b"] = 25
    coord._desired_zone_valves["day_room"] = 25
    hass.states.async_set("number.locked_a_valve_position", "25")
    hass.states.async_set("number.locked_b_valve_position", "25")
    hass.states.async_set("number.day_room_valve_position", "25")
    hass.states.async_set("sensor.day_room_temp", "18.5")  # no longer hungry; boiler still running on locked_a/b? Make boiler ON via Eco
    hass.states.async_set("sensor.locked_a_temp", "17.5")
    await coord.async_refresh()
    await hass.async_block_till_done()
    # day_room (unlocked) must be raised before locked_a/locked_b are touched
    assert int(hass.states.get("number.day_room_valve_position").state) == 80
    assert hass.states.get("number.locked_a_valve_position").state == "25"
    assert hass.states.get("number.locked_b_valve_position").state == "25"


async def test_target_temp_sensor_and_hourly_force_update(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify dedicated target_temp sensor updates immediately on changes and emits hourly keepalive points."""
    from homeassistant.const import EVENT_STATE_CHANGED

    freezer.move_to(datetime(2026, 11, 30, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.5, eco_target=18.0),
    ]
    entry = await _setup_integration(
        hass,
        zones,
        dry_run=True,
        season_on=True,
        mode=MODE_COMFORT,
        initial_temp=20.0,
    )

    state = hass.states.get("sensor.zonetherm_kitchen_target_temp")
    assert state is not None
    assert state.state == "21.5"
    assert state.attributes["device_class"] == "temperature"
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["active_mode"] == MODE_COMFORT

    events: list = []
    unsub = hass.bus.async_listen(
        EVENT_STATE_CHANGED,
        lambda ev: events.append(ev)
        if ev.data.get("entity_id") == "sensor.zonetherm_kitchen_target_temp"
        else None,
    )
    try:
        # Regular 3-min tick with unchanged target must NOT emit a state_changed event
        events.clear()
        freezer.tick(timedelta(minutes=3))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert len(events) == 0

        # Hourly keepalive MUST emit a state_changed event even though target_temp is still 21.5
        freezer.tick(timedelta(minutes=57))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert len(events) == 1
        assert events[0].data["new_state"].state == "21.5"

        # Switching to Eco updates target_temp immediately
        events.clear()
        await async_set_zone_mode(hass, entry, MODE_ECO)
        assert hass.states.get("sensor.zonetherm_kitchen_target_temp").state == "18.0"
        assert len(events) >= 1
    finally:
        unsub()


async def test_per_room_maintenance_valve_position_inheritance_and_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify per-room maintenance_valve_position inherits global default and allows 1% overrides."""
    from pathlib import Path

    from custom_components.zonetherm.const import (
        CONF_MAINTENANCE_VALVE_POSITION,
        STEP_MAINTENANCE_VALVE_POSITION,
    )
    from custom_components.zonetherm.diagnostics import async_get_config_entry_diagnostics
    from custom_components.zonetherm.frontend import build_dashboard_layout

    assert STEP_MAINTENANCE_VALVE_POSITION == 1

    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("hallway", "Hallway", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=True,
        mode=MODE_COMFORT,
        initial_temp=21.0,
        outdoor_temp=3.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_AUTO_LEARN_ENABLED: True,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
        },
    )
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coord = entry.runtime_data

    # Keep hallway calling for heat while kitchen & bedroom are at target (maintenance mode)
    hass.states.async_set("sensor.hallway_temp", "18.5")
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await coord.async_refresh()
    await hass.async_block_till_done()

    kitchen_maint = hass.states.get("number.zonetherm_kitchen_maintenance_valve_position")
    bedroom_maint = hass.states.get("number.zonetherm_bedroom_maintenance_valve_position")
    assert kitchen_maint is not None
    assert bedroom_maint is not None
    assert int(float(kitchen_maint.state)) == 15
    assert int(float(bedroom_maint.state)) == 15
    assert kitchen_maint.attributes["inherited_from_global"] is True
    assert bedroom_maint.attributes["inherited_from_global"] is True
    assert bedroom_maint.attributes["global_default"] == 15
    assert bedroom_maint.attributes["step"] == 1
    assert int(float(hass.states.get("number.kitchen_valve_position").state)) == 15
    assert int(float(hass.states.get("number.bedroom_valve_position").state)) == 15

    # Changing global maintenance_valve_position via OptionsFlow updates all inheriting rooms
    opt_res = await hass.config_entries.options.async_init(entry.entry_id)
    opt_res = await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {
                CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
                CONF_DRY_RUN: False,
            },
            SECTION_HEATING_SEASON: {
                CONF_SEASON_MODE: SEASON_MODE_EXTERNAL,
                CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            },
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {CONF_UPDATE_INTERVAL: 3},
            SECTION_THERMAL_MODEL: {
                CONF_AUTO_LEARN_ENABLED: True,
                CONF_MAINTENANCE_VALVE_POSITION: 12,
            },
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
        },
    )
    assert opt_res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coord = entry.runtime_data
    await coord.async_refresh()
    await hass.async_block_till_done()

    assert int(float(hass.states.get("number.zonetherm_kitchen_maintenance_valve_position").state)) == 12
    assert int(float(hass.states.get("number.zonetherm_bedroom_maintenance_valve_position").state)) == 12
    assert int(float(hass.states.get("number.kitchen_valve_position").state)) == 12
    assert int(float(hass.states.get("number.bedroom_valve_position").state)) == 12

    # Locked while auto_learn_enabled=True
    bedroom_maint_locked = hass.states.get("number.zonetherm_bedroom_maintenance_valve_position")
    assert bedroom_maint_locked.attributes["editable"] is False
    assert bedroom_maint_locked.attributes["auto_learned"] is True
    with pytest.raises(
        HomeAssistantError,
        match="Cannot manually edit thermal parameters while Auto-Learn is enabled",
    ):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.zonetherm_bedroom_maintenance_valve_position", "value": 7},
            blocking=True,
        )

    # Disable auto_learn_enabled via OptionsFlow -> manual override to 7% (1% step) unlocks
    opt_res = await hass.config_entries.options.async_init(entry.entry_id)
    opt_res = await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            SECTION_SYSTEM_ENTITIES: {
                CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
                CONF_DRY_RUN: False,
            },
            SECTION_HEATING_SEASON: {
                CONF_SEASON_MODE: SEASON_MODE_EXTERNAL,
                CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
            },
            SECTION_WEATHER_OUTDOOR: {CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY},
            SECTION_REGULATION_CYCLE: {CONF_UPDATE_INTERVAL: 3},
            SECTION_THERMAL_MODEL: {
                CONF_AUTO_LEARN_ENABLED: False,
                CONF_MAINTENANCE_VALVE_POSITION: 12,
            },
            SECTION_VENTILATION_DEFAULTS: {},
            SECTION_HARDWARE_PROTECTION: {},
            SECTION_ANTI_SEIZE_FREEZE: {CONF_ANTI_FREEZE_ENABLED: False},
        },
    )
    assert opt_res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coord = entry.runtime_data
    await coord.async_refresh()
    await hass.async_block_till_done()

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.zonetherm_bedroom_maintenance_valve_position", "value": 7},
        blocking=True,
    )
    await coord.async_refresh()
    await hass.async_block_till_done()

    bedroom_maint = hass.states.get("number.zonetherm_bedroom_maintenance_valve_position")
    kitchen_maint = hass.states.get("number.zonetherm_kitchen_maintenance_valve_position")
    assert int(float(bedroom_maint.state)) == 7
    assert bedroom_maint.attributes["inherited_from_global"] is False
    assert bedroom_maint.attributes["global_default"] == 12
    assert int(float(kitchen_maint.state)) == 12
    assert kitchen_maint.attributes["inherited_from_global"] is True

    # Bedroom uses 7% maintenance while kitchen stays on inherited 12%
    assert int(float(hass.states.get("number.bedroom_valve_position").state)) == 7
    assert int(float(hass.states.get("number.kitchen_valve_position").state)) == 12
    assert hass.states.get("sensor.zonetherm_bedroom_virtual_valve").state == "7"
    assert hass.states.get("sensor.zonetherm_kitchen_virtual_valve").state == "12"

    # Override persisted into room subentry without needing global reload
    bedroom_sub = next(
        sub
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_ROOM and sub.data.get(CONF_ZONE_ID) == "bedroom"
    )
    assert bedroom_sub.data[CONF_MAINTENANCE_VALVE_POSITION] == 7

    # Dashboard payload + diagnostics + frontend card JS expose per-room maintenance control
    layout = build_dashboard_layout(hass)
    bedroom_payload = next(
        r for r in layout["unassigned_rooms"] if r["zone_id"] == "bedroom"
    )
    assert (
        bedroom_payload["card"]["maintenance_valve_entity"]
        == "number.zonetherm_bedroom_maintenance_valve_position"
    )
    assert layout["header"]["outdoor_temp_entity"] == TEST_OUTDOOR_TEMP_ENTITY
    dry_run_state = hass.states.get("switch.zonetherm_dry_run")
    assert dry_run_state is not None
    assert dry_run_state.attributes["outdoor_temp_entity"] == TEST_OUTDOOR_TEMP_ENTITY
    diag = await async_get_config_entry_diagnostics(hass, entry)
    zones_diag = diag["coordinator_snapshot"]["zones"]
    assert zones_diag["bedroom"]["maintenance_valve_position"] == 7
    assert zones_diag["kitchen"]["maintenance_valve_position"] == 12

    js_source = (
        Path(__file__).resolve().parent.parent
        / "custom_components"
        / "zonetherm"
        / "frontend"
        / "zonetherm-cards.js"
    ).read_text(encoding="utf-8")
    assert "deriveMaintenanceValveEntity" in js_source
    assert "maintenance_valve_entity" in js_source


async def test_auto_learn_maintenance_valve_position_adjustments(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service_recorder: ServiceRecorder,
) -> None:
    """Verify Auto-Learn calibrates per-room maintenance valve down to 0% and up on fast cooling."""
    from custom_components.zonetherm.const import CONF_MAINTENANCE_VALVE_POSITION
    from custom_components.zonetherm.diagnostics import async_get_config_entry_diagnostics

    freezer.move_to(datetime(2026, 11, 28, 12, 0, 0, tzinfo=PRAGUE_TZ))
    zones = [
        make_zone("hallway", "Hallway", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        make_zone("kitchen", "Kitchen", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
        make_zone("bedroom", "Bedroom", coefficient=1.0, comfort_target=21.0, eco_target=18.0),
    ]
    await _setup_integration(
        hass,
        zones,
        dry_run=False,
        boiler_on=True,
        mode=MODE_COMFORT,
        initial_temp=21.0,
        outdoor_temp=3.0,
        global_extra={
            CONF_ROOMS_THRESHOLD: 1,
            CONF_AUTO_LEARN_ENABLED: True,
            CONF_MAINTENANCE_VALVE_POSITION: 15,
            CONF_DELTA_ON: 0.3,
            CONF_DELTA_OFF: 0.0,
            CONF_MIN_TOTAL_VALVE_OPEN: 0,
        },
    )
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coord = entry.runtime_data

    # Hallway calls for heat -> after 15s pre-open delay boiler starts; kitchen & bedroom maintain at 15%
    hass.states.async_set("sensor.hallway_temp", "18.5")
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await coord.async_refresh()
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(TEST_BOILER_ENTITY).state == "on"

    # 1. Within 15-min settling window -> even rising temp must NOT adjust yet
    freezer.tick(timedelta(minutes=10))
    hass.states.async_set("sensor.bedroom_temp", "21.3")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.get_zone_maintenance_position("bedroom") == 15

    # 2. Complete 15m settling (sample_start_temp = 21.1) -> 31m later overheating (+0.2C) lowers 15 -> 14%
    freezer.tick(timedelta(minutes=6))
    hass.states.async_set("sensor.bedroom_temp", "21.1")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.get_zone_maintenance_position("bedroom") == 15

    freezer.tick(timedelta(minutes=31))
    hass.states.async_set("sensor.bedroom_temp", "21.3")
    hass.states.async_set("sensor.kitchen_temp", "21.0")
    await coord.async_refresh()
    await hass.async_block_till_done()

    assert coord.get_zone_maintenance_position("bedroom") == 14
    assert coord.get_zone_maintenance_position("kitchen") == 15
    assert (
        hass.states.get("sensor.zonetherm_bedroom_virtual_valve").attributes[
            "learning_samples_maint"
        ]
        == 1
    )
    bedroom_sub = next(
        sub
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_ROOM and sub.data.get(CONF_ZONE_ID) == "bedroom"
    )
    assert bedroom_sub.data[CONF_MAINTENANCE_VALVE_POSITION] == 14

    # 3. Fast cooling into hungry from near-target while settled raises +1% (10 -> 11%)
    coord.zone_maintenance_positions["bedroom"] = 10
    hass.states.async_set("sensor.bedroom_temp", "21.0")
    await coord.async_refresh()
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=16))
    await coord.async_refresh()
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=20))
    hass.states.async_set("sensor.bedroom_temp", "20.6")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.get_zone_maintenance_position("bedroom") == 11

    # 4. Hitting day_overheat_offset after settling drops immediately by 2% (down to 0% allowed)
    coord.zone_maintenance_positions["bedroom"] = 1
    hass.states.async_set("sensor.bedroom_temp", "21.1")
    await coord.async_refresh()
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=16))
    await coord.async_refresh()
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("sensor.bedroom_temp", "21.6")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.get_zone_maintenance_position("bedroom") == 0
    assert bedroom_sub.data[CONF_MAINTENANCE_VALVE_POSITION] == 0

    # 5. Clear day-overheat state (< 20.7), then cool slowly from 21.4C at 0% (> 60m) -> stays 0%
    hass.states.async_set("sensor.bedroom_temp", "20.6")
    await coord.async_refresh()
    await hass.async_block_till_done()
    hass.states.async_set("sensor.bedroom_temp", "21.4")
    await coord.async_refresh()
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=16))
    await coord.async_refresh()
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=70))
    hass.states.async_set("sensor.bedroom_temp", "20.6")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.get_zone_maintenance_position("bedroom") == 0

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["coordinator_snapshot"]["zones"]["bedroom"]["runtime"]["learning_samples_maint"] >= 3


