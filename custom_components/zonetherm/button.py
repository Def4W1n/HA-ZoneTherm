"""Button entities for ZoneTherm."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ZoneThermConfigEntry
from .const import (
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_BOOST_DURATION_MINUTES,
    DEFAULT_BOOST_TEMP_OFFSET,
    DOMAIN,
)
from .coordinator import ZoneThermCoordinator, get_entry_zones


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZoneThermConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ZoneTherm boost button entities for this config entry."""
    coordinator = entry.runtime_data
    for zone in get_entry_zones(entry):
        entity = ZoneThermBoostButton(
            coordinator, entry, zone[CONF_ZONE_ID], zone[CONF_ZONE_NAME]
        )
        if subentry_id := zone.get("_subentry_id"):
            async_add_entities([entity], config_subentry_id=subentry_id)
        else:
            async_add_entities([entity])


class ZoneThermBoostButton(CoordinatorEntity[ZoneThermCoordinator], ButtonEntity):
    """Button triggering a temporary 60-minute heating boost for a single zone."""

    _attr_has_entity_name = True
    _attr_translation_key = "zone_boost"
    _attr_icon = "mdi:fire"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the zone boost button."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = f"{entry.entry_id}_{zone_id}_boost"
        self.entity_id = f"button.zonetherm_{zone_id}_boost"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_zone_{zone_id}")},
            name=zone_name,
        )

    async def async_press(self) -> None:
        """Activate a 60-minute +2.0 °C boost for this room."""
        await self.coordinator.async_activate_boost(
            self._zone_id,
            duration_minutes=DEFAULT_BOOST_DURATION_MINUTES,
            temp_offset=DEFAULT_BOOST_TEMP_OFFSET,
        )
