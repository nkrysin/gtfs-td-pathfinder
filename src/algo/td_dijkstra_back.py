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
from src.algo.path import PathStep, reconstruct_path_backward


@dataclass
class TDBackwardResult:
    """
    Result of the backward TD-Dijkstra (who can reach the target on time).
    """
    departures_s: np.ndarray       # best departure time by stop indexes
    target_idx: int                # index of the target stop
    target_time_s: int             # target arrival time (sec. from start of day)
    reached_count: int             # how many stops can reach the target
    df: pd.DataFrame               # table (stop_id, latest_departure_s, travel_time_s)
    output_path: Optional[str]     # path to parquet (or None)
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]]    # parent info for path reconstruction
    graph: TDGraph                 # reference to the graph

    def path_to(self, stop_id_or_idx: str | int) -> List[PathStep]:
        """
        Reconstructs the optimal path from the given stop to the target stop.

        Args:
            stop_id_or_idx: stop_id (str) or index (int) of the source stop

        Returns:
            PathStep list representing the path from source to target stop.
            Empty list if the stop is unreachable or is the target.
        """
        # Resolve source index
        if isinstance(stop_id_or_idx, str):
            if stop_id_or_idx not in self.graph.stop_id_to_idx:
                return []
            source_idx = self.graph.stop_id_to_idx[stop_id_or_idx]
        else:
            source_idx = stop_id_or_idx

        return reconstruct_path_backward(
            source_idx=source_idx,
            target_idx=self.target_idx,
            parents=self.parents,
            departures_s=self.departures_s,
            graph=self.graph,
        )


def _sanitize_for_path(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def _build_reverse_rides(graph: TDGraph) -> Dict[int, Dict[int, Dict[str, np.ndarray]]]:
    """
    Builds a reversed structure for ride edges: for each direction v->u
    creates arrays sorted by arrival time (arr_s).

    Returns:
        reverse_rides[to_idx][from_idx] = {
            "arr_s": sorted array of arrival times,
            "dep_s": corresponding array of departure times,
            "trip_id": array of trip IDs,
            "route_id": array of route IDs
        }
    """
    reverse_rides: Dict[int, Dict[int, Dict[str, np.ndarray]]] = {}

    # Iterate over all forward edges
    for from_idx, destinations in graph.rides.items():
        for to_idx, pack in destinations.items():
            dep_s = pack["dep_s"]
            arr_s = pack["arr_s"]
            trip_ids = pack.get("trip_id")
            route_ids = pack.get("route_id")

            # Sort by arrival time for backward search
            sort_indices = np.argsort(arr_s)

            # Create reverse edge: to_idx -> from_idx
            if to_idx not in reverse_rides:
                reverse_rides[to_idx] = {}

            reverse_rides[to_idx][from_idx] = {
                "arr_s": arr_s[sort_indices],
                "dep_s": dep_s[sort_indices],
            }

            if trip_ids is not None:
                reverse_rides[to_idx][from_idx]["trip_id"] = trip_ids[sort_indices]
            if route_ids is not None:
                reverse_rides[to_idx][from_idx]["route_id"] = route_ids[sort_indices]

    return reverse_rides


def _build_reverse_transfers(graph: TDGraph) -> Dict[int, Dict[int, int]]:
    """
    Builds a reversed structure for transfers: for each u->v creates v->u.

    Returns:
        reverse_transfers[to_idx][from_idx] = min_transfer_time_s
    """
    reverse_transfers: Dict[int, Dict[int, int]] = {}

    for from_idx, destinations in graph.transfers.items():
        for to_idx, dt_s in destinations.items():
            if to_idx not in reverse_transfers:
                reverse_transfers[to_idx] = {}
            reverse_transfers[to_idx][from_idx] = dt_s

    return reverse_transfers


def _relax_ride_edges_backward(
    v_idx: int,
    cur_time_s: int,
    reverse_rides_of_v: Dict[int, Dict[str, np.ndarray]],
    best_depart: np.ndarray,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    pq: List[Tuple[int, int]],
    target_time_s: int,
    max_travel_time_s: Optional[int],
    transfer_slack_s: int,
) -> None:
    """
    Relaxation of ride edges in the backward direction: for each (v<-u) selects the best trip.
    - If the next step (forward) is the same trip T, finds it without slack (stay-on-board).
    - Otherwise finds the last trip with arr <= cur_time - slack (transfer).
    - For the last arrival at the target no slack is applied.
    When best_depart[u] improves, parent info is stored for path reconstruction.

    Args:
        v_idx: Index of the current stop
        cur_time_s: Current best departure time from v
        reverse_rides_of_v: Reversed edges from v
        best_depart: Array of best departure times
        parents: Parent array
        pq: Priority queue (Max-Heap via -time)
        target_time_s: Target arrival time
        max_travel_time_s: Max. travel time
        transfer_slack_s: Transfer buffer
    """
    # Determine which trip we "depart" from v (in the backward direction this is the next forward step).
    # Needed for stay-on-board logic: if continuing the same trip, no slack needed.
    parent_info = parents[v_idx]
    outgoing_trip_id: Optional[str] = None
    if parent_info is not None:
        _, kind, meta = parent_info
        if kind == "ride":
            outgoing_trip_id = meta.get("trip_id")

    # Iterate over all backward directions v <- u
    for u_idx, pack in reverse_rides_of_v.items():
        arr_s = pack["arr_s"]  # sorted in ascending order
        dep_s = pack["dep_s"]
        trip_ids = pack.get("trip_id")
        route_ids = pack.get("route_id")

        if arr_s.size == 0:
            continue

        best_cand: Optional[int] = None
        best_i: Optional[int] = None

        # STEP 1: Try stay-on-board (same trip, without slack).
        # If the next step (forward) is trip T, look for T among trips u->v.
        if outgoing_trip_id is not None and trip_ids is not None:
            # Find the last trip of the same trip with arr <= cur_time (without slack!)
            i = bisect.bisect_right(arr_s, cur_time_s) - 1
            while i >= 0:
                if trip_ids[i] == outgoing_trip_id:
                    # Found the same trip - best option (stay-on-board)
                    best_cand, best_i = int(dep_s[i]), i
                    break
                # If already too early (earlier than cur_time - slack), further search is pointless
                # (any other trip will require slack, which we'll find in step 2)
                if arr_s[i] < cur_time_s - transfer_slack_s:
                    break
                i -= 1

        # STEP 2: If no stay-on-board - look for a transfer (with slack).
        if best_cand is None:
            # Slack is only applied when transferring between trips (ride->ride).
            # After a walking transfer, no slack needed - time already included in min_transfer_time.
            # At the last arrival (parent_info is None) the passenger arrives directly - no slack needed.
            if parent_info is not None:
                _, kind, _ = parent_info
                if kind == "ride":
                    # Transfer between trips - apply slack (subtract in backward direction)
                    latest_arrival = cur_time_s - transfer_slack_s
                else:
                    # Arrived via transfer - slack already included in min_transfer_time
                    latest_arrival = cur_time_s
            else:
                latest_arrival = cur_time_s

            # Binary search: last trip with arr <= latest_arrival
            i = bisect.bisect_right(arr_s, latest_arrival) - 1

            # If a suitable departure was found - remember as candidate
            if i >= 0:
                best_cand, best_i = int(dep_s[i]), i

        # If neither stay-on-board nor transfer found - skip this direction
        if best_cand is None or best_i is None:
            continue

        # (Optional) Total travel time limit
        if max_travel_time_s is not None and target_time_s - best_cand > max_travel_time_s:
            continue

        # IMPORTANT: Update only on strict (>) improvement (later = better)
        if best_cand > best_depart[u_idx]:
            best_depart[u_idx] = best_cand
            # Use negative time for Max-Heap
            heapq.heappush(pq, (-best_cand, u_idx))

            # Metadata for path reconstruction
            meta = {
                "dep_idx": int(best_i),
                "dep_time_s": int(dep_s[best_i]),
                "arr_time_s": int(arr_s[best_i]),
            }
            if trip_ids is not None and best_i < len(trip_ids):
                meta["trip_id"] = str(trip_ids[best_i])
            if route_ids is not None and best_i < len(route_ids):
                meta["route_id"] = str(route_ids[best_i])

            # Record that u is reached from v via a ride
            parents[u_idx] = (v_idx, "ride", meta)


def _relax_transfer_edges_backward(
    v_idx: int,
    cur_time_s: int,
    reverse_transfers_of_v: Dict[int, int],
    best_depart: np.ndarray,
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]],
    pq: List[Tuple[int, int]],
    target_time_s: int,
    max_travel_time_s: Optional[int],
    allow_initial_transfer: bool,
) -> None:
    """
    Relaxation of transfer edges in the backward direction: for each (v<-u) subtracts transfer time.

    Args:
        v_idx: Index of the current stop
        cur_time_s: Current best departure time from v
        reverse_transfers_of_v: Reversed transfers from v
        best_depart: Array of best departure times
        parents: Parent array
        pq: Priority queue
        target_time_s: Target time
        max_travel_time_s: Max. travel time
        allow_initial_transfer: Allow final transfer to target
    """
    # Get parent info (how we arrived at v)
    parent_info = parents[v_idx]

    # If this is the target stop (parent_info == None) and final transfers are forbidden, return
    if parent_info is None and not allow_initial_transfer:
        return

    # If the last step was a transfer, forbid the next transfer (avoid chains)
    if parent_info is not None:
        _, kind, _ = parent_info
        if kind == "transfer":
            return

    # Iterate over all reversed transfers v <- u
    for u_idx, dt_s in reverse_transfers_of_v.items():
        # Departure time from u: must leave dt_s earlier
        cand = cur_time_s - dt_s

        # (Optional) Total travel time limit
        if max_travel_time_s is not None and target_time_s - cand > max_travel_time_s:
            continue

        # IMPORTANT: Update only on strict (>) improvement
        if cand > best_depart[u_idx]:
            best_depart[u_idx] = cand
            heapq.heappush(pq, (-cand, u_idx))

            # Metadata for path reconstruction
            meta = {
                "dt_s": dt_s,
            }

            # Record that u is reached from v via a transfer
            parents[u_idx] = (v_idx, "transfer", meta)


def td_dijkstra_backward(
    graph: TDGraph,
    target_stop_id: str,
    target_time_s: int,
    *,
    date_like: str | int,
    max_travel_time_s: Optional[int] = None,
    transfer_slack_s: int = 0,
    allow_final_transfer: bool = True,
    save_output: bool = True,
) -> TDBackwardResult:
    """
    Backward TD-Dijkstra: finds for each stop the latest departure time
    to reach the target stop by the given time.

    Args:
        graph: TDGraph from td_graph_builder
        target_stop_id: Target stop (GTFS stop_id)
        target_time_s: Target arrival time in seconds
        date_like: Date for output file name
        max_travel_time_s: Travel time limit
        transfer_slack_s: Transfer buffer
        allow_final_transfer: Allow final transfer to the target
        save_output: Save parquet

    Returns:
        TDBackwardResult with path information
    """
    # Total number of stops in the graph
    n = len(graph.idx_to_stop_id)

    # Find the index of the target stop
    target_idx = graph.stop_id_to_idx[target_stop_id]

    # Build reversed structures
    print("[TD-Dijkstra-Backward] Building reversed ride structures...")
    reverse_rides = _build_reverse_rides(graph)
    print("[TD-Dijkstra-Backward] Building reversed transfer structures...")
    reverse_transfers = _build_reverse_transfers(graph)

    # Initialization
    # "Minus infinity" constant for unreachable stops
    MINF = np.iinfo(np.int64).min

    # Array of best departure times. Initially all = MINF, except the target.
    best_depart = np.full(n, MINF, dtype=np.int64)
    best_depart[target_idx] = target_time_s

    # Parent array: for each stop stores where and how it was reached (in reverse direction)
    parents: List[Optional[Tuple[int, str, Dict[str, Any]]]] = [None] * n

    # Priority queue (Max-Heap via negative values)
    pq: List[Tuple[int, int]] = [(-target_time_s, target_idx)]

    # While the queue is not empty - process the stop with the largest departure time
    while pq:
        neg_cur_depart, v_idx = heapq.heappop(pq)
        cur_depart = -neg_cur_depart

        # Skip if this entry is stale
        if cur_depart != best_depart[v_idx]:
            continue

        # Get all reversed edges from v
        reverse_rides_of_v = reverse_rides.get(v_idx, {})

        # Relax all ride edges
        _relax_ride_edges_backward(
            v_idx=v_idx,
            cur_time_s=cur_depart,
            reverse_rides_of_v=reverse_rides_of_v,
            best_depart=best_depart,
            parents=parents,
            pq=pq,
            target_time_s=target_time_s,
            max_travel_time_s=max_travel_time_s,
            transfer_slack_s=transfer_slack_s,
        )

        # Get all reversed transfers from v
        reverse_transfers_of_v = reverse_transfers.get(v_idx, {})

        # Relax all transfer edges
        _relax_transfer_edges_backward(
            v_idx=v_idx,
            cur_time_s=cur_depart,
            reverse_transfers_of_v=reverse_transfers_of_v,
            best_depart=best_depart,
            parents=parents,
            pq=pq,
            target_time_s=target_time_s,
            max_travel_time_s=max_travel_time_s,
            allow_initial_transfer=allow_final_transfer,
        )

    # Mask of reachable stops (best_depart > MINF)
    reachable_mask = best_depart > MINF
    reached_count = int(reachable_mask.sum())

    # Convert results to DataFrame
    stop_ids = np.array(graph.idx_to_stop_id, dtype=object)
    df = pd.DataFrame({
        "stop_id": stop_ids[reachable_mask],
        "latest_departure_s": best_depart[reachable_mask].astype(np.int64),
    })

    # Add travel_time_s = target_time - latest_departure column
    df["travel_time_s"] = (target_time_s - df["latest_departure_s"]).astype(np.int64)

    print(f"[TD-Dijkstra-Backward] Stops reached: {reached_count} of {n}. Target stop: {target_stop_id}.")

    output_path = None
    if save_output:
        date_int = yyyymmdd_to_int(date_like)
        t_label = seconds_to_hhmmss(target_time_s).replace(":", "")
        target_label = _sanitize_for_path(target_stop_id)
        output_name = f"backward_reachable_{date_int}_{t_label}_to_{target_label}.parquet"
        path = OUTPUT_DIR / output_name
        df.to_parquet(path, index=False)
        output_path = str(path)
        print(f"[TD-Dijkstra-Backward] Result saved: {output_path}")

    # Return a TDBackwardResult object
    return TDBackwardResult(
        departures_s=best_depart,
        target_idx=target_idx,
        target_time_s=target_time_s,
        reached_count=reached_count,
        df=df,
        output_path=output_path,
        parents=parents,
        graph=graph,
    )