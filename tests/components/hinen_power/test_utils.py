"""Tests for Hinen Power utility helpers."""

from custom_components.hinen_power.utils import (
    extract_property_specs,
    extract_property_value,
    get_dynamic_lower_limit,
    resolve_enum_options,
    resolve_enum_percentage_value,
    resolve_enum_value,
)


class ModelWithDump:
    """Object exposing model_dump like a pydantic model."""

    def __init__(self, data: dict) -> None:
        """Initialize the model."""
        self._data = data

    def model_dump(self) -> dict:
        """Return the model data."""
        return self._data


class ModelWithDict:
    """Object exposing dict like a legacy pydantic model."""

    def __init__(self, data: dict) -> None:
        """Initialize the model."""
        self._data = data

    def dict(self) -> dict:
        """Return the model data."""
        return self._data


def test_extract_property_value() -> None:
    """Property values are unwrapped from coordinator data."""
    assert extract_property_value({"value": 10, "specs": None}) == 10
    assert extract_property_value({"specs": None}) == {"specs": None}
    assert extract_property_value(3) == 3


def test_extract_property_specs_handles_models() -> None:
    """Struct specs are flattened from dictionaries and models."""
    value = {
        "value": [],
        "specs": {
            "arrayType": "struct",
            "specs": [
                {"identifier": "PeriodSOC", "specs": {"min": 10, "max": 100}},
                "invalid",
                {"specs": {}},
            ],
        },
    }
    assert extract_property_specs(value) == {
        "PeriodSOC": {"min": 10, "max": 100}
    }

    assert extract_property_specs(
        {"specs": ModelWithDump({"specs": [{"identifier": "A", "specs": {}}]})}
    ) == {"A": {}}
    assert extract_property_specs(
        {"specs": ModelWithDict({"specs": [{"identifier": "B", "specs": None}]})}
    ) == {"B": {}}


def test_extract_property_specs_invalid_inputs() -> None:
    """Invalid specs inputs return an empty mapping."""
    assert extract_property_specs(None) == {}
    assert extract_property_specs({}) == {}
    assert extract_property_specs({"specs": None}) == {}
    assert extract_property_specs({"specs": "invalid"}) == {}
    assert extract_property_specs({"specs": {"specs": "invalid"}}) == {}


def test_resolve_enum_options_known_and_dynamic_values() -> None:
    """Known values keep stable keys, new values use specs text."""
    property_data = {
        "value": 15,
        "specs": {
            "enumList": [
                {"value": 15, "text": "Custom Mode"},
                {"value": 16, "text": "New Work Mode"},
                {"value": "invalid", "text": "Ignored"},
                "invalid",
            ]
        },
    }
    known = {15: "custom_mode"}
    assert resolve_enum_options(property_data, known) == {
        15: "custom_mode",
        16: "New Work Mode",
    }
    assert resolve_enum_value(property_data, known) == "custom_mode"


def test_resolve_enum_options_fallbacks() -> None:
    """Missing or unusable specs fall back to known options."""
    assert resolve_enum_options(None, {1: "one"}) == {1: "one"}
    assert resolve_enum_options({"specs": {}}, {1: "one"}) == {1: "one"}
    assert resolve_enum_options(
        {"specs": {"enumList": [{"value": None, "text": "bad"}]}},
        {1: "one"},
    ) == {1: "one"}


def test_resolve_enum_value_specs_and_default() -> None:
    """Unknown enum values use specs text or the provided default."""
    property_data = {
        "value": 8,
        "specs": {"enumList": [{"value": 8, "text": "New VPP"}]},
    }
    assert resolve_enum_value(property_data, {}) == "New VPP"
    assert resolve_enum_value({"value": 99}, {}) is None
    assert resolve_enum_value({"value": 99}, {}, "none") == "none"
    assert resolve_enum_value(None, {}, "none") == "none"


def test_dynamic_lower_limit_and_percentage() -> None:
    """Enum text values are converted to numeric values."""
    data = {
        "value": 1,
        "specs": {
            "enumList": [
                {"value": 0, "text": "10"},
                {"value": 1, "text": "5"},
            ]
        },
    }
    device_detail = {"BatSettableMinSocLevel": data}
    assert get_dynamic_lower_limit(data) == 5
    assert resolve_enum_percentage_value(device_detail, "BatSettableMinSocLevel") == 5
    assert get_dynamic_lower_limit({"value": 1, "specs": {"enumList": []}}) is None
    assert resolve_enum_percentage_value({}, "missing") is None

    invalid = {
        "value": 1,
        "specs": {"enumList": [{"value": 1, "text": "invalid"}]},
    }
    assert get_dynamic_lower_limit(invalid) is None
    assert resolve_enum_percentage_value(
        {"BatSettableMinSocLevel": invalid}, "BatSettableMinSocLevel"
    ) is None


def test_enum_specs_from_models() -> None:
    """Pydantic model specs are normalized through model_dump/dict."""
    dumped = {
        "value": 1,
        "specs": ModelWithDump({"enumList": [{"value": 1, "text": "Dump"}]}),
    }
    legacy = {
        "value": 1,
        "specs": ModelWithDict(
            {"enumList": [{"value": 1, "text": "Legacy"}]}
        ),
    }
    assert resolve_enum_options(dumped, {}) == {1: "Dump"}
    assert resolve_enum_options(legacy, {}) == {1: "Legacy"}


def test_enum_value_invalid_property_value() -> None:
    """Invalid current values are ignored."""
    assert resolve_enum_value({"value": "invalid"}, {}, "fallback") == "fallback"
