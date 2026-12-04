"""Switch entities for ZoneTherm."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ZoneThermConfigEntry
from .const import (
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_APARTMENTS,
    CONF_DRY_RUN,
    CONF_ENTRY_TYPE,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DOMAIN,
    ENTITY_HEATING_SEASON,
    ENTRY_TYPE_APARTMENT,
    ENTRY_TYPE_GLOBAL,
    MODE_COMFORT,
    SEASON_MODE_BUILTIN,
)
from .coordinator import ZoneThermCoordinator, get_entry_zones


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZoneThermConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ZoneTherm switch entities for this config entry."""
    coordinator = entry.runtime_data
    entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_GLOBAL)
    entities: list[SwitchEntity] = []

    if entry_type == ENTRY_TYPE_APARTMENT:
        entities.append(
            ZoneThermApartmentHolidaySwitch(
                coordinator,
                entry,
                entry.data[CONF_APARTMENT_ID],
                entry.data[CONF_APARTMENT_NAME],
            )
        )
        async_add_entities(entities)
    else:
        entities.append(ZoneThermDryRunSwitch(coordinator, entry))
        if coordinator.season_mode == SEASON_MODE_BUILTIN:
            entities.append(ZoneThermHeatingSeasonSwitch(coordinator, entry))
        for apt in entry.options.get(CONF_APARTMENTS, []):
            entities.append(
                ZoneThermApartmentHolidaySwitch(
                    coordinator,
                    entry,
                    apt[CONF_APARTMENT_ID],
                    apt[CONF_APARTMENT_NAME],
                )
            )
        async_add_entities(entities)

    for zone in get_entry_zones(entry):
        zone_holiday = ZoneThermZoneHolidaySwitch(
            coordinator,
            entry,
            zone[CONF_ZONE_ID],
            zone[CONF_ZONE_NAME],
        )
        if subentry_id := zone.get("_subentry_id"):
            async_add_entities([zone_holiday], config_subentry_id=subentry_id)
        else:
            async_add_entities([zone_holiday])


class ZoneThermDryRunSwitch(
    CoordinatorEntity[ZoneThermCoordinator], SwitchEntity, RestoreEntity
):
    """Simulation mode switch (ON by default after installation)."""

    _attr_has_entity_name = True
    _attr_translation_key = "dry_run"
    _attr_icon = "mdi:test-tube"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize the dry run switch."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_dry_run"
        self.entity_id = "switch.zonetherm_dry_run"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="ZoneTherm",
        )

    async def async_added_to_hass(self) -> None:
        """Restore previous dry-run state (respecting explicit config value if present)."""
        await super().async_added_to_hass()
        if CONF_DRY_RUN in self._entry.data:
            self.coordinator.dry_run = bool(self._entry.data[CONF_DRY_RUN])
            return
        last_state = await self.async_get_last_state()
        if last_state is not None:
            if last_state.state == STATE_OFF:
                self.coordinator.dry_run = False
            elif last_state.state == STATE_ON:
                self.coordinator.dry_run = True

    @property
    def is_on(self) -> bool:
        """Return True if dry-run simulation mode is active."""
        return self.coordinator.dry_run

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose global heating entity IDs and simulated boiler state for UI cards."""
        global_data = self.coordinator.global_data
        attrs: dict[str, Any] = {
            "simulated_boiler_on": self.coordinator.simulated_boiler_on,
            "night_lock_active": self.coordinator.night_lock_active,
            "anti_seize_active": self.coordinator.anti_seize_active,
            "anti_freeze_active": self.coordinator.anti_freeze_active,
            "anti_freeze_enabled": self.coordinator.anti_freeze_enabled,
            "anti_freeze_temp": self.coordinator.anti_freeze_temp,
            "night_overheat_offset": self.coordinator.night_overheat_offset,
            "maintenance_valve_position": self.coordinator.maintenance_valve_position,
            "day_overheat_offset": self.coordinator.day_overheat_offset,
            "full_open_demand": self.coordinator.full_open_demand,
            "house_mode": (
                self.coordinator.data.house_mode
                if self.coordinator.data is not None
                else MODE_COMFORT
            ),
            "simulated_hour": self.coordinator.simulated_hour,
            "boiler_hold_reason": self.coordinator.boiler_hold_reason,
            "boiler_hold_remaining_seconds": self.coordinator.boiler_hold_remaining_seconds,
            "boiler_cooldown_active": self.coordinator.boiler_cooldown_active,
            "boiler_cooldown_remaining_seconds": self.coordinator.boiler_cooldown_remaining_seconds,
            "boiler_unavailable": self.coordinator.boiler_unavailable,
            "flow_protection_active": self.coordinator.flow_protection_active,
            "total_valve_open_percent": self.coordinator.total_valve_open_percent,
        }
        if self.coordinator.last_heartbeat_sent is not None:
            attrs["last_heartbeat_sent"] = (
                self.coordinator.last_heartbeat_sent.isoformat()
            )
        if self.coordinator.simulated_boiler_last_changed is not None:
            attrs["simulated_boiler_last_changed"] = (
                self.coordinator.simulated_boiler_last_changed.isoformat()
            )
        if boiler_ent := global_data.get("boiler_entity"):
            attrs["boiler_entity"] = boiler_ent
        if season_ent := self.coordinator.effective_season_entity:
            attrs["season_entity"] = season_ent
        if outdoor_ent := global_data.get(CONF_OUTDOOR_TEMP_ENTITY):
            attrs["outdoor_temp_entity"] = outdoor_ent
        if weather_ent := global_data.get(CONF_WEATHER_ENTITY):
            attrs["weather_entity"] = weather_ent
        return attrs

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable dry-run mode."""
        self.coordinator.set_dry_run_persisted(True)
        self.async_write_ha_state()
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable dry-run mode and immediately evaluate physical control."""
        self.coordinator.set_dry_run_persisted(False)
        self.coordinator.simulated_boiler_on = False
        self.coordinator.simulated_boiler_last_changed = None
        self.coordinator.last_boiler_on_time = None
        self.coordinator.last_boiler_off_time = None
        self.coordinator.last_boiler_command_time = None
        self.coordinator.last_heartbeat_sent = None
        self.coordinator._prev_boiler_on = None
        self.coordinator.simulated_valves.clear()
        self.coordinator.simulated_hour = None
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class ZoneThermHeatingSeasonSwitch(
    CoordinatorEntity[ZoneThermCoordinator], SwitchEntity, RestoreEntity
):
    """Built-in heating season toggle (ON = winter heating, OFF = summer)."""

    _attr_has_entity_name = True
    _attr_translation_key = "heating_season"
    _attr_icon = "mdi:snowflake"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
    ) -> None:
        """Initialize built-in heating season switch."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_heating_season"
        self.entity_id = ENTITY_HEATING_SEASON
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="ZoneTherm",
        )

    async def async_added_to_hass(self) -> None:
        """Restore previous built-in heating season state (defaults ON)."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            if last_state.state == STATE_OFF:
                self.coordinator.builtin_season_on = False
            elif last_state.state == STATE_ON:
                self.coordinator.builtin_season_on = True
            await self.coordinator.async_request_refresh()

    @property
    def is_on(self) -> bool:
        """Return True when heating season is active."""
        return self.coordinator.builtin_season_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable heating season (winter mode)."""
        self.coordinator.builtin_season_on = True
        self.async_write_ha_state()
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable heating season (summer mode)."""
        self.coordinator.builtin_season_on = False
        self.async_write_ha_state()
        await self.coordinator.async_refresh()


class _ZoneThermHolidaySwitchBase(
    CoordinatorEntity[ZoneThermCoordinator], SwitchEntity, RestoreEntity
):
    """Shared base for apartment and per-room holiday mode switches."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:airplane"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        scope: str,
        target_id: str,
        unique_id: str,
        entity_id: str,
        device_identifier: str,
        device_name: str,
    ) -> None:
        """Initialize a persistent holiday mode switch."""
        super().__init__(coordinator)
        self._scope = scope
        self._target_id = target_id
        self._attr_unique_id = unique_id
        self.entity_id = entity_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_identifier)},
            name=device_name,
        )

    async def async_added_to_hass(self) -> None:
        """Restore previous holiday mode state and date-range schedule."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            attrs = last_state.attributes or {}
            self.coordinator.restore_holiday_schedule(
                self._scope,
                self._target_id,
                active=last_state.state == STATE_ON,
                start_raw=attrs.get("holiday_start"),
                end_raw=attrs.get("holiday_end"),
            )
            await self.coordinator.async_request_refresh()

    @property
    def is_on(self) -> bool:
        """Return True if holiday mode is currently active."""
        flags_map = (
            self.coordinator.apartment_holidays
            if self._scope == "apartment"
            else self.coordinator.zone_holidays
        )
        return flags_map.get(self._target_id, False)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose optional scheduled holiday start/end timestamps."""
        start_utc, end_utc, is_scheduled = self.coordinator.get_holiday_schedule(
            self._scope, self._target_id
        )
        return {
            "holiday_start": start_utc.isoformat() if start_utc is not None else None,
            "holiday_end": end_utc.isoformat() if end_utc is not None else None,
            "holiday_scheduled": is_scheduled,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable indefinite holiday mode."""
        await self.coordinator.async_set_holiday(
            self._scope, self._target_id, active=True
        )
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable holiday mode and clear any schedule."""
        await self.coordinator.async_set_holiday(
            self._scope, self._target_id, clear=True
        )
        self.async_write_ha_state()


class ZoneThermApartmentHolidaySwitch(_ZoneThermHolidaySwitchBase):
    """Holiday mode switch shared across all rooms assigned to an apartment."""

    _attr_translation_key = "apartment_holiday"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        apt_id: str,
        apt_name: str,
    ) -> None:
        """Initialize the apartment holiday switch."""
        super().__init__(
            coordinator=coordinator,
            scope="apartment",
            target_id=apt_id,
            unique_id=f"{entry.entry_id}_apt_{apt_id}_holiday",
            entity_id=f"switch.zonetherm_{apt_id}_holiday_mode",
            device_identifier=f"{entry.entry_id}_apt_{apt_id}",
            device_name=f"ZoneTherm {apt_name}",
        )


class ZoneThermZoneHolidaySwitch(_ZoneThermHolidaySwitchBase):
    """Built-in holiday mode switch dedicated to a single room."""

    _attr_translation_key = "zone_holiday"

    def __init__(
        self,
        coordinator: ZoneThermCoordinator,
        entry: ZoneThermConfigEntry,
        zone_id: str,
        zone_name: str,
    ) -> None:
        """Initialize the per-room holiday switch."""
        super().__init__(
            coordinator=coordinator,
            scope="zone",
            target_id=zone_id,
            unique_id=f"{entry.entry_id}_{zone_id}_holiday",
            entity_id=f"switch.zonetherm_{zone_id}_holiday_mode",
            device_identifier=f"{entry.entry_id}_zone_{zone_id}",
            device_name=zone_name,
        )
