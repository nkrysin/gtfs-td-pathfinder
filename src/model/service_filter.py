# ==============================================================================
# GTFS Active Service Filter
# ==============================================================================
# Purpose: Module for determining the set of active 'service_id's for a given date.
# Importance: This is a critical step before building the graph. An incorrect set
#             of service_ids will result in a broken graph (missing trips or
#             inclusion of unnecessary ones).
#
# Algorithm:
# 1. Determine the day of week (e.g. "monday") and date in YYYYMMDD format.
# 2. Get the base set of service_ids from 'calendar.parquet':
#    - The service is active on this day of the week (e.g. monday == 1).
#    - The date falls within [start_date, end_date].
# 3. Apply exceptions from 'calendar_dates.parquet' for this date:
#    - Remove service_ids with exception_type == 2 (service removed).
#    - Add service_ids with exception_type == 1 (service added).
#      Type 2 (removal) takes priority over Type 1 in case of conflict.
# ==============================================================================

from __future__ import annotations
import pandas as pd
import datetime
from .timeutil import yyyymmdd_to_int

# Column names for days of the week in GTFS, matching the order of datetime.weekday() (Mon=0, Sun=6)
WEEKDAY_COLS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday"
]


def _validate_dataframe_columns(df: pd.DataFrame, required_cols: list[str], df_name: str):
    """
    Checks for the presence of required columns in a DataFrame.
    """
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns in {df_name}: {', '.join(missing_cols)}")


def _get_weekday_name(date_like: str | int | datetime.date) -> str:
    """
    Helper function to get the weekday column name (e.g. "monday") from a date.
    """
    d_int = yyyymmdd_to_int(date_like)
    ds = str(d_int)

    try:
        dt = datetime.date(int(ds[0:4]), int(ds[4:6]), int(ds[6:8]))
    except ValueError as e:
        raise ValueError(f"Invalid date integer '{d_int}' derived from '{date_like}'.") from e

    idx = dt.weekday()  # 0..6 (Monday..Sunday)
    return WEEKDAY_COLS[idx]


def get_active_services(
        calendar_df: pd.DataFrame,
        calendar_dates_df: pd.DataFrame | None,
        date_like: str | int | datetime.date
) -> set[str]:
    """
    Returns a set of active service_ids for the specified date.

    Args:
        calendar_df: DataFrame from 'calendar.parquet'.
        calendar_dates_df: DataFrame from 'calendar_dates.parquet' or None if the file is absent.
        date_like: Date to check (string 'YYYY-MM-DD', 'YYYYMMDD', int YYYYMMDD, or datetime.date object).

    Returns:
        set[str]: A set of unique, active service_ids.
    """

    # 1. Normalize date and determine day of week
    d_int = yyyymmdd_to_int(date_like)
    weekday_col = _get_weekday_name(d_int)

    # 2. Validate and get base set of services from calendar.parquet

    # Check for all required columns
    calendar_required_cols = ["start_date", "end_date", "service_id", weekday_col]
    _validate_dataframe_columns(calendar_df, calendar_required_cols, "'calendar.parquet'")

    # Copy to avoid SettingWithCopyWarning
    cal_df = calendar_df.copy()

    # Safe type conversion (pd.to_numeric defaults to errors='raise')
    try:
        cal_df['start_date'] = pd.to_numeric(cal_df['start_date'])
        cal_df['end_date'] = pd.to_numeric(cal_df['end_date'])
        cal_df[weekday_col] = pd.to_numeric(cal_df[weekday_col])
    except (ValueError, TypeError) as e:
        raise ValueError(f"Invalid non-numeric data found in calendar.parquet date/flag columns: {e}")

    base_services_mask = (
            (cal_df["start_date"] <= d_int) &
            (cal_df["end_date"] >= d_int) &
            (cal_df[weekday_col] == 1)
    )

    active_service_ids = set(cal_df[base_services_mask]["service_id"].astype(str).tolist())

    # 3. Apply exceptions from calendar_dates.parquet
    if calendar_dates_df is not None and not calendar_dates_df.empty:

        # Validate columns
        dates_required_cols = ["date", "exception_type", "service_id"]
        _validate_dataframe_columns(calendar_dates_df, dates_required_cols, "'calendar_dates.parquet'")

        cd_df = calendar_dates_df.copy()

        # Safe type conversion
        try:
            cd_df['date'] = pd.to_numeric(cd_df['date'])
            cd_df['exception_type'] = pd.to_numeric(cd_df['exception_type'])
        except (ValueError, TypeError) as e:
            raise ValueError(f"Invalid non-numeric data found in calendar_dates.parquet date/type columns: {e}")

        exceptions_today = cd_df[cd_df["date"] == d_int].copy()

        if not exceptions_today.empty:
            # Conflict resolution: removal (2) > addition (1)
            exceptions_today.sort_values(by='exception_type', ascending=False, inplace=True)
            exceptions_today.drop_duplicates(subset=['service_id'], keep='first', inplace=True)

            # Apply deduplicated exceptions
            for _, row in exceptions_today.iterrows():
                service_id_str = str(row['service_id'])

                if row['exception_type'] == 1:
                    # Type 1: Add service
                    active_service_ids.add(service_id_str)
                elif row['exception_type'] == 2:
                    # Type 2: Remove service (if present)
                    active_service_ids.discard(service_id_str)

    return active_service_ids
