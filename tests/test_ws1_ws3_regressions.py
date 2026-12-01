"""Regression gates for authoritative epoch, available replicas and 89D packing."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))
from d1_causal_pipeline import CausalWindowError, CausalWindowLoader, D1Run
from forecast_data import SERVICES, STATIC_EDGES
from twin_observation_extended import (
    extract_shared_forecasts_from_model_output, build_policy_observation_extended)


class WS1WS3Tests(unittest.TestCase):
    def _run(self, root):
        start, grid = 1700000117, 1700000110
        d = Path(root)
        (d / "meta.json").write_text(json.dumps({"run_id": "r1", "start": start,
            "end": start + 410, "wall_start": start, "split": "train"}))
        with (d / "arrival_trace.csv").open("w", newline="") as f:
            w = csv.writer(f); w.writerow(("t", "kind"))
            for t in (0.1, 0.2, 2.6, 10.1, 34.1, 89.1, 127.2, 201.2, 399.8):
                w.writerow((t, "session"))
        with (d / "node_metrics.csv").open("w", newline="") as f:
            w = csv.writer(f); w.writerow(("timestamp", "service", "cpu_cores", "replicas"))
            for j in range(42):
                for i, service in enumerate(SERVICES):
                    w.writerow((grid + j * 10, service, .01 * (i + 1), 2 if i == 0 and j >= 8 else 1))
        return D1Run("r1", d, start, start + 410, "r1")

    def test_epoch_and_available_replica_contract(self):
        with tempfile.TemporaryDirectory() as t:
            run = self._run(t)
            X, yg, yn = CausalWindowLoader([run]).load_windows()
            self.assertEqual(X.shape[1:], (18, 11, 3))
            self.assertTrue(np.any(X[..., 0] > 0))
            self.assertEqual(float(X[..., 2].max()), 2.0)
            self.assertEqual(len(STATIC_EDGES), 15)

    def test_train_only_scaler_provenance(self):
        with tempfile.TemporaryDirectory() as t:
            loader = CausalWindowLoader([self._run(t)])
            arrays = loader.load_windows()
            with self.assertRaisesRegex(CausalWindowError, "forbidden"):
                loader.fit_scalers(*arrays, source_split="VALID")
            loader.fit_scalers(*arrays, source_split="TRAIN")
            self.assertEqual(loader.scaler_provenance, "CALLER_ATTESTED_TRAIN_ONLY")

    def test_two_head_to_89d(self):
        demand = np.arange(6, dtype=np.float32).reshape(1, 6, 1)
        cpu = np.repeat(demand.reshape(1, 6, 1, 1), 11, axis=2)
        block = extract_shared_forecasts_from_model_output((demand, cpu))
        self.assertEqual(build_policy_observation_extended(np.ones(65), block).shape, (89,))


if __name__ == "__main__":
    unittest.main()
