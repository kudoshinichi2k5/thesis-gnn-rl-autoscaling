import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.ppo105d_v2.observation_adapters import (  # noqa: E402
    ContractV2Error, CausalHistoryV2, SimulatorObservationAdapter,
    RealObservationAdapter, run_forecast_and_build_105d, load_contract,
    SERVICES, GRAPH_EDGES, SCALABLE_SERVICES,
)


class _Predictor:
    def predict(self, node, edge):
        assert node.shape == (1, 18, 11, 10)
        assert edge.shape == (1, 18, 15, 3)
        return np.ones((1, 6, 11, 2), dtype=np.float32)


def _rows(count, names):
    return [{name: float(i + j + 1) for j, name in enumerate(names)} for i in range(count)]


class FeatureContractV2Tests(unittest.TestCase):
    def test_contract_has_exact_10_plus_3_and_explicit_metadata(self):
        contract = load_contract()
        self.assertEqual(len(contract["features"]["node"]), 10)
        self.assertEqual(len(contract["features"]["edge"]), 3)
        for item in contract["features"]["node"] + contract["features"]["edge"]:
            for key in ("meaning", "unit", "time_window", "source_population",
                        "real_observability", "simulator_generation", "action_dependence",
                        "missingness", "train_valid", "evidence", "limitation"):
                self.assertIn(key, item)

    def test_graph_and_action_identity_are_versioned(self):
        self.assertEqual(SERVICES[0], "frontend")
        self.assertEqual(SERVICES[9], "redis-cart")
        self.assertEqual(len(GRAPH_EDGES), 15)
        self.assertEqual(len(SCALABLE_SERVICES), 10)
        self.assertNotIn("redis-cart", SCALABLE_SERVICES)

    def test_missing_simulator_channels_fail_closed(self):
        adapter = SimulatorObservationAdapter()
        with self.assertRaises(ContractV2Error):
            adapter.record_snapshot({"time": 0, "services": []})

    def test_bool_cannot_self_certify_simulator_and_delta_can_be_signed(self):
        adapter = SimulatorObservationAdapter()
        node = _rows(11, ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms", "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas"))
        node[0]["rps_in_delta"] = -1.0
        edge = _rows(15, ("call_rate", "call_ratio", "edge_latency_p95_ms"))
        with self.assertRaises(ContractV2Error):
            adapter.record_snapshot({"time": 0, "node_features": node, "edge_features": edge}, calibration_approval=True)
        adapter.record_snapshot({"time": 0, "node_features": node, "edge_features": edge})
        with self.assertRaises(ContractV2Error):
            adapter.record_snapshot({"time": 11, "node_features": node, "edge_features": edge})

    def test_causal_history_and_105d_integration(self):
        history = CausalHistoryV2()
        node = _rows(11, ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms", "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas"))
        edge = _rows(15, ("call_rate", "call_ratio", "edge_latency_p95_ms"))
        for i in range(18):
            history.append(i * 10.0, node, edge, provenance="train_calibrated_validated", action=[1] * 10)
        window = history.window()
        self.assertTrue(np.all(np.diff(window["timestamp"]) > 0))
        obs = run_forecast_and_build_105d(_Predictor(), window, np.zeros(65, dtype=np.float32))
        self.assertEqual(obs.shape, (105,))
        self.assertTrue(np.isfinite(obs).all())

    def test_real_adapter_rejects_non_train_valid_and_lineage(self):
        adapter = RealObservationAdapter()
        with self.assertRaises(ContractV2Error):
            adapter.add_aligned_bin(0, [], [], split="TEST", source_ids={})


if __name__ == "__main__":
    unittest.main()
