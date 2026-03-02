"""
Path reconstruction utilities for TD-Dijkstra algorithms.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict, Any

import numpy as np

from src.model.td_graph_builder import TDGraph


@dataclass
class PathStep:
    """
    A single step on the optimal path.
    """
    from_stop_id: str
    to_stop_id: str
    kind: str  # "ride" or "transfer"
    dep_time_s: Optional[int] = None
    arr_time_s: Optional[int] = None
    trip_id: Optional[str] = None
    route_id: Optional[str] = None
    dt_s: Optional[int] = None  # duration for transfers


def reconstruct_path_forward(
    target_idx: int,
    source_idx: int,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    arrivals_s: np.ndarray,
    graph: TDGraph,
) -> List[PathStep]:
    """
    Reconstructs the path from source to target for the forward algorithm (forward TD-Dijkstra).
    Traverses the parents array backwards from target to source.

    Args:
        target_idx: Index of the target stop
        source_idx: Index of the source stop
        parents: Parent array (u_idx, kind, meta)
        arrivals_s: Arrival times array
        graph: TDGraph for index-to-stop_id conversion

    Returns:
        PathStep list from source to target. Empty list if path does not exist.
    """
    # Check whether the target is reachable
    INF = np.iinfo(np.int64).max
    if arrivals_s[target_idx] >= INF:
        return []

    # Traverse the path from target to source
    path_reversed = []
    current_idx = target_idx

    while current_idx != source_idx:
        parent_info = parents[current_idx]
        if parent_info is None:
            # Should not happen if the target is reachable
            return []

        u_idx, kind, meta = parent_info
        from_stop_id = graph.idx_to_stop_id[u_idx]
        to_stop_id = graph.idx_to_stop_id[current_idx]

        if kind == "ride":
            step = PathStep(
                from_stop_id=from_stop_id,
                to_stop_id=to_stop_id,
                kind="ride",
                dep_time_s=meta["dep_time_s"],
                arr_time_s=meta["arr_time_s"],
                trip_id=meta.get("trip_id"),
                route_id=meta.get("route_id"),
            )
        elif kind == "transfer":
            step = PathStep(
                from_stop_id=from_stop_id,
                to_stop_id=to_stop_id,
                kind="transfer",
                dt_s=meta["dt_s"],
                arr_time_s=arrivals_s[current_idx],
            )
        else:
            # Unknown edge type
            return []

        path_reversed.append(step)
        current_idx = u_idx

    # Reverse the path to get the source → target direction
    return list(reversed(path_reversed))


def reconstruct_path_backward(
    source_idx: int,
    target_idx: int,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    departures_s: np.ndarray,
    graph: TDGraph,
) -> List[PathStep]:
    """
    Reconstructs the path from source to target for the backward algorithm (backward TD-Dijkstra).
    Traverses the parents array forwards from source to target.

    Args:
        source_idx: Index of the source stop
        target_idx: Index of the target stop
        parents: Parent array (v_idx, kind, meta) - in reverse direction
        departures_s: Departure times array
        graph: TDGraph for index-to-stop_id conversion

    Returns:
        PathStep list from source to target. Empty list if path does not exist.
    """
    # Check whether the source is reachable (in the backward search)
    MINF = np.iinfo(np.int64).min
    if departures_s[source_idx] <= MINF:
        return []

    # In the backward algorithm, parents[u] = (v, kind, meta) means one can go from u to v.
    # We need to build the path from source_idx to target_idx.
    # Strategy: traverse the parent graph from the source, following the chain.

    # Build children index: where can one go from each node
    # parents[u] = (v, kind, meta) means: from u we go to v
    children: Dict[int, List[Tuple[int, str, Dict[str, Any]]]] = {}
    for u_idx, parent_info in enumerate(parents):
        if parent_info is not None:
            v_idx, kind, meta = parent_info
            if u_idx not in children:
                children[u_idx] = []
            children[u_idx].append((v_idx, kind, meta))

    # Traverse the path from source to target
    path: List[PathStep] = []
    current_idx = source_idx

    while current_idx != target_idx:
        if current_idx not in children:
            # No path from the current node
            return []

        # Select the first child (in a deterministic algorithm there should be one)
        if len(children[current_idx]) == 0:
            return []

        next_idx, kind, meta = children[current_idx][0]
        from_stop_id = graph.idx_to_stop_id[current_idx]
        to_stop_id = graph.idx_to_stop_id[next_idx]

        if kind == "ride":
            step = PathStep(
                from_stop_id=from_stop_id,
                to_stop_id=to_stop_id,
                kind="ride",
                dep_time_s=meta["dep_time_s"],
                arr_time_s=meta["arr_time_s"],
                trip_id=meta.get("trip_id"),
                route_id=meta.get("route_id"),
            )
        elif kind == "transfer":
            # For transfer we need to compute the arrival time
            dep_time = departures_s[current_idx]
            dt_s = meta["dt_s"]
            step = PathStep(
                from_stop_id=from_stop_id,
                to_stop_id=to_stop_id,
                kind="transfer",
                dep_time_s=int(dep_time),
                arr_time_s=int(dep_time + dt_s),
                dt_s=dt_s,
            )
        else:
            # Unknown edge type
            return []

        path.append(step)
        current_idx = next_idx

    return path