"""Number entities for ZoneTherm."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE, UnitOfTemperature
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
    CONF_DELTA_OFF,
    CONF_DELTA_ON,
    CONF_ECO_TARGET,
    CONF_ENTRY_TYPE,
    CONF_HEATING_COEFFICIENT,
    CONF_ICON,
    CONF_MAINTENANCE_VALVE_POSITION,
    CONF_NIGHT_LOSS_RATE,
    CONF_ROOMS_THRESHOLD,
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
    MAX_MAINTENANCE_VALVE_POSITION,
    MAX_NIGHT_LOSS_RATE,
    MAX_ROOMS_THRESHOLD,
    MIN_COEFFICIENT,
    MIN_DELTA,
    MIN_MAINTENANCE_VALVE_POSITION,
    MIN_NIGHT_LOSS_RATE,
    MIN_ROOMS_THRESHOLD,
    STEP_COEFFICIENT,
    STEP_DELTA,
    STEP_MAINTENANCE_VALVE_POSITION,
    STEP_NIGHT_LOSS_RATE,
    TEMP_CONTROL_APARTMENT,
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
            ZoneThermMaintenanceValveNumber(
                coordinator,
                entry,
                zone_id,
                zone_name,
                zone.get(CONF_MAINTENANCE_VALVE_POSITION),
                icon=zone_icon,
            ),
        ]
        if (
            zone.get(CONF_TEMP_CONTROL_MODE) == TEMP_CONTROL_ROOM
            or (
                not zone.get(CONF_APARTMENT_ID)
                and zone.get(CONF_TEMP_CONTROL_MODE) != TEMP_CONTROL_APARTMENT
            )
        ):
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
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="ZoneTherm",
        )


class _ZoneThermGlobalNumberBase(ZoneThermBaseNumber):
    """Shared persistence & restore logic for global boiler tuning numbers."""

    _config_key: str = ""
    _coord_attr: str = ""
    _is_int: bool = False

    def _coerce(self, value: float) -> float | int:
        return int(round(value)) if self._is_int else float(value)

    async def async_added_to_hass(self) -> None:
        """Initialize from global entry config, or restore last entity value."""
        await super().async_added_to_hass()
        if self._config_key in self._entry.data:
            setattr(
                self.coordinator,
                self._coord_attr,
                self._coerce(float(self._entry.data[self._config_key])),
            )
            return
        last_data = await self.async_get_last_number_data()
        if last_data is not None and last_data.native_value is not None:
            setattr(
                self.coordinator,
                self._coord_attr,
                self._coerce(float(last_data.native_value)),
            )
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float | int:
        """Return current tuned value."""
        return getattr(self.coordinator, self._coord_attr)

    async def async_set_native_value(self, value: float) -> None:
        """Persist change back to global config entry and refresh."""
        self.coordinator.set_global_number_persisted(
            self._config_key, self._coerce(value)
        )
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermDeltaOnNumber(_ZoneThermGlobalNumberBase):
    """Hysteresis offset to start the boiler."""

    _config_key = CONF_DELTA_ON
    _coord_attr = "delta_on"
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


class ZoneThermDeltaOffNumber(_ZoneThermGlobalNumberBase):
    """Hysteresis offset to stop the boiler."""

    _config_key = CONF_DELTA_OFF
    _coord_attr = "delta_off"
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


class ZoneThermRoomsThresholdNumber(_ZoneThermGlobalNumberBase):
    """Minimum number of hungry zones required to start the boiler."""

    _config_key = CONF_ROOMS_THRESHOLD
    _coord_attr = "rooms_threshold"
    _is_int = True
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


class ZoneThermMaintenanceValveNumber(ZoneThermBaseNumber):
    """Daytime maintenance valve position (%) for a single room (inherits global default)."""

    _attr_translation_key = "zone_maintenance_valve_position"
    _attr_native_min_value = MIN_MAINTENANCE_VALVE_POSITION
    _attr_native_max_value = MAX_MAINTENANCE_VALVE_POSITION
    _attr_native_step = STEP_MAINTENANCE_VALVE_POSITION
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
        explicit_position: Any = None,
        *,
        icon: str | None = None,
    ) -> None:
        """Initialize room maintenance valve position number entity."""
        super().__init__(coordinator, entry)
        self._zone_id = zone_id
        self._explicit_position: int | None = None
        if explicit_position is not None:
            try:
                self._explicit_position = max(
                    MIN_MAINTENANCE_VALVE_POSITION,
                    min(
                        MAX_MAINTENANCE_VALVE_POSITION,
                        int(round(float(explicit_position))),
                    ),
                )
            except (TypeError, ValueError):
                self._explicit_position = None
        self._attr_unique_id = (
            f"{entry.entry_id}_{zone_id}_maintenance_valve_position"
        )
        self.entity_id = f"number.zonetherm_{zone_id}_maintenance_valve_position"
        self._attr_icon = icon or "mdi:valve"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )

    async def async_added_to_hass(self) -> None:
        """Initialize override from zone config if configured."""
        await super().async_added_to_hass()
        if self._explicit_position is not None:
            self.coordinator.zone_maintenance_positions[self._zone_id] = (
                self._explicit_position
            )
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self) -> float:
        """Return effective maintenance valve opening (%) for this room."""
        return float(
            self.coordinator.get_zone_maintenance_position(self._zone_id)
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose edit-lock, auto-learned, and inheritance state."""
        auto_learn = self.coordinator.auto_learn_enabled
        return {
            "editable": not auto_learn,
            "auto_learned": auto_learn,
            "inherited_from_global": (
                self._zone_id not in self.coordinator.zone_maintenance_positions
            ),
            "global_default": self.coordinator.maintenance_valve_position,
        }

    async def async_set_native_value(self, value: float) -> None:
        """Update maintenance valve opening when auto-learn is disabled; reject when locked."""
        if self.coordinator.auto_learn_enabled:
            raise HomeAssistantError(
                "Cannot manually edit thermal parameters while Auto-Learn is enabled"
            )
        new_val = max(
            MIN_MAINTENANCE_VALVE_POSITION,
            min(MAX_MAINTENANCE_VALVE_POSITION, int(round(float(value)))),
        )
        self.coordinator.zone_maintenance_positions[self._zone_id] = new_val
        self.coordinator.persist_zone_parameter(
            self._zone_id, CONF_MAINTENANCE_VALVE_POSITION, new_val
        )
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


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
