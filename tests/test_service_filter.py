# Unit test module for the Active Service Filter

import pytest
import pandas as pd
from datetime import date
from src.model.service_filter import get_active_services, _get_weekday_name


# --- Fixtures: Creating mock data ---
@pytest.fixture
def sample_calendar_df() -> pd.DataFrame:
    """
    A mock DataFrame simulating calendar.parquet.
    """
    data = {
        "service_id": ["S_WEEKDAY", "S_WEEKEND", "S_ALWAYS", "S_EXPIRED", "S_FUTURE"],
        "monday": [1, 0, 1, 1, 1],
        "tuesday": [1, 0, 1, 1, 1],
        "wednesday": [1, 0, 1, 1, 1],  # S_WEEKDAY, S_ALWAYS, S_EXPIRED, S_FUTURE
        "thursday": [1, 0, 1, 1, 1],
        "friday": [1, 0, 1, 1, 1],
        "saturday": [0, 1, 1, 0, 0],
        "sunday": [0, 1, 1, 0, 0],
        "start_date": [20250101, 20250101, 20250101, 20240101, 20260101],
        "end_date": [20251231, 20251231, 20251231, 20241231, 20261231],
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_calendar_dates_df() -> pd.DataFrame:
    """
    A mock DataFrame simulating calendar_dates.parquet.
    """
    # Test date: 2025-10-22 (Wednesday) -> 20251022
    data = {
        "service_id": [
            "S_WEEKDAY",    # Case 1: Removal of a service that should be active
            "S_WEEKEND",    # Case 2: Addition of a service that should not be active
            "S_CONFLICT_A", # Case 3: Conflict (Add + Remove) -> Remove wins
            "S_CONFLICT_A",
            "S_CONFLICT_B", # Case 4: Conflict (Remove + Add) -> Remove wins
            "S_CONFLICT_B",
            "S_NEW_ONLY"    # Case 5: Service not present in calendar
        ],
        "date": [
            20251022,  # Wednesday
            20251022,  # Wednesday
            20251022,
            20251022,
            20251022,
            20251022,
            20251022
        ],
        "exception_type": [
            2,  # 2 = Remove
            1,  # 1 = Add
            1,  # Add
            2,  # Remove
            2,  # Remove
            1,  # Add
            1   # Add
        ]
    }
    return pd.DataFrame(data)


# --- Tests for _get_weekday_name ---
def test_get_weekday_name():
    """ Tests correct determination of the weekday. """
    assert _get_weekday_name("2025-10-20") == "monday"    # Mon
    assert _get_weekday_name("2025-10-22") == "wednesday" # Wed
    assert _get_weekday_name(20251026) == "sunday"        # Sun
    assert _get_weekday_name(date(2025, 10, 24)) == "friday" # Fri


# --- Tests for get_active_services ---
def test_base_calendar_logic(sample_calendar_df):
    """
    Test of the base logic (without calendar_dates).
    Date: 2025-10-22 (Wednesday).
    """
    # Expected: S_WEEKDAY (Wed=1) and S_ALWAYS (Wed=1).
    # S_WEEKEND (Wed=0) - no.
    # S_EXPIRED (end_date) - no.
    # S_FUTURE (start_date) - no.

    expected = {"S_WEEKDAY", "S_ALWAYS"}
    # Empty DataFrame for calendar_dates
    empty_dates_df = pd.DataFrame(columns=["service_id", "date", "exception_type"])

    result = get_active_services(sample_calendar_df, empty_dates_df, "2025-10-22")
    assert result == expected


def test_calendar_exceptions_logic(sample_calendar_df, sample_calendar_dates_df):
    """
    Test of the full logic with exceptions (add/remove).
    Date: 2025-10-22 (Wednesday).
    """
    # Base set (from test_base_calendar_logic): {"S_WEEKDAY", "S_ALWAYS"}
    #
    # Applying calendar_dates:
    # 1. S_WEEKDAY (type 2: Remove) -> removed
    # 2. S_WEEKEND (type 1: Add) -> added
    # 3. S_CONFLICT_A (type 1+2) -> removed (Remove wins)
    # 4. S_CONFLICT_B (type 2+1) -> removed (Remove wins)
    # 5. S_NEW_ONLY (type 1: Add) -> added
    #
    # Final result: {"S_ALWAYS", "S_WEEKEND", "S_NEW_ONLY"}

    expected = {"S_ALWAYS", "S_WEEKEND", "S_NEW_ONLY"}
    result = get_active_services(sample_calendar_df, sample_calendar_dates_df, 20251022)
    assert result == expected


def test_missing_columns_raise_error(sample_calendar_df, sample_calendar_dates_df):
    """
    Test: function should fail when columns are missing.
    """

    # Test for calendar_df
    bad_calendar_df = sample_calendar_df.drop(columns=["start_date"])
    with pytest.raises(ValueError, match="Missing required columns in 'calendar.parquet'"):
        get_active_services(bad_calendar_df, sample_calendar_dates_df, "2025-10-22")

    # Test for calendar_dates_df
    bad_dates_df = sample_calendar_dates_df.drop(columns=["exception_type"])
    with pytest.raises(ValueError, match="Missing required columns in 'calendar_dates.parquet'"):
        get_active_services(sample_calendar_df, bad_dates_df, "2025-10-22")


def test_empty_inputs(sample_calendar_df):
    """
    Test with None or empty calendar_dates_df.
    """
    expected = {"S_WEEKDAY", "S_ALWAYS"}  # Expected base set
    empty_dates_df = pd.DataFrame(columns=["service_id", "date", "exception_type"])

    # Test with empty DF
    result_empty = get_active_services(sample_calendar_df, empty_dates_df, "2025-10-22")
    assert result_empty == expected

    # Test with None
    result_none = get_active_services(sample_calendar_df, None, "2025-10-22")
    assert result_none == expected
