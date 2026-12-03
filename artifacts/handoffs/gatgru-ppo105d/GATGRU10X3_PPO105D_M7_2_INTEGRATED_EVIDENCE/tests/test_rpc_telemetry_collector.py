import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from rpc_telemetry_collector import SimulatedRPCObserver  # noqa: E402


class RPCObserverTest(unittest.TestCase):
    def setUp(self):
        self.observer = SimulatedRPCObserver(
            ("frontend", "cartservice", "redis-cart"),
            (("frontend", "cartservice"), ("cartservice", "redis-cart")),
        )

    def test_explicit_edge_events_and_latency_are_reported(self):
        frontend_call = self.observer.start_rpc(
            1.0, caller="frontend", callee="cartservice"
        )
        redis_call = self.observer.start_rpc(
            2.0, caller="cartservice", callee="redis-cart"
        )
        self.observer.finish_rpc(3.0, redis_call)
        self.observer.finish_rpc(5.0, frontend_call)

        self.assertTrue(self.observer.request_invariant())
        window = self.observer.close_window(10.0)
        self.assertEqual(
            window["edges"]["frontend->cartservice"]["simulated_edge_invocation_rps"],
            0.1,
        )
        self.assertEqual(
            window["nodes"]["cartservice"]["simulated_invocation_p95_ms"],
            4000.0,
        )
        self.assertIsNone(window["nodes"]["cartservice"]["mem_mib"])
        self.assertFalse(window["gat_input_ready"])
        self.assertEqual(window["edges"]["cartservice->redis-cart"]["started"], 1)

    def test_rejects_an_edge_absent_from_the_declared_graph(self):
        with self.assertRaises(ValueError):
            self.observer.start_rpc(
                1.0, caller="frontend", callee="redis-cart"
            )

    def test_cancellation_and_inflight_calls_preserve_conservation(self):
        self.observer.start_rpc(2.0, caller=None, callee="frontend")
        self.assertTrue(self.observer.request_invariant())
        window = self.observer.close_window(10.0)
        self.assertEqual(window["inflight_rpc_count"], 1)
        self.assertTrue(self.observer.request_invariant())

    def test_duplicate_finish_is_rejected(self):
        handle = self.observer.start_rpc(0.0, caller=None, callee="frontend")
        self.observer.finish_rpc(1.0, handle)
        with self.assertRaises(ValueError):
            self.observer.finish_rpc(2.0, handle)

    def test_cancel_does_not_create_latency_sample(self):
        handle = self.observer.start_rpc(
            0.0, caller="frontend", callee="cartservice"
        )
        self.observer.cancel_rpc(1.0, handle)
        self.assertTrue(self.observer.request_invariant())
        window = self.observer.close_window(10.0)
        self.assertEqual(window["nodes"]["cartservice"]["started"], 1)
        self.assertEqual(window["nodes"]["cartservice"]["cancelled"], 1)
        self.assertIsNone(
            window["nodes"]["cartservice"]["simulated_invocation_p95_ms"]
        )

    def test_event_window_boundaries_and_next_window(self):
        with self.assertRaises(ValueError):
            self.observer.start_rpc(10.0, caller=None, callee="frontend")
        self.observer.close_window(10.0)
        self.observer.start_rpc(10.0, caller=None, callee="frontend")
        self.assertTrue(self.observer.request_invariant())

    def test_rejects_boolean_timestamps(self):
        with self.assertRaises(ValueError):
            self.observer.start_rpc(True, caller=None, callee="frontend")


if __name__ == "__main__":
    unittest.main()
