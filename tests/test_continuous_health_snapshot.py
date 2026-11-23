import ast
import csv
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import traceback
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest


ROOT = Path(__file__).resolve().parents[1]
LOAD_TESTING = ROOT / "load-testing"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_locust_pieces():
    tree = ast.parse((LOAD_TESTING / "locustfile.py").read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ExecutionLog"
        or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_report"
    ]
    report = next(node for node in nodes if getattr(node, "name", "") == "_report")
    report.decorator_list = []
    module = types.ModuleType("health_locust_pieces")
    module.__dict__.update({
        "Path": Path, "csv": csv, "json": json, "time": time, "os": os,
        "traceback": traceback, "urlsplit": urlsplit,
        "CONFIG": {"model": "mmpp"},
        "RECORDER": None, "SAMPLER": None, "FINAL_REPORT_WRITTEN": False,
        "STATS": {
            "planned": 0, "started": 0, "dropped": 0, "completed": 0,
            "failed": 0, "max_in_flight": 0,
        },
        "SEED": 1, "SCENARIO": "mmpp", "DURATION": 1,
        "MAX_CONCURRENT": 1, "TRACE_DIR": ".",
    })
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "locustfile.py", "exec"),
         module.__dict__)
    return module


sys.path.insert(0, str(LOAD_TESTING))
LOCUST = load_locust_pieces()
RUNNER = load(LOAD_TESTING / "continuous_intervention.py", "health_runner")
REAL_SUBPROCESS_RUN = subprocess.run


class LocalSsh:
    def ssh_base(self, _args):
        return ["unused-ssh"]


def read_snapshot_locally(command, **kwargs):
    remote = shlex.split(command[-1])
    assert remote[:2] == ["python3", "-c"]
    return REAL_SUBPROCESS_RUN(
        [sys.executable, "-c", remote[2], *remote[3:]], **kwargs
    )


def health_request(tmp_path, stamp, now, clock_measurement=(0.1, 0.0, 0.01)):
    path = tmp_path / "latest_health.json"
    path.write_text(json.dumps({
        "schema": "continuous-loadgen-health-v1",
        "sequence": 7,
        "observed_epoch": stamp,
        "monotonic_sec": 3.0,
        "status": "RUNNING",
        "abort_category": "",
        "abort_reason": "",
        "requests_in_flight": 2,
        "requests_started": 100,
        "requests_completed": 98,
        "sessions_started": 20,
        "sessions_completed": 18,
        "sessions_in_flight": 2,
        "driver_exceptions": 0,
        "http_error_responses": 0,
        "transport_errors": 0,
        "dropped": 0,
        "recorder_closed": False,
    }))
    registration = {"max_observation_age_sec": 5}
    with patch.object(RUNNER.subprocess, "run", side_effect=read_snapshot_locally), \
         patch.object(RUNNER.time, "time", return_value=now), \
         patch.object(RUNNER, "remote_process_alive", return_value=True):
        return RUNNER.online_health(
            SimpleNamespace(), LocalSsh(), str(tmp_path), {}, registration,
            clock_measurement,
        )


def test_atomic_health_snapshot_survives_thousands_of_concurrent_reads(tmp_path):
    recorder = LOCUST.ExecutionLog(tmp_path)
    recorder.latest_health_status = "RUNNING"
    failures = []
    finished = threading.Event()

    def publish():
        try:
            for _ in range(400):
                recorder.snapshot_sequence += 1
                recorder.publish_health()
                time.sleep(0.001)
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()

    writer = threading.Thread(target=publish)
    writer.start()
    reads = 0
    while not finished.is_set() or reads < 4000:
        try:
            data = json.loads((tmp_path / "latest_health.json").read_text())
            assert data["sequence"] >= 1
            reads += 1
            time.sleep(0.0005)
        except (FileNotFoundError, PermissionError):
            continue
        except BaseException as exc:
            failures.append(exc)
            break
    writer.join()
    recorder.close()
    assert failures == [], repr(failures)
    assert reads >= 4000


def test_real_snapshot_reader_handles_clock_offsets_and_stale_data(tmp_path):
    positive = health_request(tmp_path, 1000.1, 1000.0, (0.11, 0.1, 0.01))
    negative = health_request(tmp_path, 999.9, 1000.0, (0.11, -0.1, 0.01))
    stale = health_request(tmp_path, 992.0, 1000.0, (0.1, 0.0, 0.01))
    assert positive["status"] == "PASS"
    assert -0.01 <= positive["sample_age_sec"] <= 0.01
    assert negative["status"] == "PASS"
    assert -0.01 <= negative["sample_age_sec"] <= 0.01
    assert stale["status"] == "FAIL"
    assert stale["category"] == "STALE_TELEMETRY"


def test_real_snapshot_reader_rejects_malformed_and_partial_json(tmp_path):
    (tmp_path / "latest_health.json").write_text('{"sequence":1,')
    with patch.object(RUNNER.subprocess, "run", side_effect=read_snapshot_locally), \
         patch.object(RUNNER, "remote_process_alive", return_value=True):
        result = RUNNER.online_health(
            SimpleNamespace(), LocalSsh(), str(tmp_path), {},
            {"max_observation_age_sec": 5}, (0.1, 0.0, 0.01),
        )
    assert result["status"] == "FAIL"
    assert result["category"] == "SSH_SNAPSHOT_READ_FAILURE"
    assert result["error_type"] == "JSONDecodeError"


@pytest.mark.parametrize("change", ["missing_counter", "negative_counter", "inconsistent", "nan"])
def test_snapshot_validation_fails_closed_and_remains_serializable(tmp_path, change):
    health_request(tmp_path, 1000, 1000)
    path = tmp_path / "latest_health.json"
    data = json.loads(path.read_text())
    if change == "missing_counter":
        del data["dropped"]
    elif change == "negative_counter":
        data["http_error_responses"] = -1
    elif change == "inconsistent":
        data["requests_completed"] = 99
    else:
        data["monotonic_sec"] = float("nan")
    path.write_text(json.dumps(data))
    with patch.object(RUNNER.subprocess, "run", side_effect=read_snapshot_locally), \
         patch.object(RUNNER.time, "time", return_value=1000), \
         patch.object(RUNNER, "remote_process_alive", return_value=True):
        result = RUNNER.online_health(
            SimpleNamespace(), LocalSsh(), str(tmp_path), {},
            {"max_observation_age_sec": 5}, (0.1, 0.0, 0.01))
    assert result["status"] == "FAIL"
    assert result["category"] == "INSTRUMENTATION_FAILURE"
    json.dumps(result, allow_nan=False)


def test_abort_reason_is_preserved_and_shutdown_is_idempotent(tmp_path):
    recorder = LOCUST.ExecutionLog(tmp_path)
    recorder.latest_health_status = "FAILED"
    recorder.publish_health(
        error={"type": "RuntimeError", "message": "abort: client p95"},
        abort_category="HTTP_SAFETY_ABORT",
        abort_reason="abort: client p95",
    )
    snapshot = json.loads((tmp_path / "latest_health.json").read_text())
    assert snapshot["abort_category"] == "HTTP_SAFETY_ABORT"
    assert snapshot["recorder_error"]["message"] == "abort: client p95"

    old_recorder = LOCUST.RECORDER
    old_sampler = LOCUST.SAMPLER
    old_written = LOCUST.FINAL_REPORT_WRITTEN
    old_trace_dir = LOCUST.TRACE_DIR
    try:
        LOCUST.RECORDER = recorder
        LOCUST.SAMPLER = None
        LOCUST.FINAL_REPORT_WRITTEN = False
        LOCUST.TRACE_DIR = str(tmp_path)
        LOCUST._report(SimpleNamespace())
        first = (tmp_path / "driver_report.json").read_bytes()
        LOCUST._report(SimpleNamespace())
        assert (tmp_path / "driver_report.json").read_bytes() == first
        assert recorder.closed
    finally:
        LOCUST.RECORDER = old_recorder
        LOCUST.SAMPLER = old_sampler
        LOCUST.FINAL_REPORT_WRITTEN = old_written
        LOCUST.TRACE_DIR = old_trace_dir


def test_snapshot_after_close_reproduces_legacy_shutdown_valueerror(tmp_path):
    recorder = LOCUST.ExecutionLog(tmp_path)
    recorder.close()
    with pytest.raises(ValueError, match="closed file"):
        recorder.snapshot()


@pytest.mark.parametrize(
    ("recorder_status", "category"),
    [("FAILED", "HTTP_SAFETY_ABORT"), ("STOPPED_VERIFIED", "DRIVER_NOT_RUNNING")],
)
def test_failed_or_stopped_driver_is_not_reported_healthy(
    tmp_path, recorder_status, category
):
    (tmp_path / "latest_health.json").write_text(json.dumps({
        "schema": "continuous-loadgen-health-v1",
        "sequence": 2,
        "observed_epoch": time.time(),
        "monotonic_sec": 3.0,
        "status": recorder_status,
        "abort_category": "HTTP_SAFETY_ABORT" if recorder_status == "FAILED" else "",
        "abort_reason": "abort: client p95" if recorder_status == "FAILED" else "",
        "requests_in_flight": 0,
        "requests_started": 1,
        "requests_completed": 1,
        "sessions_started": 1,
        "sessions_completed": 1,
        "sessions_in_flight": 0,
        "driver_exceptions": 0,
        "http_error_responses": 0,
        "transport_errors": 0,
        "dropped": 0,
        "recorder_closed": recorder_status == "STOPPED_VERIFIED",
    }))
    with patch.object(RUNNER.subprocess, "run", side_effect=read_snapshot_locally), \
         patch.object(RUNNER, "remote_process_alive", return_value=True):
        result = RUNNER.online_health(
            SimpleNamespace(), LocalSsh(), str(tmp_path), {},
            {"max_observation_age_sec": 5}, (0.1, 0.0, 0.01),
        )
    assert result["status"] == "FAIL"
    assert result["category"] == category


def test_actual_locust_driver_completes_against_isolated_http_fixture(tmp_path):
    if importlib.util.find_spec("locust") is None:
        pytest.skip("Locust is not installed in the active test environment")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            self.do_GET()

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    fixture = tmp_path / "fixture"
    output = tmp_path / "actual-driver"
    fixture.mkdir()
    (fixture / "sitecustomize.py").write_text(
        "import pathlib,os\n"
        "_read = pathlib.Path.read_text\n"
        "def patched(path, *args, **kwargs):\n"
        " name = path.as_posix()\n"
        " if name.endswith('/proc/stat'): return 'cpu 100 0 0 100 0 0 0 0 0 0\\n'\n"
        " if name.endswith('/proc/meminfo'): return 'MemTotal: 2000000 kB\\nMemAvailable: 1000000 kB\\n'\n"
        " if name.endswith('/proc/self/statm'): return '1 10 0 0 0 0 0\\n'\n"
        " return _read(path, *args, **kwargs)\n"
        "pathlib.Path.read_text = patched\n"
        "if not hasattr(os, 'sysconf'): os.sysconf = lambda _: 4096\n"
    )
    env = os.environ.copy()
    env.update({
        "SCENARIO": "onoff",
        "SEED": "2026112001",
        "RUN_DURATION_SEC": "3",
        "TRACE_DIR": str(output),
        "MAX_CONCURRENT": "50",
        "LOAD_MULTIPLIER": "0.1",
        "PYTHONPATH": os.pathsep.join(
            [str(fixture), str(LOAD_TESTING), env.get("PYTHONPATH", "")]
        ),
        "PROFILE_CELL_JSON": json.dumps({"abort_rules": {
            "window_sec": 2,
            "min_requests": 100,
            "max_http_error_fraction": 0.3,
            "max_client_p95_ms": 5000,
            "max_dropped": 0,
            "min_lag_samples": 1000,
            "max_scheduling_p99_ms": 1000,
            "min_loadgen_available_mib": 1,
            "max_sampler_gap_sec": 3,
        }}),
    })
    try:
        completed = subprocess.run([
            sys.executable, "-m", "locust",
            "-f", str(LOAD_TESTING / "locustfile.py"),
            "--headless", "--users", "1", "--spawn-rate", "1",
            "--run-time", "5s", "--stop-timeout", "5",
            "--only-summary", "--exit-code-on-error", "1",
            "--host", f"http://127.0.0.1:{server.server_port}",
        ], env=env, cwd=tmp_path, text=True, capture_output=True, timeout=30)
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)
    assert completed.returncode == 0, completed.stderr + completed.stdout
    report = json.loads((output / "driver_report.json").read_text())
    health = json.loads((output / "latest_health.json").read_text())
    assert report["planned"] == report["started"] + report["dropped"]
    assert report["started"] == report["completed"] + report["failed"] + report["unfinished"]
    assert not report.get("execution_logging_error")
    assert report["requests_started"] == report["requests_completed"]
    assert health["status"] == "STOPPED_VERIFIED"
    assert health["recorder_closed"] is True
    assert (output / "arrival_trace.csv").is_file()
    assert (output / "in_flight.csv").is_file()
    assert (output / "client_requests.csv").is_file()
