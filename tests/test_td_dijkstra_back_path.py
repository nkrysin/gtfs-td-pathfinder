import numpy as np
from src.algo.td_dijkstra_back import td_dijkstra_backward
from src.model.td_graph_builder import TDGraph


def create_toy_graph() -> TDGraph:
    """
    Creates a toy graph for testing backward TD-Dijkstra.

    Stops: A, B, C, D

    Trips (rides):
      Trip 1: A -> B (dep 100, arr 150) | B -> C (dep 160, arr 200)
      Trip 2: A -> B (dep 120, arr 180) | B -> C (dep 190, arr 220)
      Trip 3: A -> D (dep 110, arr 160)

    For backward search with target C and target_time=200:
        Optimal path from A to C: A -> B (100-150) -> C (160-200)
        Latest departure from A: 100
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


def test_backward_path_reconstruction():
    """
    Verify correct path reconstruction in the backward algorithm.
    """
    graph = create_toy_graph()

    result = td_dijkstra_backward(
        graph=graph,
        target_stop_id="C",
        target_time_s=200,
        date_like="18000101",
        save_output=False,
    )

    # Check departure times
    assert result.departures_s[2] == 200, "Target departure time should be target_time"
    assert result.departures_s[1] == 160, f"Expected departure B at 160, got {result.departures_s[1]}"
    assert result.departures_s[0] == 100, f"Expected departure A at 100, got {result.departures_s[0]}"

    # Reconstruct path from A to C
    path = result.path_to("A")

    assert len(path) == 2, f"Expected 2 steps, got {len(path)}"

    # Step 1: A -> B
    step1 = path[0]
    assert step1.from_stop_id == "A"
    assert step1.to_stop_id == "B"
    assert step1.kind == "ride"
    assert step1.dep_time_s == 100
    assert step1.arr_time_s == 150
    assert step1.trip_id == "trip1"

    # Step 2: B -> C
    step2 = path[1]
    assert step2.from_stop_id == "B"
    assert step2.to_stop_id == "C"
    assert step2.kind == "ride"
    assert step2.dep_time_s == 160
    assert step2.arr_time_s == 200
    assert step2.trip_id == "trip1"

    # Path from B to C
    path_b = result.path_to("B")
    assert len(path_b) == 1
    assert path_b[0].from_stop_id == "B"
    assert path_b[0].to_stop_id == "C"
    assert path_b[0].dep_time_s == 160
    assert path_b[0].arr_time_s == 200

    # Path to target should be empty
    path_target = result.path_to("C")
    assert len(path_target) == 0, "Path to target should be empty"

    print("Backward path reconstruction completed successfully.")


def test_backward_determinism():
    """
    Verify result stability across multiple runs.
    """
    graph = create_toy_graph()

    results = []
    for i in range(3):
        result = td_dijkstra_backward(
            graph=graph,
            target_stop_id="C",
            target_time_s=200,
            date_like="18000101",
            save_output=False,
        )
        path = result.path_to("A")
        results.append(path)

    for i in range(1, len(results)):
        assert len(results[i]) == len(results[0]), "Path lengths differ between runs"
        for j, (step_i, step_0) in enumerate(zip(results[i], results[0])):
            assert step_i.from_stop_id == step_0.from_stop_id, f"Difference at step {j} (from)"
            assert step_i.to_stop_id == step_0.to_stop_id, f"Difference at step {j} (to)"
            assert step_i.dep_time_s == step_0.dep_time_s, f"Difference at step {j} (dep)"
            assert step_i.arr_time_s == step_0.arr_time_s, f"Difference at step {j} (arr)"

    print("Backward determinism confirmed: results are stable across runs.")


def test_backward_path_with_equal_alternatives():
    """
    Verify behavior with equal alternatives.

    When departure times are identical, the parent should not be overwritten (determinism).
    """
    stop_id_to_idx = {"X": 0, "Y": 1}
    idx_to_stop_id = ["X", "Y"]

    rides = {
        0: {  # from X
            1: {  # to Y - two trips with potentially same departure time
                "dep_s": np.array([100, 110], dtype=np.int64),
                "arr_s": np.array([150, 170], dtype=np.int64),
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

    result = td_dijkstra_backward(
        graph=graph,
        target_stop_id="Y",
        target_time_s=170,
        date_like="18000101",
        save_output=False,
    )

    path = result.path_to("X")
    assert len(path) == 1
    # The trip with the latest departure should be selected
    assert path[0].dep_time_s == 110, f"Expected later trip (dep=110), got {path[0].dep_time_s}"
    assert path[0].trip_id == "trip_b", f"Expected trip_b, got {path[0].trip_id}"

    print("With equal alternatives, the latest trip is selected (backward determinism).")


def test_backward_path_with_transfer():
    """
    Verify path reconstruction with a transfer in backward direction.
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

    result = td_dijkstra_backward(
        graph=graph,
        target_stop_id="D",
        target_time_s=300,
        date_like="18000101",
        save_output=False,
    )

    # Check departure times
    assert result.departures_s[3] == 300  # D: target
    assert result.departures_s[2] == 250  # C: ride C->D
    assert result.departures_s[1] == 200  # B: 250 - 50 (transfer)
    assert result.departures_s[0] == 100  # A: ride A->B

    # Path reconstruction from A to D: A -> B (ride) -> C (transfer) -> D (ride)
    path = result.path_to("A")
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
    assert step2.dep_time_s == 200
    assert step2.arr_time_s == 250

    # Step 3: ride C -> D
    step3 = path[2]
    assert step3.from_stop_id == "C"
    assert step3.to_stop_id == "D"
    assert step3.kind == "ride"
    assert step3.dep_time_s == 250
    assert step3.arr_time_s == 300
    assert step3.trip_id == "trip2"

    print("Backward path with transfer reconstructed successfully.")


def test_backward_path_with_multiple_transfers():
    """
    Verify that paths with multiple transfers are correctly reconstructed.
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

    result = td_dijkstra_backward(
        graph=graph,
        target_stop_id="E",
        target_time_s=340,
        date_like="18000101",
        save_output=False,
    )

    # Expected departure times
    assert result.departures_s[4] == 340  # E: target
    assert result.departures_s[3] == 300  # D: 340 - 40 (transfer D->E)
    assert result.departures_s[2] == 250  # C: ride C->D
    assert result.departures_s[1] == 200  # B: 250 - 50 (transfer B->C)
    assert result.departures_s[0] == 100  # A: ride A->B

    # Path from A to E: A -> B (ride) -> C (transfer) -> D (ride) -> E (transfer)
    path = result.path_to("A")
    assert len(path) == 4

    assert path[0].kind == "ride" and path[0].from_stop_id == "A" and path[0].to_stop_id == "B"
    assert path[1].kind == "transfer" and path[1].from_stop_id == "B" and path[1].to_stop_id == "C"
    assert path[2].kind == "ride" and path[2].from_stop_id == "C" and path[2].to_stop_id == "D"
    assert path[3].kind == "transfer" and path[3].from_stop_id == "D" and path[3].to_stop_id == "E"

    print("Backward path with multiple transfers reconstructed successfully.")


def test_backward_path_determinism_with_transfers():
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
        result = td_dijkstra_backward(
            graph=graph,
            target_stop_id="C",
            target_time_s=180,
            date_like="18000101",
            save_output=False,
        )
        path = result.path_to("A")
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

    print("Backward determinism with transfers confirmed.")


if __name__ == "__main__":
    test_backward_path_reconstruction()
    test_backward_determinism()
    test_backward_path_with_equal_alternatives()
    test_backward_path_with_transfer()
    test_backward_path_with_multiple_transfers()
    test_backward_path_determinism_with_transfers()
    print("\nAll backward path tests completed successfully!")