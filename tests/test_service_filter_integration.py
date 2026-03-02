# Integration test

import sys
import pytest
import pandas as pd
from pathlib import Path

# --- 1. Path setup to be able to import 'src/model' ---

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
SRC_PATH = PROJECT_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

try:
    from model.service_filter import get_active_services
except ImportError:
    print(f"ERROR: Import of 'model.service_filter' failed.")
    print(f"Check whether 'src' exists here: {SRC_PATH}")
    sys.exit(1)

# --- 2. Define data path ---
CACHE_PATH = PROJECT_ROOT / "cache"


def test_get_active_services_with_real_data():
    """
    Tests get_active_services with real Parquet files.
    """

    # --- 1. Define paths and check file existence ---
    calendar_file = CACHE_PATH / "calendar.parquet"
    calendar_dates_file = CACHE_PATH / "calendar_dates.parquet"

    # Skip test if files are not found, rather than failing
    if not calendar_file.exists():
        pytest.skip(f"Skipping test: Real data file not found at {calendar_file}")

    if not CACHE_PATH.exists():
        pytest.fail(f"Test setup error: Cache directory not found at {CACHE_PATH}")

    # --- 2. Load real data ---
    try:
        calendar_df = pd.read_parquet(calendar_file)
    except Exception as e:
        pytest.fail(f"Failed to read {calendar_file}: {e}")

    calendar_dates_df = None
    if calendar_dates_file.exists():
        try:
            calendar_dates_df = pd.read_parquet(calendar_dates_file)
        except Exception as e:
            pytest.fail(f"Failed to read {calendar_dates_file}: {e}")
    else:
        print(f"\nInfo: {calendar_dates_file.name} not found, testing with calendar.parquet only.")

    # --- 3. Run test ---
    TEST_DATE = "2025-07-12"

    try:
        active_set = get_active_services(calendar_df, calendar_dates_df, TEST_DATE)

        # --- 4. Check result ---
        assert isinstance(active_set, set)
        assert len(active_set) > 0

        print(f"\nIntegration test for {TEST_DATE}: Found {len(active_set)} active services.")
        if active_set:
            print(f"Example services: {list(active_set)[:5]}")
        else:
            print("WARNING: No active services found. This might be correct or TEST_DATE is wrong.")

    except Exception as e:
        pytest.fail(f"get_active_services failed on real data: {e}")