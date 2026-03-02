"""
Module for computing real walking routes via API.
"""

import requests
from typing import Optional, Tuple
from src.config import GRAPHHOPPER_URL, OSM_URL


def _get_walking_route_graphhopper(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    timeout: int = 10
) -> Optional[Tuple[float, float]]:
    """
    Retrieves the real distance and time of a walking route via the GraphHopper API.
    Uses the "foot" profile for walking route calculation.

    Args:
        lat1, lon1: Start coordinates (WGS84/EPSG:4326)
        lat2, lon2: Target coordinates (WGS84/EPSG:4326)
        timeout: Request timeout in seconds

    Returns:
        Tuple[float, float]: (distance in meters, time in seconds) or None on error
    """
    params = {
        'point': [
            f'{lat1},{lon1}',
            f'{lat2},{lon2}'
        ],
        'profile': 'foot',
        'calc_points': 'false',
        'points_encoded': 'false',
        'instructions': 'false'
    }

    headers = {'User-Agent': 'python-requests/2.21.0'}

    try:
        response = requests.get(GRAPHHOPPER_URL, params=params, headers=headers, timeout=timeout)
        response.raise_for_status()

        data = response.json()

        if 'paths' in data and len(data['paths']) > 0:
            path = data['paths'][0]
            distance_m = path.get('distance', 0)
            time_s = path.get('time', 0) / 1000
            return (distance_m, time_s)
        else:
            # No routes available
            return None

    except requests.exceptions.Timeout:
        print(f"[GRAPHHOPPER] Timeout for request: {lat1},{lon1} -> {lat2},{lon2}")
        return None
    except requests.exceptions.RequestException as e:
        print(f"[GRAPHHOPPER] Request error: {e}")
        return None
    except (KeyError, ValueError, TypeError) as e:
        print(f"[GRAPHHOPPER] Error parsing response: {e}")
        return None

def _get_walking_route_osm(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    timeout: int = 10
) -> Optional[Tuple[float, float]]:
    """
    Retrieves the real distance and time of a walking route via the OSM API.
    Uses the "foot" profile for walking route calculation.

    Args:
        lat1, lon1: Start coordinates (WGS84/EPSG:4326)
        lat2, lon2: Target coordinates (WGS84/EPSG:4326)
        timeout: Request timeout in seconds

    Returns:
        Tuple[float, float]: (distance in meters, time in seconds) or None on error
    """

    coordinates = f"{lon1},{lat1};{lon2},{lat2}"
    url = f"{OSM_URL}{coordinates}"

    params = {
        'overview': 'false',
        'geometries': 'geojson',
        'steps': 'false'
    }

    headers = {'User-Agent': 'python-requests/2.21.0'}

    try:
        response = requests.get(url, params=params, headers=headers, timeout=timeout)
        response.raise_for_status()

        data = response.json()

        if 'routes' in data and len(data['routes']) > 0:
            route = data['routes'][0]
            distance_m = route.get('distance', 0)
            time_s = distance_m
            return (distance_m, time_s)
        else:
            # No routes available
            return None

    except requests.exceptions.Timeout:
        print(f"[OSM] Timeout for request: {lat1},{lon1} -> {lat2},{lon2}")
        return None
    except requests.exceptions.RequestException as e:
        print(f"[OSM] Request error: {e}")
        return None
    except (KeyError, ValueError, TypeError) as e:
        print(f"[OSM] Error parsing response: {e}")
        return None


def get_walking_route(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    timeout: int = 10
) -> Optional[Tuple[float, float]]:
    """
    Retrieves the real distance and time of a walking route with automatic fallback.
    First tries the GraphHopper API; on failure switches to OSM.

    Args:
        lat1, lon1: Start coordinates (WGS84/EPSG:4326)
        lat2, lon2: Target coordinates (WGS84/EPSG:4326)
        timeout: Request timeout in seconds

    Returns:
        Tuple[float, float]: (distance in meters, time in seconds) or None on error
    """
    result = _get_walking_route_graphhopper(lat1, lon1, lat2, lon2, timeout)
    if result is not None and result[0] > 0:
        return result

    result = _get_walking_route_osm(lat1, lon1, lat2, lon2, timeout)
    if result is not None and result[0] > 0:
        return result

    return None


def _get_test_stops_from_bounds() -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """
        Fetches two random stops from cache/stops.parquet within the GraphHopper API bounds.
        Bounds: lon_min=11.5050806, lon_max=12.3039502, lat_min=49.9568502, lat_max=50.4411415

    Returns:
        Tuple[Tuple[float, float], Tuple[float, float]]: ((lat1, lon1), (lat2, lon2)) or None on error
    """
    import pandas as pd
    from src.config import CACHE_DIR

    LON_MIN, LON_MAX = 11.5050806, 12.3039502
    LAT_MIN, LAT_MAX = 49.9568502, 50.4411415

    stops_path = CACHE_DIR / "stops.parquet"

    if not stops_path.exists():
        print(f"[TEST_STOPS] Error: {stops_path} does not exist")
        return None

    try:
        stops_df = pd.read_parquet(stops_path)

        filtered = stops_df[
            (stops_df['stop_lon'] >= LON_MIN) &
            (stops_df['stop_lon'] <= LON_MAX) &
            (stops_df['stop_lat'] >= LAT_MIN) &
            (stops_df['stop_lat'] <= LAT_MAX)
        ]

        if len(filtered) < 2:
            print(f"[TEST_STOPS] Not enough stops found within bounds: {len(filtered)}")
            return None

        sample = filtered.sample(n=2)
        stops = sample[['stop_lat', 'stop_lon']].values

        stop1 = (float(stops[0][0]), float(stops[0][1]))
        stop2 = (float(stops[1][0]), float(stops[1][1]))

        print(f"[TEST_STOPS] Selected stops:")
        print(f"  Stop 1: lat={stop1[0]:.6f}, lon={stop1[1]:.6f}")
        print(f"  Stop 2: lat={stop2[0]:.6f}, lon={stop2[1]:.6f}")

        return (stop1, stop2)

    except Exception as e:
        print(f"[TEST_STOPS] Error loading: {e}")
        return None


if __name__ == "__main__":
    """
        Selects two random stops within the GraphHopper bounds,
        computes routes with both APIs and compares the results (distance, time, speed).
    """
    result = _get_test_stops_from_bounds()
    (lat_a, lon_a), (lat_b, lon_b) = result

    result_graphhopper = _get_walking_route_graphhopper(lat_a, lon_a, lat_b, lon_b)
    print(f"[GRAPHHOPPER] Walking: {result_graphhopper[0]:.0f} meters; "
          f"Time: ~{result_graphhopper[1]} s; "
          f"Speed: {result_graphhopper[0]/result_graphhopper[1]} m/s")

    result_osm = _get_walking_route_osm(lat_a, lon_a, lat_b, lon_b)
    print(f"[OSM] Walking: {result_osm[0]:.0f} meters; "
          f"Time: ~{result_osm[1]} s; "
          f"Speed: {result_osm[0]/result_osm[1]} m/s")

    print(f"Difference (GRAPHHOPPER-OSM): {result_graphhopper[0]-result_osm[0]:.0f}, "
          f"Time: {result_graphhopper[1]-result_osm[1]:.0f} s; "
          f"Speed: {result_graphhopper[0]/result_graphhopper[1]-result_osm[0]/result_osm[1]:.3f} m/s" )
