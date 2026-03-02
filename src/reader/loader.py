import pandas as pd
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import (
    GTFS_DIR, PARQUET_PATHS,
    REQUIRED_FILES, REQUIRED_COLUMNS,
    GTFS_OPTIMIZED_DTYPES
)


def _txt_path(name: str) -> Path:
    # Helper: returns the path to the GTFS text file (e.g. "stops.txt")
    return GTFS_DIR / f"{name}.txt"


def _validate_required_columns(name: str, df: pd.DataFrame) -> None:
    """
    Validates that all required columns for a table are present.
    Raises ValueError if any columns are missing.
    """
    req = REQUIRED_COLUMNS.get(name, set())
    if not req:
        return
    missing = req - set(df.columns)
    if missing:
        raise ValueError(
            f"In '{name}' required columns are missing: {sorted(missing)}. "
            f"Present: {sorted(df.columns)}"
        )


def _read_small_table(name: str, usecols: list[str] | None = None) -> pd.DataFrame:
    """
    For small tables (stops, routes, trips, calendar, etc.).
    Uses optimized data types defined in config (memory/performance benefits).

    Notes:
    - If `usecols` is set, only those columns are read (faster, less RAM).
    - Required column validation only runs when reading the entire table.
    """
    path = _txt_path(name)
    if not path.exists():
        if name in REQUIRED_FILES:
            # Hard requirement: without this file the feed is invalid
            raise FileNotFoundError(f"Required file missing: {path}")
        print(f"[INFO] Optional file missing: {path}")
        return pd.DataFrame()

    # 1) Determine optimized data types from config
    table_dtypes = GTFS_OPTIMIZED_DTYPES.get(name, {})

    # 2) Apply only for columns actually being read
    effective_dtypes = {}

    # If `usecols` is set, check only those; otherwise all known types
    cols_to_check = usecols if usecols is not None else table_dtypes.keys()

    for col in cols_to_check:
        # Use optimized type if available, otherwise str as fallback
        effective_dtypes[col] = table_dtypes.get(col, str)

    df = pd.read_csv(
        path,
        dtype_backend="pyarrow",  # Arrow backend for more efficient memory representation
        dtype=effective_dtypes,   # Apply optimized types
        keep_default_na=False,    # Do not create automatic NaNs from empty strings
        usecols=usecols           # Optionally load a column subset
    )

    # Validate required columns only when reading the full table
    if usecols is None:
        _validate_required_columns(name, df)

    return df


def _materialize_stop_times_parquet(chunksize: int = 1_000_000) -> Path:
    """
    Materializes stop_times.txt (the largest GTFS file) as a performant Parquet file.
    Uses chunking to save RAM and enriches metadata (route_id, service_id) from 'trips'.
    The Parquet output is cached for fast and memory-efficient analysis.

    Process:
    1) Load trips and build a fast mapping trip_id -> (route_id, service_id).
    2) Read stop_times.txt in chunks, type stop_sequence, enrich with trips metadata.
    3) Convert each chunk to an Arrow table and stream to Parquet.
    """
    name = "stop_times"
    pq_path = PARQUET_PATHS[name]
    txt_path = _txt_path(name)

    if not txt_path.exists():
        raise FileNotFoundError(f"Required file missing: {txt_path}")

    # Columns to read from TXT
    usecols = REQUIRED_COLUMNS["stop_times"]

    # Load trips once and prepare mappings (faster merge)
    trips = _read_small_table("trips", usecols=["trip_id", "route_id", "service_id"])
    trip_map = None
    if len(trips):
        # Categorical types for index-based merge (memory & merge efficient)
        trips = trips.astype({"trip_id": "category", "route_id": "category", "service_id": "category"})
        trip_map = trips.set_index("trip_id")[["route_id", "service_id"]]
        print(f"[INFO] trip_map built from {len(trips)} trips.")

    # Define Parquet schema (fixed column types)
    schema_fields = [
        pa.field("trip_id", pa.string()),
        pa.field("stop_id", pa.string()),
        pa.field("arrival_time", pa.string()),
        pa.field("departure_time", pa.string()),
        pa.field("stop_sequence", pa.int32()),
        pa.field("route_id", pa.string()),   # enriched from trips
        pa.field("service_id", pa.string()), # enriched from trips
    ]
    schema = pa.schema(schema_fields)

    writer = None
    total_rows = 0
    chunk_idx = 0

    # Read stop_times in chunks
    for chunk in pd.read_csv(
            txt_path,
            dtype_backend="pyarrow",
            dtype=str,          # conservative: read everything as str, convert selectively later
            keep_default_na=False,
            usecols=usecols,
            chunksize=chunksize,
            low_memory=True
    ):
        chunk_idx += 1
        if chunk_idx == 1:
            _validate_required_columns("stop_times", chunk)

        # 1) Convert stop_sequence to integer type (Int32)
        try:
            chunk["stop_sequence"] = pd.to_numeric(chunk["stop_sequence"], errors="coerce").astype("Int32")
        except Exception as e:
            print(f"[WARN] Could not convert stop_sequence in chunk {chunk_idx} to Int32: {e}")
            pass

        # 2) Attach trips metadata (left join via trip_id)
        if trip_map is not None and len(trip_map):
            chunk = chunk.merge(trip_map, left_on="trip_id", right_index=True, how="left")

        # 3) Convert to Arrow table and stream to Parquet
        table = pa.Table.from_pandas(chunk, schema=schema, preserve_index=False)

        if writer is None:
            writer = pq.ParquetWriter(pq_path, schema=schema, compression="snappy")
        writer.write_table(table)

        total_rows += len(chunk)
        print(f"[STOP_TIMES] Chunk {chunk_idx}: +{len(chunk)} rows (total {total_rows})")

    if writer is not None:
        writer.close()
        print(f"[OK] stop_times.txt → {pq_path.name} ({total_rows} rows)")

    return pq_path


def read_table(name: str) -> pd.DataFrame:
    """
    Unified entry point: tries to read Parquet; if not available,
    creates Parquet from TXT. For stop_times a memory-efficient
    chunk pipeline is used.

    Returns:
    - Complete DataFrame of the requested table.
    - Side effects: may write to the cache (Parquet).
    """
    pq = PARQUET_PATHS[name]
    if pq.exists():
        df = pd.read_parquet(pq)
        _validate_required_columns(name, df)
        print(f"[CACHE] {name}: {len(df)} rows from {pq.name}")
        return df

    if name == "stop_times":
        # Special memory-efficient conversion
        _materialize_stop_times_parquet()
        df = pd.read_parquet(pq)
        _validate_required_columns(name, df)
        return df

    # All other tables are smaller and are read completely directly
    df = _read_small_table(name)
    try:
        # Store in Parquet cache for future runs
        df.to_parquet(pq, index=False)
        print(f"[OK] {name}.txt → {pq.name} ({len(df)} rows)")
    except Exception as e:
        print(f"[WARN] Could not save {pq.name}: {e}")
    return df


def load_all() -> dict:
    """
    Loads all relevant GTFS tables in a sensible order.
    First the small tables (e.g. for metadata/merges),
    then the large stop_times table (chunked, low RAM footprint).

    Returns:
    - Dict: { table_name: DataFrame }
    - Only available/required tables are loaded.
    """
    data = {}
    # Load small tables first (so stop_times can use them for enrichment)
    for name in REQUIRED_FILES:
        if name == "stop_times":
            continue
        # Check file existence upfront to avoid errors
        if _txt_path(name).exists():
            data[name] = read_table(name)
        else:
            print(f"[INFO] Skipping missing optional file: {name}.txt")

    # Then the heavy stop_times (already RAM-efficient via chunking)
    if _txt_path("stop_times").exists():
        data["stop_times"] = read_table("stop_times")

    # Calculate transfers based on distances between stops
    try:
        from src.transfers.transfers import calculate_transfers
        data["transfers"] = calculate_transfers()
    except Exception as e:
        print(f"[WARN] Could not calculate transfers: {e}")
        data["transfers"] = pd.DataFrame()

    return data
