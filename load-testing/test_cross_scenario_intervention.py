import importlib.util
import csv
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


cross = module("cross_scenario_intervention", HERE / "cross_scenario_intervention.py")
executor = module("cross_scenario_live_executor", HERE / "cross_scenario_live_executor.py")
analysis = module("analyze_cross_scenario", HERE / "analyze_cross_scenario.py")
sync_manifest = module("build_cross_scenario_sync_manifest",
                       HERE / "build_cross_scenario_sync_manifest.py")
twin_effects = module("analyze_twin_effects",
                      HERE.parent / "research" / "p2" / "analyze_twin_effects.py")
PLAN = HERE / "cross-scenario-intervention-v3.json"


class CrossScenarioInterventionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = cross.build_registry(PLAN)

    def inventory(self, epoch=100.0, frontend=1):
        deployments = {}
        names = ["adservice", "cartservice", "checkoutservice", "currencyservice",
                 "emailservice", "frontend", "paymentservice", "productcatalogservice",
                 "recommendationservice", "shippingservice", "redis-cart"]
        for name in names:
            count = frontend if name == "frontend" else 1
            deployments[name] = {"uid": "uid-" + name, "resource_version": "1",
                                 "template_sha256": "template-" + name,
                                 "ownership_sha256": "ownership-" + name,
                                 "desired": count, "ready": count, "physical": count,
                                 "pending": 0, "terminating": 0, "available": count,
                                 "pod_uids": ["pod-" + name]}
        return {"observed_epoch": epoch, "context": "k3s", "namespace": "online-boutique",
                "deployments": deployments, "physical_total": 10 + frontend,
                "pending_total": 0, "terminating_total": 0, "hpa_count": 0,
                "competing_scalers": []}

    def result(self, pair, unfinished=0, timeouts=0):
        periods = []
        for index, level in enumerate(pair["period_order"]):
            starts = 100
            counts = {"starts": starts, "completions": starts - unfinished - timeouts,
                      "errors": 0, "timeouts": timeouts, "unfinished": unfinished}
            metrics = {name: (0.1 if name.endswith("_rate") else 1.0)
                       for name in cross.PERIOD_METRICS}
            metrics.update({"http_error_rate": 0.0, "timeout_rate": timeouts / starts,
                            "offered_rps": starts / pair["trace_identity"]["duration_sec"],
                            "achieved_rps": (starts - unfinished - timeouts)
                            / pair["trace_identity"]["duration_sec"]})
            period = {
                "level": level, "execution_id": "exec-1", "workload_seed": pair["seed"],
                "trace_identity": pair["trace_identity"], "started_epoch": 110 + index * 100,
                "completed_epoch": 180 + index * 100,
                "cluster_before": self.inventory(105 + index * 100,
                                                  pair["treatment_levels"][level]),
                "cluster_after": self.inventory(181 + index * 100,
                                                 pair["treatment_levels"][level]),
                "client_counts": counts,
                "measurement": {"client_operation": self.registry["plan"]["measurement"]["client_operation"],
                                "request_population": self.registry["plan"]["measurement"]["request_population"],
                                "p95_definition": self.registry["plan"]["measurement"]["p95_definition"],
                                "slo_threshold_ms": 500.0,
                                "window_definition": self.registry["plan"]["measurement"]["window_definition"],
                                "denominator_definition": self.registry["plan"]["measurement"]["denominator_definition"]},
                "generator_counts": {"planned": 100, "started": 100, "dropped": 0,
                                     "completed": 100, "failed": 0, "unfinished": 0,
                                     "requests_started": 100, "requests_completed": 100,
                                     "request_censored": 0},
                "metrics": metrics,
                "window_metrics": [{"index": window, "operations": 10, "status": "TRAFFIC",
                                    "start_epoch": 110 + index * 100 + window * 30,
                                    "end_epoch": 140 + index * 100 + window * 30,
                                    "p95_ms": 1.0, "slo_exceedance_rate": 0.0}
                                   for window in range(15)],
                "coverage": {"prometheus_fraction": 1.0, "jaeger_fraction": 1.0,
                             "jaeger_window_fraction": 1.0, "jaeger_sample_adequate": True,
                             "frontend_server_spans": 100, "trace_parity_fraction": 1.0},
                "clock": {"error_bound_sec": .01, "offset_sec": 0, "uncertainty_sec": .01},
            }
            period["raw_measurement_sha256"] = cross.digest({key: period[key] for key in
                ("trace_identity", "client_counts", "generator_counts", "metrics",
                 "window_metrics", "coverage", "measurement")})
            periods.append(period)
        baseline = {name: (1 if name == "frontend" else item["desired"])
                    for name, item in self.inventory(100)["deployments"].items()}
        return {"schema": "cross-scenario-pair-result-v3", "study_id": cross.STUDY_ID,
                "pair_id": pair["pair_id"], "pair_identity_sha256": pair["pair_identity_sha256"],
                "status": cross.COMPLETE, "execution_id": "exec-1",
                "execution": {"started_epoch": 100, "completed_epoch": 400},
                "source_hashes": self.registry["source_hashes"],
                "plan_sha256": self.registry["plan_sha256"], "pre_inventory": self.inventory(100),
                "experimental_baseline": {"vector": baseline,
                                          "stable_inventory": self.inventory(105),
                                          "transition_history": [{"observed_epoch": 105}]},
                "washout_evidence": [{"carryover_eliminated": "NOT_ESTABLISHED",
                                      "stable_inventory": self.inventory(205),
                                      "transition_history": [{"observed_epoch": 205}]}],
                "periods": periods,
                "restore_evidence": {"authoritative": True, "fresh_ready_verified": True,
                                     "post_inventory": self.inventory(390)},
                "accounting": {"failed_periods": 0, "aborted_periods": 0,
                               "censored_operations": unfinished * 2, "timeouts": timeouts * 2},
                "artifacts": [{"path": "raw.txt", "sha256": "0" * 64, "bytes": 1}]}

    def write_raw_period(self, root, pair, execution_id="exec-raw", level=None,
                         empty_first_window=False, origin=1000.0):
        arrivals = module("arrival_models_fixture", HERE / "arrival_models.py")
        config = cross.scaled_config(HERE, pair["scenario"], pair["load_multiplier"])
        trace = arrivals.build_trace(config, pair["trace_identity"]["duration_sec"], pair["seed"])
        if empty_first_window:
            trace["events"] = [event for event in trace["events"] if event["t"] >= 30]
        arrivals.write_trace(trace, root)
        duration = pair["trace_identity"]["duration_sec"]
        (root / "driver_started.json").write_text(json.dumps({
            "trace_start_epoch": origin, "scenario": pair["scenario"], "seed": pair["seed"],
            "trace_sha256": arrivals.trace_identity(trace)}), encoding="utf-8")
        required = ("locustfile.py", "arrival_models.py", "collect_metrics.py",
                    "run-profile-loadgen.sh", pair["scenario"] + ".py")
        code_hashes = {name: next(value for path, value in self.registry["source_hashes"].items()
                                         if Path(path).name == name) for name in required}
        meta = {"scenario": pair["scenario"], "seed": pair["seed"], "duration_sec": duration,
                "load_multiplier": pair["load_multiplier"], "start": int(origin),
                "locust_exit_code": 0,
                "code_sha256": code_hashes,
                "profiling": {"execution_id": execution_id, "pair_id": pair["pair_id"],
                              "period_level": level or pair["period_order"][0],
                              "abort_rules": executor.period_abort_rules(self.registry["plan"])}}
        (root / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        session_fields = ["session_id", "scheduled_ts", "actual_start_ts", "planned_size",
                          "actual_size", "end_ts", "dropped", "kind", "source",
                          "planned_requests", "lag_ms", "outcome", "driver_error", "censored_at"]
        request_fields = ["session_id", "endpoint", "t_start", "t_end", "status", "latency_ms",
                          "redirect_count", "error", "request_id", "method", "redirect_chain",
                          "censored_at"]
        request_count = 0
        with (root / "client_requests.csv").open("w", encoding="utf-8", newline="") as client, \
                (root / "sessions.csv").open("w", encoding="utf-8", newline="") as session_file:
            request_writer = csv.DictWriter(client, fieldnames=request_fields)
            session_writer = csv.DictWriter(session_file, fieldnames=session_fields)
            request_writer.writeheader(); session_writer.writeheader()
            for index, event in enumerate(trace["events"]):
                sid = "%s-%d-%d" % (pair["scenario"], pair["seed"], index)
                planned = (event["size"] + (3 if pair["scenario"] == "pareto" else 1)
                           if event["kind"] == "session" else 1)
                start = origin + event["t"] + .01
                session_writer.writerow({"session_id": sid, "scheduled_ts": origin + event["t"],
                    "actual_start_ts": start, "planned_size": event["size"], "actual_size": planned,
                    "end_ts": start + planned * .11, "dropped": 0, "kind": event["kind"],
                    "source": event["source"], "planned_requests": planned, "lag_ms": 10,
                    "outcome": "completed", "driver_error": "", "censored_at": ""})
                for item in range(planned):
                    request_count += 1
                    stamp = start + item * .11
                    request_writer.writerow({"session_id": sid, "endpoint": "GET /",
                        "t_start": stamp, "t_end": stamp + .1, "status": 200, "latency_ms": 100,
                        "redirect_count": 0, "error": "", "request_id": request_count, "method": "GET",
                        "redirect_chain": '[{"path":"/","method":"GET","status":200}]', "censored_at": ""})
        driver = {"scenario": pair["scenario"], "seed": pair["seed"], "duration": duration,
                  "trace_start_epoch": origin, "trace_events_total": len(trace["events"]),
                  "planned": len(trace["events"]), "started": len(trace["events"]), "dropped": 0,
                  "completed": len(trace["events"]), "failed": 0, "unfinished": 0,
                  "sessions_started": len(trace["events"]), "sessions_completed": len(trace["events"]),
                  "driver_exceptions": 0, "session_censored": 0,
                  "requests_started": request_count, "requests_completed": request_count,
                  "request_censored": 0}
        (root / "driver_report.json").write_text(json.dumps(driver), encoding="utf-8")
        with (root / "node_windows_30s.csv").open("w", encoding="utf-8", newline="") as stream:
            fields = ["window_end", "service"] + list(executor.NODE_FIELDS)
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
            for window in range(15):
                for service in self.inventory()["deployments"]:
                    writer.writerow({"window_end": origin + (window + 1) * 30, "service": service,
                                     **{field: 1 for field in executor.NODE_FIELDS}})
        with (root / "jaeger_server_spans.csv").open("w", encoding="utf-8", newline="") as stream:
            fields = ["timestamp", "bucket_timestamp", "service", "latency_ms", "error",
                      "operation", "trace_id", "span_id", "end_timestamp", "endpoint",
                      "effective_service_latency_ms"]
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
            for window in range(15):
                for item in range(2):
                    stamp = origin + window * 30 + item
                    writer.writerow({"timestamp": stamp, "bucket_timestamp": int(stamp // 5 * 5),
                        "service": "frontend", "latency_ms": 5, "error": 0, "operation": "GET",
                        "trace_id": "t%d%d" % (window, item), "span_id": "s", "end_timestamp": stamp+.005,
                        "endpoint": "GET /", "effective_service_latency_ms": 5})
        (root / "collect_report.json").write_text(json.dumps({
            "jaeger_failed_queries": [], "prometheus_query_failures": [],
            "jaeger_services": {"frontend": "frontend.online-boutique"},
            "jaeger_truncated_windows": 0}), encoding="utf-8")
        return trace

    def test_registry_preserved_v2_is_fixed_counterbalanced(self):
        self.assertTrue(cross.validate_registry(self.registry, PLAN))
        self.assertEqual(len(self.registry["pairs"]), 12)
        self.assertEqual(self.registry["plan"]["allocation_design"],
                         "COUNTERBALANCED_FIXED_ORDER_WITH_PLACEBO")
        self.assertTrue(all("randomized_order" not in p for p in self.registry["pairs"]))

    def test_runtime_lower_bound(self):
        self.assertEqual(self.registry["runtime"]["per_pair_lower_bound_sec"], 5160)
        self.assertEqual(self.registry["runtime"]["total_lower_bound_sec"], 61920)

    def test_mutating_and_every_unfinished_state_fail_closed(self):
        registry_sha = cross.digest(self.registry)
        for state_name in ("MUTATING", "RESTORING", "MANUAL_RECOVERY_REQUIRED"):
            with self.subTest(state=state_name), tempfile.TemporaryDirectory() as folder:
                state = cross.initial_state(registry_sha)
                state.update(state=state_name, active_pair=self.registry["pairs"][0]["pair_id"])
                path = Path(folder) / "state.json"
                cross.atomic_json(path, state)
                with self.assertRaisesRegex(RuntimeError, "not resumable"):
                    cross.load_state(path, registry_sha)

    def test_fabricated_complete_restored_is_rejected(self):
        pair = self.registry["pairs"][0]
        fake = {"schema": "cross-scenario-pair-result-v3", "study_id": cross.STUDY_ID,
                "pair_id": pair["pair_id"], "pair_identity_sha256": pair["pair_identity_sha256"],
                "status": cross.COMPLETE}
        with self.assertRaisesRegex(ValueError, "partial pair export"):
            cross.validate_result(fake, pair, self.registry)

    def test_missing_metric_hash_mismatch_trace_and_clock_drift_rejected(self):
        pair = self.registry["pairs"][0]
        cases = []
        missing = self.result(pair); del missing["periods"][0]["metrics"]["client_p95_ms"]
        cases.append((missing, "missing preregistered"))
        bad_hash = self.result(pair); bad_hash["source_hashes"] = {}
        cases.append((bad_hash, "source hash"))
        drift = self.result(pair); drift["periods"][1]["trace_identity"] = dict(pair["trace_identity"], seed=-1)
        cases.append((drift, "trace parity"))
        clock = self.result(pair); clock["periods"][0]["clock"]["error_bound_sec"] = .2
        cases.append((clock, "clock drift"))
        for value, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                cross.validate_result(value, pair, self.registry)

    def test_incomplete_restore_and_stale_ready_rejected(self):
        pair = self.registry["pairs"][0]
        incomplete = self.result(pair)
        del incomplete["restore_evidence"]["post_inventory"]["deployments"]["redis-cart"]
        stale = self.result(pair)
        stale["restore_evidence"]["post_inventory"]["observed_epoch"] = 200
        for value, message in ((incomplete, "Redis"), (stale, "stale")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                cross.validate_result(value, pair, self.registry)

    def test_raw_artifact_sha_is_checked(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "raw.txt").write_text("x", encoding="utf-8")
            value = self.result(pair)
            path = root / "pair_result.json"; path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                cross.validate_result(value, pair, self.registry, path)

    def test_registry_deletion_corruption_and_source_mismatch(self):
        corrupted = json.loads(json.dumps(self.registry)); corrupted["pairs"] = []
        with self.assertRaisesRegex(ValueError, "twelve"):
            cross.validate_registry(corrupted)
        corrupted = json.loads(json.dumps(self.registry)); corrupted["pairs"][0]["seed"] = -1
        with self.assertRaisesRegex(ValueError, "pair identity"):
            cross.validate_registry(corrupted)
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "registry.json"
            with self.assertRaises(FileNotFoundError):
                cross.read_json(missing)

    def test_manifest_checksum_mismatch_each_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "file.py").write_text("actual", encoding="utf-8")
            entries = [{"path": "file.py", "sha256": "0" * 64}]
            mismatch = sync_manifest.verify_manifest_entries(root, entries)
            self.assertEqual(mismatch[0]["path"], "file.py")
            self.assertEqual(sync_manifest.verify_manifest_entries(root, []), [])

    def test_admission_rejects_pending_terminating_and_budget(self):
        plan = self.registry["plan"]
        for mutation, message in (("pending", "Pending"), ("terminating", "Terminating"),
                                  ("budget", "budget")):
            value = self.inventory()
            if mutation == "pending":
                value["deployments"]["frontend"]["pending"] = value["pending_total"] = 1
            elif mutation == "terminating":
                value["deployments"]["frontend"]["terminating"] = value["terminating_total"] = 1
            else:
                value["physical_total"] = 18
            with self.subTest(mutation=mutation), self.assertRaisesRegex(RuntimeError, message):
                executor.admission(value, plan)

    def test_admission_rejects_competing_scaler(self):
        value = self.inventory()
        value["competing_scalers"] = ["scaledobjects.keda.sh/frontend"]
        with self.assertRaisesRegex(RuntimeError, "competing scaler"):
            executor.admission(value, self.registry["plan"])

    def test_admission_rejects_incorrect_redis_replica_count(self):
        value = self.inventory()
        value["deployments"]["redis-cart"].update(desired=2, ready=2, physical=2)
        value["physical_total"] += 1
        with self.assertRaisesRegex(RuntimeError, "Redis replica"):
            executor.admission(value, self.registry["plan"])

    def test_campaign_reference_fences_background_and_allows_frontend_changes(self):
        pair, plan = self.registry["pairs"][0], self.registry["plan"]
        original = self.inventory(frontend=3)
        reference = cross.background_reference(original)
        executor.validate_campaign_inventory(self.inventory(frontend=2), plan, pair, reference, cross)
        for field in ("desired", "template_sha256", "ownership_sha256", "uid"):
            drift = self.inventory(frontend=2)
            item = drift["deployments"]["cartservice"]
            if field == "desired":
                item.update(desired=2, ready=2, physical=2)
                drift["physical_total"] += 1
            else:
                item[field] += "-changed"
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, "background reference"):
                executor.validate_campaign_inventory(drift, plan, pair, reference, cross)
        over = self.inventory(frontend=1)
        over["physical_total"] = plan["safety"]["max_total_app_pods_including_redis"]
        with self.assertRaisesRegex(RuntimeError, "treatment exceeds"):
            executor.validate_campaign_inventory(over, plan, pair, None, cross)

    def test_resume_rejects_completed_state_without_background_reference(self):
        sha = cross.digest(self.registry)
        state = cross.initial_state(sha)
        state["completed"] = {"pair": {"status": cross.COMPLETE}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            cross.atomic_json(path, state)
            with self.assertRaisesRegex(RuntimeError, "lacks background reference"):
                cross.load_state(path, sha)

    def test_loadgen_source_hashes_must_match_registry(self):
        args = type("Args", (), {"ssh_key": "key", "loadgen_target": "loadgen",
                                  "remote_dir": "/remote"})()
        names = ("locustfile.py", "arrival_models.py", "collect_metrics.py", "calibration.py",
                 "run-profile-loadgen.sh", "scenarios/nhpp.py", "scenarios/mmpp.py",
                 "scenarios/onoff.py", "scenarios/pareto.py")
        expected = {name: self.registry["source_hashes"][name] for name in names}
        with patch.object(executor, "run_json", return_value=expected):
            self.assertEqual(executor.verify_remote_sources(args, self.registry["source_hashes"]),
                             expected)
        corrupted = dict(expected, **{"arrival_models.py": "0" * 64})
        with patch.object(executor, "run_json", return_value=corrupted):
            with self.assertRaisesRegex(RuntimeError, "source hashes differ"):
                executor.verify_remote_sources(args, self.registry["source_hashes"])

    def test_incomplete_dependency_preflight_cannot_report_pass(self):
        args = type("Args", (), {"kube_context": "k", "namespace": "n",
            "ssh_key": "key", "loadgen_target": "loadgen", "remote_dir": "/remote",
            "observability_target": "obs", "k3s_target": "k3s"})()
        dependency_probe = type("Probe", (), {
            "probe_new_pilot_dependencies": staticmethod(lambda _args, _plan: {
                name: {"status": "UNVERIFIED", "reason": "no remote evidence"}
                for name in ("locust", "prometheus", "jaeger", "clock", "instrumentation")
            }),
            "prometheus_job_names": staticmethod(lambda _text: []),
            "envoy_random_sampling_percentages": staticmethod(lambda _dump: []),
        })()
        with patch.object(cross, "validate_registry"), \
                patch.object(cross, "source_hashes", return_value=self.registry["source_hashes"]), \
                patch.object(executor.subprocess, "run",
                             return_value=subprocess.CompletedProcess([], 0, stdout="yes")), \
                patch.object(executor.subprocess, "check_output", return_value=""), \
                patch.object(executor, "cluster_inventory", return_value=self.inventory()), \
                patch.object(executor, "_load_preflight_probe", return_value=dependency_probe), \
                patch.object(executor, "probe_sync_manifest",
                             return_value={"status": "UNVERIFIED",
                                           "reason": "no frozen manifest"}), \
                patch.object(executor, "run_json", side_effect=[
                    {"items": [{"status": {"conditions": [
                        {"type": "Ready", "status": "True"}]}}]},
                    {"metadata": {"name": "n"}, "status": {"phase": "Active"}}]):
            result = executor.read_only_preflight(
                args, self.registry, self.registry["pairs"][0], cross
            )
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertTrue(result["implementation"]["complete"])
        self.assertEqual(result["remote_verification_status"], "UNVERIFIED")
        self.assertEqual(result["capabilities"]["prometheus"]["evidence_origin"],
                         "remote_probe")
        self.assertEqual(executor.preflight_overall_status({
            "one": {"status": "UNVERIFIED"}, "two": {"status": "PASS"},
        }), "UNVERIFIED")
        self.assertEqual(executor.preflight_overall_status({
            "one": {"status": "FAIL"}, "two": {"status": "PASS"},
        }), "FAIL")

    def test_executor_releases_owned_lock_when_fresh_snapshot_setup_fails(self):
        pair = self.registry["pairs"][0]
        commands = []

        def capture_run(command, **kwargs):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0)

        def owned_lock(_command, **_kwargs):
            owner = next(value.partition("--from-literal=owner=")[2] for value in commands[-1]
                         if value.startswith("--from-literal=owner="))
            return {"data": {"owner": owner}}

        with tempfile.TemporaryDirectory() as folder:
            registry_path = Path(folder) / "registry.json"
            cross.atomic_json(registry_path, self.registry)
            args = [
                "--registry", str(registry_path),
                "--pair-id", pair["pair_id"],
                "--output", str(Path(folder) / "output"),
                "--approve-live",
                "--kube-context", "test-context",
                "--namespace", "online-boutique",
                "--loadgen-target", "test-loadgen",
                "--ssh-key", "test-key",
            ]
            with patch.object(executor, "load_coordinator", return_value=cross), \
                    patch.object(executor, "read_only_preflight", return_value={"status": "PASS"}), \
                    patch.object(executor.subprocess, "run", side_effect=capture_run), \
                    patch.object(executor, "cluster_inventory",
                                 side_effect=RuntimeError("fresh snapshot failed")), \
                    patch.object(executor, "run_json", side_effect=owned_lock):
                with self.assertRaisesRegex(RuntimeError, "fresh snapshot failed"):
                    executor.main(args)

        self.assertEqual(len(commands), 2)
        self.assertIn("create", commands[0])
        self.assertIn("delete", commands[1])
        self.assertNotIn("scale", commands[0] + commands[1])

    def test_real_raw_schema_valid_and_executed_trace_mismatch(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.write_raw_period(root, pair)
            evidence = executor.build_period_evidence(
                self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            self.assertEqual(evidence["coverage"]["prometheus_fraction"], 1.0)
            self.assertTrue(evidence["coverage"]["jaeger_sample_adequate"])
            rows = (root / "arrival_trace.csv").read_text(encoding="utf-8").splitlines()
            cells = rows[1].split(","); cells[0] = str(float(cells[0]) + 1)
            rows[1] = ",".join(cells); (root / "arrival_trace.csv").write_text("\n".join(rows)+"\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "canonical events"):
                executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])

    def test_session_emission_identity_timing_and_request_linkage(self):
        pair = {"scenario": "nhpp", "seed": 42}
        trace = {"events": [{"t": 2.0, "kind": "session", "source": 7, "size": 1}]}
        session = {"session_id": "nhpp-42-0", "scheduled_ts": "1002", "actual_start_ts": "1002.01",
                   "planned_size": "1", "actual_size": "2", "end_ts": "1003", "dropped": "0",
                   "kind": "session", "source": "7", "planned_requests": "2", "lag_ms": "10",
                   "outcome": "completed", "driver_error": "", "censored_at": ""}
        requests = [{"session_id": "nhpp-42-0", "request_id": "1", "t_start": "1002.02"},
                    {"session_id": "nhpp-42-0", "request_id": "2", "t_start": "1002.03"}]
        driver = {"planned": 1, "started": 1, "dropped": 0, "completed": 1, "failed": 0,
                  "unfinished": 0, "sessions_started": 1, "sessions_completed": 1,
                  "driver_exceptions": 0, "session_censored": 0}
        self.assertEqual(executor.validate_session_emission(
            pair, trace, [session], requests, driver, 1000)["completed"], 1)
        for field, value, message in (("session_id", "nhpp-42-1", "unregistered"),
                                      ("scheduled_ts", "1003", "registered arrival"),
                                      ("lag_ms", "5000", "scheduling lag"),
                                      ("actual_size", "1", "operation count")):
            changed = dict(session, **{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                executor.validate_session_emission(pair, trace, [changed], requests, driver, 1000)
        with self.assertRaisesRegex(ValueError, "request/session identity"):
            executor.validate_session_emission(pair, trace, [session],
                                                [requests[0], requests[0]], driver, 1000)
        with self.assertRaisesRegex(ValueError, "safety abort"):
            executor.validate_session_emission(pair, trace, [session], requests,
                                                dict(driver, execution_logging_error="abort"), 1000)

    def test_onoff_empty_window_and_missing_telemetry_are_distinct(self):
        pair = next(item for item in self.registry["pairs"] if item["scenario"] == "onoff")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            trace = self.write_raw_period(root, pair, empty_first_window=True)
            started = {"trace_start_epoch": 1000, "scenario": pair["scenario"], "seed": pair["seed"]}
            with patch.object(executor, "_canonical_trace_evidence",
                              return_value=(trace, "fixture", started)):
                evidence = executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            window = evidence["window_metrics"][0]
            self.assertEqual(window["status"], "NO_TRAFFIC")
            self.assertIsNone(window["p95_ms"])
            self.assertIsNone(window["slo_exceedance_rate"])
            self.assertEqual(evidence["coverage"]["prometheus_fraction"], 1.0)
            telemetry = root / "node_windows_30s.csv"
            with telemetry.open(encoding="utf-8", newline="") as stream:
                node_rows = list(csv.DictReader(stream))
            node_rows = [row for row in node_rows if float(row["window_end"]) != 1030]
            with telemetry.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(node_rows[0]))
                writer.writeheader(); writer.writerows(node_rows)
            with patch.object(executor, "_canonical_trace_evidence",
                              return_value=(trace, "fixture", started)):
                evidence = executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            self.assertEqual(evidence["window_metrics"][0]["status"], "NO_TRAFFIC")
            self.assertLess(evidence["coverage"]["prometheus_fraction"], .95)

    def test_result_validation_accepts_only_undefined_no_traffic_latency(self):
        pair = next(item for item in self.registry["pairs"] if item["scenario"] == "onoff")
        result = self.result(pair)
        period = result["periods"][0]
        period["window_metrics"][0].update(
            status="NO_TRAFFIC", operations=0, p95_ms=None, slo_exceedance_rate=None)
        period["raw_measurement_sha256"] = cross.digest({
            key: period[key] for key in ("trace_identity", "client_counts", "generator_counts",
                                         "metrics", "window_metrics", "coverage", "measurement")})
        self.assertTrue(cross.validate_result(result, pair, self.registry))
        period["window_metrics"][0]["p95_ms"] = 0.0
        with self.assertRaisesRegex(ValueError, "invalid NO_TRAFFIC"):
            cross.validate_result(result, pair, self.registry)

    def test_jaeger_query_identity_and_truncation_are_checked(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.write_raw_period(root, pair)
            report_path = root / "collect_report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            del report["jaeger_services"]["frontend"]
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "frontend query was not registered"):
                executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            report["jaeger_services"]["frontend"] = "frontend.online-boutique"
            report["jaeger_failed_queries"] = [{"service": "frontend.online-boutique"}]
            report_path.write_text(json.dumps(report), encoding="utf-8")
            evidence = executor.build_period_evidence(
                self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            self.assertEqual(evidence["coverage"]["jaeger_fraction"], 0)
            report["jaeger_truncated_windows"] = 1
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "truncated"):
                executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])

    def test_missing_metric_keys_and_wrong_measurement_with_valid_raw_hash(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = self.result(pair)
            for index, level in enumerate(pair["period_order"]):
                period_root = root / ("period-%d-%s" % (index + 1, level))
                period_root.mkdir()
                self.write_raw_period(period_root, pair, execution_id="exec-1", level=level)
                result["periods"][index] = executor.build_period_evidence(
                    self.registry, pair, level, "exec-1", 110 + index * 100,
                    180 + index * 100, self.inventory(105 + index * 100),
                    self.inventory(181 + index * 100), period_root, .01, 0, .01, [])
            result["artifacts"] = executor.artifacts(root, cross)
            result["periods"][0]["metrics"]["client_p95_ms"] += 1
            result["periods"][0]["raw_measurement_sha256"] = cross.digest({
                key: result["periods"][0][key] for key in
                ("trace_identity", "client_counts", "generator_counts", "metrics",
                 "window_metrics", "coverage", "measurement")})
            with self.assertRaisesRegex(ValueError, "raw measurement content mismatch"):
                cross.validate_result(result, pair, self.registry, root / "pair_result.json")

    def test_duplicate_or_missing_prometheus_keys_reduce_coverage(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.write_raw_period(root, pair)
            with (root / "node_windows_30s.csv").open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            rows = [row for row in rows if row["service"] != "redis-cart"]
            with (root / "node_windows_30s.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            evidence = executor.build_period_evidence(
                self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            self.assertLess(evidence["coverage"]["prometheus_fraction"], .95)
            rows.append(dict(rows[0]))
            with (root / "node_windows_30s.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "duplicate Prometheus"):
                executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])

    def test_prometheus_millisecond_timestamp_alignment(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.write_raw_period(root, pair)
            with (root / "node_windows_30s.csv").open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            for row in rows:
                row["window_end"] = str(float(row["window_end"]) + .0004)
            with (root / "node_windows_30s.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            evidence = executor.build_period_evidence(
                self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])
            self.assertEqual(evidence["coverage"]["prometheus_fraction"], 1.0)

    def test_acquisition_transitions_workload_and_restore(self):
        plan = json.loads(json.dumps(self.registry["plan"]))
        plan["timing"].update(treatment_ready_sec=0, recovery_sec=0, poll_sec=1)
        registry = dict(self.registry, plan=plan)
        pair = self.registry["pairs"][0]
        original = self.inventory(100, 1)
        ready_b = self.inventory(103, 2)
        ready_b["deployments"]["frontend"]["pod_uids"] = ["pod-frontend", "pod-frontend-2"]
        pending = json.loads(json.dumps(ready_b))
        pending["observed_epoch"] = 102
        pending["deployments"]["frontend"]["ready"] = 1
        pending["deployments"]["frontend"]["pending"] = pending["pending_total"] = 1
        terminating = self.inventory(107, 1)
        terminating["deployments"]["frontend"].update(
            physical=2, terminating=1, pod_uids=["pod-frontend", "pod-frontend-2"])
        terminating.update(physical_total=12, terminating_total=1)
        ready_a = self.inventory(108, 1)
        fresh = self.inventory(110, 1)
        process = type("Process", (), {"returncode": 0, "poll": lambda self: next(self.polls)})()
        process.polls = iter([None, 0])
        args = type("Args", (), {"kube_context": "k", "namespace": "n",
            "ssh_key": "key", "loadgen_target": "loadgen", "remote_dir": "/remote",
            "max_concurrent": 2000})()
        inventories = [original, pending, ready_b, ready_b, ready_b,
                       ready_b, terminating, ready_a, ready_a, ready_a, fresh]
        commands = []
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(executor, "cluster_inventory", side_effect=inventories), \
                patch.object(executor, "clock_bound", return_value=(.01, 0, .01)), \
                patch.object(executor, "build_period_evidence", return_value={"ok": True}), \
                patch.object(executor.subprocess, "Popen", return_value=process) as popen, \
                patch.object(executor.subprocess, "run",
                             side_effect=lambda command, **_: commands.append(command)), \
                patch.object(executor.time, "sleep"), \
                patch.object(executor.time, "time", return_value=99):
            audit = Path(folder) / "audit.jsonl"
            evidence = executor.run_period(args, registry, pair, "B", 0, Path(folder),
                                           original, audit, "exec")
            executor.scale_frontend(args, plan, original, 1, audit)
            executor.wait_ready(args, plan, original, 1, 0, audit)
            restored = executor.restore_all(args, plan, original, audit)
        scales = [cmd for cmd in commands if "scale" in cmd]
        self.assertEqual([cmd[-2] for cmd in scales], ["--replicas=2", "--replicas=1"])
        self.assertIn("setsid", popen.call_args.args[0][-1])
        self.assertEqual(evidence, {"ok": True})
        self.assertEqual(restored["deployments"]["frontend"]["desired"], 1)

    def test_fresh_restore_observation_must_match_snapshot(self):
        plan = json.loads(json.dumps(self.registry["plan"]))
        plan["timing"].update(recovery_sec=0, poll_sec=1)
        original, ready, drift = self.inventory(100), self.inventory(101), self.inventory(102, 2)
        args = type("Args", (), {"kube_context": "k", "namespace": "n"})()
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(executor, "cluster_inventory", side_effect=[ready, ready, drift]), \
                patch.object(executor.time, "time", return_value=99):
            with self.assertRaisesRegex(RuntimeError, "external replica mutation"):
                executor.restore_all(args, plan, original, Path(folder) / "audit.jsonl")

    def test_driver_failure_requires_confirmed_abort_before_restore(self):
        pair, plan = self.registry["pairs"][0], self.registry["plan"]
        args = type("Args", (), {"kube_context": "k", "namespace": "n",
            "ssh_key": "key", "loadgen_target": "loadgen", "remote_dir": "/remote",
            "max_concurrent": 2000})()
        process = type("Process", (), {"returncode": 1, "poll": lambda self: 1})()
        for abort_failure in (False, True):
            events = []
            def abort(*unused):
                events.append("abort")
                if abort_failure:
                    raise RuntimeError("no remote process identity")
            def restore():
                events.append("restore")
                return {}
            with self.subTest(abort_failure=abort_failure), tempfile.TemporaryDirectory() as folder, \
                    patch.object(executor, "scale_frontend"), \
                    patch.object(executor, "wait_ready", return_value=(self.inventory(), [])), \
                    patch.object(executor, "clock_bound", return_value=(.01, 0, .01)), \
                    patch.object(executor.subprocess, "Popen", return_value=process), \
                    patch.object(executor, "remote_abort", side_effect=abort):
                def work():
                    return executor.run_period(args, self.registry, pair, "A", 0,
                                               Path(folder), self.inventory(),
                                               Path(folder) / "audit.jsonl", "exec")
                expected = executor.RemoteStopUnconfirmed if abort_failure else subprocess.CalledProcessError
                with self.assertRaises(expected):
                    executor.run_with_restore(work, restore)
            self.assertEqual(events, ["abort"] if abort_failure else ["abort", "restore"])

    def test_post_period_safety_violation_rejected(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.write_raw_period(root, pair)
            with (root / "client_requests.csv").open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            for row in rows:
                row["status"], row["error"] = "500", "HTTP_500"
            with (root / "client_requests.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "safety acceptance"):
                executor.build_period_evidence(
                    self.registry, pair, pair["period_order"][0], "exec-raw", 900, 3200,
                    self.inventory(900), self.inventory(3200), root, .01, 0, .01, [])

    def test_aa_original_frontend_three_scales_once_to_a(self):
        pair = next(item for item in self.registry["pairs"] if item["placebo"])
        original, at_a, calls = self.inventory(frontend=3), self.inventory(frontend=1), []
        plan = self.registry["plan"]
        with patch.object(executor, "cluster_inventory", side_effect=[original, at_a]), \
                patch.object(executor.subprocess, "run", side_effect=lambda command, **_: calls.append(command)), \
                tempfile.TemporaryDirectory() as folder:
            audit = Path(folder) / "audit.jsonl"
            executor.scale_frontend(type("A", (), {"kube_context":"k", "namespace":"n"})(),
                                    plan, original, 1, audit)
            executor.scale_frontend(type("A", (), {"kube_context":"k", "namespace":"n"})(),
                                    plan, original, 1, audit)
        self.assertEqual(len(calls), 1)
        self.assertEqual(pair["period_order"], ["A", "A"])

    def test_collector_ssh_or_workload_loss_marks_manual_recovery(self):
        pair, registry_sha = self.registry["pairs"][0], cross.digest(self.registry)
        for label in ("collector", "ssh", "workload"):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as folder:
                root = Path(folder); state = cross.initial_state(registry_sha)
                registry_path, state_path = root / "registry.json", root / "state.json"
                cross.atomic_json(registry_path, self.registry)
                args = type("Args", (), {"approve_live": True, "executor": "executor",
                    "state": str(state_path), "registry": str(registry_path),
                    "executor_arg": []})()
                original = self.registry["plan"]["output_dir"]
                self.registry["plan"]["output_dir"] = str(root / "output")
                try:
                    with patch.object(cross.subprocess, "run", side_effect=[None,
                            subprocess.CalledProcessError(1, label)]):
                        with self.assertRaises(subprocess.CalledProcessError):
                            cross.execute_one(args, self.registry, registry_sha, state, pair)
                    saved = cross.read_json(state_path)
                    self.assertEqual(saved["state"], "MANUAL_RECOVERY_REQUIRED")
                finally:
                    self.registry["plan"]["output_dir"] = original

    def test_coordinator_commits_valid_executor_result_after_preflight(self):
        pair = self.registry["pairs"][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            registry = json.loads(json.dumps(self.registry))
            registry["plan"]["output_dir"] = str(root / "output")
            registry_path, state_path = root / "registry.json", root / "state.json"
            cross.atomic_json(registry_path, registry)
            registry_sha = cross.digest(registry)
            state = cross.initial_state(registry_sha)
            args = type("Args", (), {
                "approve_live": True, "executor": "reviewed-executor",
                "registry": str(registry_path), "state": str(state_path),
                "executor_arg": [], "kube_context": "k3s",
                "namespace": "online-boutique", "loadgen_target": "loadgen",
                "observability_target": "observability", "k3s_target": "k3s",
                "ssh_key": "key", "remote_dir": "/remote",
            })()
            commands = []

            def invoke_executor(command, check):
                commands.append(command)
                if "--preflight-only" in command:
                    return subprocess.CompletedProcess(command, 0)
                output = Path(command[command.index("--output") + 1])
                output.mkdir(parents=True)
                result = self.result(pair)
                period_results = []
                duration = pair["trace_identity"]["duration_sec"]
                for index, level in enumerate(pair["period_order"]):
                    start = 900 + index * 3100
                    origin = start + 100
                    end = origin + duration + 100
                    raw = output / ("period-%d-%s" % (index + 1, level))
                    raw.mkdir()
                    self.write_raw_period(
                        raw, pair, execution_id="exec-1", level=level, origin=origin
                    )
                    replicas = pair["treatment_levels"][level]
                    before = self.inventory(start, replicas)
                    after = self.inventory(end - 1, replicas)
                    period_results.append(executor.build_period_evidence(
                        registry, pair, level, "exec-1", start, end,
                        before, after, raw, .01, 0, .01, [],
                    ))
                result.update({
                    "execution": {"started_epoch": 800, "completed_epoch": 7300},
                    "pre_inventory": self.inventory(800, 1),
                    "periods": period_results,
                    "experimental_baseline": {
                        "vector": {name: (1 if name == "frontend" else item["desired"])
                                   for name, item in self.inventory(800)["deployments"].items()},
                        "stable_inventory": self.inventory(850, 1),
                        "transition_history": [],
                    },
                    "washout_evidence": [{
                        "carryover_eliminated": "NOT_ESTABLISHED",
                        "stable_inventory": self.inventory(4100, 1),
                        "transition_history": [],
                    }],
                    "restore_evidence": {
                        "authoritative": True, "fresh_ready_verified": True,
                        "post_inventory": self.inventory(7200, 1),
                    },
                    "artifacts": executor.artifacts(output, cross),
                })
                (output / "pair_result.json").write_text(
                    json.dumps(result), encoding="utf-8"
                )
                return subprocess.CompletedProcess(command, 0)

            with patch.object(cross.subprocess, "run", side_effect=invoke_executor):
                committed = cross.execute_one(
                    args, registry, registry_sha, state, pair
                )

            saved = cross.read_json(state_path)
            self.assertEqual(len(commands), 2)
            self.assertIn("--preflight-only", commands[0])
            self.assertIn("--approve-live", commands[1])
            self.assertEqual(committed["status"], cross.COMPLETE)
            self.assertEqual(saved["state"], "READY")
            self.assertIn(pair["pair_id"], saved["completed"])
            self.assertEqual(saved["background_reference"],
                             cross.background_reference(committed["pre_inventory"]))

    def test_crash_points_always_restore_and_restore_failure_is_fail_closed(self):
        for point in ("before_mutation", "mid_treatment", "collector_failure",
                      "after_restore_before_commit"):
            calls = []
            def fail(point=point):
                raise RuntimeError(point)
            def restore():
                calls.append("restore")
                return {"fresh": True}
            with self.subTest(point=point), self.assertRaisesRegex(RuntimeError, point):
                executor.run_with_restore(fail, restore)
            self.assertEqual(calls, ["restore"])
        with self.assertRaisesRegex(RuntimeError, "fresh READY verification failure"):
            executor.run_with_restore(lambda: "periods",
                                      lambda: (_ for _ in ()).throw(
                                          RuntimeError("fresh READY verification failure")))

    def test_duplicate_campaign_process_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder) / "lock"
            with cross.process_lock(lock, "one"):
                with self.assertRaisesRegex(RuntimeError, "already exists"):
                    with cross.process_lock(lock, "two"):
                        pass

    def test_censored_rejected_but_timeout_accounted(self):
        pair = self.registry["pairs"][0]
        with self.assertRaisesRegex(ValueError, "censored/timeout"):
            cross.validate_result(self.result(pair, unfinished=1), pair, self.registry)
        self.assertTrue(cross.validate_result(self.result(pair, timeouts=1), pair, self.registry))

    def test_placebo_has_no_treatment_scaling_effect(self):
        for pair in self.registry["pairs"]:
            if pair["placebo"]:
                self.assertEqual(pair["period_order"], ["A", "A"])
                self.assertEqual(pair["treatment_levels"], {"A": 1, "B": 1})

    def test_analysis_is_descriptive_only_at_n_two(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for pair in self.registry["pairs"]:
                pair_root = root / pair["pair_id"]; pair_root.mkdir(parents=True)
                raw = pair_root / "raw.txt"; raw.write_text("x", encoding="utf-8")
                result = self.result(pair)
                result["artifacts"] = [{"path": "raw.txt", "sha256": cross.file_sha256(raw),
                                        "bytes": raw.stat().st_size}]
                (pair_root / "pair_result.json").write_text(json.dumps(result), encoding="utf-8")
            with patch.object(cross, "validate_result", return_value=True):
                rows, summary, exclusions = analysis.analyze(self.registry, root, cross)
        self.assertEqual(len(rows), 12); self.assertEqual(exclusions, [])
        self.assertTrue(all(x["inference_status"] == "DESCRIPTIVE_ONLY" for x in summary))
        self.assertTrue(all(x["causal_certainty"] == "NOT_ESTABLISHED" for x in summary))

    def test_twin_effect_comparison_ba_order_and_inconclusive_direction(self):
        pair = next(item for item in self.registry["pairs"] if item["period_order"] == ["B", "A"])
        result = self.result(pair)
        result["periods"][0]["metrics"]["client_p95_ms"] = 80
        result["periods"][1]["metrics"]["client_p95_ms"] = 100
        prediction = {"pair_id": pair["pair_id"], "pair_identity_sha256": pair["pair_identity_sha256"],
                      "registry_sha256": "registry", "candidate_sha256": "candidate",
                      "trace_identity": pair["trace_identity"], "mode": "autonomous",
                      "background_vector": result["experimental_baseline"]["vector"],
                      "initial_state_sha256": cross.digest(result["experimental_baseline"]["stable_inventory"]),
                      "periods": [{"level": period["level"], "measurement": period["measurement"],
                                   "metrics": dict(period["metrics"])} for period in result["periods"]]}
        prediction["periods"][0]["metrics"]["client_p95_ms"] = 85
        prediction["periods"][1]["metrics"]["client_p95_ms"] = 100
        compared = twin_effects.compare_pair(pair, result, prediction, "registry", "candidate", 50, cross)
        metric = next(item for item in compared["metrics"] if item["metric"] == "client_p95_ms")
        self.assertEqual((metric["delta_real"], metric["delta_twin"], metric["effect_error"]),
                         (-20, -15, 5))
        self.assertEqual(metric["direction_agreement"], "INCONCLUSIVE")
        prediction["trace_identity"] = dict(pair["trace_identity"], seed=-1)
        with self.assertRaisesRegex(ValueError, "provenance"):
            twin_effects.compare_pair(pair, result, prediction, "registry", "candidate", 50, cross)

    def test_twin_candidate_rejects_source_and_model_hash_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.py"
            source.write_bytes(b"source")
            archive = root / "model.zip"
            with zipfile.ZipFile(archive, "w") as stream:
                stream.writestr("model.pt", b"weights")
            candidate = {
                "files": {"source.py": cross.file_sha256(source),
                          "model.zip": cross.file_sha256(archive)},
                "archive": "model.zip",
                "archive_entries": {"model.pt": cross.digest(b"weights")},
            }
            with patch.object(twin_effects, "ROOT", root):
                twin_effects.verify_candidate(candidate, cross)
                candidate["archive_entries"]["model.pt"] = cross.digest(b"other")
                with self.assertRaisesRegex(ValueError, "archive entry hash mismatch"):
                    twin_effects.verify_candidate(candidate, cross)
                source.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "source hash mismatch"):
                    twin_effects.verify_candidate(candidate, cross)

    def test_current_twin_candidate_manifest_matches_frozen_sources(self):
        candidate_path = HERE.parent / "research" / "p2" / "twin_candidate_v11_10.json"
        candidate = cross.read_json(candidate_path)
        twin_effects.verify_candidate(candidate, cross)
        self.assertFalse(candidate["p2_outcomes_used"])
        self.assertIn("modeling-common/twin_reward.py", candidate["files"])


if __name__ == "__main__":
    unittest.main()
