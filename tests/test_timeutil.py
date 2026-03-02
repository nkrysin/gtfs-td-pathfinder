# Unit test module for time and date conversion functions

import pytest
from datetime import date
from src.model.timeutil import hhmmss_to_seconds, seconds_to_hhmmss, yyyymmdd_to_int

# --- Tests for hhmmss_to_seconds (String -> Seconds) ---
def test_hhmmss_standard_time():
    """Verify standard time conversion up to 24 hours."""
    assert hhmmss_to_seconds("00:00:00") == 0
    assert hhmmss_to_seconds("12:00:00") == 43200
    assert hhmmss_to_seconds("23:59:59") == 86399

def test_hhmmss_gtfs_over_24h():
    """Verify time values exceeding 24 hours (overnight trips)."""
    # 24:00:00
    assert hhmmss_to_seconds("24:00:00") == 86400
    # 24:10:00 -> 86400 + 600 = 87000 (edge case)
    assert hhmmss_to_seconds("24:10:00") == 87000
    # 26:00:00 -> 93600 (edge case)
    assert hhmmss_to_seconds("26:00:00") == 93600

def test_hhmmss_with_whitespace():
    """Verify handling of leading/trailing whitespace."""
    assert hhmmss_to_seconds(" 01:00:00 ") == 3600

def test_hhmmss_invalid_input_raises():
    """Verify that incorrect formats and out-of-range values raise ValueError."""
    # Invalid format (two parts)
    with pytest.raises(ValueError):
        hhmmss_to_seconds("10:30")
    # Letters
    with pytest.raises(ValueError):
        hhmmss_to_seconds("abc")
    # Minutes out of range (24:60:00)
    with pytest.raises(ValueError):
        hhmmss_to_seconds("24:60:00")
    # Seconds out of range
    with pytest.raises(ValueError):
        hhmmss_to_seconds("01:00:60")
    # Negative hours
    with pytest.raises(ValueError):
        hhmmss_to_seconds("-01:00:00")


# --- Tests for seconds_to_hhmmss (Seconds -> String) ---
def test_seconds_to_hhmmss_standard():
    """Verify reverse conversion for standard time."""
    assert seconds_to_hhmmss(0) == "00:00:00"
    assert seconds_to_hhmmss(86399) == "23:59:59"

def test_seconds_to_hhmmss_over_24h():
    """Verify reverse conversion for times > 24 hours."""
    # 87000 sec -> 24:10:00 (edge case)
    assert seconds_to_hhmmss(87000) == "24:10:00"
    # 93600 sec -> 26:00:00 (edge case)
    assert seconds_to_hhmmss(93600) == "26:00:00"

def test_seconds_to_hhmmss_negative_input():
    """Verify that negative seconds raise ValueError."""
    with pytest.raises(ValueError):
        seconds_to_hhmmss(-1)


# --- Tests for yyyymmdd_to_int (Date -> Integer) ---
def test_yyyymmdd_string_formats():
    """Verify various string date formats."""
    # YYYYMMDD
    assert yyyymmdd_to_int("20251231") == 20251231
    # YYYY-MM-DD
    assert yyyymmdd_to_int("2025-12-31") == 20251231
    # With whitespace
    assert yyyymmdd_to_int(" 2025-12-31 ") == 20251231

def test_yyyymmdd_int_input():
    """Verify integer input."""
    assert yyyymmdd_to_int(20240101) == 20240101

def test_yyyymmdd_datetime_input():
    """Verify datetime.date object input."""
    test_date = date(2024, 5, 20)
    assert yyyymmdd_to_int(test_date) == 20240520

def test_yyyymmdd_invalid_input_raises():
    """Verify that invalid date formats raise ValueError."""
    # Invalid length
    with pytest.raises(ValueError):
        yyyymmdd_to_int("2024-1-1")
    # Contains letters
    with pytest.raises(ValueError):
        yyyymmdd_to_int("202401ab")
