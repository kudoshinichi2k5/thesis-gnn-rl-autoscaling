"""Offline fixtures only. Synthetic cases are explicitly marked SYNTHETIC."""
import json
import pathlib
import unittest

from research.r35_lifecycle_offline_readiness.passive_lifecycle import PassiveLifecycle, matched_start_cohort
from research.r30_physical_qualification.integrated_pipeline import effective_request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def pod(uid="p1", rv="1", *, last=None, current=None, sidecar=None, spec=None):
    return {"metadata": {"uid": uid, "name": uid, "resourceVersion": rv,
                         "ownerReferences": [{"uid": "rs1", "kind": "ReplicaSet"}]},
            "spec": spec or {"nodeName": "worker1", "containers": [{"name": "app", "resources": {
                "requests": {"cpu": "150m", "memory": "256Mi"}}}],
                "initContainers": [{"name": "istio-proxy", "restartPolicy": "Always",
                    "resources": {"requests": {"cpu": "100m", "memory": "128Mi"}}}]},
            "status": {"conditions": [{"type": "Ready", "status": "True"}],
                "containerStatuses": [{"name": "app", "state": current or {"running": {}},
                                       "lastState": last or {}, "restartCount": 1 if last else 0}],
                "initContainerStatuses": [{"name": "istio-proxy", "state": sidecar or {"running": {}},
                                            "lastState": {}, "restartCount": 0}]}}


def sl(uid="p1", ready=True, serving=True, terminating=False):
    return {"metadata": {"uid": "slice1", "name": "slice1", "labels": {
        "kubernetes.io/service-name": "cartservice"}}, "endpoints": [{"targetRef": {"uid": uid},
        "conditions": {"ready": ready, "serving": serving, "terminating": terminating}}]}


class OfflineLifecycleTest(unittest.TestCase):
    def test_attached_four_watch_counterexamples(self):
        # Adapted from attached audit_watch.py: coverage is keyed (service, target UID).
        r = PassiveLifecycle(); r.observe_snapshot([pod()], [sl()], 1)
        r.ingest_watch("DELETED", "Pod", pod(rv="2"), 2)
        self.assertNotIn("p1", r.pods)
        self.assertFalse(any(e["kind"] == "container_end_observed" for e in r.events))
        r = PassiveLifecycle(); r.observe_snapshot([pod()], [sl()], 1)
        empty = sl(); empty["metadata"]["resourceVersion"] = "2"; empty["endpoints"] = []
        r.ingest_watch("MODIFIED", "EndpointSlice", empty, 2)
        self.assertNotIn(("cartservice", "p1"), r.endpoints)
        r = PassiveLifecycle(); r.observe_snapshot([pod()], [sl()], 1)
        r.ingest_watch("MODIFIED", "Pod", pod(rv="2", current={"terminated": {"finishedAt": "now"}}), 2)
        self.assertEqual(len([e for e in r.events if e["kind"] == "container_end_observed"]), 1)
        r = PassiveLifecycle(); r.observe_snapshot([pod()], [sl()], 1)
        r.mark_watch_gap(1, 2, "disconnect"); r.observe_snapshot([pod()], None, 3)
        r.observe_snapshot([], [], 4)
        self.assertTrue(next(e["censored_by_watch_gap"] for e in r.events
                             if e["kind"] == "pod_api_disappearance_interval"))

    def test_synthetic_duplicate_slices_partial_resync_and_streams(self):
        r = PassiveLifecycle()
        second = sl(); second["metadata"].update(uid="s2", name="s2")
        r.observe_snapshot([pod()], [sl(), second], 1)
        self.assertEqual(r.endpoints[("cartservice", "p1")]["slice_count"], 2)
        missing = sl(); missing["metadata"].update(uid="s2", name="s2", resourceVersion="2")
        missing["endpoints"][0].pop("conditions")
        r.ingest_watch("MODIFIED", "EndpointSlice", missing, 2)
        self.assertIsNone(r.endpoints[("cartservice", "p1")]["serving"])
        self.assertEqual(r.ingest_watch("MODIFIED", "EndpointSlice", missing, 3)["kind"], "duplicate_watch_event")
        r.mark_watch_gap(2, 3, "disconnect")
        r.observe_snapshot([pod()], None, 4)
        self.assertTrue(r.needs_resync)
        self.assertTrue(r.gap)
        r.observe_snapshot([], [], 5)
        self.assertTrue(any(e["kind"] == "pod_api_disappearance_interval" and e["censored_by_watch_gap"] for e in r.events))
        self.assertFalse(r.gap)

    def test_synthetic_disappearance_without_terminal(self):
        r = PassiveLifecycle(effective_request)
        r.observe_snapshot([pod()], [sl()], 1)
        r.observe_snapshot([], [], 2)
        e = next(x for x in r.events if x["kind"] == "pod_api_disappearance_interval")
        self.assertEqual((e["lower_epoch"], e["upper_epoch"]), (1, 2))
        self.assertFalse(e["container_termination_proven"])
        self.assertFalse(any(x["kind"] == "container_end_observed" for x in r.events))

    def test_synthetic_laststate_is_previous_restart(self):
        r = PassiveLifecycle(effective_request)
        r.observe_snapshot([pod(last={"terminated": {"finishedAt": "prior"}})], [sl()], 1)
        self.assertEqual(r.pods["p1"]["app_container_statuses"]["app"]["last_state_terminated"]["finishedAt"], "prior")
        self.assertFalse(any(x["kind"] == "container_end_observed" for x in r.events))

    def test_synthetic_terminating_but_serving(self):
        r = PassiveLifecycle()
        r.observe_snapshot([pod()], [sl()], 1)
        r.observe_snapshot([pod(rv="2")], [sl(ready=False, serving=True, terminating=True)], 2)
        self.assertTrue(any(x["kind"] == "endpoint_ready_withdrawal_interval" for x in r.events))
        self.assertFalse(any(x["kind"] == "endpoint_serving_end_interval" for x in r.events))

    def test_synthetic_missing_slice_blocks_inference(self):
        r = PassiveLifecycle()
        r.observe_snapshot([pod()], [sl()], 1)
        r.observe_snapshot([pod(rv="2")], None, 2)
        self.assertTrue(any(x["kind"] == "endpoint_slice_missing" for x in r.events))
        self.assertFalse(any("withdrawal_interval" in x["kind"] for x in r.events))

    def test_synthetic_order_duplicate_gap_resync(self):
        r = PassiveLifecycle()
        r.observe_snapshot([pod()], [sl()], 1)
        self.assertEqual(r.ingest_watch("MODIFIED", "Pod", pod(), 2)["kind"], "duplicate_watch_event")
        self.assertEqual(r.ingest_watch("MODIFIED", "Pod", pod(rv="2"), 1)["kind"], "stale_watch_event")
        r.ingest_watch("MODIFIED", "Pod", pod(rv="2"), 2, source_epoch=3)
        self.assertTrue(any(x["kind"] == "timestamp_order_ambiguous" for x in r.events))
        r.mark_watch_gap(2, 3, "disconnect")
        self.assertTrue(r.ingest_watch("DELETED", "Pod", pod(rv="3"), 4)["ignored"])
        r.observe_snapshot([], [], 5)
        self.assertTrue(any(x["kind"] == "pod_api_disappearance_interval" and x["censored_by_watch_gap"] for x in r.events))
        self.assertFalse(r.needs_resync)

    def test_synthetic_counter_reset_and_stale(self):
        r = PassiveLifecycle()
        r.ingest_cpu_counter("p", "app", 1, 1.1, 10)
        self.assertEqual(r.ingest_cpu_counter("p", "app", 2, 2.1, 1)["kind"], "cpu_counter_reset")
        self.assertIsNone(r.ingest_cpu_counter("p", "app", 1.5, 2.2, 50)["measured_cores"])
        self.assertAlmostEqual(r.ingest_cpu_counter("p", "app", 3, 3.1, 2)["measured_cores"], 1)

    def test_synthetic_full_pod_reservation_and_cohort(self):
        r = PassiveLifecycle(effective_request)
        r.observe_snapshot([pod()], [sl()], 1)
        self.assertAlmostEqual(r.scheduler_request_occupancy()["cpu_cores"], .25)
        self.assertEqual(r.scheduler_request_occupancy()["memory_bytes"], 384 * 1024**2)
        cohort = matched_start_cohort([{"request_id":"a","t_start":1,"t_end":2,"status":200},
                                      {"request_id":"b","t_start":2,"censored_at":5},
                                      {"request_id":"c","t_start":5,"t_end":6,"status":500}], 1, 5, 7)
        self.assertEqual((cohort["starts"], cohort["completed"], cohort["censored_or_unresolved"]), (2,1,1))

    def test_historical_excerpt_has_no_terminal_proof(self):
        path = ROOT / "r35_env_targeted_gap_handoff" / "RELEVANT_ORIGINAL_EVENTS.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        snapshots = [x for x in rows if x.get("kind") == "INVENTORY"]
        self.assertGreaterEqual(len(snapshots), 2)
        before, after = snapshots[0], snapshots[-1]
        uid = "b178a842-28b4-4d73-b671-d8d7a5524edd"
        def has_uid(row):
            return uid in row["inventory"]["deployments"]["frontend"]["pod_uids"]
        self.assertTrue(has_uid(before))
        self.assertFalse(has_uid(after))
        self.assertNotIn("finishedAt", json.dumps([x for x in rows if x.get("kind") != "INVENTORY"]))

    def test_historical_r31_failure_status_and_safety_sample(self):
        base = ROOT / "r31_env_metrics_campaign"
        hold = json.loads((base / "attempt_01" / "result.json").read_text())
        up = json.loads((base / "attempt_02_up" / "result.json").read_text())
        self.assertEqual(hold["status"], "FAILED")
        self.assertEqual(up["status"], "FAILED")
        triggers = list((base / "attempt_02_up" / "workloads").glob("*/safety_trigger.json"))
        self.assertEqual(len(triggers), 1)
        trigger = json.loads(triggers[0].read_text())
        self.assertEqual(trigger["guard"], "lag")
        self.assertGreater(trigger["observed"], trigger["ceiling"])
        self.assertLess(trigger["lag_contract"]["rolling_p99_ms"], trigger["ceiling"])


if __name__ == "__main__":
    unittest.main()
