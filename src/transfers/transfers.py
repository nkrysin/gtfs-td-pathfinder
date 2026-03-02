"""
Module for computing possible transfers between stops based on distances.
Uses GeoPandas for coordinate transformation and distance calculation.
"""

import hashlib
import json

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.config import CACHE_DIR, TRANSFERS_MAX_DISTANCE, TRANSFERS_WALKING_SPEED, TRANSFERS_MODE, TRANSFERS_CACHE_PATH, TRANSFERS_PARAMS_PATH, TRANSFERS_USE_HUMAN_SPEED, TRANSFERS_MAX_API_PAIRS
from src.transfers.direct_dist import transform_to_metric, calculate_euclidean_distance
from src.transfers.api_dist import get_walking_route


def _compute_stops_hash() -> str:
    """
    Computes the SHA256 hash of the stops.parquet file to check cache validity.

    Returns:
        Hash string of the file
    """
    stops_path = CACHE_DIR / "stops.parquet"
    if not stops_path.exists():
        return ""

    hash_obj = hashlib.sha256()
    with open(stops_path, "rb") as f:
        # Read the file in chunks to save memory
        for chunk in iter(lambda: f.read(8192), b""):
            hash_obj.update(chunk)

    return hash_obj.hexdigest()


def _check_cache_validity(max_distance: float, walk_speed: float) -> bool:
    """
    Checks whether the cache exists and whether the calculation parameters match.

    Args:
        max_distance: Maximum distance
        walk_speed: Walking speed

    Returns:
        True if the cache is valid
    """
    # Check existence of cache files
    if not TRANSFERS_CACHE_PATH.exists() or not TRANSFERS_PARAMS_PATH.exists():
        return False

    try:
        # Load saved parameters
        with open(TRANSFERS_PARAMS_PATH, "r", encoding="utf-8") as f:
            saved_params = json.load(f)

        # Compute current hash of stops.parquet
        current_hash = _compute_stops_hash()

        # Compare parameters and hash
        return (
            saved_params.get("max_distance") == max_distance
            and saved_params.get("walk_speed") == walk_speed
            and saved_params.get("transfers_max_api_pairs") == TRANSFERS_MAX_API_PAIRS
            and saved_params.get("stops_hash") == current_hash
        )
    except (json.JSONDecodeError, KeyError):
        return False


def _save_cache_params(max_distance: float, walk_speed: float) -> None:
    """
    Saves the calculation parameters to a JSON file.

    Args:
        max_distance: Maximum distance
        walk_speed: Walking speed
    """
    params = {
        "max_distance": max_distance,
        "walk_speed": walk_speed,
        "transfers_max_api_pairs": TRANSFERS_MAX_API_PAIRS,
        "crs_source": "EPSG:4326",
        "crs_target": "EPSG:3035",
        "stops_hash": _compute_stops_hash(),
    }

    with open(TRANSFERS_PARAMS_PATH, "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2, ensure_ascii=False)

def calculate_pairwise_distances(
    gdf_metric: gpd.GeoDataFrame,
    max_distance: float
) -> pd.DataFrame:
    """
    Computes pairwise distances between all stops within max_distance.
    Uses spatial join with buffers for optimization.

    Args:
        gdf_metric: GeoDataFrame with stops in metric coordinate system
        max_distance: Maximum search distance (in meters)

    Returns:
        DataFrame with columns: stop_id_from, stop_id_to, distance
    """
    print(f"[DIRECT_DIST] Searching for stop pairs within {max_distance} meters...")

    # Create buffers around all stops (vectorized operation)
    gdf_buffered = gdf_metric.copy()
    gdf_buffered['geometry'] = gdf_metric.geometry.buffer(max_distance)

    # Spatial join to find all stops within the buffers
    joined = gpd.sjoin(
        gdf_buffered[['stop_id', 'geometry']],
        gdf_metric[['stop_id', 'x_m', 'y_m', 'geometry']],
        how='inner',
        predicate='intersects',
        lsuffix='from',
        rsuffix='to'
    )

    # Remove transfers from a stop to itself
    joined = joined[joined['stop_id_from'] != joined['stop_id_to']].copy()
    print(f"[DIRECT_DIST] {len(joined)} potential transfer pairs found, computing exact distances...")

    # Get coordinates for from-stops
    from_coords = gdf_metric.set_index('stop_id')[['x_m', 'y_m']]
    joined['x_m_from'] = joined['stop_id_from'].map(from_coords['x_m'])
    joined['y_m_from'] = joined['stop_id_from'].map(from_coords['y_m'])

    # Compute exact distances (vectorized)
    joined['distance'] = calculate_euclidean_distance(
        joined['x_m_from'],
        joined['y_m_from'],
        joined['x_m'],
        joined['y_m']
    )

    # Filter by exact distance
    joined = joined[joined['distance'] <= max_distance].copy()

    # Exclude transfers with zero distance
    joined = joined[joined['distance'] > 0].copy()

    # Round distance and select required columns
    joined['distance'] = joined['distance'].round(2)
    result_df = joined[['stop_id_from', 'stop_id_to', 'distance']].copy()

    return result_df


def calculate_pairwise_distances_api(
    gdf: gpd.GeoDataFrame,
    max_distance: float
) -> pd.DataFrame:
    """
    Computes pairwise distances between stops using GraphHopper/OSM API.
    Uses real walking routes instead of straight-line distances.

    Args:
        gdf: GeoDataFrame with stops (WGS84)
        max_distance: Maximum search distance (in meters)

    Returns:
        DataFrame with columns: stop_id_from, stop_id_to, distance, api_time_s
    """
    from tqdm import tqdm

    print(f"[TRANSFERS_API] Searching for stop pairs within {max_distance} meters...")

    # Convert to metric system for initial filtering
    gdf_metric = transform_to_metric(gdf.copy())

    # First find candidates using direct distance (fast)
    candidates_df = calculate_pairwise_distances(gdf_metric, max_distance)

    print(f"[TRANSFERS_API] {len(candidates_df)} candidate pairs found, computing real routes...")

    # Apply pair count limit if set
    if TRANSFERS_MAX_API_PAIRS is not None and len(candidates_df) > TRANSFERS_MAX_API_PAIRS:
        print(f"[TRANSFERS_API] Limit TRANSFERS_MAX_API_PAIRS={TRANSFERS_MAX_API_PAIRS} applied, computing only first {TRANSFERS_MAX_API_PAIRS} pairs")
        candidates_df = candidates_df.head(TRANSFERS_MAX_API_PAIRS)

    # For each candidate, compute the real distance via GraphHopper
    results = []

    # Create dictionary for fast coordinate access
    stop_coords = gdf.set_index('stop_id')[['stop_lat', 'stop_lon']].to_dict('index')

    for _, row in tqdm(candidates_df.iterrows(), total=len(candidates_df), desc="GraphHopper Requests"):
        from_stop = row['stop_id_from']
        to_stop = row['stop_id_to']

        from_coords = stop_coords[from_stop]
        to_coords = stop_coords[to_stop]

        result = get_walking_route(
            from_coords['stop_lat'],
            from_coords['stop_lon'],
            to_coords['stop_lat'],
            to_coords['stop_lon']
        )

        if result:
            distance_m, time_s = result
            # Filter by real distance
            if distance_m <= max_distance and distance_m > 0:
                results.append({
                    'stop_id_from': from_stop,
                    'stop_id_to': to_stop,
                    'distance': round(distance_m, 2),
                    'api_time_s': round(time_s, 2)
                })

    if not results:
        return pd.DataFrame(columns=['stop_id_from', 'stop_id_to', 'distance', 'api_time_s'])

    result_df = pd.DataFrame(results)
    print(f"[TRANSFERS_API] {len(result_df)} real routes found")

    return result_df


def calculate_transfers(
    max_distance: float = TRANSFERS_MAX_DISTANCE,
    walk_speed: float = TRANSFERS_WALKING_SPEED,
    use_cache: bool = True
) -> pd.DataFrame:
    """
    Computes possible transfers between stops based on distance.
    Uses caching to speed up repeated calls with the same parameters.

    Args:
        max_distance: Maximum walking distance (in meters)
        walk_speed: Walking speed (m/s)
        use_cache: Whether to use cache for loading/saving results

    Returns:
        DataFrame with columns: from_stop_id, to_stop_id, distance, min_transfer_time

    Example output Parquet file structure:
    | from_stop_id | to_stop_id | distance | min_transfer_time |
    |--------------|------------|----------|-------------------|
    | stop_001     | stop_002   | 45.23    | 32                |
    | stop_001     | stop_015   | 78.90    | 56                |
    | stop_002     | stop_001   | 45.23    | 32                |
    """

    # Check cache validity
    if use_cache and _check_cache_validity(max_distance, walk_speed):
        print(f"[TRANSFERS] Loading transfers from cache (max_distance={max_distance}m, walk_speed={walk_speed}m/s)...")
        transfers_df = pd.read_parquet(TRANSFERS_CACHE_PATH)
        print(f"[TRANSFERS] {len(transfers_df)} transfers loaded from cache")
        return transfers_df

    print(f"[TRANSFERS] Recomputing transfers (max_distance={max_distance}m, walk_speed={walk_speed}m/s)...")

    # Load stop data
    stops_path = CACHE_DIR / "stops.parquet"
    print(f"[TRANSFERS] Loading stops from {stops_path}...")
    stops_df = pd.read_parquet(stops_path)

    # Check for required columns
    required_cols = {"stop_id", "stop_name", "stop_lat", "stop_lon"}
    if not required_cols.issubset(stops_df.columns):
        raise ValueError(f"[TRANSFERS] Missing required columns: {required_cols - set(stops_df.columns)}")
    print(f"[TRANSFERS] {len(stops_df)} stops loaded")

    # Convert stop_id to string to avoid categorical issues during spatial join
    stops_df["stop_id"] = stops_df["stop_id"].astype(str)

    # Create GeoDataFrame with point geometry
    geometry = [Point(lon, lat) for lon, lat in zip(stops_df["stop_lon"], stops_df["stop_lat"])]
    gdf = gpd.GeoDataFrame(
        stops_df[["stop_id", "stop_name", "stop_lat", "stop_lon"]],
        geometry=geometry,
        crs="EPSG:4326"  # WGS84 (degrees)
    )

    # Compute distances depending on the selected mode
    print(f"[TRANSFERS] Mode: {TRANSFERS_MODE}")

    if TRANSFERS_MODE == "api":
        # Use API for real walking routes
        distance_df = calculate_pairwise_distances_api(gdf, max_distance)
    else:  # "direct" or any other value
        # Use direct Euclidean distance
        gdf_metric = transform_to_metric(gdf)
        distance_df = calculate_pairwise_distances(gdf_metric, max_distance)

    # Rename columns to match expected format
    joined = distance_df.rename(columns={'stop_id_from': 'from_stop_id', 'stop_id_to': 'to_stop_id'})

    # Compute minimum transfer time (round up!)
    if TRANSFERS_MODE == "api" and not TRANSFERS_USE_HUMAN_SPEED:
        # Use time directly from API
        if 'api_time_s' in joined.columns:
            joined['min_transfer_time'] = np.ceil(joined['api_time_s']).astype(int)
            print(f"[TRANSFERS] Using API times (TRANSFERS_USE_HUMAN_SPEED=False)")
        else:
            # Fallback to speed-based calculation if API time is missing
            joined['min_transfer_time'] = np.ceil(joined['distance'] / walk_speed).astype(int)
            print(f"[TRANSFERS] API time not available, using walk_speed")
    else:
        # Use walking speed calculation
        joined['min_transfer_time'] = np.ceil(joined['distance'] / walk_speed).astype(int)
        if TRANSFERS_USE_HUMAN_SPEED:
            print(f"[TRANSFERS] Using walking speed {walk_speed}m/s (TRANSFERS_USE_HUMAN_SPEED=True)")

    # Build final DataFrame
    transfers_df = joined[['from_stop_id', 'to_stop_id', 'distance', 'min_transfer_time']].copy()

    print(f"[TRANSFERS] {len(transfers_df)} possible transfers found")

    if len(transfers_df) > 0:
        # Optimize data types
        transfers_df["from_stop_id"] = transfers_df["from_stop_id"].astype("category")
        transfers_df["to_stop_id"] = transfers_df["to_stop_id"].astype("category")
        transfers_df["distance"] = transfers_df["distance"].astype("float32")
        transfers_df["min_transfer_time"] = transfers_df["min_transfer_time"].astype("Int32")

        # Sort for convenience
        transfers_df = transfers_df.sort_values(["from_stop_id", "distance"]).reset_index(drop=True)

        # Save results and parameters to cache
        if use_cache:
            print(f"[TRANSFERS] Saving transfers to cache...")
            transfers_df.to_parquet(TRANSFERS_CACHE_PATH, index=False)
            _save_cache_params(max_distance, walk_speed)
            print(f"[TRANSFERS] Cache saved to {TRANSFERS_CACHE_PATH}")

    return transfers_df
