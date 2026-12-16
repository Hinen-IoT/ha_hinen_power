"""Tests for Hinen Power config entry setup."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from aiohttp import ClientError, ClientResponseError
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
)
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hinen_power import (
    async_setup_entry,
    async_unload_entry,
    delete_devices,
)
from custom_components.hinen_power.const import DOMAIN


def _entry() -> MockConfigEntry:
    """Return a new-format config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="account_1",
        data={
            "token": {
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "host": "https://example.test",
                "region_code": "CN",
            }
        },
    )


async def test_setup_entry_success(hass) -> None:
    """A valid entry sets runtime data and forwards platforms."""
    assert await async_setup_component(hass, "http", {})
    entry = _entry()
    entry.add_to_hass(hass)
    coordinator = Mock()
    coordinator.async_config_entry_first_refresh = AsyncMock()
    auth = Mock()
    auth.check_and_refresh_token = AsyncMock()

    with (
        patch(
            "custom_components.hinen_power.async_get_config_entry_implementation",
            AsyncMock(return_value=Mock()),
        ),
        patch("custom_components.hinen_power.OAuth2Session", Mock()),
        patch(
            "custom_components.hinen_power.AsyncConfigEntryAuth",
            return_value=auth,
        ),
        patch(
            "custom_components.hinen_power.HinenDataUpdateCoordinator",
            return_value=coordinator,
        ),
        patch(
            "custom_components.hinen_power.delete_devices",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.hinen_power.async_register_services",
            new=AsyncMock(),
        ),
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            new=AsyncMock(),
        ),
        patch.object(
            hass.http,
            "async_register_static_paths",
            new=AsyncMock(),
        ),
    ):
        assert await async_setup_entry(hass, entry) is True

    assert entry.runtime_data.coordinator is coordinator
    assert entry.runtime_data.auth is auth


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            ClientResponseError(Mock(), (), status=401),
            ConfigEntryAuthFailed,
        ),
        (
            ClientResponseError(Mock(), (), status=500),
            ConfigEntryNotReady,
        ),
        (ClientError("connection failed"), ConfigEntryNotReady),
    ],
)
async def test_setup_entry_auth_errors(hass, error, expected) -> None:
    """Authentication and connection errors map to config entry errors."""
    entry = _entry()
    entry.add_to_hass(hass)
    auth = Mock()
    auth.check_and_refresh_token = AsyncMock(side_effect=error)

    with (
        patch(
            "custom_components.hinen_power.async_get_config_entry_implementation",
            AsyncMock(return_value=Mock()),
        ),
        patch("custom_components.hinen_power.OAuth2Session", Mock()),
        patch(
            "custom_components.hinen_power.AsyncConfigEntryAuth",
            return_value=auth,
        ),
    ):
        with pytest.raises(expected):
            await async_setup_entry(hass, entry)


async def test_unload_entry(hass) -> None:
    """Unload delegates platform unloading."""
    entry = _entry()
    with patch.object(
        hass.config_entries,
        "async_unload_platforms",
        new=AsyncMock(return_value=True),
    ):
        assert await async_unload_entry(hass, entry) is True


async def test_delete_devices_keeps_current_devices(hass) -> None:
    """Devices still present in the account are kept."""
    entry = _entry()
    coordinator = Mock()
    coordinator.account_device_ids = {"device_1"}
    device_registry = Mock()
    device_entry = Mock()
    device_entry.identifiers = {(DOMAIN, "account_1_device_1")}
    device_entry.id = "registry_device"

    with (
        patch(
            "custom_components.hinen_power.dr.async_get",
            return_value=device_registry,
        ),
        patch(
            "custom_components.hinen_power.dr.async_entries_for_config_entry",
            return_value=[device_entry],
        ),
    ):
        await delete_devices(hass, entry, coordinator)

    device_registry.async_update_device.assert_not_called()


async def test_delete_devices_removes_stale_devices(hass) -> None:
    """Devices no longer present in the account are removed."""
    entry = _entry()
    coordinator = Mock()
    coordinator.account_device_ids = {"device_1"}
    device_registry = Mock()
    device_entry = Mock()
    device_entry.identifiers = {(DOMAIN, "account_1_device_2")}
    device_entry.id = "registry_device"

    with (
        patch(
            "custom_components.hinen_power.dr.async_get",
            return_value=device_registry,
        ),
        patch(
            "custom_components.hinen_power.dr.async_entries_for_config_entry",
            return_value=[device_entry],
        ),
    ):
        await delete_devices(hass, entry, coordinator)

    device_registry.async_update_device.assert_called_once_with(
        "registry_device",
        remove_config_entry_id=entry.entry_id,
    )


async def test_delete_devices_ignores_other_integrations(hass) -> None:
    """Devices shared with other integrations are not touched."""
    entry = _entry()
    coordinator = Mock()
    coordinator.account_device_ids = {"device_1"}
    device_registry = Mock()
    device_entry = Mock()
    device_entry.identifiers = {("other_domain", "account_1_device_2")}
    device_entry.id = "registry_device"

    with (
        patch(
            "custom_components.hinen_power.dr.async_get",
            return_value=device_registry,
        ),
        patch(
            "custom_components.hinen_power.dr.async_entries_for_config_entry",
            return_value=[device_entry],
        ),
    ):
        await delete_devices(hass, entry, coordinator)

    device_registry.async_update_device.assert_not_called()


async def test_legacy_token_requires_reauthentication(hass) -> None:
    """Entries with legacy token credentials require reauthentication."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "token": {
                "client_id": "legacy-client-id",
                "client_secret": "legacy-client-secret",
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "host": "https://example.test",
            }
        },
    )
    entry.add_to_hass(hass)

    with pytest.raises(ConfigEntryAuthFailed):
        await async_setup_entry(hass, entry)
