# config.py Structure
Central configuration and constants file for the GTFS processing project.

This file defines all project-wide paths, required files,
validation rules, and optimizations.

Contents and Purpose:
1. **Project Structure** (`PROJECT_ROOT`, `GTFS_DIR`, `CACHE_DIR`, `OUTPUT_DIR`): 
   Defines the absolute directory structure to consistently locate the GTFS feed, cache (Parquet),
   and final outputs.

2. **File and Column Validation** (`REQUIRED_FILES`, `REQUIRED_COLUMNS`):
   Ensures that the loaded GTFS feed meets the minimum requirements for files
   and columns before processing begins. This prevents runtime errors.

3. **Data Optimization** (`GTFS_OPTIMIZED_DTYPES`):
   Explicitly defines optimized data types (e.g., `category`, `Int8`, `Int32`) for
   each GTFS table. The goal is a drastic reduction of RAM consumption
   and acceleration of read/write operations with Pandas/PyArrow.

4. **Cache Management** (`PARQUET_PATHS`):
   Generates the full paths to the Parquet cache files to enable fast
   access to pre-processed data.
```mermaid
classDiagram
    direction LR

    class GTFSConfig_Constants {
        <<Configuration>>
        + Path PROJECT_ROOT
        + Path GTFS_DIR
        + Path CACHE_DIR
        + Set REQUIRED_FILES
        + Dict REQUIRED_COLUMNS
        + Dict GTFS_OPTIMIZED_DTYPES
        + Dict PARQUET_PATHS
    }
    
    class REQUIRED_COLUMNS {
        <<ValidationStructure>>
        stops: (stop_id, stop_name, stop_lat, stop_lon)
        routes: (route_id, route_type)
        trips: (trip_id, route_id, service_id, trip_headsign)
        stop_times: (trip_id, stop_id, arrival_time, departure_time, stop_sequence)
        calendar: (service_id, monday, tuesday, wednesday, thursday, friday, saturday, sunday, start_date, end_date)
        calendar_dates: (service_id, date, exception_type)
        transfers: (from_stop_id, to_stop_id, min_transfer_time)
    }
    
    class GTFS_OPTIMIZED_DTYPES {
        <<TypeOptimization>>
        stop_times: (trip_id: category, stop_id: category, stop_sequence: Int32, pickup_type: Int8, drop_off_type: Int8)
        trips: (trip_id: category, route_id: category, service_id: category, direction_id: Int8, shape_id: category, trip_headsign: category, trip_short_name: category)
        stops: (stop_id: category, stop_code: category, stop_name: category, location_type: Int8, parent_station: category)
        routes: (route_id: category, agency_id: category, route_short_name: category, route_long_name: category, route_type: Int8)
        calendar: (service_id: category, monday: Int8, tuesday: Int8, wednesday: Int8, thursday: Int8, friday: Int8, saturday: Int8, sunday: Int8)
        calendar_dates: (service_id: category, exception_type: Int8)
        transfers: (from_stop_id: category, to_stop_id: category, transfer_type: Int8, min_transfer_time: Int32)
    }

    GTFSConfig_Constants "1" --> "1" REQUIRED_COLUMNS : contains
    GTFSConfig_Constants "1" --> "1" GTFS_OPTIMIZED_DTYPES : contains
```