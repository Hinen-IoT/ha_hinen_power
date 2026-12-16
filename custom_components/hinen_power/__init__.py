"""Support for Hinen Power integration."""

from __future__ import annotations

import logging

from aiohttp.client_exceptions import ClientError, ClientResponseError
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.config_entry_oauth2_flow import (
    OAuth2Session,
    async_get_config_entry_implementation,
)

from .auth_config import AsyncConfigEntryAuth
from .const import ATTR_ACCOUNT_ID, DOMAIN
from .coordinator import HinenDataUpdateCoordinator, HinenPowerRuntimeData
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.NUMBER, Platform.SELECT, Platform.SENSOR]


def _get_account_id(entry: ConfigEntry) -> str:
    """Return the account ID stored in the config entry token."""
    return str(entry.data.get(CONF_TOKEN, {}).get(ATTR_ACCOUNT_ID) or "")


def _has_account_id_conflict(
    hass: HomeAssistant, entry: ConfigEntry, account_id: str
) -> bool:
    """Return whether another entry already uses the account ID."""
    for other_entry in hass.config_entries.async_entries(DOMAIN):
        if other_entry.entry_id == entry.entry_id:
            continue
        if (
            _get_account_id(other_entry) == account_id
            or other_entry.unique_id == account_id
        ):
            return True
    return False


def _collect_entity_updates(
    entity_registry: er.EntityRegistry,
    entry: ConfigEntry,
    account_id: str,
) -> list[tuple[str, str]] | None:
    """Collect entity unique_id updates, or return None on conflict."""
    old_prefix = f"{entry.entry_id}_"
    new_prefix = f"{account_id}_"
    updates: list[tuple[str, str]] = []
    for entity_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        if not entity_entry.unique_id.startswith(old_prefix):
            continue
        new_unique_id = f"{new_prefix}{entity_entry.unique_id[len(old_prefix) :]}"
        existing_entity_id = entity_registry.async_get_entity_id(
            entity_entry.domain, entity_entry.platform, new_unique_id
        )
        if (
            existing_entity_id is not None
            and existing_entity_id != entity_entry.entity_id
        ):
            return None
        updates.append((entity_entry.entity_id, new_unique_id))
    return updates


def _collect_device_updates(
    device_registry: dr.DeviceRegistry,
    entry: ConfigEntry,
    account_id: str,
) -> list[tuple[str, set[tuple[str, str]]]] | None:
    """Collect device identifier updates, or return None on conflict."""
    old_prefix = f"{entry.entry_id}_"
    new_prefix = f"{account_id}_"
    updates: list[tuple[str, set[tuple[str, str]]]] = []
    for device_entry in dr.async_entries_for_config_entry(
        device_registry, entry.entry_id
    ):
        new_identifiers = set()
        changed = False
        for domain, identifier in device_entry.identifiers:
            if domain == DOMAIN and identifier.startswith(old_prefix):
                new_identifiers.add(
                    (DOMAIN, f"{new_prefix}{identifier[len(old_prefix) :]}")
                )
                changed = True
            else:
                new_identifiers.add((domain, identifier))
        if not changed:
            continue
        for identifier in new_identifiers:
            existing_device = device_registry.async_get_device(identifiers={identifier})
            if existing_device is not None and existing_device.id != device_entry.id:
                return None
        updates.append((device_entry.id, new_identifiers))
    return updates


def _apply_entity_updates(
    entity_registry: er.EntityRegistry,
    updates: list[tuple[str, str]],
) -> None:
    """Apply entity unique_id updates."""
    for entity_id, new_unique_id in updates:
        entity_registry.async_update_entity(entity_id, new_unique_id=new_unique_id)


def _apply_device_updates(
    device_registry: dr.DeviceRegistry,
    updates: list[tuple[str, set[tuple[str, str]]]],
) -> None:
    """Apply device identifier updates."""
    for device_id, new_identifiers in updates:
        device_registry.async_update_device(device_id, new_identifiers=new_identifiers)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate config entry, entities and devices to account-based identifiers."""
    if entry.version >= 2:
        return True

    account_id = _get_account_id(entry)
    if not account_id:
        _LOGGER.error("Cannot migrate entry %s: missing account_id", entry.entry_id)
        return False

    if _has_account_id_conflict(hass, entry, account_id):
        _LOGGER.error("Cannot migrate entry %s: account_id conflict", entry.entry_id)
        return False

    entity_registry = er.async_get(hass)
    device_registry = dr.async_get(hass)
    entity_updates = _collect_entity_updates(entity_registry, entry, account_id)
    if entity_updates is None:
        _LOGGER.error(
            "Cannot migrate entry %s: entity unique_id conflict",
            entry.entry_id,
        )
        return False

    device_updates = _collect_device_updates(device_registry, entry, account_id)
    if device_updates is None:
        _LOGGER.error(
            "Cannot migrate entry %s: device identifier conflict",
            entry.entry_id,
        )
        return False

    _apply_entity_updates(entity_registry, entity_updates)
    _apply_device_updates(device_registry, device_updates)
    hass.config_entries.async_update_entry(
        entry,
        unique_id=account_id,
        version=2,
    )
    _LOGGER.info("Migrated entry %s to account-based identifiers", entry.entry_id)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the Hinen Auth component."""
    token = entry.data["token"]
    if "client_id" in token or "client_secret" in token:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="auth_failed",
        )

    implementation = await async_get_config_entry_implementation(hass, entry)
    session = OAuth2Session(hass, entry, implementation)
    auth = AsyncConfigEntryAuth(hass, session)
    try:
        await auth.check_and_refresh_token()
    except ClientResponseError as err:
        if 400 <= err.status < 500:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
            ) from err
        raise ConfigEntryNotReady from err
    except ClientError as err:
        raise ConfigEntryNotReady from err
    coordinator = HinenDataUpdateCoordinator(hass, entry, auth)

    await coordinator.async_config_entry_first_refresh()

    await delete_devices(hass, entry, coordinator)

    entry.runtime_data = HinenPowerRuntimeData(
        coordinator=coordinator,
        auth=auth,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register services (only once across the whole hass instance)
    await async_register_services(hass)

    # Register static path (for www/ custom cards)
    www_path = hass.config.path("custom_components", DOMAIN, "www")
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                url_path=f"/{DOMAIN}/static",
                path=www_path,
                cache_headers=False,
            )
        ]
    )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def delete_devices(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: HinenDataUpdateCoordinator
) -> None:
    """Remove devices no longer present in the Hinen account."""
    account_id = str(entry.unique_id or "")
    if not account_id or not coordinator.account_device_ids:
        return
    expected_identifiers = {
        (DOMAIN, f"{account_id}_{device_id}")
        for device_id in coordinator.account_device_ids
    }
    device_registry = dr.async_get(hass)
    dev_entries = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    for dev_entry in dev_entries:
        if not any(domain == DOMAIN for domain, _ in dev_entry.identifiers):
            continue
        if dev_entry.identifiers & expected_identifiers:
            continue
        device_registry.async_update_device(
            dev_entry.id, remove_config_entry_id=entry.entry_id
        )
