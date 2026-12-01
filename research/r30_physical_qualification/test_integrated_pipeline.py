import copy
import datetime as dt
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import integrated_pipeline as r30
import aligned_export


class Backend:
    def __init__(self, root, arm, mode="ok"):
        self.root = Path(root)
        self.arm = arm
        self.mode = mode
        self.t = 0
        self.events = []
        self.replicas = dict(self.baseline)
        self.rv = "1"

    @property
    def baseline(self): return {s: 1 for s in r30.SERVICES}

    def snapshot(self):
        return {"replicas": dict(self.replicas), "deployments": {
            s: {"metadata": {"uid": "uid-" + s, "resourceVersion": self.rv},
                "spec": {"replicas": n}} for s, n in self.replicas.items()}}

    def launch(self, arm, attempt):
        self.attempt = attempt
        self.events.append("launch")
        folder = self.root / attempt
        folder.mkdir(parents=True)
        (folder / "driver_started.json").write_text(json.dumps({
            "trace_start_epoch": 995 if self.mode == "late_action" else 1000,
            "trace_sha256": arm["trace_identity"]}))
        (folder / "client_requests.csv").write_text(
            "request_id,t_start,t_end,latency_ms,status,error,censored_at\n"
            "one,1001,1001.1,100,200,,\n")
        if self.mode == "launch_uncertain": raise RuntimeError("launch uncertain")
        return {"pid": 123, "owner": attempt}

    def poll(self): return None if self.t < 7 and "stop" not in self.events else 0
    def health(self, attempt):
        if self.mode == "abort" and self.t >= 4: raise RuntimeError("abort")
        if self.mode == "ownership_conflict" and self.t >= 4 and "scale" in self.events:
            self.rv = "99"
    def freshness(self, manifest, now, keys):
        if self.mode == "stale_metric" and self.t >= 3:
            raise RuntimeError("stale metric")
    def scale(self, service, target, snapshot):
        self.events.append("scale")
        if self.mode == "ack_fail": raise RuntimeError("ack failed")
        self.replicas[service] = target
        self.rv = str(int(self.rv) + 1)
        return {"metadata": {"resourceVersion": self.rv}}
    def receipt(self, attempt):
        if self.mode == "bad_receipt": return {"attempt_id": "wrong", "trace_hash": self.arm["trace_hash"], "quality_pass": True, "start_epoch": 1000}
        return {"attempt_id": attempt, "trace_hash": self.arm["trace_hash"],
                "quality_pass": True, "start_epoch": 1000}
    def stop(self, attempt):
        self.events.append("stop")
        if self.mode == "stop_fail": raise RuntimeError("stop uncertain")


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.trace = self.root / "trace.json"
        trace = {"model": "fixture", "seed": 1, "duration": 6, "meta": {},
                 "events": [{"t": 0, "size": 1}], "rate": 1}
        self.trace.write_text(json.dumps(trace))
        arrival = r30.load_module("test_arrival", r30.E24 / "native" / "arrival_models.py")
        self.arm = {"arm_id": "I-01", "stage": "I", "order": 0, "action": "UP", "service": "frontend",
                    "target_replicas": 2, "trace_path": str(self.trace),
                    "trace_hash": hashlib.sha256(self.trace.read_bytes()).hexdigest(),
                    "event_hash": hashlib.sha256(b'[{"size":1,"t":0}]').hexdigest(),
                    "trace_identity": arrival.trace_identity(trace), "anchor_seconds": 3, "duration_seconds": 6,
                    "drain_seconds": 1, "action_tolerance_seconds": 1,
                    "steady_start_seconds": 0, "family": "fixture", "seed": 1, "load_level": 1}
        self.m = {"schema": "r30-integrated-v1", "status": "REGISTERED",
                  "services": list(r30.SERVICES), "baseline": {s: 1 for s in r30.SERVICES},
                  "fixed_replicas": {"redis-cart": 1}, "context": "default",
                  "campaign_id": "test-campaign", "max_budget_runs": 2,
                  "server": "https://127.0.0.1:6443", "namespace": "online-boutique",
                  "namespace_uid": "uid", "template_fingerprint": "fingerprint",
                  "readiness_timeout_seconds": 3, "completion_grace_seconds": 2,
                  "origin_receipt_timeout_seconds": 2, "clock_error_bound_seconds": .1,
                  "prometheus": "http://fixture:9090", "freshness_poll_seconds": 1,
                  "node_app_ip": "192.168.120.242", "loadgen_ip": "192.168.120.235",
                  "remote_bundle_dir": "/tmp/fixture", "remote_out_base": "/tmp/fixture-runs",
                  "remote_source_manifest_sha256": "0" * 64,
                  "q_node_safety": {"max_cpu_usage_fraction": .8,
                                    "max_memory_usage_fraction": .8,
                                    "max_node_metric_age_seconds": 30},
                  "required_metrics": ["cpu_seconds_raw"],
                  "deferred_traffic_metrics": [], "metric_warmup_seconds": 0,
                  "workload_argv": ["fixture"], "workload_host": "http://fixture",
                  "workload_source_sha256": {"fixture": "0" * 64},
                  "native_abort_rules": {"fixture": True},
                  "lock_path": str(self.root / "r30.lock"),
                  "safety": {k: 1 for k in ("max_error_fraction", "max_p95_ms",
                      "max_scheduler_lag_ms", "max_concurrency", "max_progress_age_seconds",
                      "max_metric_age_seconds", "progress_start_grace_seconds")}, "arms": [self.arm]}
        self.auth = self.authorization()

    def authorization(self):
        return {"approved": True, "approved_by": "owner", "nonce": "one-use",
                "expires_utc": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).isoformat(),
                "manifest_sha256": r30.digest(self.m), "permitted_arm_ids": [self.arm["arm_id"]],
                "allow_workload": True, "allow_rollback": True,
                "permitted_mutations": [] if self.arm["action"] == "HOLD" else [
                    {"service": "frontend", "from": 1, "to": 2}],
                **{k: self.m[k] for k in ("context", "server", "namespace", "namespace_uid")}}

    def execute(self, mode="ok"):
        b = Backend(self.root / "workloads", self.arm, mode)
        def stable(s, targets):
            if mode == "never_ready" and b.t >= 3 and targets.get("frontend") == 2:
                return False
            return s["replicas"] == targets
        with patch.object(r30.e24, "validate_snapshot", return_value=[]), \
             patch.object(r30.e24, "validate_registered_resource_versions"), \
             patch.object(r30.e24, "stable", side_effect=stable), \
             patch.object(r30, "q_validate_snapshot", return_value={}), \
             patch.object(r30, "check_freshness", return_value=None):
            result = r30.run_arm(self.m, self.arm, self.auth, b, self.root / "out",
                                 clock=lambda: b.t, wall=lambda: 1000 + b.t,
                                 sleep=lambda _: setattr(b, "t", b.t + 1))
        return result, b

    def test_timed_up_accounting_and_restore(self):
        result, b = self.execute()
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(result["accounting"]["starts"], 1)
        self.assertEqual(b.events, ["launch", "scale", "stop", "scale"])
        self.assertEqual(b.replicas, b.baseline)

    def test_r31_up_reserves_target_and_waits_for_post_ack_ready(self):
        self.m["r31_campaign"] = {"schema": "r31-metrics-v1"}
        admitted = []
        def admission(snapshot, manifest, targets):
            admitted.append(dict(targets))
            return ([{"service": "frontend", "node": "worker",
                     "reservation": {"cpu": .15, "memory": 128 * 2**20}}]
                    if targets["frontend"] == 2 else [])
        with patch.object(r30, "validate"), patch.object(r30, "authorize"), \
             patch.object(r30, "validate_admission", side_effect=admission), \
             patch.object(r30, "validate_operational_headroom") as headroom, \
             patch.object(r30, "validate_restore_ownership"), \
             patch.object(aligned_export, "export", return_value={"bins": 1}):
            result, _ = self.execute()
        self.assertEqual(result["status"], "MEASURED")
        self.assertIn(2, [targets["frontend"] for targets in admitted])
        self.assertEqual(headroom.call_args.args[2][0]["reservation"]["cpu"], .15)
        events = [json.loads(line) for line in (self.root / "out/journal.jsonl").read_text().splitlines()]
        ack = next(i for i, event in enumerate(events) if event["event"] == "ACTION_ACK")
        ready = next(i for i, event in enumerate(events) if event["event"] == "READY_OBSERVED")
        self.assertGreater(ready, ack + 1)

    def test_q_hold_no_scale_write(self):
        self.arm.update(stage="Q", action="HOLD", target_replicas=1)
        self.auth = self.authorization()
        result, b = self.execute()
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(b.events, ["launch", "stop"])

    def test_abort_stops_and_restores(self):
        with self.assertRaisesRegex(r30.GateError, "abort"):
            self.execute("abort")

    def test_failed_action_stops_without_blind_restore(self):
        with self.assertRaisesRegex(r30.GateError, "ack failed"):
            self.execute("ack_fail")

    def test_uncertain_launch_attempts_stop(self):
        with self.assertRaisesRegex(r30.GateError, "launch uncertain"):
            self.execute("launch_uncertain")

    def test_duplicate_arm_rejected(self):
        self.m["arms"].append(copy.deepcopy(self.arm))
        with self.assertRaisesRegex(r30.GateError, "duplicate"):
            r30.validate(self.m, self.arm)

    def test_trace_bytes_rejected(self):
        self.trace.write_text("{}")
        with self.assertRaisesRegex(r30.GateError, "trace_bytes_mismatch"):
            r30.validate(self.m, self.arm)

    def test_expired_authorization_rejected(self):
        self.auth["expires_utc"] = "2020-01-01T00:00:00+00:00"
        with self.assertRaisesRegex(r30.GateError, "authorization_expired"):
            r30.authorize(self.m, self.arm, self.auth)

    def test_native_sidecar_effective_request(self):
        spec = {"initContainers": [
                    {"resources": {"requests": {"cpu": "100m", "memory": "128Mi"}}},
                    {"restartPolicy": "Always", "resources": {"requests": {"cpu": "100m", "memory": "128Mi"}}}],
                "containers": [{"resources": {"requests": {"cpu": "150m", "memory": "256Mi"}}}]}
        got = r30.effective_request(spec)
        self.assertAlmostEqual(got["cpu"], .25)
        self.assertEqual(got["memory"], 384 * 2**20)

    def test_metrics_server_cpu_quantities(self):
        self.assertAlmostEqual(r30.parse_cpu_cores("476650u"), .47665)
        self.assertAlmostEqual(r30.parse_cpu_cores("476650000n"), .47665)
        self.assertAlmostEqual(r30.parse_cpu_cores("476.65m"), .47665)

    def test_node_abort_persists_raw_sample_and_dimension_first(self):
        nodes = [{"metadata": {"name": "worker"}, "status": {
            "allocatable": {"cpu": "4", "memory": "1000"},
            "conditions": [{"type": k, "status": "True" if k == "Ready" else "False"}
                           for k in ("Ready", "MemoryPressure", "DiskPressure", "PIDPressure")]}}]
        deployments = {s: {"metadata": {"uid": "uid-" + s}} for s in (*r30.SERVICES, "redis-cart")}
        snapshot = {"context": "c", "server": "s", "namespace": "n", "namespace_uid": "u",
                    "hpas": [], "controllers_unknown": False, "pods": [], "nodes": nodes,
                    "deployments": deployments}
        manifest = {k: snapshot[k] for k in ("context", "server", "namespace", "namespace_uid")}
        manifest.update(baseline={s: 1 for s in r30.SERVICES}, fixed_replicas={"redis-cart": 1},
                        template_fingerprint="fingerprint",
                        deployment_uids={s: "uid-" + s for s in deployments},
                        clock_error_bound_seconds=1,
                        q_node_safety={"max_cpu_usage_fraction": .7,
                                       "max_memory_usage_fraction": .8,
                                       "max_node_metric_age_seconds": 30})
        metrics = {"items": [{"metadata": {"name": "worker"},
                             "timestamp": "2026-01-01T00:00:00Z", "window": "10s",
                             "usage": {"cpu": "3000000u", "memory": "500"}}]}
        class B:
            def node_metrics(self): return metrics
        events = []
        with patch.object(r30.e24, "stable", return_value=True), \
             patch.object(r30.e24, "fingerprint", return_value="fingerprint"):
            with self.assertRaisesRegex(r30.GateError, "Q_node_usage_ceiling_worker"):
                r30.q_validate_snapshot(snapshot, manifest, B(), 1767225600,
                                        lambda event, **fields: events.append((event, fields)))
        self.assertEqual([x[0] for x in events], ["NODE_METRICS_RAW_PRECHECK", "NODE_USAGE_CEILING_ABORT"])
        self.assertEqual(events[1][1]["dimensions"], ["cpu"])
        self.assertEqual(events[1][1]["raw_usage"]["cpu"], "3000000u")

    def test_stop_uncertain_defers_restore(self):
        with self.assertRaisesRegex(r30.GateError, "RECONCILIATION_REQUIRED"):
            self.execute("stop_fail")

    def test_status_resource_version_drift_uses_fresh_cas(self):
        result, backend = self.execute("ownership_conflict")
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(backend.replicas, backend.baseline)

    def test_late_action_fails(self):
        with self.assertRaisesRegex(r30.GateError, "action_late"):
            self.execute("late_action")

    def test_readiness_timeout(self):
        with self.assertRaisesRegex(r30.GateError, "readiness_timeout"):
            self.execute("never_ready")

    def test_receipt_identity_failure(self):
        with self.assertRaisesRegex(r30.GateError, "receipt_identity"):
            self.execute("bad_receipt")

    def test_stale_metric_aborts_and_stops(self):
        with self.assertRaisesRegex(r30.GateError, "stale metric"):
            self.execute("stale_metric")

    def test_cpu_export_requires_complete_counter_endpoints(self):
        telemetry = {"series": {"cpu_seconds_raw": [{"metric": {
            "container": "server", "pod": "frontend-abc"},
            "values": [[0, "1"], [30, "2"]],
            "source_values": [[0, 1], [30, 2]]}]}}
        self.assertEqual(aligned_export.cpu_delta(telemetry, "frontend", 0, 30), (1.0, None))
        self.assertEqual(aligned_export.cpu_delta(telemetry, "frontend", 0, 60)[0], None)

    def test_cpu_source_bracket_bounds(self):
        telemetry = {"series": {"cpu_seconds_raw": [{"metric": {
            "container": "frontend", "pod": "frontend-abc"},
            "source_values": [[-5, 1], [5, 2], [25, 4], [35, 5]]}]}}
        self.assertEqual(aligned_export.cpu_delta_bounds(telemetry, "frontend", 0, 30),
                         (2.0, 4.0, None))
        self.assertEqual(aligned_export.cpu_delta_bounds(telemetry, "frontend", -10, 30)[2],
                         "boundary_not_bracketed")

    def test_pod_request_bounds_include_native_sidecar_cpu_and_memory(self):
        pod = {"pod_uid": "pod-1", "effective_request": {"cpu": .25, "memory": 384 * 2**20},
               "app_only_request": {"cpu": .15, "memory": 256 * 2**20}}
        journal = self.root / "pod_state.jsonl"
        journal.write_text("\n".join(json.dumps({"event": "STATE_SAMPLE", "sample_epoch": t,
                                                  "state": {"pods": [pod]}}) for t in (0, 30)))
        cost, reason = aligned_export.request_bounds(journal, 0, 30)
        self.assertIsNone(reason)
        self.assertAlmostEqual(cost["full_cpu_lower"], 7.5)
        self.assertAlmostEqual(cost["app_cpu_lower"], 4.5)
        self.assertEqual(cost["full_memory_lower"], 384 * 2**20 * 30)
        self.assertEqual(cost["app_memory_lower"], 256 * 2**20 * 30)


if __name__ == "__main__": unittest.main()
