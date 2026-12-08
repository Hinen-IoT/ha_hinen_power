"""Tests for Hinen Power services."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from hinen_open_api.exceptions import HinenBackendError, UnauthorizedError

from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
)

from custom_components.hinen_power.const import (
    CD_PERIOD_TIMES2,
    CD_PERIOD_WEEK_SUPPORT,
    DOMAIN,
    PERIOD_AC_ENABLE,
    PERIOD_ENABLE,
    PERIOD_POWER,
    PERIOD_SOC,
    PERIOD_START_TIME,
    PERIOD_TIME_END,
    PERIOD_TIME_RATE,
    PERIOD_TIME_START,
    PERIOD_TIME_STOP_SOC,
    PERIOD_WEEK_ENABLE,
    POWER_PROTECTION_MODE_TIME_PERIOD,
    SERVICE_SET_PERIOD_TIMES2,
    SERVICE_SET_POWER_PROTECTION_MODE_TIME_PERIOD,
)
from custom_components.hinen_power.coordinator import HinenPowerRuntimeData
from custom_components.hinen_power.services import (
    _find_runtime_data_for_device,
    _handle_set_period_times2,
    _handle_set_power_protection_mode_time_period,
    _parse_week_enable,
    _periods_have_overlap,
    _validate_periods,
    _validate_power_protection_periods,
    _write_periods_and_broadcast,
    async_register_services,
)

PERIOD_SPECS = {
    PERIOD_TIME_RATE: {"min": 0, "max": 100},
    PERIOD_TIME_STOP_SOC: {"min": 10, "max": 100},
}


def _period(**overrides):
    """Return a valid period."""
    period = {
        PERIOD_ENABLE: 1,
        PERIOD_WEEK_ENABLE: "1,1,1,1,1,1,1",
        PERIOD_TIME_START: 100,
        PERIOD_TIME_END: 200,
        PERIOD_TIME_RATE: 50,
        PERIOD_TIME_STOP_SOC: 50,
    }
    period.update(overrides)
    return period


def _runtime_data(device_data: dict, *, hinen_open=None):
    """Return runtime data backed by mocks."""
    coordinator = Mock()
    coordinator.data = {"device_1": device_data}
    coordinator.async_set_updated_data = Mock()
    auth = AsyncMock()
    auth.get_resource = AsyncMock(return_value=hinen_open or AsyncMock())
    return HinenPowerRuntimeData(coordinator=coordinator, auth=auth)


def test_parse_week_enable() -> None:
    """Week enable parsing validates format and range."""
    assert _parse_week_enable("") == []
    assert _parse_week_enable("1,0,1,1,1,0,0") == [1, 0, 1, 1, 1, 0, 0]

    with pytest.raises(ServiceValidationError) as exc:
        _parse_week_enable("x,0,1,1,1,0,0")
    assert exc.value.translation_key == "invalid_week_enable"

    with pytest.raises(ServiceValidationError):
        _parse_week_enable("1,0,1")

    with pytest.raises(ServiceValidationError):
        _parse_week_enable("1,0,1,1,1,0,2")


def test_period_overlap_cross_midnight() -> None:
    """Overlap detection handles periods crossing midnight."""
    assert _periods_have_overlap(100, 200, 150, 250)
    assert _periods_have_overlap(1400, 100, 1350, 1450)
    assert not _periods_have_overlap(100, 200, 300, 400)
    assert not _periods_have_overlap(100, 200, 1400, 100)


def test_validate_periods_success_and_disabled() -> None:
    """Disabled periods are skipped and valid periods pass."""
    _validate_periods([_period(**{PERIOD_ENABLE: 0})], True, {})
    _validate_periods([_period()], True, PERIOD_SPECS)
    _validate_periods(
        [
            _period(),
            _period(**{PERIOD_TIME_START: 300, PERIOD_TIME_END: 400}),
        ],
        True,
        PERIOD_SPECS,
    )


def test_validate_periods_specs_required() -> None:
    """Device specs are required for enabled periods."""
    with pytest.raises(ServiceValidationError) as exc:
        _validate_periods([_period()], True, {})
    assert exc.value.translation_key == "period_specs_unavailable"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({PERIOD_TIME_RATE: 101}, "period_rate_out_of_range"),
        ({PERIOD_TIME_STOP_SOC: 101}, "period_soc_out_of_range"),
        ({PERIOD_TIME_START: 200, PERIOD_TIME_END: 200}, "period_start_after_end"),
    ],
)
def test_validate_periods_invalid_values(overrides, reason) -> None:
    """Out-of-range and reversed periods are rejected."""
    with pytest.raises(ServiceValidationError) as exc:
        _validate_periods([_period(**overrides)], True, PERIOD_SPECS)
    assert exc.value.translation_key == reason


def test_validate_periods_overlap() -> None:
    """Overlaps on shared weekdays are rejected."""
    periods = [
        _period(),
        _period(**{PERIOD_TIME_START: 150, PERIOD_TIME_END: 250}),
    ]
    with pytest.raises(ServiceValidationError) as exc:
        _validate_periods(periods, True, PERIOD_SPECS)
    assert exc.value.translation_key == "period_overlap"


def test_validate_periods_overlap_without_shared_weekdays() -> None:
    """Time overlaps without shared weekdays are allowed."""
    periods = [
        _period(**{PERIOD_WEEK_ENABLE: "1,0,0,0,0,0,0"}),
        _period(
            **{
                PERIOD_WEEK_ENABLE: "0,1,0,0,0,0,0",
                PERIOD_TIME_START: 150,
                PERIOD_TIME_END: 250,
            }
        ),
    ]
    _validate_periods(periods, True, PERIOD_SPECS)


def test_validate_periods_overlap_without_week_support() -> None:
    """Without week support, overlapping times always conflict."""
    periods = [
        _period(),
        _period(**{PERIOD_TIME_START: 150, PERIOD_TIME_END: 250}),
    ]
    with pytest.raises(ServiceValidationError):
        _validate_periods(periods, False, PERIOD_SPECS)


def test_validate_power_protection_periods() -> None:
    """Power protection validation checks specs, SOC and power."""
    specs = {
        PERIOD_SOC: {"min": 10, "max": 100},
        PERIOD_POWER: {"min": 0, "max": 5000},
    }
    _validate_power_protection_periods(
        [{PERIOD_SOC: 50, PERIOD_POWER: 1000}], specs
    )

    with pytest.raises(ServiceValidationError) as exc:
        _validate_power_protection_periods([], {})
    assert exc.value.translation_key == "power_protection_specs_unavailable"

    with pytest.raises(ServiceValidationError) as exc:
        _validate_power_protection_periods(
            [{PERIOD_SOC: 101, PERIOD_POWER: 1000}], specs
        )
    assert exc.value.translation_key == "power_protection_soc_out_of_range"

    with pytest.raises(ServiceValidationError) as exc:
        _validate_power_protection_periods(
            [{PERIOD_SOC: 50, PERIOD_POWER: 6000}], specs
        )
    assert exc.value.translation_key == "power_protection_power_out_of_range"


def test_find_runtime_data_for_device(hass) -> None:
    """Runtime data is found by device or raises a validation error."""
    runtime_data = _runtime_data({})
    entry = Mock()
    entry.runtime_data = runtime_data
    with patch.object(hass.config_entries, "async_entries", return_value=[entry]):
        assert _find_runtime_data_for_device(hass, "device_1") is runtime_data

        with pytest.raises(ServiceValidationError) as exc:
            _find_runtime_data_for_device(hass, "missing")
    assert exc.value.translation_key == "device_not_found"


async def test_write_periods_and_broadcast_success() -> None:
    """Successful writes update the coordinator data."""
    hinen_open = AsyncMock()
    runtime_data = _runtime_data(
        {
            CD_PERIOD_TIMES2: {
                "value": [],
                "specs": {"existing": True},
            }
        },
        hinen_open=hinen_open,
    )

    await _write_periods_and_broadcast(
        runtime_data,
        "device_1",
        [{"x": 1}],
        CD_PERIOD_TIMES2,
        "set_period_failed",
        "period config",
    )

    hinen_open.set_property.assert_awaited_once()
    updated_data = runtime_data.coordinator.async_set_updated_data.call_args.args[0]
    assert updated_data["device_1"][CD_PERIOD_TIMES2] == {
        "value": [{"x": 1}],
        "specs": {"existing": True},
    }


@pytest.mark.parametrize(
    "error",
    [
        UnauthorizedError("unauthorized"),
        HinenBackendError("backend"),
        RuntimeError("unexpected"),
    ],
)
async def test_write_periods_and_broadcast_errors(error) -> None:
    """Write errors are translated into HomeAssistantError."""
    hinen_open = AsyncMock()
    hinen_open.set_property = AsyncMock(side_effect=error)
    runtime_data = _runtime_data({}, hinen_open=hinen_open)

    with pytest.raises(HomeAssistantError) as exc:
        await _write_periods_and_broadcast(
            runtime_data,
            "device_1",
            [],
            CD_PERIOD_TIMES2,
            "set_period_failed",
            "period config",
        )

    assert exc.value.translation_key == "set_period_failed"


async def test_handle_set_period_times2(hass) -> None:
    """Period service validates and writes periods."""
    runtime_data = _runtime_data(
        {
            CD_PERIOD_WEEK_SUPPORT: {"value": 0, "specs": None},
            CD_PERIOD_TIMES2: {
                "value": [],
                "specs": {
                    "specs": [
                        {
                            "identifier": PERIOD_TIME_RATE,
                            "specs": {"min": 0, "max": 100},
                        },
                        {
                            "identifier": PERIOD_TIME_STOP_SOC,
                            "specs": {"min": 10, "max": 100},
                        },
                    ]
                },
            },
        }
    )
    call = SimpleNamespace(
        hass=hass,
        data={"device_id": "device_1", "periods": [_period()]},
    )

    with (
        patch(
            "custom_components.hinen_power.services._find_runtime_data_for_device",
            return_value=runtime_data,
        ),
        patch(
            "custom_components.hinen_power.services._write_periods_and_broadcast",
            new=AsyncMock(),
        ) as write_mock,
    ):
        await _handle_set_period_times2(call)

    periods = write_mock.await_args.args[2]
    assert periods[0][PERIOD_WEEK_ENABLE] == "1,1,1,1,1,1,1"


async def test_handle_set_power_protection(hass) -> None:
    """Power protection service validates and writes periods."""
    runtime_data = _runtime_data(
        {
            POWER_PROTECTION_MODE_TIME_PERIOD: {
                "value": [],
                "specs": {
                    "specs": [
                        {
                            "identifier": PERIOD_SOC,
                            "specs": {"min": 10, "max": 100},
                        },
                        {
                            "identifier": PERIOD_POWER,
                            "specs": {"min": 0, "max": 5000},
                        },
                    ]
                },
            }
        }
    )
    call = SimpleNamespace(
        hass=hass,
        data={
            "device_id": "device_1",
            "periods": [
                {
                    PERIOD_SOC: 50,
                    PERIOD_AC_ENABLE: 1,
                    PERIOD_START_TIME: 100,
                    PERIOD_POWER: 1000,
                }
            ],
        },
    )

    with (
        patch(
            "custom_components.hinen_power.services._find_runtime_data_for_device",
            return_value=runtime_data,
        ),
        patch(
            "custom_components.hinen_power.services._write_periods_and_broadcast",
            new=AsyncMock(),
        ) as write_mock,
    ):
        await _handle_set_power_protection_mode_time_period(call)

    write_mock.assert_awaited_once()


async def test_register_services_is_idempotent(hass) -> None:
    """Services are registered once."""
    await async_register_services(hass)
    await async_register_services(hass)

    assert hass.services.has_service(DOMAIN, SERVICE_SET_PERIOD_TIMES2)
    assert hass.services.has_service(
        DOMAIN, SERVICE_SET_POWER_PROTECTION_MODE_TIME_PERIOD
    )
