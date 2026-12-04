"""Sensor entities for ZoneTherm."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ZoneThermConfigEntry
from .const import (
    CONF_APARTMENT_ID,
    CONF_ICON,
    CONF_NIGHT_LOCK_ENABLED,
    CONF_VENTILATION_MODE,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_NIGHT_LOCK_ENABLED,
    DEFAULT_VENTILATION_MODE,
    DOMAIN,
    MODE_COMFORT,
)
from .coordinator import ZoneThermCoordinator, get_entry_zones


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZoneThermConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ZoneTherm sensor entities for this config entry."""
    coordinator = entry.runtime_data
    for zone in get_entry_zones(entry):
        zone_id = zone[CONF_ZONE_ID]
        zone_name = zone[CONF_ZONE_NAME]
        icon = zone.get(CONF_ICON)
        subentry_id = zone.get("_subentry_id")
        entities: list[SensorEntity] = [
            ZoneThermVirtualValveSensor(
                coordinator,
                entry,
                zone_id,
                zone_name,
                icon=icon,
                night_lock_enabled=bool(
                    zone.get(CONF_NIGHT_LOCK_ENABLED, DEFAULT_NIGHT_LOCK_ENABLED)
                ),
                zone=zone,
            ),
            ZoneThermPredictedMorningTempSensor(
                coordinator, entry, zone_id, zone_name
            ),
            ZoneThermTargetTempSensor(
                coordinator, entry, zone_id, zone_name
            ),
        ]
        if subentry_id:
            async_add_entities(entities, config_subentry_id=subentry_id)
        else:
            async_add_entities(entities)


class ZoneThermBaseSensor(
    CoordinatorEntity[ZoneThermCoordinator], SensorEntity
):
    """Base sensor for ZoneTherm room metrics."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the base sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )


class ZoneThermVirtualValveSensor(ZoneThermBaseSensor):
    """Sensor exposing the calculated proportional virtual valve demand."""

    _attr_translation_key = "virtual_valve"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:valve"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        *,
        icon: str | None = None,
        night_lock_enabled: bool = DEFAULT_NIGHT_LOCK_ENABLED,
        zone: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the virtual valve sensor."""
        super().__init__(coordinator, entry, zone_id, zone_name)
        self._night_lock_enabled = night_lock_enabled
        self._zone = zone or {
            CONF_ZONE_ID: zone_id,
            CONF_NIGHT_LOCK_ENABLED: night_lock_enabled,
        }
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_virtual_valve"
        self.entity_id = f"sensor.zonetherm_{zone_id}_virtual_valve"
        if icon:
            self._attr_icon = icon

    @property
    def native_value(self) -> int | None:
        """Return the calculated virtual valve demand (0-95%)."""
        if not self.coordinator.data:
            return None
        zone_state = self.coordinator.data.zones.get(self._zone_id)
        return zone_state.virtual_valve if zone_state else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose night lock setting, apartment schedule, and simulated valve position."""
        zone_state = (
            self.coordinator.data.zones.get(self._zone_id)
            if self.coordinator.data
            else None
        )
        group_id = str(self._zone.get(CONF_APARTMENT_ID) or "__global__")
        night_start, night_end, _, _, _ = self.coordinator.get_group_night_window(
            group_id
        )
        attrs: dict[str, Any] = {
            "night_lock_enabled": (
                zone_state.night_lock_enabled
                if zone_state is not None
                else self._night_lock_enabled
            ),
            "night_lock_active": self.coordinator.is_zone_night_locked(self._zone),
            "night_start": night_start,
            "night_end": night_end,
            "ventilation_mode": (
                zone_state.ventilation_mode
                if zone_state is not None
                else self._zone.get(CONF_VENTILATION_MODE, DEFAULT_VENTILATION_MODE)
            ),
            "window_open": (
                zone_state.window_open if zone_state is not None else False
            ),
            "post_ventilation_active": (
                zone_state.post_ventilation_active
                if zone_state is not None
                else False
            ),
            "post_ventilation_until": (
                zone_state.post_ventilation_until
                if zone_state is not None
                else None
            ),
            "sensor_disconnected": (
                zone_state.sensor_disconnected if zone_state is not None else False
            ),
            "trv_unavailable": (
                zone_state.trv_unavailable if zone_state is not None else False
            ),
            "window_sensor_unavailable": (
                zone_state.window_sensor_unavailable
                if zone_state is not None
                else False
            ),
            "flow_protection_active": (
                zone_state.flow_protection_active if zone_state is not None else False
            ),
            "maintaining_temp": (
                zone_state.maintaining_temp if zone_state is not None else False
            ),
            "current_temp": (
                zone_state.current_temp if zone_state is not None else None
            ),
            "target_temp": (
                zone_state.target_temp if zone_state is not None else None
            ),
            "boost_active": (
                zone_state.boost_active if zone_state is not None else False
            ),
            "boost_remaining_minutes": (
                zone_state.boost_remaining_minutes if zone_state is not None else 0
            ),
            "boost_until": (
                zone_state.boost_until if zone_state is not None else None
            ),
            "boost_indefinite": (
                zone_state.boost_indefinite if zone_state is not None else False
            ),
            "anti_freeze_active": (
                zone_state.anti_freeze_active if zone_state is not None else False
            ),
            "holiday_active": (
                zone_state.holiday_active if zone_state is not None else False
            ),
            "holiday_scope": (
                zone_state.holiday_scope if zone_state is not None else None
            ),
            "want_heat": (
                zone_state.want_heat if zone_state is not None else False
            ),
            "active_mode": (
                zone_state.active_mode if zone_state is not None else MODE_COMFORT
            ),
            "auto_learn_enabled": self.coordinator.auto_learn_enabled,
            "learning_samples_loss": (
                zone_state.learning_samples_loss if zone_state is not None else 0
            ),
            "learning_samples_heat": (
                zone_state.learning_samples_heat if zone_state is not None else 0
            ),
            "learning_samples_maint": (
                zone_state.learning_samples_maint if zone_state is not None else 0
            ),
            "last_learned_at": (
                zone_state.last_learned_at if zone_state is not None else None
            ),
        }
        if self.coordinator.dry_run:
            attrs["simulated_valve"] = self.coordinator.simulated_valves.get(
                self._zone_id, 0
            )
        return attrs


class ZoneThermPredictedMorningTempSensor(ZoneThermBaseSensor):
    """Sensor exposing the estimated 07:00 temperature for the zone."""

    _attr_translation_key = "predicted_morning_temp"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the predicted morning temperature sensor."""
        super().__init__(coordinator, entry, zone_id, zone_name)
        self._attr_unique_id = (
            f"{entry.entry_id}_{zone_id}_predicted_morning_temp"
        )
        self.entity_id = f"sensor.zonetherm_{zone_id}_predicted_morning_temp"

    @property
    def native_value(self) -> float | None:
        """Return the predicted morning temperature in °C."""
        if not self.coordinator.data:
            return None
        zone_state = self.coordinator.data.zones.get(self._zone_id)
        return zone_state.predicted_morning_temp if zone_state else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose night outdoor forecast average and outdoor factor."""
        if not self.coordinator.data:
            return {}
        return {
            "avg_night_outdoor_temp": self.coordinator.data.avg_night_outdoor_temp,
            "outdoor_factor": round(self.coordinator.data.outdoor_factor, 3),
        }


class ZoneThermTargetTempSensor(ZoneThermBaseSensor):
    """Sensor exposing the active effective target temperature for the zone."""

    _attr_translation_key = "target_temp"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:thermostat"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the active target temperature sensor."""
        super().__init__(coordinator, entry, zone_id, zone_name)
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_target_temp"
        self.entity_id = f"sensor.zonetherm_{zone_id}_target_temp"

    async def async_added_to_hass(self) -> None:
        """Register hourly forced write so Grafana/InfluxDB always has in-window points."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass,
                self._async_hourly_force_write,
                timedelta(hours=1),
            )
        )

    @callback
    def _async_hourly_force_write(self, _now: datetime) -> None:
        """Emit an hourly state_changed update even when target temperature is steady."""
        self._attr_force_update = True
        try:
            self.async_write_ha_state()
        finally:
            self._attr_force_update = False

    @property
    def native_value(self) -> float | None:
        """Return the active effective target temperature in °C."""
        if not self.coordinator.data:
            return None
        zone_state = self.coordinator.data.zones.get(self._zone_id)
        if zone_state is None or zone_state.target_temp is None:
            return None
        return round(float(zone_state.target_temp), 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose active mode and override flags affecting the target temperature."""
        if not self.coordinator.data:
            return {}
        zone_state = self.coordinator.data.zones.get(self._zone_id)
        if zone_state is None:
            return {}
        return {
            "active_mode": zone_state.active_mode,
            "boost_active": zone_state.boost_active,
            "holiday_active": zone_state.holiday_active,
            "anti_freeze_active": zone_state.anti_freeze_active,
        }
