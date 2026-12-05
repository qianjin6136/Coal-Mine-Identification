"""Shared station-number range used by recognition, rules and reports."""

from __future__ import annotations


MIN_STATION_NUMBER = 1
MAX_STATION_NUMBER = 5
DEFAULT_ALLOWED_STATION_NUMBERS = tuple(
    range(MIN_STATION_NUMBER, MAX_STATION_NUMBER + 1)
)


def is_allowed_station_number(value: object) -> bool:
    """Return whether *value* is an integer station number in the field range."""

    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return False
    try:
        number = int(value)
    except (TypeError, ValueError):
        return False
    return MIN_STATION_NUMBER <= number <= MAX_STATION_NUMBER
