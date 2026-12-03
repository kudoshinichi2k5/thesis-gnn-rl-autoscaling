import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

import forecast_data as fd  # noqa: E402
from gatgru_inference import EXPECTED_EDGES  # noqa: E402
from gatgru_measurement_adapter import MeasurementBridgeConfig  # noqa: E402
from gatgru_serving import FrozenGATGRUServing, ServingContractError  # noqa: E402


class FakePredictor:
    def __init__(self, path):
        self.checkpoint_path = path
        self.edges_named = list(EXPECTED_EDGES)
        self.meta = {
            "config": {"window": 18},
            "data_contract": {"step_sec": 10, "horizon": 6},
            "targets": ["rps_in", "cpu_cores"],
            "services": list(fd.SERVICES),
            "node_features": [
                "rps_in", "rps_in_delta", "rps_per_replica",
                "latency_p50_ms", "latency_p95_ms", "cpu_cores",
                "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas",
            ],
            "edge_features": ["call_rate", "call_ratio", "edge_latency_p95_ms"],
        }
        self.called_with = None

    def predict_twin(self, x, e, **kwargs):
        self.called_with = kwargs
        result = np.ones((1, 6, len(fd.SERVICES), 2), dtype=np.float32)
        result[0, 2, :, 0] = 2.0
        result[0, 2, :, 1] = 3.0
        result[0, 5, :, 0] = -4.0
        result[0, 5, :, 1] = -5.0
        result[0, 5, 0, 1] = 0.09
        return result


class FrozenGATGRUServingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.checkpoint = Path(self.temp.name) / "checkpoint.pt"
        self.checkpoint.write_bytes(b"fixture checkpoint bytes")
        self.checkpoint_hash = hashlib.sha256(self.checkpoint.read_bytes()).hexdigest()
        self.predictor = FakePredictor(self.checkpoint)
        self.serving = FrozenGATGRUServing(
            self.predictor,
            expected_checkpoint_sha256=self.checkpoint_hash,
            bridge_config=MeasurementBridgeConfig(),
        )
        self.node = np.zeros((18, len(fd.SERVICES), 10), dtype=np.float32)
        self.edge = np.zeros((18, len(EXPECTED_EDGES), 3), dtype=np.float32)
        self.times = np.arange(100, 280, 10, dtype=np.float64)

    def tearDown(self):
        self.temp.cleanup()

    def predict(self, **overrides):
        kwargs = {
            "sample_times_epoch": self.times,
            "node_feature_order": self.predictor.meta["node_features"],
            "edge_feature_order": self.predictor.meta["edge_features"],
            "service_order": self.predictor.meta["services"],
            "edge_order": self.predictor.edges_named,
            "source_units": "operational",
            "now": 280,
        }
        kwargs.update(overrides)
        return self.serving.predict(self.node, self.edge, **kwargs)

    def test_hash_shape_sampling_projection_and_horizon_semantics(self):
        result = self.predict()
        self.assertEqual(result["forecast_horizon_sec"], [30, 60])
        self.assertEqual(result["projected_predictions"].shape, (1, 6, 11, 2))
        self.assertEqual(result["forecasts"][30]["sampled_rps_in"]["frontend"], 2.0)
        self.assertAlmostEqual(
            result["forecasts"][30]["operational_rps_in"]["frontend"],
            2.0 / self.serving.bridge_config.c_op_global,
            places=5,
        )
        self.assertEqual(result["raw_predictions"][0, 5, 0, 0], -4.0)
        self.assertEqual(result["projected_predictions"][0, 5, 0, 0], 0.0)
        self.assertAlmostEqual(result["forecasts"][60]["cpu_cores"]["frontend"], 0.09,
                               places=6)
        self.assertEqual(result["forecasts"][60]["cpu_cores"]["adservice"], 0.0)
        self.assertEqual(self.predictor.called_with["source_units"], "operational")
        self.assertFalse(result["mutates_cluster"])

    def test_rejects_hash_feature_order_staleness_and_bad_sampling(self):
        with self.assertRaises(ServingContractError):
            FrozenGATGRUServing(
                self.predictor, expected_checkpoint_sha256="0" * 64
            )
        wrong_order = list(self.predictor.meta["node_features"])
        wrong_order[0], wrong_order[1] = wrong_order[1], wrong_order[0]
        with self.assertRaises(ValueError):
            self.predict(node_feature_order=wrong_order)
        with self.assertRaises(ServingContractError):
            self.predict(now=310)
        with self.assertRaises(ServingContractError):
            self.predict(sample_times_epoch=self.times + np.arange(18))
        with self.assertRaises(ServingContractError):
            self.predict(service_order=list(reversed(self.predictor.meta["services"])))
        with self.assertRaises(ServingContractError):
            self.predict(edge_order=list(reversed(self.predictor.edges_named)))

    def test_rejects_incomplete_shape_and_unknown_unit_semantics(self):
        with self.assertRaises(ServingContractError):
            self.serving.predict(
                self.node[:-1],
                self.edge[:-1],
                sample_times_epoch=self.times[:-1],
                node_feature_order=self.predictor.meta["node_features"],
                edge_feature_order=self.predictor.meta["edge_features"],
                service_order=self.predictor.meta["services"],
                edge_order=self.predictor.edges_named,
                source_units="operational",
                now=280,
            )
        with self.assertRaises(ServingContractError):
            self.predict(source_units="unknown")

    def test_serving_output_flows_through_inventory_admission_without_mutation(self):
        shadow_path = ROOT / "load-testing" / "shadow_controller.py"
        spec = importlib.util.spec_from_file_location("shadow_integration", shadow_path)
        shadow = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(shadow)
        inference = self.predict(now=271)
        shadow.APPROVED_CHECKPOINT_SHA256 = inference["checkpoint_sha256"]
        inventory = {service: 1 for service in shadow.SERVICES}
        snapshot = {
            "schema": shadow.SCHEMA,
            "telemetry_observed_at_epoch": {
                key: 270 for key in shadow.TIMESTAMP_KEYS
            },
            "cpu_population_mapping_verified": True,
            "desired": dict(inventory),
            "ready": dict(inventory),
            "physical": dict(inventory),
            "pending": {service: 0 for service in shadow.SERVICES},
            "terminating": {service: 0 for service in shadow.SERVICES},
            "cpu_request_cores": {
                service: 0.1 for service in shadow.CONTROLLED
            },
            "cpu_throttle_ratio": {
                service: 0.0 for service in shadow.CONTROLLED
            },
            "cooldown_ticks": {
                service: 0 for service in shadow.CONTROLLED
            },
        }
        bound = shadow.bind_verified_forecast(snapshot, inference)
        result = shadow.recommend(bound, now=272)
        self.assertEqual(result["action"], "RECOMMEND")
        self.assertEqual(result["proposed_replicas"]["frontend"], 2)
        self.assertEqual(sum(bool(value) for value in result["action_delta"].values()), 1)
        self.assertFalse(result["mutates_cluster"])
        self.assertEqual(snapshot["desired"], inventory)


if __name__ == "__main__":
    unittest.main()
