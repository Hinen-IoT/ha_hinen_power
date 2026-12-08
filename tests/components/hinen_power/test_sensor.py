"""Tests for Hinen Power sensor enum handling."""

import pytest
from hinen_open_api.enum import DeviceAlertStatus, DeviceStatus

from homeassistant.components.sensor import SensorDeviceClass

from custom_components.hinen_power.const import ATTR_ALERT_STATUS, ATTR_STATUS
from custom_components.hinen_power.sensor import (
    REPORTED_OPTIONS,
    SENSOR_TYPES,
    _enum_value,
)


def test_reported_options_exclude_unknown() -> None:
    """Unknown is represented by None, not by an enum option."""
    assert "unknown" not in REPORTED_OPTIONS[DeviceStatus]
    assert "unknown" not in REPORTED_OPTIONS[DeviceAlertStatus]


def test_enum_value_converts_known_values() -> None:
    """Known enum values are returned as lowercase states."""
    assert _enum_value(DeviceStatus, DeviceStatus.NORMAL.value) == "normal"
    assert _enum_value(DeviceStatus, DeviceStatus.OFF.value) == "off"
    assert _enum_value(DeviceAlertStatus, DeviceAlertStatus.ALARM.value) == "alarm"


@pytest.mark.parametrize("value", [None, -1, 999])
def test_enum_value_returns_none_for_unknown(value) -> None:
    """Unknown enum values return None."""
    assert _enum_value(DeviceStatus, value) is None


def test_status_sensors_are_enum_sensors() -> None:
    """Status and alert sensors declare enum metadata."""
    descriptions = {description.key: description for description in SENSOR_TYPES}

    assert descriptions[ATTR_STATUS].device_class is SensorDeviceClass.ENUM
    assert descriptions[ATTR_STATUS].options == REPORTED_OPTIONS[DeviceStatus]

    assert descriptions[ATTR_ALERT_STATUS].device_class is SensorDeviceClass.ENUM
    assert (
        descriptions[ATTR_ALERT_STATUS].options
        == REPORTED_OPTIONS[DeviceAlertStatus]
    )
