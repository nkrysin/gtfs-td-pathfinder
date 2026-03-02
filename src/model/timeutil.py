# ==============================================================================
# GTFS Time and Date Utilities
# ==============================================================================
# Purpose: Module for unified handling of GTFS time and date values.
# Importance: The main goal is correct conversion of times in HH:MM:SS format
#             to integer seconds "since the start of the service day", without
#             truncating at 24 hours. This is critical for overnight trips
#             (>24:00:00), which represent events after midnight within the
#             same service day.
#
# Function requirements:
# - DAY_SEC = 86400: Constant for 24 hours in seconds.
# - hhmmss_to_seconds(s: str) -> int: Accepts H:MM:SS (H >= 0) and returns seconds. Includes validation.
# - seconds_to_hhmmss(x: int) -> str: Reverse conversion; H may be > 24.
# - parse_date_yyyymmdd(date_str: str) -> int: Converts 'YYYY-MM-DD' or 'YYYYMMDD' to integer YYYYMMDD.
# - yyyymmdd_to_int(date_like: str|int) -> int: Unified function for date input.
#
# Edge cases:
# - Time 23:59:59 -> 86399 sec.
# - Time 24:10:00 -> 87000 sec.
# - Time 26:00:00 -> 93600 sec.
# ==============================================================================

from __future__ import annotations
import datetime

# Number of seconds in 24 hours. Used for normalization.
DAY_SEC = 24 * 3600


def hhmmss_to_seconds(s: str) -> int:
    """
    Converts a GTFS time string (HH:MM:SS, where HH can be > 24) to seconds.

    >>> hhmmss_to_seconds("23:59:59")
    86399
    >>> hhmmss_to_seconds("24:10:00")
    87000
    >>> hhmmss_to_seconds(" 26:00:00 ")
    93600
    >>> hhmmss_to_seconds("24:60:00")
    Traceback (most recent call last):
        ...
    ValueError: Out-of-range time '24:60:00': Minute component (m=60) must be between 0 and 59.

    Args:
        s: Time string, for example "24:15:30".

    Returns:
        Total number of seconds since start of day.

    Raises:
        ValueError: If the format is invalid or minute/second values are out of range (0-59).
    """
    s = s.strip()
    parts = s.split(":")

    # Validate the number of colons.
    if len(parts) != 3:
        raise ValueError(f"Invalid time format '{s}', expected HH:MM:SS")

    try:
        h = int(parts[0])
        m = int(parts[1])
        sec = int(parts[2])
    except ValueError as e:
        raise ValueError(f"Time parts must be integers: '{s}'") from e

    if h < 0:
        raise ValueError(f"Out-of-range time '{s}': Hour component (h={h}) must be non-negative.")
    if not (0 <= m < 60):
        raise ValueError(f"Out-of-range time '{s}': Minute component (m={m}) must be between 0 and 59.")
    if not (0 <= sec < 60):
        raise ValueError(f"Out-of-range time '{s}': Second component (sec={sec}) must be between 0 and 59.")

    return h * 3600 + m * 60 + sec


def seconds_to_hhmmss(x: int) -> str:
    """
    Converts a total number of seconds back to HH:MM:SS format (hours may be > 24).

    >>> seconds_to_hhmmss(86399)
    '23:59:59'
    >>> seconds_to_hhmmss(87000)
    '24:10:00'
    >>> seconds_to_hhmmss(93600)
    '26:00:00'

    Args:
        x: Total number of seconds since start of day.

    Returns:
        Time string in HH:MM:SS format.
    """
    if x < 0:
        raise ValueError(f"Negative seconds '{x}' not allowed for GTFS time.")

    h = x // 3600
    r = x % 3600
    m = r // 60
    s = r % 60

    # Hours are not capped at 24, which is important for GTFS (e.g. "26:00:00").
    return f"{h:02d}:{m:02d}:{s:02d}"


def parse_date_yyyymmdd(date_str: str) -> int:
    """
    Converts a date string ('YYYY-MM-DD' or 'YYYYMMDD') to an integer YYYYMMDD.

    >>> parse_date_yyyymmdd("2025-10-22")
    20251022
    >>> parse_date_yyyymmdd(" 20251022 ")
    20251022

    Args:
        date_str: Date string.

    Returns:
        Date as integer (e.g. 20251022).
    """
    # Remove spaces and hyphens for unification.
    ds = date_str.strip().replace("-", "")

    if len(ds) != 8 or not ds.isdigit():
        raise ValueError(f"Invalid date '{date_str}', expected YYYY-MM-DD or YYYYMMDD")

    return int(ds)


def yyyymmdd_to_int(date_like: int | str | datetime.date) -> int:
    """
    Unifies date input (int, str, or datetime.date) to an integer YYYYMMDD.

    >>> from datetime import date
    >>> yyyymmdd_to_int(date(2024, 1, 15))
    20240115
    >>> yyyymmdd_to_int("2023-11-05")
    20231105
    """
    # Handle datetime.date object directly.
    if isinstance(date_like, datetime.date):
        return date_like.year * 10000 + date_like.month * 100 + date_like.day

    return parse_date_yyyymmdd(str(date_like))
