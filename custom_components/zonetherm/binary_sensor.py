"""Binary sensor entities for ZoneTherm."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ZoneThermConfigEntry
from .const import CONF_ZONE_ID, CONF_ZONE_NAME, DOMAIN
from .coordinator import ZoneThermCoordinator, get_entry_zones


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZoneThermConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ZoneTherm binary sensor entities for this config entry."""
    coordinator = entry.runtime_data
    for zone in get_entry_zones(entry):
        entity = ZoneThermHungryBinarySensor(
            coordinator, entry, zone[CONF_ZONE_ID], zone[CONF_ZONE_NAME]
        )
        if subentry_id := zone.get("_subentry_id"):
            async_add_entities([entity], config_subentry_id=subentry_id)
        else:
            async_add_entities([entity])


class ZoneThermHungryBinarySensor(
    CoordinatorEntity[ZoneThermCoordinator], BinarySensorEntity
):
    """Binary sensor indicating whether a room has active heat demand."""

    _attr_has_entity_name = True
    _attr_translation_key = "zone_hungry"
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the heat demand binary sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_hungry"
        self.entity_id = f"binary_sensor.zonetherm_{zone_id}_hungry"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )

    @property
    def is_on(self) -> bool | None:
        """Return True when the zone has active heat demand."""
        if not self.coordinator.data:
            return None
        zone_state = self.coordinator.data.zones.get(self._zone_id)
        return zone_state.hungry if zone_state else None
