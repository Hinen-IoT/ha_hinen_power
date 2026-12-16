"""Tests for the Hinen Power coordinator."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from hinen_open_api.exceptions import HinenBackendError, UnauthorizedError
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hinen_power.const import (
    BATTERY_POWER,
    CONF_DEVICES,
    DOMAIN,
    GENERATION_POWER,
)
from custom_components.hinen_power.coordinator import HinenDataUpdateCoordinator


def _device_detail(
    device_id: str, properties: list[SimpleNamespace] | None = None
) -> SimpleNamespace:
    """Return a minimal Hinen device detail."""
    return SimpleNamespace(
        id=device_id,
        serial_number=f"SN_{device_id}",
        device_name=f"Device {device_id}",
        status=1,
        alert_status=0,
        properties=properties or [],
    )


class MockHinen:
    """Mock Hinen client resource."""

    def __init__(
        self,
        device_ids: list[str],
        *,
        info_error: Exception | None = None,
        detail_errors: dict[str, Exception] | None = None,
        properties: dict[str, list[SimpleNamespace]] | None = None,
    ) -> None:
        """Initialize the mock client."""
        self._device_ids = device_ids
        self._info_error = info_error
        self._detail_errors = detail_errors or {}
        self._properties = properties or {}

    async def get_device_infos(self):
        """Yield device infos."""
        if self._info_error is not None:
            raise self._info_error
        for device_id in self._device_ids:
            yield SimpleNamespace(id=device_id)

    async def get_device_detail(self, device_id: str):
        """Yield one device detail or raise its configured error."""
        if error := self._detail_errors.get(device_id):
            raise error
        yield _device_detail(device_id, self._properties.get(device_id))


def _coordinator(
    hass, resource: MockHinen, options: dict | None = None
) -> HinenDataUpdateCoordinator:
    """Create a coordinator backed by a mock Hinen resource."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options or {})
    entry.add_to_hass(hass)
    auth = AsyncMock()
    auth.get_resource = AsyncMock(return_value=resource)
    return HinenDataUpdateCoordinator(hass, entry, auth)


async def test_fetches_all_devices(hass) -> None:
    """The coordinator fetches every device from the account."""
    coordinator = _coordinator(hass, MockHinen(["device_1", "device_2"]))

    result = await coordinator._async_update_data()

    assert set(result) == {"device_1", "device_2"}
    assert result["device_1"]["device_name"] == "Device device_1"
    assert coordinator.account_device_ids == {"device_1", "device_2"}


async def test_only_reported_properties_are_stored(hass) -> None:
    """Properties not reported by the device are omitted from coordinator data."""
    property_stub = SimpleNamespace(
        identifier="GenerationPower", value=123, specs={"unit": "W"}
    )
    coordinator = _coordinator(
        hass,
        MockHinen(
            ["device_1", "device_2"],
            properties={"device_1": [property_stub]},
        ),
    )

    result = await coordinator._async_update_data()

    assert result["device_1"][GENERATION_POWER] == {
        "value": 123,
        "specs": {"unit": "W"},
    }
    assert BATTERY_POWER not in result["device_1"]
    assert GENERATION_POWER not in result["device_2"]


async def test_only_selected_devices_are_fetched(hass) -> None:
    """Only devices selected in options are fetched."""
    coordinator = _coordinator(
        hass,
        MockHinen(["device_1", "device_2"]),
        options={CONF_DEVICES: ["device_2"]},
    )

    result = await coordinator._async_update_data()

    assert set(result) == {"device_2"}
    assert coordinator.account_device_ids == {"device_1", "device_2"}


async def test_selection_without_matching_devices_returns_empty(hass) -> None:
    """A selection with no matching account devices is not an update failure."""
    coordinator = _coordinator(
        hass,
        MockHinen(["device_1"]),
        options={CONF_DEVICES: ["missing"]},
    )

    assert await coordinator._async_update_data() == {}


async def test_partial_device_failure_keeps_successful_devices(hass) -> None:
    """One failing device does not discard other devices."""
    coordinator = _coordinator(
        hass,
        MockHinen(
            ["device_1", "device_2"],
            detail_errors={"device_2": HinenBackendError("backend failure")},
        ),
    )

    result = await coordinator._async_update_data()

    assert set(result) == {"device_1"}


async def test_all_device_failures_raise_update_failed(hass) -> None:
    """All device failures fail the coordinator update."""
    coordinator = _coordinator(
        hass,
        MockHinen(
            ["device_1", "device_2"],
            detail_errors={
                "device_1": HinenBackendError("backend failure 1"),
                "device_2": HinenBackendError("backend failure 2"),
            },
        ),
    )

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_device_list_backend_error_raises_update_failed(hass) -> None:
    """A device list backend error fails the coordinator update."""
    coordinator = _coordinator(
        hass,
        MockHinen([], info_error=HinenBackendError("backend failure")),
    )

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_unauthorized_device_list_raises_auth_failed(hass) -> None:
    """An unauthorized device list request triggers reauthentication."""
    coordinator = _coordinator(
        hass,
        MockHinen([], info_error=UnauthorizedError("unauthorized")),
    )

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_unauthorized_device_detail_raises_auth_failed(hass) -> None:
    """An unauthorized device detail triggers reauthentication."""
    coordinator = _coordinator(
        hass,
        MockHinen(
            ["device_1"],
            detail_errors={"device_1": UnauthorizedError("unauthorized")},
        ),
    )

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_no_devices_returns_empty_data(hass) -> None:
    """No devices produces an empty coordinator result."""
    coordinator = _coordinator(hass, MockHinen([]))

    assert await coordinator._async_update_data() == {}
