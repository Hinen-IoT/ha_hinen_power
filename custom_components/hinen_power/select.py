"""Support for Hinen Sensors."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from hinen_open_api import HinenOpen
from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    AUTH,
    COORDINATOR,
    DOMAIN,
    PROPERTIES,
    WORK_MODE_NONE,
    WORK_MODE_OPTIONS,
    WORK_MODE_SELF_CONSUMPTION,
    WORK_MODE_SETTING,
)
from .coordinator import HinenDataUpdateCoordinator
from .entity import HinenDeviceEntity
from .utils import extract_property_value, resolve_enum_options

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=False)
class HinenSelectEntityDescription(SelectEntityDescription):
    """Describes Hinen select entity."""


SELECT_TYPES = [
    HinenSelectEntityDescription(
        key=WORK_MODE_SETTING,
        translation_key=WORK_MODE_SETTING,
        options=list(WORK_MODE_OPTIONS.values()),
        entity_category=EntityCategory.CONFIG,
    )
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Hinen select."""
    coordinator: HinenDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        COORDINATOR
    ]
    hinen_open: HinenOpen = hass.data[DOMAIN][entry.entry_id][AUTH].hinen_open

    entities: list = []
    for device_id in coordinator.data:
        device_data = coordinator.data[device_id]
        for select_type in SELECT_TYPES:
            if device_data.get(select_type.key) is not None:
                entities.append(
                    HinenWorkModeSelect(coordinator, hinen_open, select_type, device_id)
                )

    async_add_entities(entities)


class HinenWorkModeSelect(HinenDeviceEntity, SelectEntity):
    """Hinen work mode select."""

    entity_description: HinenSelectEntityDescription

    def _options_by_value(self) -> dict[int, str]:
        """Return device-supported options keyed by API value."""
        device_data = self.coordinator.data.get(self._device_id, {})
        work_mode_data = device_data.get(WORK_MODE_SETTING)
        options = resolve_enum_options(work_mode_data, WORK_MODE_OPTIONS)
        options.pop(WORK_MODE_NONE, None)
        current_mode = extract_property_value(work_mode_data)
        if current_mode == WORK_MODE_NONE:
            current_mode = WORK_MODE_SELF_CONSUMPTION
        if current_mode in WORK_MODE_OPTIONS:
            options.setdefault(current_mode, WORK_MODE_OPTIONS[current_mode])
        return options

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return True

    @property
    def options(self) -> list[str]:
        """Return options supported by the device."""
        return list(self._options_by_value().values())

    @property
    def current_option(self) -> str | None:
        """Return the current work mode."""
        if not self.coordinator.data:
            return None

        device_data = self.coordinator.data.get(self._device_id, {})
        work_mode_data = device_data.get(WORK_MODE_SETTING)
        if work_mode_data is None:
            return None

        mode = extract_property_value(work_mode_data)
        _LOGGER.debug("current mode_value: %s", mode)
        # API mode 0 (WORK_MODE_NONE) maps to self_consumption for display purposes
        if mode == WORK_MODE_NONE:
            mode = WORK_MODE_SELF_CONSUMPTION
        return self._options_by_value().get(
            mode, WORK_MODE_OPTIONS[WORK_MODE_SELF_CONSUMPTION]
        )

    async def async_select_option(self, option: str) -> None:
        """Change the work mode."""
        mode_value = None
        for key, value in self._options_by_value().items():
            if value == option:
                mode_value = key
                break
        _LOGGER.debug("mode_value: %s", mode_value)
        if mode_value is not None:
            await self.hinen_open.set_property(
                mode_value, self._device_id, PROPERTIES[WORK_MODE_SETTING]
            )

            # Update coordinator data with new structure
            device_data = self.coordinator.data.get(self._device_id, {})
            work_mode_data = device_data.get(WORK_MODE_SETTING)
            if isinstance(work_mode_data, dict):
                work_mode_data["value"] = mode_value
            else:
                device_data[WORK_MODE_SETTING] = {"value": mode_value, "specs": None}

            self.async_write_ha_state()
