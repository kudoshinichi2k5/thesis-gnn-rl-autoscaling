import sys
import json
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from full_pod_accounting import PodRequest, from_kubernetes_spec, integrate_physical_request_cost, fixed_trajectory_full_pod_cost, integrate_sampled_pod_occupancy, occupancy_from_state_journal


class FullPodAccountingTests(unittest.TestCase):
    def test_current_native_sidecar_adds_to_app_request(self):
        spec = {"containers": [{"resources": {"requests": {"cpu": "150m", "memory": "256Mi"}}}],
                "initContainers": [{"name": "istio-proxy", "restartPolicy": "Always",
                                    "resources": {"requests": {"cpu": "100m", "memory": "128Mi"}}}]}
        req = from_kubernetes_spec(spec)
        self.assertAlmostEqual(req.app_cpu_cores, .15)
        self.assertAlmostEqual(req.full_cpu_cores, .25)
        self.assertEqual(req.full_memory_bytes - req.app_memory_bytes, 128 * 2**20)

    def test_physical_lifetime_includes_start_and_drain_overlap(self):
        req = {"frontend": PodRequest(.15, .25, 256, 384)}
        result = integrate_physical_request_cost([(0, 10, {"frontend": 1}),
                                                   (10, 15, {"frontend": 2}),
                                                   (15, 20, {"frontend": 1})], req)
        self.assertEqual(result["physical_replica_seconds"], 25)
        self.assertAlmostEqual(result["app_cpu_core_seconds"], 3.75)
        self.assertAlmostEqual(result["full_pod_cpu_core_seconds"], 6.25)
        self.assertEqual(result["additional_full_pod_memory_byte_seconds"], 128 * 25)

    def test_legacy_and_full_cost_stay_separate(self):
        self.assertEqual(fixed_trajectory_full_pod_cost(100, 200, .1), 120)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            integrate_physical_request_cost([(0, 10, {"frontend": 1}),
                                             (9, 12, {"frontend": 1})],
                                            {"frontend": PodRequest(.1, .2, 1, 2)})

    def test_observed_uid_bounds_include_startup_overlap_and_native_sidecar(self):
        req = PodRequest(.15, .25, 256, 384)
        samples = [(0, {"a": req}), (10, {"a": req, "b": req}),
                   (20, {"b": req})]
        got = integrate_sampled_pod_occupancy(samples, 0, 20)
        self.assertEqual(got["lower"]["physical_replica_seconds"], 20)
        self.assertEqual(got["upper"]["physical_replica_seconds"], 40)
        self.assertAlmostEqual(got["lower"]["full_pod_cpu_core_seconds"], 5)
        self.assertAlmostEqual(got["upper"]["full_pod_cpu_core_seconds"], 10)
        self.assertEqual(got["boundary_unobserved"], [])

    def test_unobserved_boundary_has_only_upper_cost(self):
        req = PodRequest(.15, .25, 256, 384)
        got = integrate_sampled_pod_occupancy([(10, {"a": req}), (20, {"a": req})], 0, 30)
        self.assertEqual(got["lower"]["physical_replica_seconds"], 10)
        self.assertEqual(got["upper"]["physical_replica_seconds"], 30)
        self.assertEqual(got["boundary_unobserved"], [(0, 10), (20, 30)])

    def test_controller_journal_adapter_preserves_uid_membership(self):
        pod = {"pod_uid": "uid-1", "effective_request": {"cpu": .25, "memory": 384},
               "app_only_request": {"cpu": .15, "memory": 256}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "journal.jsonl"
            path.write_text("\n".join(json.dumps({"event": "STATE_SAMPLE", "sample_epoch": t,
                                                 "state": {"pods": [pod]}}) for t in (0, 10)))
            got = occupancy_from_state_journal(path, 0, 10)
        self.assertEqual(got["lower"]["physical_replica_seconds"], 10)
        self.assertEqual(got["lower"]["full_pod_cpu_core_seconds"], 2.5)


if __name__ == "__main__": unittest.main()
