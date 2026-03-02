import unittest
import numpy as np
from src.algo.td_dijkstra_back import (
    td_dijkstra_backward,
    _build_reverse_rides,
    _build_reverse_transfers,
    TDBackwardResult,
)
from src.model.td_graph_builder import TDGraph


class TestTDDijkstraBackward(unittest.TestCase):
    """Simple tests for the backward TD-Dijkstra algorithm."""

    def setUp(self):
        """
        Create a simple test graph.
        """
        # Simple graph: A -> B -> C
        # A (idx=0), B (idx=1), C (idx=2)
        stop_id_to_idx = {"A": 0, "B": 1, "C": 2}
        idx_to_stop_id = ["A", "B", "C"]

        # Trips: A->B departure 100, arrival 200
        #        B->C departure 300, arrival 400
        rides = {
            0: {
                1: {
                    "dep_s": np.array([100]),
                    "arr_s": np.array([200]),
                    "trip_id": np.array(["trip1"]),
                    "route_id": np.array(["route1"]),
                }
            },
            1: {
                2: {
                    "dep_s": np.array([300]),
                    "arr_s": np.array([400]),
                    "trip_id": np.array(["trip2"]),
                    "route_id": np.array(["route1"]),
                }
            },
        }

        # No transfers
        transfers = {}

        self.graph = TDGraph(
            stop_id_to_idx=stop_id_to_idx,
            idx_to_stop_id=idx_to_stop_id,
            rides=rides,
            transfers=transfers,
        )

    def test_simple_backward_search(self):
        """
        Test of the simple backward search to the target stop.
        """
        result = td_dijkstra_backward(
            graph=self.graph,
            target_stop_id="C",
            target_time_s=400,
            date_like="20250101",
            save_output=False,
        )

        # Check that the target is reachable
        self.assertIsInstance(result, TDBackwardResult)
        self.assertEqual(result.target_idx, 2)
        self.assertEqual(result.target_time_s, 400)
        self.assertGreater(result.reached_count, 0)

        # Check that B can reach C (departure at 300)
        self.assertEqual(result.departures_s[1], 300)

    def test_unreachable_stops(self):
        """
        Test for unreachable stops.
        """
        # Create isolated stop D
        self.graph.stop_id_to_idx["D"] = 3
        self.graph.idx_to_stop_id.append("D")

        result = td_dijkstra_backward(
            graph=self.graph,
            target_stop_id="C",
            target_time_s=400,
            date_like="20250101",
            save_output=False,
        )

        # D should be unreachable (MINF)
        MINF = np.iinfo(np.int64).min
        self.assertEqual(result.departures_s[3], MINF)

    def test_build_reverse_rides(self):
        """
        Test construction of reversed ride edges.
        """
        reverse_rides = _build_reverse_rides(self.graph)

        # Check that the reversed edge B <- A exists
        self.assertIn(1, reverse_rides)
        self.assertIn(0, reverse_rides[1])

        # Check sorting by arr_s
        pack = reverse_rides[1][0]
        self.assertTrue(np.array_equal(pack["arr_s"], np.array([200])))
        self.assertTrue(np.array_equal(pack["dep_s"], np.array([100])))

    def test_build_reverse_transfers(self):
        """
        Test construction of reversed transfers.
        """
        # Add transfer A -> B with 60 seconds
        self.graph.transfers = {0: {1: 60}}

        reverse_transfers = _build_reverse_transfers(self.graph)

        # Check reversed transfer B <- A
        self.assertIn(1, reverse_transfers)
        self.assertIn(0, reverse_transfers[1])
        self.assertEqual(reverse_transfers[1][0], 60)

    def test_with_transfer_slack(self):
        """
        Test with transfer buffer time.
        """
        result = td_dijkstra_backward(
            graph=self.graph,
            target_stop_id="C",
            target_time_s=400,
            date_like="20250101",
            transfer_slack_s=30,
            save_output=False,
        )

        # Algorithm should work with buffer
        self.assertGreater(result.reached_count, 0)