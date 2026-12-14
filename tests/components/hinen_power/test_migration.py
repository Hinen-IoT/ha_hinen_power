"""Tests for account-based registry migration."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hinen_power import async_migrate_entry
from custom_components.hinen_power.const import DOMAIN


def _legacy_entry(hass, account_id: str | None = "account_1") -> MockConfigEntry:
    """Create a version 1 entry with legacy identifiers."""
    token = {
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "host": "https://example.test",
        "region_code": "CN",
    }
    if account_id is not None:
        token["account_id"] = account_id
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id="device_1",
        data={"token": token},
    )
    entry.add_to_hass(hass)
    return entry


def _add_entity(entity_registry, entry, unique_id: str, name: str):
    """Add a registry entity owned by the entry."""
    return entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        unique_id,
        config_entry=entry,
        suggested_object_id=name,
    )


def _add_device(device_registry, entry, identifier: str):
    """Add a registry device owned by the entry."""
    return device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, identifier)},
    )


async def test_migrates_entry_entities_and_devices(
    hass, entity_registry, device_registry
) -> None:
    """Legacy identifiers are migrated to account-based identifiers."""
    entry = _legacy_entry(hass)
    entity = _add_entity(
        entity_registry,
        entry,
        f"{entry.entry_id}_device_1_status",
        "migration_status",
    )
    device = _add_device(device_registry, entry, f"{entry.entry_id}_device_1")

    assert await async_migrate_entry(hass, entry) is True

    assert entry.version == 2
    assert entry.unique_id == "account_1"
    migrated_entity = entity_registry.async_get(entity.entity_id)
    assert migrated_entity.unique_id == "account_1_device_1_status"
    migrated_device = device_registry.async_get(device.id)
    assert (DOMAIN, "account_1_device_1") in migrated_device.identifiers
    assert (DOMAIN, f"{entry.entry_id}_device_1") not in migrated_device.identifiers


async def test_migration_is_idempotent(hass, entity_registry) -> None:
    """Already migrated entries are left unchanged."""
    entry = _legacy_entry(hass)
    entity = _add_entity(
        entity_registry,
        entry,
        "account_1_device_1_status",
        "migration_already_done",
    )
    hass.config_entries.async_update_entry(entry, version=2)

    assert await async_migrate_entry(hass, entry) is True
    assert entity_registry.async_get(entity.entity_id).unique_id == (
        "account_1_device_1_status"
    )


async def test_migration_requires_account_id(hass) -> None:
    """Missing account IDs fail safely."""
    entry = _legacy_entry(hass, account_id=None)
    assert await async_migrate_entry(hass, entry) is False
    assert entry.version == 1


@pytest.mark.parametrize("conflict_field", ["token", "unique_id"])
async def test_migration_rejects_account_conflict(hass, conflict_field: str) -> None:
    """Another entry using the same account blocks migration."""
    entry = _legacy_entry(hass)
    if conflict_field == "token":
        other = MockConfigEntry(
            domain=DOMAIN,
            data={"token": {"account_id": "account_1"}},
        )
    else:
        other = MockConfigEntry(domain=DOMAIN, unique_id="account_1")
    other.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is False
    assert entry.version == 1


async def test_migration_rejects_entity_conflict(hass, entity_registry) -> None:
    """An existing target entity unique_id blocks migration."""
    entry = _legacy_entry(hass)
    old_entity = _add_entity(
        entity_registry,
        entry,
        f"{entry.entry_id}_device_1_status",
        "migration_old_status",
    )
    other = MockConfigEntry(domain=DOMAIN)
    other.add_to_hass(hass)
    _add_entity(
        entity_registry,
        other,
        "account_1_device_1_status",
        "migration_conflict_status",
    )

    assert await async_migrate_entry(hass, entry) is False
    assert entity_registry.async_get(old_entity.entity_id).unique_id == (
        f"{entry.entry_id}_device_1_status"
    )


async def test_migration_rejects_device_conflict(hass, device_registry) -> None:
    """An existing target device identifier blocks migration."""
    entry = _legacy_entry(hass)
    old_device = _add_device(device_registry, entry, f"{entry.entry_id}_device_1")
    other = MockConfigEntry(domain=DOMAIN)
    other.add_to_hass(hass)
    _add_device(device_registry, other, "account_1_device_1")

    assert await async_migrate_entry(hass, entry) is False
    assert (DOMAIN, f"{entry.entry_id}_device_1") in (
        device_registry.async_get(old_device.id).identifiers
    )


async def test_migration_skips_unrelated_identifiers(
    hass, entity_registry, device_registry
) -> None:
    """Unrelated entity/device identifiers are ignored."""
    entry = _legacy_entry(hass)
    entity = _add_entity(
        entity_registry, entry, "other_prefix_status", "migration_other_status"
    )
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("other_domain", "other_identifier")},
    )

    assert await async_migrate_entry(hass, entry) is True
    assert entity_registry.async_get(entity.entity_id).unique_id == (
        "other_prefix_status"
    )
    assert ("other_domain", "other_identifier") in (
        device_registry.async_get(device.id).identifiers
    )
