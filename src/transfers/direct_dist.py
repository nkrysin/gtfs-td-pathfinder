"""
Module for computing direct (straight-line) distances between points.
Uses Euclidean distance in the metric coordinate system.
"""

import geopandas as gpd
import numpy as np
from typing import Union
from src.config import METRIC_CRS, SOURCE_CRS


def transform_to_metric(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Transforms a GeoDataFrame from WGS84 (EPSG:4326) to a metric coordinate system (EPSG:3035).

    Args:
        gdf: GeoDataFrame with WGS84 coordinates

    Returns:
        GeoDataFrame with metric coordinates
    """
    print(f"[DIRECT_DIST] Coordinate transformation from {SOURCE_CRS} to {METRIC_CRS}...")
    gdf_metric = gdf.to_crs(METRIC_CRS)

    # Extract coordinates in meters for easy access
    gdf_metric["x_m"] = gdf_metric.geometry.x
    gdf_metric["y_m"] = gdf_metric.geometry.y

    return gdf_metric


def calculate_euclidean_distance(
    x1: Union[np.ndarray, float],
    y1: Union[np.ndarray, float],
    x2: Union[np.ndarray, float],
    y2: Union[np.ndarray, float]
) -> Union[np.ndarray, float]:
    """
    Computes the Euclidean distance between two points or arrays of points.

    Args:
        x1, y1: Coordinates of the first point(s)
        x2, y2: Coordinates of the second point(s)

    Returns:
        Distance in meters
    """
    return np.sqrt((x2 - x1)**2 + (y2 - y1)**2)
