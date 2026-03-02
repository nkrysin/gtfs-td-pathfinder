from __future__ import annotations

import heapq
import bisect
import re
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional, Any

import numpy as np
import pandas as pd

from src.model.timeutil import seconds_to_hhmmss, yyyymmdd_to_int
from src.model.td_graph_builder import TDGraph
from src.config import OUTPUT_DIR
from src.algo.path import PathStep, reconstruct_path_forward


@dataclass
class TDResult:
    """Forward TD-Dijkstra reachability result."""
    arrivals_s: np.ndarray       # best_arrival by stop indexes
    source_idx: int              # start index
    t0_s: int                    # start time (sec. from start of service day)
    reached_count: int           # how many stops were reached (including source)
    df: pd.DataFrame             # Table (stop_id, arrival_time_s, travel_time_s)
    output_path: Optional[str]   # Path to parquet (if saved), else None
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]]  # parent info: (u_idx, kind, meta)
    """
    Example:
    
    parents = [
        None, # source (A)
        (0, "ride", {"dep_time_s":28800, "arr_time_s":29400, "trip_id":"T1"}),  # A→B
        (1, "ride", {"dep_time_s":29400, "arr_time_s":30600, "trip_id":"T1"})   # B→C
    ]
    """
    graph: TDGraph               # reference to graph for path reconstruction

    def path_to(self, stop_id_or_idx: str | int) -> List[PathStep]:
        """
        Reconstructs the optimal path from the source to the given stop.

        Args:
            stop_id_or_idx: stop_id (str) like "C" or index (int)

        Returns:
            PathStep list representing the path from source to target stop.
            Empty list if the stop is unreachable or is the source.
        """
        # Resolve target index
        if isinstance(stop_id_or_idx, str):
            if stop_id_or_idx not in self.graph.stop_id_to_idx:
                return []
            target_idx = self.graph.stop_id_to_idx[stop_id_or_idx]
        else:
            target_idx = stop_id_or_idx

        return reconstruct_path_forward(
            target_idx=target_idx,
            source_idx=self.source_idx,
            parents=self.parents,
            arrivals_s=self.arrivals_s,
            graph=self.graph,
        )


def _sanitize_for_path(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def _relax_ride_edges_for_node(
    u_idx: int,
    cur_time_s: int,
    rides_of_u: Dict[int, Dict[str, np.ndarray]],
    best_arrival: np.ndarray,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    pq: List[Tuple[int, int]],
    t0_s: int,
    max_travel_time_s: Optional[int],
    transfer_slack_s: int,
) -> None:
    """
    Relaxation of ride arcs: for each (u->v) selects the best trip.
    - If the passenger arrived via trip T, first checks continuation of T (stay-on-board, without slack).
    - Otherwise finds the first departure with dep >= cur_time + slack (transfer).
    - For the first boarding (from source) no slack is applied.
    When best_arrival[v] improves, parent info is stored for path reconstruction.
    """

    # Determine which trip we arrived at u with (if we arrived by ride).
    # Needed for stay-on-board logic: if continuing the same trip, no slack needed.
    parent_info = parents[u_idx]
    incoming_trip_id: Optional[str] = None
    if parent_info is not None:
        _, kind, meta = parent_info
        if kind == "ride":
            incoming_trip_id = meta.get("trip_id")

    # Iterate over all directions u -> v and their "packs" (synchronized arrays dep/arr/trip/route).
    for v_idx, pack in rides_of_u.items():
        # Extract dep_s-sorted departure/arrival arrays.
        dep_s = pack["dep_s"]
        arr_s = pack["arr_s"]
        trip_ids = pack.get("trip_id")
        route_ids = pack.get("route_id")

        # No trips on u->v - skip.
        if dep_s.size == 0:
            continue

        best_cand: Optional[int] = None
        best_i: Optional[int] = None

        # STEP 1: Try stay-on-board (same trip, without slack).
        # If we arrived via trip T and it continues u->v, stay on it.
        if incoming_trip_id is not None and trip_ids is not None:
            # Find a departure of the same trip with dep >= cur_time (without slack!)
            i = bisect.bisect_left(dep_s, cur_time_s)
            while i < dep_s.size:
                if trip_ids[i] == incoming_trip_id:
                    # Found continuation of the same trip - best option
                    best_cand, best_i = int(arr_s[i]), i
                    break
                # If departure is already beyond cur_time + slack, further search is pointless
                # (any other trip will require slack, which we'll find in step 2)
                if dep_s[i] > cur_time_s + transfer_slack_s:
                    break
                i += 1

        # STEP 2: If no stay-on-board - look for a transfer (with slack).
        if best_cand is None:
            # Slack is only applied when transferring between trips (ride->ride).
            # After a walking transfer, no slack is needed - time already included in min_transfer_time.
            # At first boarding (parent_info is None) the passenger is already there - no slack needed.
            if parent_info is not None:
                _, kind, _ = parent_info
                if kind == "ride":
                    # Transfer between trips - apply slack
                    ready_after = cur_time_s + transfer_slack_s
                else:
                    # Arrived via transfer - slack already included in min_transfer_time
                    ready_after = cur_time_s
            else:
                ready_after = cur_time_s

            # Binary search: index of the first reachable departure (dep >= ready_after).
            i = bisect.bisect_left(dep_s, ready_after)

            # If a suitable departure was found - remember as candidate
            if i < dep_s.size:
                best_cand, best_i = int(arr_s[i]), i

        # If neither stay-on-board nor transfer found - skip this direction
        if best_cand is None or best_i is None:
            continue

        # (Optional) Total travel time limit: if arrival is too late relative to t0 - discard.
        if max_travel_time_s is not None and best_cand - t0_s > max_travel_time_s:
            continue

        # IMPORTANT for determinism: update only on strict (<) improvement.
        # If equal arrival time, parent is NOT overwritten - first found option remains.
        if best_cand < best_arrival[v_idx]:
            # Record new best arrival and add to queue
            best_arrival[v_idx] = best_cand
            heapq.heappush(pq, (best_cand, v_idx))

            # Path step metadata for reconstruction: dep/arr index/time as well as trip/route if available.
            meta = {
                "dep_idx": int(best_i),
                "dep_time_s": int(dep_s[best_i]),
                "arr_time_s": int(arr_s[best_i]),
            }
            if trip_ids is not None and best_i < len(trip_ids):
                meta["trip_id"] = str(trip_ids[best_i])
            if route_ids is not None and best_i < len(route_ids):
                meta["route_id"] = str(route_ids[best_i])

            # Record the parent for v: came from u via "ride" edge with the given metadata.
            parents[v_idx] = (u_idx, "ride", meta)


def _relax_transfer_edges_for_node(
    u_idx: int,
    cur_time_s: int,
    transfers_of_u: Dict[int, int],
    best_arrival: np.ndarray,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    pq: List[Tuple[int, int]],
    t0_s: int,
    max_travel_time_s: Optional[int],
    allow_initial_transfer: bool,
) -> None:
    """
    Relaxation of transfer arcs (walking connections): for each (u->v) adds min_transfer_time to cur_time.
    When best_arrival[v] improves, parent info is stored for path reconstruction.
    IMPORTANT: Transfers are only allowed after rides, to avoid chains of walking transfers.

    Args:
        u_idx: Index of the current stop
        cur_time_s: Current arrival time at u
        transfers_of_u: Transfer dict from u: {to_idx: min_transfer_time_s}
        best_arrival: Array of best arrival times
        parents: Parent array for path reconstruction
        pq: Priority queue
        t0_s: Start time
        max_travel_time_s: Maximum travel time
        allow_initial_transfer: Allow an initial transfer from the source
    """

    # Get parent info (how we arrived at u)
    parent_info = parents[u_idx]

    # If this is the source stop (parent_info == None) and initial transfers are forbidden, return
    if parent_info is None and not allow_initial_transfer:
        return

    # If the last step was a transfer, forbid the next transfer (avoid chains)
    if parent_info is not None:
        _, kind, _ = parent_info
        if kind == "transfer":
            return

    # Iterate over all available transfers from stop u
    for v_idx, dt_s in transfers_of_u.items():
        # Arrival time at v via walking: cur_time + transfer time
        cand = cur_time_s + dt_s

        # (Optional) Total travel time limit
        if max_travel_time_s is not None and cand - t0_s > max_travel_time_s:
            continue

        # IMPORTANT for determinism: update only on strict (<) improvement
        if cand < best_arrival[v_idx]:
            # Record new best arrival and add to queue
            best_arrival[v_idx] = cand
            heapq.heappush(pq, (cand, v_idx))

            # Path metadata: transfer duration
            meta = {
                "dt_s": dt_s,  # transfer duration in seconds
            }

            # Record the parent for v: came from u via "transfer" edge
            parents[v_idx] = (u_idx, "transfer", meta)


def td_dijkstra_forward(
    graph: TDGraph,
    source_stop_id: str,
    t0_s: int,
    *,
    date_like: str | int,
    max_travel_time_s: Optional[int] = None,
    transfer_slack_s: int = 0,
    allow_initial_transfer: bool = False,
    save_output: bool = True,
) -> TDResult:
    """
    Finds minimum arrival times at each stop from the source.
    Also tracks optimal paths for reconstruction.

    Args:
        graph: TDGraph from td_graph_builder (must contain:
               - idx_to_stop_id: List[str]
               - stop_id_to_idx: Dict[str,int]
               - rides: Dict[u_idx, Dict[v_idx, {'dep_s': np.ndarray, 'arr_s': np.ndarray}]]
        source_stop_id: Start stop (GTFS stop_id).
        t0_s: Start time in seconds from start of service day.
        date_like: Date for output file name (YYYY-MM-DD | YYYYMMDD | int YYYYMMDD).
        max_travel_time_s: Travel time limit (sec), if set.
        transfer_slack_s: Transfer buffer (sec) for ride arcs.
        allow_initial_transfer: Allow initial walking transfer from source.
                                Default: False (route must start with a ride).
        save_output: Saves parquet with reachability.

    Returns:
        TDResult with path information (parents) for reconstructing optimal routes.
    """

    # Total number of stops in the graph
    n = len(graph.idx_to_stop_id)
    # Find the index of the source stop (e.g. "A" -> 0)
    src_idx = graph.stop_id_to_idx[source_stop_id]

    # Initialization
    # "Infinity" constant for unreachable stops
    INF = np.iinfo(np.int64).max
    # Array of minimum arrival times. Initially all = INF, except the source.
    best_arrival = np.full(n, INF, dtype=np.int64)
    best_arrival[src_idx] = t0_s

    # Parent array: for each stop stores where and how we arrived
    # (u_idx, "ride"/"transfer", {meta}). Initially empty (None).
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]] = [None] * n

    # Priority queue (min-heap). Stores pairs (arrival time, stop index).
    pq: List[Tuple[int, int]] = [(t0_s, src_idx)]

    # While the queue is not empty - process the next stop by time
    while pq:
        # Extract the node with the smallest known arrival time
        cur_arrival, u_idx = heapq.heappop(pq)
        # Skip if this entry is stale (a better time has already been found)
        if cur_arrival != best_arrival[u_idx]:
            continue

        # Get all outgoing rides (edges) from stop u
        rides_of_u = graph.rides.get(u_idx, {})
        # Relax all "ride" edges (ride arcs)
        # For each direction (u→v), find the first departure dep >= cur_time + slack.
        _relax_ride_edges_for_node(
            u_idx=u_idx,
            cur_time_s=cur_arrival,
            rides_of_u=rides_of_u,
            best_arrival=best_arrival,
            parents=parents,
            pq=pq,
            t0_s=t0_s,
            max_travel_time_s=max_travel_time_s,
            transfer_slack_s=transfer_slack_s,
        )

        # Get all walking transfers from stop u
        transfers_of_u = graph.transfers.get(u_idx, {})
        # Relax all "transfer" edges (transfer arcs)
        # For each direction (u→v), add walking time to the current time.
        _relax_transfer_edges_for_node(
            u_idx=u_idx,
            cur_time_s=cur_arrival,
            transfers_of_u=transfers_of_u,
            best_arrival=best_arrival,
            parents=parents,
            pq=pq,
            t0_s=t0_s,
            max_travel_time_s=max_travel_time_s,
            allow_initial_transfer=allow_initial_transfer,
        )

    # Mask of reachable stops (best_arrival < INF)
    reachable_mask = best_arrival < INF
    reached_count = int(reachable_mask.sum())

    # Convert results to a DataFrame
    stop_ids = np.array(graph.idx_to_stop_id, dtype=object)
    df = pd.DataFrame({
        "stop_id": stop_ids[reachable_mask],
        "arrival_time_s": best_arrival[reachable_mask].astype(np.int64),
    })
    # Add travel_time_s = arrival_time_s - t0_s column
    df["travel_time_s"] = (df["arrival_time_s"] - t0_s).astype(np.int64)

    print(f"[TD-Dijkstra] Stops reached: {reached_count} of {n}. From stop: {source_stop_id}.")

    output_path = None
    if save_output:
        date_int = yyyymmdd_to_int(date_like)
        t_label = seconds_to_hhmmss(t0_s).replace(":", "")
        src_label = _sanitize_for_path(source_stop_id)
        output_name = f"reachable_{date_int}_{t_label}_from_{src_label}.parquet"
        path = OUTPUT_DIR / output_name
        df.to_parquet(path, index=False)
        output_path = str(path)
        print(f"[TD-Dijkstra] Result saved: {output_path}")

    # Return a TDResult object - complete set of algorithm results
    return TDResult(
        arrivals_s=best_arrival,          # array of minimum arrival times
        source_idx=src_idx,               # source index
        t0_s=t0_s,                        # start time (seconds)
        reached_count=reached_count,      # number of stops reached
        df=df,                            # result table (stop_id, arrival_time, travel_time)
        output_path=output_path,          # path to parquet (or None)
        parents=parents,                  # parent array for path reconstruction
        graph=graph,                      # reference to the original TDGraph (not a copy!)
    )