import numpy as np
from src.algo.td_dijkstra import td_dijkstra_forward
from src.model.td_graph_builder import TDGraph


def create_toy_graph():
    # Stops: A(0) -> B(1), A(0) -> C(2)
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
    idx_to_stop_id = ["A", "B", "C"]

    # Trips:
    # A->B: two departures: 1000s->1100s and 2000s->2100s
    # A->C: one trip: 1200s->1500s
    rides = {
        0: {
            1: {
                "dep_s": np.array([1000, 2000], dtype=np.int64),
                "arr_s": np.array([1100, 2100], dtype=np.int64),
                "trip_id": np.array(["t1", "t2"], dtype=object),
                "route_id": np.array(["r1", "r1"], dtype=object),
            },
            2: {
                "dep_s": np.array([1200], dtype=np.int64),
                "arr_s": np.array([1500], dtype=np.int64),
                "trip_id": np.array(["t3"], dtype=object),
                "route_id": np.array(["r2"], dtype=object),
            },
        }
    }

    # No transfers for simple graph
    transfers = {}

    return TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )


def test_td_dijkstra_basic():
    """Test basic functionality of TD-Dijkstra."""
    g = create_toy_graph()

    # Start at A at 1000s
    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        max_travel_time_s=None,
        transfer_slack_s=0,
        save_output=True,
    )

    # Check number of reachable stops (including source)
    assert res.reached_count == 3

    # Indices
    a, b, c = g.stop_id_to_idx["A"], g.stop_id_to_idx["B"], g.stop_id_to_idx["C"]

    # A: arrival = start
    assert int(res.arrivals_s[a]) == 1000

    # B: first trip 1000->1100
    assert int(res.arrivals_s[b]) == 1100

    # C: direct trip A->C (1200->1500)
    assert int(res.arrivals_s[c]) == 1500

    # Check the DataFrame
    got = {row.stop_id: int(row.arrival_time_s) for _, row in res.df.iterrows()}
    assert got["A"] == 1000
    assert got["B"] == 1100
    assert got["C"] == 1500


def test_td_dijkstra_max_travel_time_limit():
    """Test maximum travel time limit."""
    g = create_toy_graph()

    # Total time limit = 100 seconds:
    # B reachable at 1100 (travel time = 100s), C only at 1500 (travel time = 500s)
    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        max_travel_time_s=100,
        transfer_slack_s=0,
        save_output=True,
    )

    a, b, c = g.stop_id_to_idx["A"], g.stop_id_to_idx["B"], g.stop_id_to_idx["C"]
    assert int(res.arrivals_s[a]) == 1000
    assert int(res.arrivals_s[b]) == 1100

    # C should be unreachable (travel time 500s > limit 100s)
    INF = np.iinfo(np.int64).max
    assert int(res.arrivals_s[c]) == INF

    # C must not appear in the DataFrame
    assert set(res.df["stop_id"]) == {"A", "B"}


def create_graph_with_transfers():
    """
    Creates a test graph with transfers:

    Stops: A(0), B(1), C(2), D(3)

    Trips:
    - A->B: departure 1000s, arrival 1100s (trip_id: t1)
    - C->D: departure 1300s, arrival 1400s (trip_id: t2)

    Transfers:
    - B->C: 150 seconds of walking

    Expected path A -> D:
    1. Trip A->B (1000-1100)
    2. Transfer B->C (150s, arrival at 1250)
    3. Trip C->D (1300-1400)
    Total arrival at D: 1400
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3}
    idx_to_stop_id = ["A", "B", "C", "D"]

    rides = {
        0: {  # from A
            1: {  # to B
                "dep_s": np.array([1000], dtype=np.int64),
                "arr_s": np.array([1100], dtype=np.int64),
                "trip_id": np.array(["t1"], dtype=object),
                "route_id": np.array(["r1"], dtype=object),
            },
        },
        2: {  # from C
            3: {  # to D
                "dep_s": np.array([1300], dtype=np.int64),
                "arr_s": np.array([1400], dtype=np.int64),
                "trip_id": np.array(["t2"], dtype=object),
                "route_id": np.array(["r2"], dtype=object),
            },
        },
    }

    # Transfer B->C: 150 seconds
    transfers = {
        1: {2: 150}  # from B to C
    }

    return TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )


def test_td_dijkstra_with_transfer():
    """Test with a simple transfer between two trips."""
    g = create_graph_with_transfers()

    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        max_travel_time_s=None,
        transfer_slack_s=0,
        save_output=True,
    )

    # All stops should be reachable
    assert res.reached_count == 4

    a, b, c, d = (g.stop_id_to_idx[x] for x in ["A", "B", "C", "D"])

    # Check arrival times
    assert int(res.arrivals_s[a]) == 1000  # source
    assert int(res.arrivals_s[b]) == 1100  # trip A->B
    assert int(res.arrivals_s[c]) == 1250  # B->C transfer (1100 + 150)
    assert int(res.arrivals_s[d]) == 1400  # trip C->D


def test_td_dijkstra_transfer_blocks_chaining():
    """
    Test that chained transfers are not allowed.
    Only one transfer after a ride is permitted.
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2, "D": 3}
    idx_to_stop_id = ["A", "B", "C", "D"]

    # Only trips A->B
    rides = {
        0: {
            1: {
                "dep_s": np.array([1000], dtype=np.int64),
                "arr_s": np.array([1100], dtype=np.int64),
                "trip_id": np.array(["t1"], dtype=object),
                "route_id": np.array(["r1"], dtype=object),
            },
        },
    }

    # Transfer chain B->C->D (should not work)
    transfers = {
        1: {2: 100},  # B->C
        2: {3: 100},  # C->D (should be blocked)
    }

    g = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        max_travel_time_s=None,
        transfer_slack_s=0,
        save_output=True,
    )

    a, b, c, d = (g.stop_id_to_idx[x] for x in ["A", "B", "C", "D"])
    INF = np.iinfo(np.int64).max

    # A and B should be reachable
    assert int(res.arrivals_s[a]) == 1000
    assert int(res.arrivals_s[b]) == 1100

    # C should be reachable via transfer
    assert int(res.arrivals_s[c]) == 1200

    # D should NOT be reachable (transfer chain blocked)
    assert int(res.arrivals_s[d]) == INF


def test_td_dijkstra_initial_transfer_disabled():
    """
    Test that initial transfers are disabled by default.
    """
    stop_id_to_idx = {"A": 0, "B": 1}
    idx_to_stop_id = ["A", "B"]

    # No direct trips
    rides = {}

    # Only transfer A->B
    transfers = {
        0: {1: 200}
    }

    g = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    # With allow_initial_transfer=False (default)
    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        allow_initial_transfer=False,
        save_output=True,
    )

    a, b = 0, 1
    INF = np.iinfo(np.int64).max

    assert int(res.arrivals_s[a]) == 1000
    # B should not be reachable without initial transfers
    assert int(res.arrivals_s[b]) == INF


def test_td_dijkstra_initial_transfer_enabled():
    """
    Test that initial transfers work when enabled.
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
    idx_to_stop_id = ["A", "B", "C"]

    # Only trip B->C
    rides = {
        1: {
            2: {
                "dep_s": np.array([1300], dtype=np.int64),
                "arr_s": np.array([1400], dtype=np.int64),
                "trip_id": np.array(["t1"], dtype=object),
                "route_id": np.array(["r1"], dtype=object),
            },
        },
    }

    # Transfer A->B
    transfers = {
        0: {1: 200}
    }

    g = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    # With allow_initial_transfer=True
    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        allow_initial_transfer=True,
        save_output=True,
    )

    a, b, c = 0, 1, 2

    assert int(res.arrivals_s[a]) == 1000
    # B should be reachable via initial transfer
    assert int(res.arrivals_s[b]) == 1200  # 1000 + 200
    # C should be reachable via subsequent trip
    assert int(res.arrivals_s[c]) == 1400


def test_td_dijkstra_transfer_vs_ride_comparison():
    """
    Test that the algorithm chooses the better route (trip vs transfer).
    """
    stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
    idx_to_stop_id = ["A", "B", "C"]

    rides = {
        0: {
            1: {
                "dep_s": np.array([1000], dtype=np.int64),
                "arr_s": np.array([1100], dtype=np.int64),
                "trip_id": np.array(["t1"], dtype=object),
                "route_id": np.array(["r1"], dtype=object),
            },
            2: {
                # Direct trip A->C: slower than via transfer
                "dep_s": np.array([1000], dtype=np.int64),
                "arr_s": np.array([1300], dtype=np.int64),
                "trip_id": np.array(["t2"], dtype=object),
                "route_id": np.array(["r2"], dtype=object),
            },
        },
    }

    # Transfer B->C: faster than direct trip A->C
    transfers = {
        1: {2: 50}  # B->C in 50 seconds
    }

    g = TDGraph(
        stop_id_to_idx=stop_id_to_idx,
        idx_to_stop_id=idx_to_stop_id,
        rides=rides,
        transfers=transfers,
    )

    res = td_dijkstra_forward(
        graph=g,
        source_stop_id="A",
        t0_s=1000,
        date_like="1800-01-01",
        save_output=True,
    )

    a, b, c = 0, 1, 2

    assert int(res.arrivals_s[a]) == 1000
    assert int(res.arrivals_s[b]) == 1100
    # C should be reachable via transfer (1100 + 50 = 1150)
    # instead of direct trip (1300)
    assert int(res.arrivals_s[c]) == 1150


if __name__ == "__main__":
    test_td_dijkstra_basic()
    test_td_dijkstra_max_travel_time_limit()
    test_td_dijkstra_with_transfer()
    test_td_dijkstra_transfer_blocks_chaining()
    test_td_dijkstra_initial_transfer_disabled()
    test_td_dijkstra_initial_transfer_enabled()
    test_td_dijkstra_transfer_vs_ride_comparison()