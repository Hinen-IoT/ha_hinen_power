"""Tests for Hinen Power entities."""

from enum import Enum
from unittest.mock import AsyncMock, Mock, patch

import pytest
from hinen_open_api.models import SpecsDefinition

from homeassistant.exceptions import ServiceValidationError

import custom_components.hinen_power.number as number_module
import custom_components.hinen_power.select as select_module
import custom_components.hinen_power.sensor as sensor_module

from custom_components.hinen_power.const import (
    BAT_CHG_MAX_SOC,
    BAT_SETTABLE_MIN_SOC_LEVEL,
    CD_PERIOD_TIMES2,
    CD_PERIOD_WEEK_SUPPORT,
    CHARGE_STOP_SOC,
    GRID_FIRST_STOP_SOC,
    LOAD_FIRST_STOP_SOC,
    POWER_PROTECTION_MODE_TIME_PERIOD,
    VPP_TYPE,
    WORK_MODE_BATTERY_PRIORITY,
    WORK_MODE_CUSTOM,
    WORK_MODE_SETTING,
)
from custom_components.hinen_power.number import HinenNumber, NUMBER_TYPES
from custom_components.hinen_power.select import HinenWorkModeSelect, SELECT_TYPES
from custom_components.hinen_power.sensor import (
    HinenPeriodHelperSensor,
    HinenPowerProtectionHelperSensor,
    HinenSensor,
    PERIOD_HELPER_TYPE,
    POWER_PROTECTION_HELPER_TYPE,
    SENSOR_TYPES,
)

DEVICE_ID = "device_1"


def _coordinator(data: dict) -> Mock:
    """Return a minimal coordinator mock."""
    coordinator = Mock()
    coordinator.data = data
    coordinator.last_update_success = True
    coordinator.config_entry = Mock(entry_id="entry_id", unique_id="entry_id")
    return coordinator


def _description(key: str):
    """Return a sensor description by key."""
    return next(
        description for description in SENSOR_TYPES if description.key == key
    )


def test_device_entity_availability() -> None:
    """Availability follows coordinator state and device presence."""
    data = {DEVICE_ID: {"device_name": "Device", "serial_number": "SN1"}}
    coordinator = _coordinator(data)
    sensor = HinenSensor(
        coordinator,
        AsyncMock(),
        _description("status"),
        DEVICE_ID,
    )

    assert sensor.available is True
    assert sensor.device_info["serial_number"] == "SN1"

    coordinator.data = {}
    assert sensor.available is False


def test_sensor_native_values() -> None:
    """Sensor descriptions resolve enum and VPP values."""
    data = {
        DEVICE_ID: {
            "status": 1,
            "alert_status": 2,
            VPP_TYPE: {
                "value": 8,
                "specs": {"enumList": [{"value": 8, "text": "New VPP"}]},
            },
        }
    }
    coordinator = _coordinator(data)

    status = HinenSensor(coordinator, AsyncMock(), _description("status"), DEVICE_ID)
    alert = HinenSensor(
        coordinator, AsyncMock(), _description("alert_status"), DEVICE_ID
    )
    vpp = HinenSensor(coordinator, AsyncMock(), _description(VPP_TYPE), DEVICE_ID)

    assert status.native_value == "normal"
    assert alert.native_value == "error"
    assert vpp.native_value == "New VPP"


def test_period_helper_sensor_attributes() -> None:
    """Period helper exposes week support and field specs."""
    data = {
        DEVICE_ID: {
            CD_PERIOD_TIMES2: {
                "value": [{"periodEnable": 1}],
                "specs": {
                    "specs": [
                        {"identifier": "periodEnable", "specs": {"min": 0, "max": 1}}
                    ]
                },
            },
            CD_PERIOD_WEEK_SUPPORT: {"value": True, "specs": None},
        }
    }
    coordinator = _coordinator(data)
    sensor = HinenPeriodHelperSensor(
        coordinator, AsyncMock(), PERIOD_HELPER_TYPE, DEVICE_ID
    )

    assert sensor.native_value == "configured"
    attributes = sensor.extra_state_attributes
    assert attributes["cd_period_times2"] == [{"periodEnable": 1}]
    assert attributes["cd_period_week_support"] == 1
    assert attributes["field_specs"]["periodEnable"] == {"min": 0, "max": 1}


def test_power_protection_helper_sensor_attributes() -> None:
    """Power protection helper exposes its configured periods."""
    data = {
        DEVICE_ID: {
            POWER_PROTECTION_MODE_TIME_PERIOD: {
                "value": [{"PeriodSOC": 50}],
                "specs": {
                    "specs": [
                        {"identifier": "PeriodSOC", "specs": {"min": 10, "max": 100}}
                    ]
                },
            }
        }
    }
    coordinator = _coordinator(data)
    sensor = HinenPowerProtectionHelperSensor(
        coordinator, AsyncMock(), POWER_PROTECTION_HELPER_TYPE, DEVICE_ID
    )

    assert sensor.native_value == "configured"
    attributes = sensor.extra_state_attributes
    assert attributes["power_protection_mode_time_period"] == [{"PeriodSOC": 50}]
    assert attributes["field_specs"]["PeriodSOC"] == {"min": 10, "max": 100}


async def test_number_properties_and_set_value() -> None:
    """Numbers expose values, specs and write updates through the API."""
    description = next(
        item for item in NUMBER_TYPES if item.key == LOAD_FIRST_STOP_SOC
    )
    data = {
        DEVICE_ID: {
            LOAD_FIRST_STOP_SOC: {
                "value": 20,
                "specs": SpecsDefinition(min=10, max=100, step=5),
            },
            BAT_CHG_MAX_SOC: {"value": 90, "specs": None},
        }
    }
    coordinator = _coordinator(data)
    hinen_open = AsyncMock()
    entity = HinenNumber(coordinator, hinen_open, description, DEVICE_ID)
    entity.async_write_ha_state = Mock()

    assert entity.native_value == 20
    assert entity.native_min_value == 10
    assert entity.native_max_value == 100
    assert entity.native_step == 1

    await entity.async_set_native_value(50)
    hinen_open.set_property.assert_awaited_once()
    assert data[DEVICE_ID][LOAD_FIRST_STOP_SOC]["value"] == 50


async def test_number_cross_entity_validation() -> None:
    """Discharge minimum cannot exceed charge maximum."""
    description = next(
        item for item in NUMBER_TYPES if item.key == LOAD_FIRST_STOP_SOC
    )
    data = {
        DEVICE_ID: {
            LOAD_FIRST_STOP_SOC: {"value": 20, "specs": None},
            BAT_CHG_MAX_SOC: {"value": 30, "specs": None},
        }
    }
    coordinator = _coordinator(data)
    entity = HinenNumber(coordinator, AsyncMock(), description, DEVICE_ID)

    with pytest.raises(ServiceValidationError) as exc_info:
        await entity.async_set_native_value(40)

    assert exc_info.value.translation_key == "discharge_min_exceeds_charge_max"


async def test_select_options_and_selection() -> None:
    """Select exposes specs options and writes the selected mode."""
    data = {
        DEVICE_ID: {
            WORK_MODE_SETTING: {
                "value": WORK_MODE_CUSTOM,
                "specs": {
                    "enumList": [
                        {"value": WORK_MODE_BATTERY_PRIORITY, "text": "Battery"},
                        {"value": WORK_MODE_CUSTOM, "text": "Custom"},
                        {"value": 16, "text": "New Mode"},
                    ]
                },
            }
        }
    }
    coordinator = _coordinator(data)
    hinen_open = AsyncMock()
    entity = HinenWorkModeSelect(
        coordinator, hinen_open, SELECT_TYPES[0], DEVICE_ID
    )
    entity.async_write_ha_state = Mock()

    assert entity.current_option == "custom_mode"
    assert "new_mode" not in entity.options
    assert "New Mode" in entity.options

    await entity.async_select_option("New Mode")
    hinen_open.set_property.assert_awaited_once()
    assert data[DEVICE_ID][WORK_MODE_SETTING]["value"] == 16

    await entity.async_select_option("missing")
    assert hinen_open.set_property.await_count == 1


def test_select_without_data() -> None:
    """Select returns no option when coordinator data is empty."""
    coordinator = _coordinator({})
    entity = HinenWorkModeSelect(
        coordinator, AsyncMock(), SELECT_TYPES[0], DEVICE_ID
    )
    assert entity.current_option is None


class DummyEnum(Enum):
    """Enum used to test invalid values."""

    ONE = 1


def test_enum_value_handles_invalid_enum_lookup() -> None:
    """Invalid enum lookups are converted to None."""
    assert sensor_module._enum_value(DummyEnum, 2) is None


def test_is_property_available() -> None:
    """Property availability handles missing, dict and scalar values."""
    assert sensor_module._is_property_available({}, "missing") is False
    assert (
        sensor_module._is_property_available({"key": {"value": None}}, "key")
        is False
    )
    assert sensor_module._is_property_available({"key": {"value": 0}}, "key") is True
    assert sensor_module._is_property_available({"key": 0}, "key") is True


async def test_platform_setup_entries(hass) -> None:
    """Platform setup creates entities from coordinator data."""
    data = {
        DEVICE_ID: {
            LOAD_FIRST_STOP_SOC: {"value": 20, "specs": None},
            CHARGE_STOP_SOC: {"value": 20, "specs": None},
            GRID_FIRST_STOP_SOC: {"value": 20, "specs": None},
            BAT_CHG_MAX_SOC: {"value": 80, "specs": None},
            WORK_MODE_SETTING: {"value": WORK_MODE_BATTERY_PRIORITY, "specs": None},
            "status": 1,
            "alert_status": 0,
            CD_PERIOD_TIMES2: {"value": [], "specs": None},
            POWER_PROTECTION_MODE_TIME_PERIOD: {"value": [], "specs": None},
        }
    }
    coordinator = _coordinator(data)
    entry = Mock()
    entry.runtime_data.coordinator = coordinator
    entry.runtime_data.auth.hinen_open = AsyncMock()
    add_entities = Mock()

    await number_module.async_setup_entry(hass, entry, add_entities)
    await select_module.async_setup_entry(hass, entry, add_entities)
    await sensor_module.async_setup_entry(hass, entry, add_entities)

    assert add_entities.call_count == 3


async def test_number_dynamic_limit_and_step() -> None:
    """Number uses dynamic SOC limit and injected specs step."""
    description = next(
        item for item in NUMBER_TYPES if item.key == LOAD_FIRST_STOP_SOC
    )
    data = {
        DEVICE_ID: {
            LOAD_FIRST_STOP_SOC: {"value": 20, "specs": None},
            BAT_SETTABLE_MIN_SOC_LEVEL: {
                "value": 1,
                "specs": {"enumList": [{"value": 1, "text": "5"}]},
            },
        }
    }
    coordinator = _coordinator(data)
    entity = HinenNumber(coordinator, AsyncMock(), description, DEVICE_ID)

    assert entity.native_min_value == 5
    with patch.object(number_module, "_extract_specs", return_value={"step": 5}):
        assert entity.native_step == 5


async def test_number_validation_and_raw_value_update() -> None:
    """Number range checks and raw value writes are covered."""
    load_description = next(
        item for item in NUMBER_TYPES if item.key == LOAD_FIRST_STOP_SOC
    )
    max_description = next(
        item for item in NUMBER_TYPES if item.key == BAT_CHG_MAX_SOC
    )
    charge_description = next(
        item for item in NUMBER_TYPES if item.key == CHARGE_STOP_SOC
    )
    data = {
        DEVICE_ID: {
            LOAD_FIRST_STOP_SOC: {
                "value": 20,
                "specs": SpecsDefinition(min=10, max=100),
            },
            BAT_CHG_MAX_SOC: {"value": 30, "specs": None},
            CHARGE_STOP_SOC: 10,
        }
    }
    coordinator = _coordinator(data)
    hinen_open = AsyncMock()

    load_entity = HinenNumber(coordinator, hinen_open, load_description, DEVICE_ID)
    with pytest.raises(ServiceValidationError) as exc:
        await load_entity.async_set_native_value(5)
    assert exc.value.translation_key == "soc_out_of_spec_range"

    max_entity = HinenNumber(coordinator, hinen_open, max_description, DEVICE_ID)
    with pytest.raises(ServiceValidationError) as exc:
        await max_entity.async_set_native_value(10)
    assert exc.value.translation_key == "discharge_min_exceeds_charge_max"

    charge_entity = HinenNumber(
        coordinator, hinen_open, charge_description, DEVICE_ID
    )
    charge_entity.async_write_ha_state = Mock()
    await charge_entity.async_set_native_value(20)
    assert data[DEVICE_ID][CHARGE_STOP_SOC] == 20


async def test_number_empty_data() -> None:
    """Number returns none without coordinator data."""
    description = next(
        item for item in NUMBER_TYPES if item.key == LOAD_FIRST_STOP_SOC
    )
    entity = HinenNumber(_coordinator({}), AsyncMock(), description, DEVICE_ID)
    assert entity.native_value is None


async def test_select_zero_mode_and_raw_data() -> None:
    """Select maps zero mode and writes raw property data."""
    data = {DEVICE_ID: {WORK_MODE_SETTING: {"value": 0, "specs": None}}}
    coordinator = _coordinator(data)
    entity = HinenWorkModeSelect(
        coordinator, AsyncMock(), SELECT_TYPES[0], DEVICE_ID
    )
    assert entity.current_option == "self_consumption"

    data[DEVICE_ID][WORK_MODE_SETTING] = WORK_MODE_BATTERY_PRIORITY
    entity.async_write_ha_state = Mock()
    await entity.async_select_option("battery_priority")
    assert data[DEVICE_ID][WORK_MODE_SETTING] == {
        "value": WORK_MODE_BATTERY_PRIORITY,
        "specs": None,
    }


def test_select_missing_work_mode() -> None:
    """Select returns none when work mode is absent."""
    entity = HinenWorkModeSelect(
        _coordinator({DEVICE_ID: {}}), AsyncMock(), SELECT_TYPES[0], DEVICE_ID
    )
    assert entity.current_option is None
