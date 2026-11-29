"""Number entities for ZoneTherm."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ZoneThermConfigEntry
from .const import (
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_APARTMENTS,
    CONF_COMFORT_TARGET,
    CONF_ECO_TARGET,
    CONF_ENTRY_TYPE,
    CONF_HEATING_COEFFICIENT,
    CONF_ICON,
    CONF_NIGHT_LOSS_RATE,
    CONF_TEMP_CONTROL_MODE,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_COMFORT_TARGET,
    DEFAULT_DELTA_OFF,
    DEFAULT_DELTA_ON,
    DEFAULT_ECO_TARGET,
    DEFAULT_HEATING_COEFFICIENT,
    DEFAULT_NIGHT_LOSS_RATE,
    DEFAULT_ROOMS_THRESHOLD,
    DOMAIN,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MAX_COEFFICIENT,
    MAX_DELTA,
    MAX_NIGHT_LOSS_RATE,
    MAX_ROOMS_THRESHOLD,
    MIN_COEFFICIENT,
    MIN_DELTA,
    MIN_NIGHT_LOSS_RATE,
    MIN_ROOMS_THRESHOLD,
    STEP_COEFFICIENT,
    STEP_DELTA,
    STEP_NIGHT_LOSS_RATE,
    TEMP_CONTROL_ROOM,
)
from .coordinator import ZoneThermCoordinator, get_entry_zones


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZoneThermConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ZoneTherm number entities for this config entry."""
    coordinator = entry.runtime_data
    entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
    entry_entities: list[RestoreNumber] = []

    if entry_type == ENTRY_TYPE_APARTMENT:
        apt_id = entry.data[CONF_APARTMENT_ID]
        apt_name = entry.data[CONF_APARTMENT_NAME]
        apt_icon = entry.data.get(CONF_ICON)
        entry_entities.extend(
            [
                ZoneThermApartmentTempNumber(
                    coordinator,
                    entry,
                    apt_id,
                    apt_name,
                    is_comfort=True,
                    default_temp=float(
                        entry.data.get(
                            CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET
                        )
                    ),
                    icon=apt_icon,
                ),
                ZoneThermApartmentTempNumber(
                    coordinator,
                    entry,
                    apt_id,
                    apt_name,
                    is_comfort=False,
                    default_temp=float(
                        entry.data.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET)
                    ),
                    icon=apt_icon,
                ),
            ]
        )
    else:
        entry_entities.extend(
            [
                ZoneThermDeltaOnNumber(coordinator, entry),
                ZoneThermDeltaOffNumber(coordinator, entry),
                ZoneThermRoomsThresholdNumber(coordinator, entry),
            ]
        )
        for apt in entry.options.get(CONF_APARTMENTS, []):
            apt_id = apt[CONF_APARTMENT_ID]
            apt_name = apt[CONF_APARTMENT_NAME]
            entry_entities.extend(
                [
                    ZoneThermApartmentTempNumber(
                        coordinator,
                        entry,
                        apt_id,
                        apt_name,
                        is_comfort=True,
                        default_temp=float(
                            apt.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET)
                        ),
                    ),
                    ZoneThermApartmentTempNumber(
                        coordinator,
                        entry,
                        apt_id,
                        apt_name,
                        is_comfort=False,
                        default_temp=float(
                            apt.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET)
                        ),
                    ),
                ]
            )

    if entry_entities:
        async_add_entities(entry_entities)

    for zone in get_entry_zones(entry):
        zone_id = zone[CONF_ZONE_ID]
        zone_name = zone[CONF_ZONE_NAME]
        zone_icon = zone.get(CONF_ICON)
        subentry_id = zone.get("_subentry_id")
        room_entities: list[RestoreNumber] = [
            ZoneThermCoefficientNumber(
                coordinator,
                entry,
                zone_id,
                zone_name,
                float(
                    zone.get(CONF_HEATING_COEFFICIENT, DEFAULT_HEATING_COEFFICIENT)
                ),
                icon=zone_icon,
            ),
            ZoneThermNightLossRateNumber(
                coordinator,
                entry,
                zone_id,
                zone_name,
                float(zone.get(CONF_NIGHT_LOSS_RATE, DEFAULT_NIGHT_LOSS_RATE)),
                icon=zone_icon,
            ),
        ]
        if zone.get(CONF_TEMP_CONTROL_MODE) == TEMP_CONTROL_ROOM:
            room_entities.append(
                ZoneThermRoomTempNumber(
                    coordinator,
                    entry,
                    zone_id,
                    zone_name,
                    is_comfort=True,
                    default_temp=float(
                        zone.get(CONF_COMFORT_TARGET, DEFAULT_COMFORT_TARGET)
                    ),
                    icon=zone_icon,
                )
            )
            room_entities.append(
                ZoneThermRoomTempNumber(
                    coordinator,
                    entry,
                    zone_id,
                    zone_name,
                    is_comfort=False,
                    default_temp=float(
                        zone.get(CONF_ECO_TARGET, DEFAULT_ECO_TARGET)
                    ),
                    icon=zone_icon,
                )
            )
        if subentry_id:
            async_add_entities(room_entities, config_subentry_id=subentry_id)
        else:
            async_add_entities(room_entities)


class ZoneThermBaseNumber(
    CoordinatorEntity[ZoneThermCoordinator], RestoreNumber
):
    """Base restored number entity for ZoneTherm."""

    _attr_has_entity_name = True
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize the base number entity."""
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="ZoneTherm",
        )


class ZoneThermDeltaOnNumber(ZoneThermBaseNumber):
    """Hysteresis offset to start the boiler."""

    _attr_translation_key = "delta_on"
    _attr_native_min_value = MIN_DELTA
    _attr_native_max_value = MAX_DELTA
    _attr_native_step = STEP_DELTA
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize Delta On number entity."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_delta_on"
        self.entity_id = "number.zonetherm_delta_on"

    async def async_added_to_hass(self) -> None:
        """Restore previous Delta On value if present."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            self.coordinator.delta_on = float(last_data.native_value)
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float:
        """Return current Delta On offset."""
        return self.coordinator.delta_on

    async def async_set_native_value(self, value: float) -> None:
        """Update Delta On offset."""
        self.coordinator.delta_on = float(value)
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermDeltaOffNumber(ZoneThermBaseNumber):
    """Hysteresis offset to stop the boiler."""

    _attr_translation_key = "delta_off"
    _attr_native_min_value = MIN_DELTA
    _attr_native_max_value = MAX_DELTA
    _attr_native_step = STEP_DELTA
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize Delta Off number entity."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_delta_off"
        self.entity_id = "number.zonetherm_delta_off"

    async def async_added_to_hass(self) -> None:
        """Restore previous Delta Off value if present."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            self.coordinator.delta_off = float(last_data.native_value)
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float:
        """Return current Delta Off offset."""
        return self.coordinator.delta_off

    async def async_set_native_value(self, value: float) -> None:
        """Update Delta Off offset."""
        self.coordinator.delta_off = float(value)
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermRoomsThresholdNumber(ZoneThermBaseNumber):
    """Minimum number of hungry zones required to start the boiler."""

    _attr_translation_key = "rooms_threshold"
    _attr_native_min_value = MIN_ROOMS_THRESHOLD
    _attr_native_max_value = MAX_ROOMS_THRESHOLD
    _attr_native_step = 1

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize Rooms Threshold number entity."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_rooms_threshold"
        self.entity_id = "number.zonetherm_rooms_threshold"

    async def async_added_to_hass(self) -> None:
        """Restore previous Rooms Threshold value if present."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            self.coordinator.rooms_threshold = int(round(last_data.native_value))
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> int:
        """Return current hungry rooms threshold."""
        return self.coordinator.rooms_threshold

    async def async_set_native_value(self, value: float) -> None:
        """Update hungry rooms threshold."""
        self.coordinator.rooms_threshold = int(round(value))
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermLearnedParameterNumber(ZoneThermBaseNumber):
    """Shared base for auto-learned / manually editable room thermal parameters."""

    _config_key: str = ""

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        default_value: float,
        *,
        suffix: str,
        icon: str | None = None,
    ) -> None:
        """Initialize learned thermal parameter number entity."""
        super().__init__(coordinator, entry)
        self._zone_id = zone_id
        self._default_value = default_value
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_{suffix}"
        self.entity_id = f"number.zonetherm_{zone_id}_{suffix}"
        if icon:
            self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )

    def _store_dict(self) -> dict[str, float]:
        """Return coordinator dictionary backing this parameter."""
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        """Restore previous parameter value if present."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            self._store_dict()[self._zone_id] = float(last_data.native_value)
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float:
        """Return current thermal parameter value for the room."""
        return self._store_dict().get(self._zone_id, self._default_value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose edit-lock and auto-learned state."""
        auto_learn = self.coordinator.auto_learn_enabled
        return {
            "editable": not auto_learn,
            "auto_learned": auto_learn,
        }

    async def async_set_native_value(self, value: float) -> None:
        """Update parameter when auto-learn is disabled; reject when locked."""
        if self.coordinator.auto_learn_enabled:
            raise HomeAssistantError(
                "Cannot manually edit thermal parameters while Auto-Learn is enabled"
            )
        new_val = float(value)
        self._store_dict()[self._zone_id] = new_val
        self.coordinator.persist_zone_parameter(
            self._zone_id, self._config_key, new_val
        )
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermCoefficientNumber(ZoneThermLearnedParameterNumber):
    """Thermal response coefficient for a single room (auto-learned or manual)."""

    _attr_translation_key = "zone_coefficient"
    _attr_native_min_value = MIN_COEFFICIENT
    _attr_native_max_value = MAX_COEFFICIENT
    _attr_native_step = STEP_COEFFICIENT
    _config_key = CONF_HEATING_COEFFICIENT

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        default_coefficient: float,
        *,
        icon: str | None = None,
    ) -> None:
        """Initialize room coefficient number entity."""
        super().__init__(
            coordinator,
            entry,
            zone_id,
            zone_name,
            default_coefficient,
            suffix="coefficient",
            icon=icon,
        )

    def _store_dict(self) -> dict[str, float]:
        """Return coordinator coefficients dictionary."""
        return self.coordinator.zone_coefficients


class ZoneThermNightLossRateNumber(ZoneThermLearnedParameterNumber):
    """Overnight heat loss rate (°C/h) for a single room (auto-learned or manual)."""

    _attr_translation_key = "zone_night_loss_rate"
    _attr_native_min_value = MIN_NIGHT_LOSS_RATE
    _attr_native_max_value = MAX_NIGHT_LOSS_RATE
    _attr_native_step = STEP_NIGHT_LOSS_RATE
    _attr_native_unit_of_measurement = "°C/h"
    _config_key = CONF_NIGHT_LOSS_RATE

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        default_loss_rate: float,
        *,
        icon: str | None = None,
    ) -> None:
        """Initialize room night heat loss rate number entity."""
        super().__init__(
            coordinator,
            entry,
            zone_id,
            zone_name,
            default_loss_rate,
            suffix="night_loss_rate",
            icon=icon,
        )

    def _store_dict(self) -> dict[str, float]:
        """Return coordinator night loss rates dictionary."""
        return self.coordinator.zone_night_loss_rates


class ZoneThermBaseTargetTempNumber(ZoneThermBaseNumber):
    """Shared base for built-in Comfort / Eco temperature number entities."""

    _attr_native_min_value = 5.0
    _attr_native_max_value = 35.0
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        target_id: str,
        is_comfort: bool,
        default_temp: float,
    ) -> None:
        """Initialize target temperature number entity."""
        super().__init__(coordinator, entry)
        self._target_id = target_id
        self._is_comfort = is_comfort
        self._default_temp = default_temp

    def _store_dict(self) -> dict[str, float]:
        """Return coordinator mapping backing this entity."""
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        """Restore previous temperature if present."""
        await super().async_added_to_hass()
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            self._store_dict()[self._target_id] = float(last_data.native_value)
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float:
        """Return current target temperature."""
        return self._store_dict().get(self._target_id, self._default_temp)

    async def async_set_native_value(self, value: float) -> None:
        """Update target temperature and refresh calculations."""
        self._store_dict()[self._target_id] = float(value)
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermApartmentTempNumber(ZoneThermBaseTargetTempNumber):
    """Shared Comfort or Eco target temperature entity for an apartment."""

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        apt_id: str,
        apt_name: str,
        *,
        is_comfort: bool,
        default_temp: float,
        icon: str | None = None,
    ) -> None:
        """Initialize apartment temperature number entity."""
        super().__init__(coordinator, entry, apt_id, is_comfort, default_temp)
        suffix = "comfort_temp" if is_comfort else "eco_temp"
        self._attr_translation_key = f"apartment_{suffix}"
        self._attr_unique_id = f"{entry.entry_id}_apt_{apt_id}_{suffix}"
        self.entity_id = f"number.zonetherm_{apt_id}_{suffix}"
        if icon:
            self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_apt_{apt_id}")},
            name=f"ZoneTherm {apt_name}",
        )

    def _store_dict(self) -> dict[str, float]:
        """Return apartment comfort or eco temperature map."""
        return (
            self.coordinator.apartment_comfort_temps
            if self._is_comfort
            else self.coordinator.apartment_eco_temps
        )


class ZoneThermRoomTempNumber(ZoneThermBaseTargetTempNumber):
    """Built-in Comfort or Eco target temperature entity for a room."""

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        *,
        is_comfort: bool,
        default_temp: float,
        icon: str | None = None,
    ) -> None:
        """Initialize room temperature number entity."""
        super().__init__(coordinator, entry, zone_id, is_comfort, default_temp)
        suffix = "comfort_temp" if is_comfort else "eco_temp"
        self._attr_translation_key = f"zone_{suffix}"
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_{suffix}"
        self.entity_id = f"number.zonetherm_{zone_id}_{suffix}"
        if icon:
            self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )

    def _store_dict(self) -> dict[str, float]:
        """Return room comfort or eco temperature map."""
        return (
            self.coordinator.zone_comfort_temps
            if self._is_comfort
            else self.coordinator.zone_eco_temps
        )
