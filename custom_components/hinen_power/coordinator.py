"""DataUpdateCoordinator for the Hinen integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from hinen_open_api.exceptions import HinenBackendError, UnauthorizedError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .auth_config import AsyncConfigEntryAuth
from .const import (
    ATTR_ALERT_STATUS,
    ATTR_DEVICE_NAME,
    ATTR_SERIAL_NUMBER,
    ATTR_STATUS,
    CONF_DEVICES,
    DOMAIN,
    LOGGER,
    PROPERTIES,
)


class HinenDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """A Hinen Data Update Coordinator."""

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry, auth: AsyncConfigEntryAuth
    ) -> None:
        """Initialize the Hinen data coordinator."""
        self._auth = auth
        self.account_device_ids: set[str] = set()
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=1),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from Hinen."""
        hinen_open = await self._auth.get_resource()
        res = {}
        failed_devices = {}
        try:
            device_infos = [
                device_info async for device_info in hinen_open.get_device_infos()
            ]
        except UnauthorizedError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
            ) from err
        except HinenBackendError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
            ) from err

        self.account_device_ids = {str(device_info.id) for device_info in device_infos}

        selected_devices = {
            str(device_id)
            for device_id in self.config_entry.options.get(CONF_DEVICES, [])
        }
        filtered_device_infos = [
            device_info
            for device_info in device_infos
            if not selected_devices or str(device_info.id) in selected_devices
        ]

        for device_info in filtered_device_infos:
            device_id = device_info.id
            try:
                async for device_detail in hinen_open.get_device_detail(device_id):
                    properties = {
                        prop.identifier: prop for prop in device_detail.properties
                    }
                    device_data = {
                        ATTR_ID: device_detail.id,
                        ATTR_SERIAL_NUMBER: device_detail.serial_number,
                        ATTR_DEVICE_NAME: device_detail.device_name,
                        ATTR_STATUS: device_detail.status,
                        ATTR_ALERT_STATUS: device_detail.alert_status,
                    }
                    for key, identifier in PROPERTIES.items():
                        prop = properties.get(identifier)
                        if prop is not None:
                            device_data[key] = {
                                "value": prop.value,
                                "specs": prop.specs,
                            }
                    res[device_detail.id] = device_data
            except UnauthorizedError as err:
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN,
                    translation_key="auth_failed",
                ) from err
            except HinenBackendError as err:
                failed_devices[device_id] = str(err)

        if failed_devices:
            LOGGER.warning("Failed to update devices: %s", failed_devices)
        if filtered_device_infos and not res:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
            )
        return res


@dataclass
class HinenPowerRuntimeData:
    """Hinen Power runtime data."""

    coordinator: HinenDataUpdateCoordinator
    auth: AsyncConfigEntryAuth
