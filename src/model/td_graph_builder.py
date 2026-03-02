from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List
import numpy as np
import pandas as pd
import pickle

from src.reader.loader import read_table
from .service_filter import get_active_services
from .timeutil import hhmmss_to_seconds, yyyymmdd_to_int
from src.transfers.transfers import calculate_transfers
from src.config import OUTPUT_DIR

@dataclass
class TDGraph:
    # Class representing the Time-Dependent Graph (TDGraph).

    # Mapping of stop_id (string) -> numeric index.
    stop_id_to_idx: Dict[str, int]

    # List of indices -> stop_id (for reverse lookup).
    idx_to_stop_id: List[str]

    # rides[from_idx][to_idx] = { "dep_s": np.ndarray, "arr_s": np.ndarray, "trip_id": np.ndarray, "route_id": np.ndarray }
    # Main structure: [from_idx][to_idx] contains sorted arrays of all trips between stops.

    rides: Dict[int, Dict[int, Dict[str, np.ndarray]]]

    # transfers[from_idx][to_idx] = min_transfer_time_s (int)
    # Transfer dictionary: [from_idx][to_idx] contains the minimum transfer time in seconds.
    transfers: Dict[int, Dict[int, int]]

def _output_path_for(date_like) -> str:
    # Helper function to build the path to the cache/output file based on the date.
    d = yyyymmdd_to_int(date_like)
    return OUTPUT_DIR / f"td_graph_{d}.pkl"

def save_td_graph(graph: TDGraph, date_like) -> str:
    # Saves the TDGraph object as a Pickle file in the OUTPUT_DIR directory.
    path = _output_path_for(date_like)
    with open(path, "wb") as f:
        pickle.dump(graph, f, protocol=pickle.HIGHEST_PROTOCOL)
    return str(path)

def load_td_graph_if_exists(date_like) -> TDGraph | None:
    # Loads the TDGraph from the Pickle file if it exists (used as cache).
    path = _output_path_for(date_like)
    if path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    return None


def build_td_graph_for_date(date_like: str | int) -> TDGraph:
    # Main function: builds the TDGraph for a given date using GTFS data.

    stops = read_table("stops")
    st = read_table("stop_times")
    cal = read_table("calendar")

    # calendar_dates is optional
    try:
        cal_dates = read_table("calendar_dates")
    except Exception:
        cal_dates = pd.DataFrame()

    required_cols = {"trip_id", "stop_id", "arrival_time", "departure_time", "stop_sequence", "route_id", "service_id"}
    missing = required_cols - set(st.columns)
    if missing:
        # Verify that enriched columns are present, which the loader should have added (route_id/service_id).
        raise KeyError(f"stop_times.parquet does not contain mandatory fields. {sorted(missing)}. Restart loader.py")

    # Get the active service_ids for the specified date.
    active = set(get_active_services(cal, cal_dates, date_like))

    # Filter stop_times to keep only active trips.
    st = st[st["service_id"].astype(str).isin(active)].copy()

    # Convert times to seconds since midnight (supports >24 hours).
    st["arr_s"] = st["arrival_time"].map(hhmmss_to_seconds)
    st["dep_s"] = st["departure_time"].map(hhmmss_to_seconds)

    # Sort by trip_id and stop sequence.
    st.sort_values(["trip_id", "stop_sequence"], inplace=True)

    # Group by trip (trip_id) and shift the 'stop_id' column up by 1 (shift(-1)).
    # This places the stop_id of the next stop (v) in the same row as the current stop (u).
    st["next_stop_id"] = st.groupby("trip_id")["stop_id"].shift(-1)

    # Similarly shift the arrival time ('arr_s'). 'arr_uv' is the arrival time at 'next_stop_id' (stop v).
    st["arr_uv"] = st.groupby("trip_id")["arr_s"].shift(-1)

    # Drop rows where 'next_stop_id' or 'arr_uv' is NaN.
    # (This automatically removes the last stop of each trip, which has no "next" stop.)
    edges = st.dropna(subset=["next_stop_id", "arr_uv"]).copy()

    # Create a unique, ordered index of all stop_ids from 'stops'.
    stop_ids = pd.Index(stops["stop_id"].astype(str).unique())

    # Create a dictionary for fast conversion: stop_id (string) -> idx (int).
    stop_id_to_idx = {sid: i for i, sid in enumerate(stop_ids)}

    # Create a list for reverse conversion: idx (int) -> stop_id (string).
    idx_to_stop_id = stop_ids.tolist()

    # Convert stop_id (u) to numeric 'from_idx' using the created dictionary.
    edges["from_idx"] = edges["stop_id"].astype(str).map(stop_id_to_idx)

    # Convert next_stop_id (v) to numeric 'to_idx'.
    edges["to_idx"] = edges["next_stop_id"].astype(str).map(stop_id_to_idx)

    # Remove edges referencing stop_ids not present in 'stops.parquet' (they received NaN from .map).
    edges.dropna(subset=["from_idx", "to_idx"], inplace=True)

    # Perform ONE large sort here, by indices and departure time.
    edges.sort_values(["from_idx", "to_idx", "dep_s"], inplace=True)

    rides: Dict[int, Dict[int, Dict[str, np.ndarray]]] = {}

    def pack_group(df: pd.DataFrame) -> Dict[str, np.ndarray]:
        # df is already sorted by dep_s thanks to sort_values before groupby
        return {
            "dep_s": df["dep_s"].to_numpy(dtype=np.int64),
            "arr_s": df["arr_uv"].to_numpy(dtype=np.int64),
            "trip_id": df["trip_id"].astype(str).to_numpy(),
            "route_id": df["route_id"].astype(str).to_numpy(),
        }

    for (u, v), g in edges.groupby(["from_idx", "to_idx"], sort=False):
        # Convert indices to int, as they may be numpy types (e.g. np.int64)
        rides.setdefault(int(u), {})[int(v)] = pack_group(g)

    # Load the calculated transfers
    print("[TD-GRAPH] Loading calculated transfers...")
    transfers_df = calculate_transfers(use_cache=True)

    # Convert transfers to an index dictionary
    transfers: Dict[int, Dict[int, int]] = {}

    if len(transfers_df) > 0:
        # Convert stop_ids to indices
        transfers_df["from_idx"] = transfers_df["from_stop_id"].astype(str).map(stop_id_to_idx)
        transfers_df["to_idx"] = transfers_df["to_stop_id"].astype(str).map(stop_id_to_idx)

        # Filter transfers to keep only those referencing existing stops
        transfers_df = transfers_df.dropna(subset=["from_idx", "to_idx"]).copy()
        transfers_df["from_idx"] = transfers_df["from_idx"].astype(int)
        transfers_df["to_idx"] = transfers_df["to_idx"].astype(int)

        # Fill the transfers dictionary
        for _, row in transfers_df.iterrows():
            from_idx = row["from_idx"]
            to_idx = row["to_idx"]
            min_time = int(row["min_transfer_time"])

            if from_idx not in transfers:
                transfers[from_idx] = {}
            transfers[from_idx][to_idx] = min_time

        print(f"[TD-GRAPH] {len(transfers_df)} transfers integrated into graph")
    else:
        print("[TD-GRAPH] No transfers found")

    return TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers
    )