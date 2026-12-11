"""Utility functions for Hinen Power integration."""

from __future__ import annotations

from typing import Any


def extract_property_value(property_data: Any) -> Any:
    """Extract value from property data.

    Handles coordinator data structure: {"value": actual_value, "specs": ...}
    """
    if isinstance(property_data, dict) and "value" in property_data:
        return property_data["value"]
    return property_data


def extract_property_specs(property_data: Any) -> dict[str, dict]:
    """Extract field specs from property data as identifier → specs map.

    Property data structure:
        {
          "value": [...],
          "specs": SpecsDefinition or dict  # from coordinator
        }

    For array-type specs with struct fields:
        {
          "specs": [
            {"identifier": "PeriodSOC", "specs": {"min": 10, "max": 100}, ...},
            ...
          ],
          "arrayType": "struct"
        }

    Returns a flat dict: {"PeriodSOC": {"min": 10, "max": 100}, ...}
    """
    if not isinstance(property_data, dict):
        return {}

    # Get specs from property_data
    outer_specs = property_data.get("specs")
    if outer_specs is None:
        return {}

    # Convert pydantic model to dict if needed
    if hasattr(outer_specs, "model_dump"):
        outer_specs = outer_specs.model_dump()
    elif hasattr(outer_specs, "dict") and not isinstance(outer_specs, dict):
        outer_specs = outer_specs.dict()  # type: ignore[attr-defined]

    if not isinstance(outer_specs, dict):
        return {}

    # For array-type specs, items are in "specs" field
    specs_list = outer_specs.get("specs")
    if not isinstance(specs_list, list):
        return {}

    result: dict[str, dict] = {}
    for item in specs_list:
        if not isinstance(item, dict):
            continue
        identifier = item.get("identifier")
        if identifier:
            result[identifier] = item.get("specs") or {}
    return result


def _enum_list(property_data: Any) -> list | None:
    """Return enum entries from a property's specs."""
    if not isinstance(property_data, dict):
        return None
    specs = property_data.get("specs")
    if hasattr(specs, "model_dump"):
        specs = specs.model_dump()
    elif hasattr(specs, "dict") and not isinstance(specs, dict):
        specs = specs.dict()  # type: ignore[attr-defined]
    if not isinstance(specs, dict):
        return None
    enum_list = specs.get("enumList")
    return enum_list if isinstance(enum_list, list) else None


def _enum_value(property_data: Any) -> int | None:
    """Return a property's current enum value as an integer."""
    if not isinstance(property_data, dict):
        return None
    try:
        return int(property_data.get("value"))
    except (TypeError, ValueError):
        return None


def _enum_text_value(property_data: Any) -> str | None:
    """Look up current enum index in property's enumList and return the text field."""
    enum_list = _enum_list(property_data)
    current_value = _enum_value(property_data)
    if enum_list is None or current_value is None:
        return None
    for entry in enum_list:
        if isinstance(entry, dict) and entry.get("value") == current_value:
            text_value = entry.get("text")
            if text_value is not None:
                return str(text_value)
    return None


def resolve_enum_options(
    property_data: Any, known_options: dict[int, str]
) -> dict[int, str]:
    """Resolve enum options from specs, retaining stable keys for known values."""
    enum_list = _enum_list(property_data)
    if enum_list is None:
        return dict(known_options)
    options = {}
    for entry in enum_list:
        if not isinstance(entry, dict):
            continue
        try:
            enum_value = int(entry.get("value"))
        except (TypeError, ValueError):
            continue
        text = entry.get("text")
        if enum_value in known_options:
            options[enum_value] = known_options[enum_value]
        elif text is not None:
            options[enum_value] = str(text)
    return options or dict(known_options)


def resolve_enum_value(
    property_data: Any,
    known_options: dict[int, str],
    default: str | None = None,
) -> str | None:
    """Resolve an enum state, falling back to specs text for new values."""
    enum_value = _enum_value(property_data)
    if enum_value in known_options:
        return known_options[enum_value]
    return resolve_enum_options(property_data, known_options).get(enum_value, default)


def get_dynamic_lower_limit(bat_settable_data: Any) -> float | None:
    """Get dynamic lower limit from BatSettableMinSocLevel data."""
    text = _enum_text_value(bat_settable_data)
    if text is None:
        return None
    try:
        return float(text)
    except (ValueError, TypeError):
        return None


def resolve_enum_percentage_value(
    device_detail: dict[str, Any], key: str
) -> int | None:
    """Resolve enum property to its text value as int."""
    text = _enum_text_value(device_detail.get(key))
    if text is None:
        return None
    try:
        return int(text)
    except (ValueError, TypeError):
        return None
