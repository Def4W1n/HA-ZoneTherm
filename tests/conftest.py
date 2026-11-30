"""Pytest fixtures for ZoneTherm tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from unittest.mock import patch

import pytest

from homeassistant.core import Context, HomeAssistant, ServiceCall, ServiceRegistry
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zonetherm.const import (
    CONF_BOILER_ENTITY,
    CONF_COMFORT_TARGET,
    CONF_COMFORT_TEMP_ENTITY,
    CONF_ECO_TARGET,
    CONF_ECO_TEMP_ENTITY,
    CONF_HEATING_COEFFICIENT,
    CONF_HOLIDAY_ENTITY,
    CONF_MODE_ENTITY,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_NIGHT_LOSS_RATE,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_PRIMARY_VALVE,
    CONF_SEASON_ENTITY,
    CONF_SECONDARY_VALVE,
    CONF_TEMP_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DOMAIN,
    MODE_COMFORT,
)

TEST_BOILER_ENTITY = "switch.boiler_relay"
TEST_MODE_ENTITY = "input_select.heating_mode"
TEST_SEASON_ENTITY = "input_boolean.heating_season"
TEST_OUTDOOR_TEMP_ENTITY = "sensor.outdoor_temperature"


@pytest.fixture(autouse=True)
async def set_test_timezone(hass: HomeAssistant) -> None:
    """Use Europe/Prague timezone in all tests."""
    await hass.config.async_set_time_zone("Europe/Prague")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Enable loading custom integrations in all tests."""


@pytest.fixture(autouse=True)
def disable_trv_command_delay():
    """Keep existing unit tests fast by disabling inter-TRV pacing delay by default."""
    with patch(
        "custom_components.zonetherm.coordinator.TRV_COMMAND_DELAY_SECONDS",
        0.0,
    ):
        yield


@dataclass
class ServiceRecorder:
    """Records mocked service calls and updates Home Assistant entity states."""

    number_set_calls: list[ServiceCall] = field(default_factory=list)
    switch_on_calls: list[ServiceCall] = field(default_factory=list)
    switch_off_calls: list[ServiceCall] = field(default_factory=list)

    def clear(self) -> None:
        """Clear recorded calls."""
        self.number_set_calls.clear()
        self.switch_on_calls.clear()
        self.switch_off_calls.clear()


@pytest.fixture
def service_recorder(hass: HomeAssistant) -> ServiceRecorder:
    """Intercept external number/switch service calls and update mock entity states."""
    recorder = ServiceRecorder()
    orig_async_call = ServiceRegistry.async_call

    async def wrapped_async_call(
        self: ServiceRegistry,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        blocking: bool = False,
        context: Context | None = None,
        target: dict[str, Any] | None = None,
        return_response: bool = False,
    ) -> Any:
        data = service_data or {}
        entity_id = data.get("entity_id")
        is_internal = isinstance(entity_id, str) and (
            entity_id.startswith("switch.zonetherm_")
            or entity_id.startswith("number.zonetherm_")
        )
        if not is_internal and isinstance(entity_id, str):
            if domain == "number" and service == "set_value":
                call = ServiceCall(hass, domain, service, dict(data), context)
                recorder.number_set_calls.append(call)
                hass.states.async_set(entity_id, str(data["value"]))
                return None
            if domain == "switch" and service == "turn_on":
                call = ServiceCall(hass, domain, service, dict(data), context)
                recorder.switch_on_calls.append(call)
                hass.states.async_set(entity_id, "on")
                return None
            if domain == "switch" and service == "turn_off":
                call = ServiceCall(hass, domain, service, dict(data), context)
                recorder.switch_off_calls.append(call)
                hass.states.async_set(entity_id, "off")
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

    with patch.object(ServiceRegistry, "async_call", wrapped_async_call):
        yield recorder


def make_zone(
    zone_id: str,
    name: str,
    *,
    coefficient: float = 1.0,
    night_loss_rate: float = 0.15,
    comfort_target: float = 21.0,
    eco_target: float = 18.0,
    comfort_temp_entity: str | None = None,
    eco_temp_entity: str | None = None,
    secondary_valve: str | None = None,
    holiday_entity: str | None = None,
    night_lock_enabled: bool = True,
) -> dict[str, Any]:
    """Create a zone configuration dictionary."""
    zone: dict[str, Any] = {
        CONF_ZONE_ID: zone_id,
        CONF_ZONE_NAME: name,
        CONF_TEMP_ENTITY: f"sensor.{zone_id}_temp",
        CONF_COMFORT_TARGET: comfort_target,
        CONF_ECO_TARGET: eco_target,
        CONF_PRIMARY_VALVE: f"number.{zone_id}_valve_position",
        CONF_HEATING_COEFFICIENT: coefficient,
        CONF_NIGHT_LOSS_RATE: night_loss_rate,
        CONF_NIGHT_LOCK_ENABLED: night_lock_enabled,
    }
    if comfort_temp_entity:
        zone[CONF_COMFORT_TEMP_ENTITY] = comfort_temp_entity
    if eco_temp_entity:
        zone[CONF_ECO_TEMP_ENTITY] = eco_temp_entity
    if secondary_valve:
        zone[CONF_SECONDARY_VALVE] = secondary_valve
    if holiday_entity:
        zone[CONF_HOLIDAY_ENTITY] = holiday_entity
    return zone


@pytest.fixture
def default_zones() -> list[dict[str, Any]]:
    """Create five test zones with the requested coefficients."""
    return [
        make_zone("kitchen", "Kitchen", coefficient=1.7, night_loss_rate=0.15),
        make_zone(
            "living_room",
            "Living Room",
            coefficient=1.5,
            night_loss_rate=0.15,
            secondary_valve="number.living_room_valve_position_2",
        ),
        make_zone("bedroom", "Bedroom", coefficient=0.9, night_loss_rate=0.20),
        make_zone(
            "moms_bedroom", "Mom's Bedroom", coefficient=1.0, night_loss_rate=0.15
        ),
        make_zone(
            "moms_living_room",
            "Mom's Living Room",
            coefficient=0.8,
            night_loss_rate=0.10,
        ),
    ]


def setup_initial_states(
    hass: HomeAssistant,
    zones: list[dict[str, Any]],
    *,
    boiler_on: bool = False,
    mode: str = MODE_COMFORT,
    season_on: bool = True,
    outdoor_temp: float = 3.0,
    initial_temp: float = 21.0,
    initial_valve: int = 0,
) -> None:
    """Populate initial HA states for global and zone entities."""
    hass.states.async_set(TEST_BOILER_ENTITY, "on" if boiler_on else "off")
    hass.states.async_set(TEST_MODE_ENTITY, mode)
    hass.states.async_set(TEST_SEASON_ENTITY, "on" if season_on else "off")
    hass.states.async_set(TEST_OUTDOOR_TEMP_ENTITY, str(outdoor_temp))

    for zone in zones:
        hass.states.async_set(zone[CONF_TEMP_ENTITY], str(initial_temp))
        hass.states.async_set(zone[CONF_PRIMARY_VALVE], str(initial_valve))
        if sec := zone.get(CONF_SECONDARY_VALVE):
            hass.states.async_set(sec, str(initial_valve))
        if hol := zone.get(CONF_HOLIDAY_ENTITY):
            hass.states.async_set(hol, "off")


def create_mock_entry(
    zones: list[dict[str, Any]], *, weather_entity: str | None = None
) -> MockConfigEntry:
    """Create a MockConfigEntry for ZoneTherm."""
    data: dict[str, Any] = {
        CONF_BOILER_ENTITY: TEST_BOILER_ENTITY,
        CONF_MODE_ENTITY: TEST_MODE_ENTITY,
        CONF_SEASON_ENTITY: TEST_SEASON_ENTITY,
        CONF_OUTDOOR_TEMP_ENTITY: TEST_OUTDOOR_TEMP_ENTITY,
    }
    if weather_entity:
        data[CONF_WEATHER_ENTITY] = weather_entity
    return MockConfigEntry(
        domain=DOMAIN,
        title="ZoneTherm",
        unique_id=DOMAIN,
        data=data,
        options={CONF_ZONES: zones},
    )
