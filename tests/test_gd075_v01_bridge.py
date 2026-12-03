import json
import unittest
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeling-common"))
from control_oriented_simulator import ServiceSpec
from request_queue_simulator import RequestQueueSimulator

from research.ppo105d_v2.frozen_v01_bridge import (
    FrozenV01BridgeError,
    FrozenV01ObservationBridge,
    RealV01ObservationBridge,
    load_authoritative_interface,
)
from research.ppo105d_v2.joint_action_admission import admit_joint_action


SERVICES = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
            "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
            "redis-cart", "shippingservice")
EDGES = (("frontend", "productcatalogservice"), ("frontend", "currencyservice"),
         ("frontend", "cartservice"), ("frontend", "recommendationservice"),
         ("frontend", "shippingservice"), ("frontend", "checkoutservice"),
         ("frontend", "adservice"), ("recommendationservice", "productcatalogservice"),
         ("checkoutservice", "paymentservice"), ("checkoutservice", "productcatalogservice"),
         ("checkoutservice", "shippingservice"), ("checkoutservice", "emailservice"),
         ("checkoutservice", "currencyservice"), ("checkoutservice", "cartservice"),
         ("cartservice", "redis-cart"))


def snapshot(t, counts=None):
    counts = counts or {s: int(t / 10) for s in SERVICES}
    return {
        "time": float(t),
        "invocations_enqueued": counts,
        "services": {s: {"ready": 1, "cpu_core_seconds": float(t) * 0.01} for s in SERVICES},
    }


class GD075BridgeTests(unittest.TestCase):
    def test_interface_is_exact_frozen_contract(self):
        data = load_authoritative_interface()
        self.assertEqual(data["model"]["checkpoint_sha256"], "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c")
        self.assertEqual(tuple(data["graph"]["services"]), SERVICES)
        self.assertEqual(tuple(map(tuple, data["graph"]["edges"])), EDGES)

    def test_reset_and_causal_engineering_window(self):
        bridge = FrozenV01ObservationBridge()
        bridge.record_snapshot(snapshot(0))
        for t in range(10, 190, 10):
            bridge.record_snapshot(snapshot(t), action=[1] * 10)
        window = bridge.engineering_window()
        self.assertEqual(window["node"].shape, (18, 11, 10))
        self.assertEqual(window["edge"].shape, (18, 15, 3))
        self.assertTrue(np.isfinite(window["node"]).all())
        self.assertTrue(window["out_of_support"])
        with self.assertRaises(FrozenV01BridgeError):
            bridge.scientific_window()
        bridge.reset()
        self.assertEqual(bridge._bins, [])

    def test_golden_original_preprocessed_rows_are_bitwise_preserved(self):
        bridge = RealV01ObservationBridge()
        for i in range(18):
            nodes = [{name: float(i + j / 100.0) for j, name in enumerate(
                ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms", "latency_p95_ms",
                 "cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas"))}
                     for _ in SERVICES]
            edges = [{name: float(i + j / 10.0) for j, name in enumerate(("call_rate", "call_ratio", "edge_latency_p95_ms"))}
                     for _ in EDGES]
            bridge.record_preprocessed_bin(1000 + i * 10, nodes, edges)
        result = bridge.window()
        self.assertEqual(result["node"].shape, (18, 11, 10))
        self.assertEqual(result["edge"].shape, (18, 15, 3))
        self.assertAlmostEqual(float(result["node"][7, 4, 5]), 7.05, places=6)
        self.assertAlmostEqual(float(result["edge"][12, 3, 2]), 12.2, places=6)

    def test_future_timestamp_and_edge_order_fail_closed(self):
        bridge = FrozenV01ObservationBridge()
        bridge.record_snapshot(snapshot(0))
        with self.assertRaises(FrozenV01BridgeError):
            bridge.record_snapshot(snapshot(20))

    def test_actual_request_queue_simulator_snapshot_bridge(self):
        specs = {s: ServiceSpec(0.1, 1.0) for s in SERVICES}
        maps = {s: 0.01 for s in SERVICES}
        sim = RequestQueueSimulator(
            specs=specs, demand_core_seconds=maps,
            effective_capacity_cores={s: 0.5 for s in SERVICES},
            startup_seconds={s: 10.0 for s in SERVICES},
            drain_seconds={s: 5.0 for s in SERVICES},
            initial_replicas={s: 1 for s in SERVICES},
            min_replicas={s: 1 for s in SERVICES},
            max_replicas={s: (1 if s == "redis-cart" else 3) for s in SERVICES},
            tick_seconds=1.0,
        )
        bridge = FrozenV01ObservationBridge()
        bridge.record_snapshot(sim.snapshot())
        for _ in range(18):
            sim.advance(10)
            bridge.record_snapshot(sim.snapshot(), action=[0] * 10)
        result = bridge.engineering_window()
        self.assertEqual(result["node"].shape, (18, 11, 10))
        self.assertEqual(result["edge"].shape, (18, 15, 3))

    def test_joint_admission_logs_projection(self):
        services = SERVICES[:10]
        current = {s: 1 for s in services}
        req = {s: 1.0 for s in services}
        result = admit_joint_action([1] * 10, services, current, req,
                                    capacity_profile={"cpu_request_budget_cores": 12.0})
        # Baseline is 10 cores and the budget is 12: exactly two one-core UPs
        # are feasible. The old one-UP expectation was arithmetically wrong.
        self.assertEqual(result["admitted_action"], [1, 1, 0, 0, 0, 0, 0, 0, 0, 0])
        self.assertTrue(result["joint_capacity_rejected"])
        self.assertEqual(sum(result["admitted_action"]), 2)
        self.assertEqual(result["decisions"][-1]["reason"], "aggregate_cpu_budget")

    def test_joint_admission_exact_boundary_and_minimum(self):
        services = tuple(f"s{i}" for i in range(10))
        current = {s: 1 for s in services}
        req = {s: 0.5 for s in services}
        exact = admit_joint_action([1] * 10, services, current, req,
                                   capacity_profile={"cpu_request_budget_cores": 5.0})
        self.assertEqual(sum(exact["admitted_action"]), 0)
        down = admit_joint_action([-1] * 10, services, current, req,
                                  capacity_profile={"cpu_request_budget_cores": 5.0})
        self.assertEqual(down["admitted_action"], [0] * 10)
        self.assertTrue(all(x["reason"] == "min_replicas" for x in down["decisions"]))

    def test_admission_is_invariant_to_serialization_order(self):
        canonical = tuple(f"s{i}" for i in range(10))
        reversed_names = tuple(reversed(canonical))
        current = {s: 1 for s in canonical}
        req = {s: 1.0 for s in canonical}
        kwargs = {"capacity_profile": {"cpu_request_budget_cores": 12.0}}
        left = admit_joint_action([1] * 10, canonical, current, req, **kwargs)
        right = admit_joint_action([1] * 10, reversed_names, current, req, **kwargs)
        self.assertEqual(left["projected_replicas"], right["projected_replicas"])


if __name__ == "__main__":
    unittest.main()
