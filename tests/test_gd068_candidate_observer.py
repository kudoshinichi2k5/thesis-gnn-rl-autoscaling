import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "research/ppo105d_gd068"))
from candidate_observer import CandidateGATGRU10x3History  # noqa: E402


class CandidateObserverTests(unittest.TestCase):
    def test_full_ledger_is_explicit_and_causal(self):
        obs = CandidateGATGRU10x3History()
        obs.fit_train([{"split": "TRAIN", "run_id": "train-1", "stage_rate": 2.0}])
        obs.add_event(timestamp=1.0, service="frontend", duration_ms=3.0)
        obs.add_event(timestamp=11.0, service="frontend", duration_ms=4.0)
        obs.add_resource(timestamp=10.0, service="frontend", cpu_cores=0.2, available_replicas=1,
                         provenance_role="measured", source_id="fixture-prom",
                         clock_domain="sim-epoch", query_lineage="cpu_query_v1")
        row = obs.emit_bin(end_timestamp=10.0)
        self.assertEqual(row["nodes"]["frontend"]["cpu_cores"].status, "measured")
        self.assertEqual(row["nodes"]["frontend"]["rps_in"].status, "unavailable")
        self.assertEqual(row["nodes"]["frontend"]["_diagnostic_stage_rate"].value, 0.1)

    def test_valid_cannot_enter_train_fit_and_reset_clears_history(self):
        obs = CandidateGATGRU10x3History()
        with self.assertRaises(ValueError):
            obs.fit_train([{"split": "VALID", "run_id": "valid-1", "stage_rate": 1.0}])
        obs.add_event(timestamp=1.0, service="frontend")
        obs.reset()
        row = obs.emit_bin(end_timestamp=10.0)
        self.assertEqual(row["nodes"]["frontend"]["_diagnostic_stage_rate"].value, 0.0)

    def test_no_fake_edge_or_future_event(self):
        obs = CandidateGATGRU10x3History()
        obs.add_event(timestamp=11.0, service="productcatalogservice", caller="frontend")
        row = obs.emit_bin(end_timestamp=10.0)
        self.assertEqual(row["nodes"]["productcatalogservice"]["_diagnostic_stage_rate"].value, 0.0)
        self.assertEqual(row["edges"]["frontend->productcatalogservice"]["call_rate"].status, "unavailable")

    def test_provider_lifecycle_and_p95_are_explicit(self):
        obs = CandidateGATGRU10x3History()
        obs.add_resource(timestamp=10.0, service="frontend", cpu_cores=0.2,
                         available_replicas=1, provenance_role="measured",
                         source_id="fixture-prom", clock_domain="sim-epoch",
                         query_lineage="cpu_query_v1")
        for t, duration in enumerate((1.0, 2.0, 3.0, 20.0), start=1):
            obs.add_event(timestamp=float(t), service="frontend", duration_ms=duration)
        obs.record(10)
        payload = obs.window()
        self.assertEqual(len(payload["timestamp"]), 18)
        self.assertIsNone(payload["node"])
        self.assertAlmostEqual(payload["nodes"]["frontend"]["_diagnostic_stage_p95_ms"].value, 17.45)
        self.assertEqual(payload["nodes"]["frontend"]["cpu_cores"].status, "measured")

    def test_measured_resource_without_lineage_fails_closed(self):
        obs = CandidateGATGRU10x3History()
        with self.assertRaises(ValueError):
            obs.add_resource(timestamp=10.0, service="frontend", mem_mib=1.0,
                             provenance_role="measured")


if __name__ == "__main__":
    unittest.main(verbosity=2)
