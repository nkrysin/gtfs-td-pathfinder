from src.reader.loader import load_all
from src.config import REQUIRED_FILES
from src.model.td_graph_builder import build_td_graph_for_date, save_td_graph
from src.algo.td_dijkstra import td_dijkstra_forward
from src.algo.td_dijkstra_back import td_dijkstra_backward
from src.model.timeutil import hhmmss_to_seconds, seconds_to_hhmmss

# ============================
# CONFIGURATION
# ============================
MODE = "BACKWARD"  # "FORWARD" or "BACKWARD"
DATE_STR = "2025-12-08"
MAX_TRAVEL_TIME = 3 * 3600  # 3 hours, can also be None
TRANSFER_SLACK = 120  # 2 minutes

# Forward search settings
FORWARD_START_STOP_ID = None  # First stop if None
FORWARD_START_TIME = "07:30:00"

# Backward search settings
BACKWARD_TARGET_STOP_ID = None  # First stop if None
BACKWARD_TARGET_TIME = "13:00:00"

# Number of paths to display
PRINT_LIMIT = 3


def _load():
    print("[INFO] Loading GTFS with cache (Parquet) and checking structure\n")
    data = load_all()

    print("\n[INFO] Loading results:")
    for name, df in data.items():
        print(f"  - {name}: {len(df)} rows")

    required = [f for f in REQUIRED_FILES if f in data]

    if all(len(data[t]) > 0 for t in required):
        missing_trips = set(data["stop_times"]["trip_id"].unique()) - set(data["trips"]["trip_id"].unique())
        if missing_trips:
            print(f"[WARN] stop_times contains trip_ids not found in trips: "
                  f"Example {list(missing_trips)[:3]} (and {max(0, len(missing_trips)-3)} more)")

        missing_routes = set(data["trips"]["route_id"].unique()) - set(data["routes"]["route_id"].unique())
        if missing_routes:
            print(f"[WARN] trips contains route_ids not found in routes: "
                  f"Example {list(missing_routes)[:3]} (and {max(0, len(missing_routes)-3)} more)")

        missing_stops = set(data["stop_times"]["stop_id"].unique()) - set(data["stops"]["stop_id"].unique())
        if missing_stops:
            print(f"[WARN] stop_times contains stop_ids not found in stops: "
                  f"Example {list(missing_stops)[:3]} (and {max(0, len(missing_stops)-3)} more)")

    print("\n[INFO] Done.")


def run_forward(graph):
    """
    Runs forward TD-Dijkstra and displays paths.
    """
    start_stop = FORWARD_START_STOP_ID or graph.idx_to_stop_id[0]
    t0_s = hhmmss_to_seconds(FORWARD_START_TIME)

    print(f"\n{'='*80}")
    print(f"FORWARD TD-DIJKSTRA")
    print(f"{'='*80}")
    print(f"Start: {start_stop} at {FORWARD_START_TIME}")
    print(f"{'='*80}\n")

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id=start_stop,
        t0_s=t0_s,
        date_like=DATE_STR,
        max_travel_time_s=MAX_TRAVEL_TIME,
        transfer_slack_s=TRANSFER_SLACK,
        save_output=True,
    )

    print(f"\n[RESULT] Stops reached: {result.reached_count}")
    if result.output_path:
        print(f"[RESULT] Saved: {result.output_path}")

    # Show paths to first N reachable stops
    reachable_stops = result.df.head(PRINT_LIMIT + 1)

    for _, row in reachable_stops.iterrows():
        target_stop_id = row["stop_id"]
        arrival_time_s = row["arrival_time_s"]
        travel_time_s = row["travel_time_s"]

        if target_stop_id == start_stop:
            continue

        print(f"\n{'─'*80}")
        print(f"Route to: {target_stop_id}")
        print(f"Arrival: {seconds_to_hhmmss(arrival_time_s)} (Travel time: {travel_time_s // 60} min)")
        print(f"{'─'*80}")

        path = result.path_to(target_stop_id)
        if not path:
            print("No path found")
            continue

        _print_path(path)


def run_backward(graph):
    """
    Runs backward TD-Dijkstra and displays paths.
    """
    target_stop = BACKWARD_TARGET_STOP_ID or graph.idx_to_stop_id[0]
    target_time_s = hhmmss_to_seconds(BACKWARD_TARGET_TIME)

    print(f"\n{'='*80}")
    print(f"BACKWARD TD-DIJKSTRA")
    print(f"{'='*80}")
    print(f"Target: {target_stop} by {BACKWARD_TARGET_TIME}")
    print(f"{'='*80}\n")

    result = td_dijkstra_backward(
        graph=graph,
        target_stop_id=target_stop,
        target_time_s=target_time_s,
        date_like=DATE_STR,
        max_travel_time_s=MAX_TRAVEL_TIME,
        transfer_slack_s=TRANSFER_SLACK,
        save_output=True,
    )

    print(f"\n[RESULT] Reachable source stops: {result.reached_count}")
    if result.output_path:
        print(f"[RESULT] Saved: {result.output_path}")

    reachable_sources = result.df.head(PRINT_LIMIT+1)

    for _, row in reachable_sources.iterrows():
        source_stop_id = row["stop_id"]
        latest_departure_s = row["latest_departure_s"]
        travel_time_s = row["travel_time_s"]

        if source_stop_id == target_stop:
            continue

        print(f"\n{'─'*80}")
        print(f"Route from: {source_stop_id}")
        print(f"Latest departure: {seconds_to_hhmmss(latest_departure_s)} (Travel time: {travel_time_s // 60} min)")
        print(f"{'─'*80}")

        path = result.path_to(source_stop_id)
        if not path:
            print("No path found")
            continue

        _print_path(path)


def _print_path(path):
    """
    Prints a path in a readable format.
    """
    print(f"   Steps: {len(path)}\n")

    for i, step in enumerate(path, 1):
        if step.kind == "ride":
            print(f"   {i}. RIDE: {step.from_stop_id} → {step.to_stop_id}")
            print(f"      Dep: {seconds_to_hhmmss(step.dep_time_s)}, "
                  f"Arr: {seconds_to_hhmmss(step.arr_time_s)} "
                  f"({(step.arr_time_s - step.dep_time_s) // 60} min)")
            if step.trip_id:
                print(f"      Trip: {step.trip_id}")
        elif step.kind == "transfer":
            print(f"   {i}. TRANSFER: {step.from_stop_id} → {step.to_stop_id}")
            print(f"      Duration: {step.dt_s // 60} min")
        print()


if __name__ == "__main__":
    _load()

    # Build graph
    print(f"\n[INFO] Building TD-Graph for {DATE_STR}...")
    g = build_td_graph_for_date(DATE_STR)
    path = save_td_graph(g, DATE_STR)

    n_nodes = len(g.idx_to_stop_id)
    n_arcs = sum(len(d) for d in g.rides.values())
    print(f"[INFO] Graph saved: {path}")
    print(f"[INFO] Stops: {n_nodes}, Edges: {n_arcs}")

    # Run selected mode
    if MODE == "FORWARD":
        run_forward(g)
    elif MODE == "BACKWARD":
        run_backward(g)
    else:
        print(f"[ERROR] Invalid MODE: {MODE}. Must be 'FORWARD' or 'BACKWARD'.")

    print(f"\n{'='*80}")
    print("Demonstration complete!")
    print(f"{'='*80}")