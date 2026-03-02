import numpy as np
from src.algo.td_dijkstra import td_dijkstra_forward
from src.model.td_graph_builder import TDGraph


def create_toy_graph() -> TDGraph:
    """
    Creates a sample graph:

    Stops: A, B, C, D

    Trips (rides):
      Trip 1: A -> B (dep 100, arr 150) | B -> C (dep 160, arr 200)
      Trip 2: A -> B (dep 120, arr 180) | B -> C (dep 190, arr 220)
      Trip 3: A -> D (dep 110, arr 160)

    Expected optimal path from A (t0=90) to C:
      Trip 1: A -> B (100-150) -> B -> C (160-200)
      Total time: 200 - 90 = 110 seconds
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3}
    idx_to_stop_id = ["A", "B", "C", "D"]

    rides = {
        0: {  # from A
            1: {  # to B
                "dep_s": np.array([100, 120], dtype=np.int64),
                "arr_s": np.array([150, 180], dtype=np.int64),
                "trip_id": np.array(["trip1", "trip2"]),
                "route_id": np.array(["route1", "route1"]),
            },
            3: {  # to D
                "dep_s": np.array([110], dtype=np.int64),
                "arr_s": np.array([160], dtype=np.int64),
                "trip_id": np.array(["trip3"]),
                "route_id": np.array(["route2"]),
            },
        },
        1: {  # from B
            2: {  # to C
                "dep_s": np.array([160, 190], dtype=np.int64),
                "arr_s": np.array([200, 220], dtype=np.int64),
                "trip_id": np.array(["trip1", "trip2"]),
                "route_id": np.array(["route1", "route1"]),
            },
        },
    }

    # No transfers for simple graph
    transfers = {}

    return TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )


def test_path_reconstruction():
    """Verify correct path reconstruction."""
    graph = create_toy_graph()

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id="A",
        t0_s=90,
        date_like="18000101",
        save_output=True,
    )

    assert result.arrivals_s[0] == 90, "Source arrival time should be t0"
    assert result.arrivals_s[1] == 150, f"Expected arrival B at 150, got {result.arrivals_s[1]}"
    assert result.arrivals_s[2] == 200, f"Expected arrival C at 200, got {result.arrivals_s[2]}"
    assert result.arrivals_s[3] == 160, f"Expected arrival D at 160, got {result.arrivals_s[3]}"

    path = result.path_to("C")

    assert len(path) == 2, f"Expected 2 steps, got {len(path)}"

    step1 = path[0]
    assert step1.from_stop_id == "A"
    assert step1.to_stop_id == "B"
    assert step1.kind == "ride"
    assert step1.dep_time_s == 100
    assert step1.arr_time_s == 150
    assert step1.trip_id == "trip1"

    step2 = path[1]
    assert step2.from_stop_id == "B"
    assert step2.to_stop_id == "C"
    assert step2.kind == "ride"
    assert step2.dep_time_s == 160
    assert step2.arr_time_s == 200
    assert step2.trip_id == "trip1"

    path_d = result.path_to("D")
    assert len(path_d) == 1
    assert path_d[0].from_stop_id == "A"
    assert path_d[0].to_stop_id == "D"
    assert path_d[0].dep_time_s == 110
    assert path_d[0].arr_time_s == 160

    path_source = result.path_to("A")
    assert len(path_source) == 0, "Path to source should be empty"

    print("All path checks completed successfully.")


def test_determinism():
    """Verify result stability across multiple runs."""
    graph = create_toy_graph()

    results = []
    for i in range(3):
        result = td_dijkstra_forward(
            graph=graph,
            source_stop_id="A",
            t0_s=90,
            date_like="18000101",
            save_output=True,
        )
        path = result.path_to("C")
        results.append(path)

    for i in range(1, len(results)):
        assert len(results[i]) == len(results[0]), "Path lengths differ between runs"
        for j, (step_i, step_0) in enumerate(zip(results[i], results[0])):
            assert step_i.from_stop_id == step_0.from_stop_id, f"Difference at step {j} (from)"
            assert step_i.to_stop_id == step_0.to_stop_id, f"Difference at step {j} (to)"
            assert step_i.dep_time_s == step_0.dep_time_s, f"Difference at step {j} (dep)"
            assert step_i.arr_time_s == step_0.arr_time_s, f"Difference at step {j} (arr)"

    print("Determinism confirmed: results are stable across runs.")


def test_path_with_equal_alternatives():
    """
    Verify behavior with equal alternatives.
    When arrival times are identical, the parent should not be overwritten (determinism).
    """
    stop_id_to_idx = {"X": 0, "Y": 1}
    idx_to_stop_id = ["X", "Y"]

    rides = {
        0: {  # from X
            1: {  # to Y - two trips with the same arrival time
                "dep_s": np.array([100, 110], dtype=np.int64),
                "arr_s": np.array([200, 200], dtype=np.int64),
                "trip_id": np.array(["trip_a", "trip_b"]),
                "route_id": np.array(["route1", "route2"]),
            },
        },
    }

    graph = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers={},
    )

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id="X",
        t0_s=90,
        date_like="18000101",
        save_output=True,
    )

    path = result.path_to("Y")
    assert len(path) == 1
    assert path[0].dep_time_s == 100, f"Expected first trip (dep=100), got {path[0].dep_time_s}"
    assert path[0].trip_id == "trip_a", f"Expected trip_a, got {path[0].trip_id}"

    print("With equal alternatives the first found trip is chosen (determinism).")


def test_path_with_transfer():
    """
    Verify path reconstruction with a transfer.
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3}
    idx_to_stop_id = ["A", "B", "C", "D"]

    rides = {
        0: {  # from A
            1: {  # to B
                "dep_s": np.array([100], dtype=np.int64),
                "arr_s": np.array([150], dtype=np.int64),
                "trip_id": np.array(["trip1"]),
                "route_id": np.array(["route1"]),
            },
        },
        2: {  # from C
            3: {  # to D
                "dep_s": np.array([250], dtype=np.int64),
                "arr_s": np.array([300], dtype=np.int64),
                "trip_id": np.array(["trip2"]),
                "route_id": np.array(["route2"]),
            },
        },
    }

    # Transfer B->C: 50 seconds
    transfers = {
        1: {2: 50}
    }

    graph = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id="A",
        t0_s=90,
        date_like="18000101",
        save_output=True,
    )

    # Check arrival times
    assert result.arrivals_s[0] == 90
    assert result.arrivals_s[1] == 150
    assert result.arrivals_s[2] == 200  # 150 + 50 (transfer)
    assert result.arrivals_s[3] == 300

    # Path reconstruction to D: A -> B (ride) -> C (transfer) -> D (ride)
    path = result.path_to("D")
    assert len(path) == 3

    # Step 1: ride A -> B
    step1 = path[0]
    assert step1.from_stop_id == "A"
    assert step1.to_stop_id == "B"
    assert step1.kind == "ride"
    assert step1.dep_time_s == 100
    assert step1.arr_time_s == 150
    assert step1.trip_id == "trip1"

    # Step 2: transfer B -> C
    step2 = path[1]
    assert step2.from_stop_id == "B"
    assert step2.to_stop_id == "C"
    assert step2.kind == "transfer"
    assert step2.dt_s == 50
    assert step2.arr_time_s == 200

    # Step 3: ride C -> D
    step3 = path[2]
    assert step3.from_stop_id == "C"
    assert step3.to_stop_id == "D"
    assert step3.kind == "ride"
    assert step3.dep_time_s == 250
    assert step3.arr_time_s == 300
    assert step3.trip_id == "trip2"


def test_path_with_multiple_transfers():
    """
    Verify that paths with multiple transfers are correctly reconstructed.
    Transfer -> Ride -> Transfer -> Ride should work.
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4}
    idx_to_stop_id = ["A", "B", "C", "D", "E"]

    rides = {
        0: {
            1: {
                "dep_s": np.array([100], dtype=np.int64),
                "arr_s": np.array([150], dtype=np.int64),
                "trip_id": np.array(["trip1"]),
                "route_id": np.array(["route1"]),
            },
        },
        2: {
            3: {
                "dep_s": np.array([250], dtype=np.int64),
                "arr_s": np.array([300], dtype=np.int64),
                "trip_id": np.array(["trip2"]),
                "route_id": np.array(["route2"]),
            },
        },
        4: {
            # No further trips
        },
    }

    # Transfers: B->C (50s), D->E (40s)
    transfers = {
        1: {2: 50},  # B->C
        3: {4: 40},  # D->E
    }

    graph = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id="A",
        t0_s=90,
        date_like="18000101",
        save_output=True,
    )

    # Expected arrival times
    assert result.arrivals_s[0] == 90   # A: start
    assert result.arrivals_s[1] == 150  # B: ride A->B
    assert result.arrivals_s[2] == 200  # C: transfer B->C
    assert result.arrivals_s[3] == 300  # D: ride C->D
    assert result.arrivals_s[4] == 340  # E: transfer D->E

    # Path to E: A -> B (ride) -> C (transfer) -> D (ride) -> E (transfer)
    path = result.path_to("E")
    assert len(path) == 4

    assert path[0].kind == "ride" and path[0].from_stop_id == "A" and path[0].to_stop_id == "B"
    assert path[1].kind == "transfer" and path[1].from_stop_id == "B" and path[1].to_stop_id == "C"
    assert path[2].kind == "ride" and path[2].from_stop_id == "C" and path[2].to_stop_id == "D"
    assert path[3].kind == "transfer" and path[3].from_stop_id == "D" and path[3].to_stop_id == "E"


def test_path_determinism_with_transfers():
    """
    Verify determinism of paths with transfers.
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
    idx_to_stop_id = ["A", "B", "C"]

    rides = {
        0: {
            1: {
                "dep_s": np.array([100], dtype=np.int64),
                "arr_s": np.array([150], dtype=np.int64),
                "trip_id": np.array(["trip1"]),
                "route_id": np.array(["route1"]),
            },
        },
    }

    # Transfer B->C
    transfers = {
        1: {2: 30}
    }

    graph = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    # Multiple runs
    results = []
    for _ in range(5):
        result = td_dijkstra_forward(
            graph=graph,
            source_stop_id="A",
            t0_s=90,
            date_like="18000101",
            save_output=True,
        )
        path = result.path_to("C")
        results.append(path)

    # All paths should be identical
    for i in range(1, len(results)):
        assert len(results[i]) == len(results[0])
        for j, (step_i, step_0) in enumerate(zip(results[i], results[0])):
            assert step_i.kind == step_0.kind
            assert step_i.from_stop_id == step_0.from_stop_id
            assert step_i.to_stop_id == step_0.to_stop_id
            if step_i.kind == "ride":
                assert step_i.dep_time_s == step_0.dep_time_s
                assert step_i.arr_time_s == step_0.arr_time_s
            elif step_i.kind == "transfer":
                assert step_i.dt_s == step_0.dt_s


def test_path_comparison_ride_vs_transfer():
    """
    Test that the optimal path is chosen (ride vs. transfer).
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
    idx_to_stop_id = ["A", "B", "C"]

    rides = {
        0: {
            1: {
                "dep_s": np.array([100], dtype=np.int64),
                "arr_s": np.array([150], dtype=np.int64),
                "trip_id": np.array(["trip1"]),
                "route_id": np.array(["route1"]),
            },
            2: {
                # Direct but slower trip A->C
                "dep_s": np.array([100], dtype=np.int64),
                "arr_s": np.array([250], dtype=np.int64),
                "trip_id": np.array(["trip2"]),
                "route_id": np.array(["route2"]),
            },
        },
    }

    # Fast transfer B->C
    transfers = {
        1: {2: 20}  # B->C in 20 seconds
    }

    graph = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    result = td_dijkstra_forward(
        graph=graph,
        source_stop_id="A",
        t0_s=90,
        date_like="18000101",
        save_output=True,
    )

    # C should be reachable via transfer (faster)
    assert result.arrivals_s[2] == 170  # 150 + 20

    path = result.path_to("C")
    assert len(path) == 2

    # Expected path: A->B (ride) -> C (transfer)
    assert path[0].kind == "ride"
    assert path[0].from_stop_id == "A"
    assert path[0].to_stop_id == "B"

    assert path[1].kind == "transfer"
    assert path[1].from_stop_id == "B"
    assert path[1].to_stop_id == "C"
    assert path[1].dt_s == 20


if __name__ == "__main__":
    test_path_reconstruction()
    test_determinism()
    test_path_with_equal_alternatives()
    test_path_with_transfer()
    test_path_with_multiple_transfers()
    test_path_determinism_with_transfers()
    test_path_comparison_ride_vs_transfer()