"""Linux-only integration of the real arm, wrapper, Locust and collectors."""
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest

from test_continuous_intervention_runtime import (
    CAPTURE, ROOT, RUNNER, SMOKE, Live, args, json_probe, registration,
)


@pytest.mark.skipif(sys.platform != "linux" or not os.environ.get("PILOT_LINUX_VENV"),
                    reason="requires explicitly configured isolated Linux Locust environment")
@pytest.mark.parametrize("fail_http_safety", [False, True])
def test_real_arm_wrapper_locust_and_collectors(tmp_path, monkeypatch, fail_http_safety):
    load = ROOT / "load-testing"
    remote_dir = tmp_path / "loadgen"
    remote_dir.mkdir()
    files = ("arrival_models.py", "collect_metrics.py", "calibration.py",
             "locustfile.py", "run-profile-loadgen.sh", "scenarios/__init__.py",
             "scenarios/mmpp.py")
    for name in files:
        dest = remote_dir / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(load / name, dest)
    (remote_dir / ".venv").symlink_to(os.environ["PILOT_LINUX_VENV"])

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            self.do_GET()

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path == "/api/v1/query_range":
                query = parse_qs(parsed.query)
                start = float(query["start"][0])
                body = {"status": "success", "data": {"result": [{
                    "metric": {"pod": "frontend-abcde-abcde", "deployment": "frontend"},
                    "values": [[start, "1"]],
                }]}}
            elif parsed.path == "/api/services":
                body = {"data": ["frontend.online-boutique"]}
            elif parsed.path == "/api/traces":
                body = {"data": []}
            else:
                body = {"fixture": "ok"}
            encoded = json.dumps(body).encode()
            self.send_response(503 if fail_http_safety and not parsed.path.startswith("/api/") else 200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    servers = []
    try:
        for address, port in (("127.0.0.1", 0), ("127.0.0.2", 9090), ("127.0.0.2", 16686)):
            server = ThreadingHTTPServer((address, port), Fixture)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            servers.append(server)
        (remote_dir / "node-ips.env").write_text(
            "NODE_OBSERVABILITY_FIXED_IP=127.0.0.2\n"
            f"FRONTEND_URL=http://127.0.0.1:{servers[0].server_port}\n")
        monkeypatch.setenv("NO_PROXY", "127.0.0.1,127.0.0.2,localhost")
        monkeypatch.setenv("no_proxy", "127.0.0.1,127.0.0.2,localhost")
        sys.path.insert(0, str(load))
        am = importlib.import_module("arrival_models")
        scenario = importlib.import_module("scenarios.mmpp")
        reg = registration()
        reg.update({"duration_sec": 8, "planned_sec": 3, "drain_sec": 12,
                    "arm_initialization_stable_sec": 1, "ready_timeout_sec": 10,
                    "driver_marker_timeout_sec": 20, "max_lateness_sec": 4,
                    "max_observation_age_sec": 5, "poll_sec": 1,
                    "order": ["HOLD_1"], "load_multiplier": 0.5})
        if fail_http_safety:
            reg["abort_rules"] = dict(reg["abort_rules"], min_requests=1,
                                      max_http_error_fraction=0)
        trace = am.build_trace(am.scaled_config(scenario.CONFIG, reg["load_multiplier"]),
                               reg["duration_sec"], reg["seed"])
        reg["trace_identity"] = am.trace_identity(trace)
        reg["remote_source_sha256"] = {
            name: hashlib.sha256((remote_dir / name).read_bytes()).hexdigest()
            for name in files
        }

        class LocalLive(Live):
            def cluster_inventory(self, _args):
                result = deepcopy(self.current)
                result["observed_epoch"] = time.time()
                return result

            def ssh_base(self, _args):
                return ["bash", "-c"]

            def remote_abort(self, options, remote):
                cross = importlib.import_module("cross_scenario_live_executor")
                with patch.object(cross, "ssh_base", return_value=["bash", "-c"]):
                    cross.remote_abort(options, remote)

        live = LocalLive([0])
        output = tmp_path / "pilot"
        output.mkdir()
        options = args(output)
        options.remote_dir = str(remote_dir)
        options.remote_results = str(tmp_path / "remote-results")
        options.istio_status = "PASS"
        original_run = subprocess.run
        original_check_output = subprocess.check_output

        def run_boundary(command, **kwargs):
            if command[0] == "rsync":
                source = command[-2].split(":", 1)[1]
                shutil.copytree(source, command[-1], dirs_exist_ok=True)
                return subprocess.CompletedProcess(command, 0)
            return original_run(command, **kwargs)

        def check_output_boundary(command, **kwargs):
            if command[0] == "ssh":
                return original_check_output(
                    ["bash", "-c", command[-1].replace("127.0.0.1:9090", "127.0.0.2:9090")],
                    **kwargs)
            return original_check_output(command, **kwargs)

        with patch.object(SMOKE, "_json", side_effect=lambda command: json_probe(live, [0], command)), \
             patch.object(RUNNER.subprocess, "run", side_effect=run_boundary), \
             patch.object(RUNNER.subprocess, "check_output", side_effect=check_output_boundary):
            started = time.monotonic()
            arm_args = (options, reg, "HOLD_1", deepcopy(live.current), output,
                        {"live": live, "smoke": SMOKE, "capture": CAPTURE},
                        output / "audit.jsonl")
            state = {"state": RUNNER.WORKLOAD_NOT_STARTED}
            if fail_http_safety:
                with pytest.raises(RUNNER.ArmFailureRestorable):
                    RUNNER.run_arm(*arm_args, workload_state=state)
            else:
                result = RUNNER.run_arm(*arm_args, workload_state=state)
            assert state["state"] == RUNNER.WORKLOAD_STOPPED_VERIFIED
        elapsed = time.monotonic() - started
        artifact = output / reg["arms"]["HOLD_1"]
        if fail_http_safety:
            journal = (output / f"{reg['arms']['HOLD_1']}.execution.jsonl").read_text()
            assert "REMOTE_STOPPED_VERIFIED_AFTER_FAILURE" in journal
            assert "PARTIAL_ARTIFACTS_PRESERVED" in journal
            health = json.loads((artifact / "latest_health.json").read_text())
            assert health["abort_category"] == "HTTP_SAFETY_ABORT"
            assert "abort: client error fraction" in health["abort_reason"]
            return
        meta = json.loads((artifact / "meta.json").read_text())
        report = json.loads((artifact / "driver_report.json").read_text())
        collect = json.loads((artifact / "collect_report.json").read_text())
        assert meta["repeat"] == 1
        assert {k: v for k, v in meta["profiling"].items() if k != "actual_trace_start_epoch"} == result["profile"]
        assert meta["profiling"]["replicas"]["frontend"] == 1
        assert meta["profiling"]["execution_id"]
        assert report["planned"] == report["started"] > 0
        assert report["requests_started"] > 0
        assert not collect["prometheus_query_failures"]
        assert not collect["jaeger_failed_queries"]
        assert (artifact / "istio_request_counters.csv").is_file()
        assert (artifact / "istio_latency_histogram_buckets.csv").is_file()
        from research.analyze_continuous_requests import read_requests, _raw_rows
        from research.analyze_continuous_requests import summarize
        validator = importlib.import_module("cross_scenario_live_executor")
        requests = read_requests(artifact / "client_requests.csv")
        raw_requests = _raw_rows(artifact / "client_requests.csv", {"session_id", "request_id", "t_start"})
        sessions = _raw_rows(artifact / "sessions.csv", {
            "session_id", "scheduled_ts", "actual_start_ts", "planned_size", "actual_size",
            "dropped", "kind", "source", "planned_requests", "lag_ms", "outcome", "censored_at"})
        validator.validate_session_emission(
            {"scenario": "mmpp", "seed": reg["seed"]}, trace, sessions, raw_requests,
            report, report["trace_start_epoch"])
        assert summarize(requests, report["trace_start_epoch"],
                         report["trace_start_epoch"] + reg["duration_sec"], 500)["operation_starts"] > 0
        assert elapsed >= reg["duration_sec"] + reg["drain_sec"] + 20
        print("METADATA_FIXTURE", json.dumps({
            "repeat": meta["repeat"], "execution_id": meta["profiling"]["execution_id"],
            "replicas": meta["profiling"]["replicas"], "elapsed_sec": round(elapsed, 2),
            "planned": report["planned"], "started": report["started"],
            "requests_started": report["requests_started"],
        }))
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
