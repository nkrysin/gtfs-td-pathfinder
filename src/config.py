from pathlib import Path

# Determines the absolute path to the file where this code is executed,
# and navigates two levels up to find the project root directory.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Path to the folder with the source GTFS files
# Defines the location of the raw GTFS text files (e.g. stops.txt, trips.txt).
GTFS_DIR = PROJECT_ROOT / "gtfs_data"  # gtfs_data or gtfs_sample

# Directories for cache and output
# Defines the path for cached, processed data (e.g. Parquet).
CACHE_DIR = PROJECT_ROOT / "cache"
# Defines the path for final results and evaluations.
OUTPUT_DIR = PROJECT_ROOT / "output"
# Creates the cache directory; exist_ok=True prevents an error if it already exists.
CACHE_DIR.mkdir(exist_ok=True)
# Creates the output directory; exist_ok=True prevents an error if it already exists.
OUTPUT_DIR.mkdir(exist_ok=True)

# Required and optional tables
REQUIRED_FILES = ["stops", "routes", "trips", "stop_times", "calendar", "calendar_dates"]
# transfers was removed

# Required columns per table (minimum for our task)
# Defines for each GTFS file (as key) a set of minimally required columns.
# This is used to validate data and for efficient column selection when loading.
REQUIRED_COLUMNS = {
    "stops": {"stop_id", "stop_name", "stop_lat", "stop_lon"},
    "routes": {"route_id", "route_type"},
    "trips": {"trip_id", "route_id", "service_id", "trip_headsign"},
    "stop_times": {"trip_id", "stop_id", "arrival_time", "departure_time", "stop_sequence"},
    "calendar": {"service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"},
    "calendar_dates": {"service_id", "date", "exception_type"},
}

# Optimized data types to save memory
# We use "category" for string IDs and Int8/Int16 for small nullable numbers.
GTFS_OPTIMIZED_DTYPES = {
    # stop_times
    "stop_times": {
        "trip_id": "category",
        "stop_id": "category",
        "stop_sequence": "Int32",
        "pickup_type": "Int8",
        "drop_off_type": "Int8",
    },
    # trips
    "trips": {
        "trip_id": "category",
        "route_id": "category",
        "service_id": "category",
        "direction_id": "Int8",
        "shape_id": "category",
        "trip_headsign": "category",
        "trip_short_name": "category",
    },
    # stops
    "stops": {
        "stop_id": "category",
        "stop_code": "category",
        "stop_name": "category",
        "location_type": "Int8",
        "parent_station": "category",
        "stop_lat": "float64",
        "stop_lon": "float64",
    },
    # routes
    "routes": {
        "route_id": "category",
        "agency_id": "category",
        "route_short_name": "category",
        "route_long_name": "category",
        "route_type": "Int16",
    },
    # calendar
    "calendar": {
        "service_id": "category",
        "monday": "Int8", "tuesday": "Int8", "wednesday": "Int8",
        "thursday": "Int8", "friday": "Int8", "saturday": "Int8",
        "sunday": "Int8",
    },
    # calendar_dates
    "calendar_dates": {
        "service_id": "category",
        "exception_type": "Int8",
    },
}

# Paths to Parquet cache
# Creates a dictionary mapping each file to its full path to the Parquet cache version.
# Parquet is an efficient format for storing and fast loading of tabular data.
PARQUET_PATHS = {name: CACHE_DIR / f"{name}.parquet" for name in REQUIRED_FILES}

# Transfer settings
TRANSFERS_MODE = "direct"  # "direct" or "api" (api = Graphhopper/OSM)
TRANSFERS_MAX_DISTANCE = 100
TRANSFERS_WALKING_SPEED = 1.4  # Average walking speed m/s
TRANSFERS_USE_HUMAN_SPEED = False  # Use TRANSFERS_WALKING_SPEED (True) or walking speed from API (False)
TRANSFERS_MAX_API_PAIRS = None  # Maximum number of point pairs for API (None = all possible)
GRAPHHOPPER_URL = "https://graphhopper.mobidig.cloud/route"
OSM_URL = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/"

# Paths to cache files
TRANSFERS_CACHE_PATH = CACHE_DIR / "calculated_transfers.parquet"
TRANSFERS_PARAMS_PATH = CACHE_DIR / "calculated_transfers_params.json"

# Required data for straight-line distance calculation in transfers
METRIC_CRS = "EPSG:3035"
SOURCE_CRS = "EPSG:4326"