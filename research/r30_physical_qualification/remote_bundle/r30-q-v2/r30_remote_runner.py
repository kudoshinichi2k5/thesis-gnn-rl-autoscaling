#!/usr/bin/env python3
"""Owned Q workload on node-loadgen, using the existing D3 native driver.

This file is staged with d3_locust_adapter, d3_e2e_contract,
arrival_models, scenarios and locustfile in an isolated versioned directory.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if not (HERE / "workload_measurement_contract.py").is_file():
    sys.path.insert(0, str(HERE.parents[1] / "load-testing"))
import d3_locust_adapter as adapter
import workload_measurement_contract as measurement_contract
from d3_e2e_contract import write_final_from_csv


class RemoteError(RuntimeError): pass


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(obj, f, allow_nan=False)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def proc_start_ticks(pid):
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        return int(stat[stat.rfind(")") + 2:].split()[19])
    except FileNotFoundError:
        return None


def owned_alive(owner):
    pid = owner["pid"]
    return proc_start_ticks(pid) == owner["start_ticks"] and os.getpgid(pid) == owner["pgid"]


def stop_owned(folder, nonce, timeout=12):
    folder = Path(folder)
    owner = json.loads((folder / "owner.json").read_text(encoding="utf-8"))
    if owner.get("nonce") != nonce or owner.get("uid") != os.getuid():
        raise RemoteError("owner_nonce_or_uid_mismatch")
    if not owned_alive(owner):
        try: os.killpg(owner["pgid"], 0)
        except ProcessLookupError: pass
        else: raise RemoteError("process_group_without_owner_uncertain")
        atomic(folder / "stop_receipt.json", {"status": "ALREADY_EXITED", "owner": owner,
                                               "checked_epoch": time.time()})
        return
    os.killpg(owner["pgid"], signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not owned_alive(owner):
            atomic(folder / "stop_receipt.json", {"status": "STOPPED", "owner": owner,
                                                   "checked_epoch": time.time()})
            return
        time.sleep(.2)
    # The owner-approved stop scope includes a bounded forced stop of this
    # exact process group only; PID start ticks prevent killing a reused PID.
    if owned_alive(owner): os.killpg(owner["pgid"], signal.SIGKILL)
    time.sleep(.5)
    if owned_alive(owner): raise RemoteError("process_group_stop_uncertain")
    atomic(folder / "stop_receipt.json", {"status": "KILLED_OWNED_GROUP", "owner": owner,
                                           "checked_epoch": time.time()})


def status_owned(folder, nonce):
    folder = Path(folder)
    owner = json.loads((folder / "owner.json").read_text(encoding="utf-8"))
    if owner.get("nonce") != nonce or owner.get("uid") != os.getuid():
        raise RemoteError("owner_nonce_or_uid_mismatch")
    marker = folder / "driver_started.json"
    health_path = folder / "latest_health.json"
    result = {"owner_alive": owned_alive(owner), "owner": owner,
              "driver_marker": json.loads(marker.read_text()) if marker.exists() else None,
              "health": json.loads(health_path.read_text()) if health_path.exists() else None,
              "final_exists": (folder / "final_receipt.json").exists(),
              "checked_epoch": time.time(), "recent_p95_ms": None,
              "recent_error_fraction": None, "max_scheduler_lag_ms": None,
              "lag_contract": None}
    if result["health"]:
        since = result["health"]["observed_epoch"] - 30
        requests = folder / "client_requests.csv"
        if requests.exists():
            with requests.open(newline="") as f:
                rows = [r for r in csv.DictReader(f) if r.get("t_end") and float(r["t_end"]) >= since and not r.get("censored_at")]
            if rows:
                values = sorted(float(r["latency_ms"]) for r in rows if r.get("latency_ms"))
                if values: result["recent_p95_ms"] = values[min(len(values)-1, int(.95 * len(values)))]
                result["recent_error_fraction"] = sum(bool(r.get("error")) or not 0 < int(r.get("status") or 0) < 400 for r in rows) / len(rows)
        dispatches = folder / "dispatch_events.csv"
        sessions = folder / "sessions.csv"
        if dispatches.exists():
            with dispatches.open(newline="") as f:
                session_rows = list(csv.DictReader(f))
            if session_rows:
                result["lag_contract"] = measurement_contract.lag_status(
                    session_rows, result["checked_epoch"], window_seconds=30, min_samples=20)
                result["max_scheduler_lag_ms"] = result["lag_contract"]["cumulative_max_ms"]
        elif sessions.exists():
            with sessions.open(newline="") as f:
                session_rows = list(csv.DictReader(f))
            if session_rows:
                # Historic bundles computed lag at worker start. Label the
                # old statistic explicitly; never reinterpret old attempts.
                lags = [float(r["lag_ms"]) for r in session_rows if r.get("lag_ms")]
                if lags: result["max_scheduler_lag_ms"] = max(lags)
                result["lag_contract"] = {"lag_semantics": "legacy_worker_start",
                                          "cumulative_max_ms": result["max_scheduler_lag_ms"],
                                          "rolling_p99_ms": None, "rolling_count": None}
    return result


def run(args):
    for value in (args.attempt_id, args.nonce):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value): raise RemoteError("unsafe_id")
    if args.duration != 900 or args.drain != 120:
        raise RemoteError("Q_duration_or_drain_mismatch")
    if not args.frontend_url.startswith("http://") and not args.frontend_url.startswith("https://"):
        raise RemoteError("frontend_url")
    verify_source(args.source_manifest)
    trace = adapter.build_trace_from_registration(args.family, args.seed, args.duration, args.multiplier)
    if (adapter.am.trace_identity(trace) != args.trace_identity or
        adapter.planned_event_hash(trace) != args.event_hash or
        len(trace["events"]) != args.event_count):
        raise RemoteError("native_trace_mismatch")
    folder = Path(args.out_base) / args.attempt_id
    folder.mkdir(parents=True, exist_ok=False)
    atomic(folder / "registration.json", {"attempt_id": args.attempt_id,
          "nonce": args.nonce, "trace_identity": args.trace_identity,
          "event_hash": args.event_hash, "event_count": args.event_count,
          "source_manifest_sha256": sha(args.source_manifest),
          "duration": args.duration, "drain": args.drain})
    env = {**os.environ, "SCENARIO": args.family, "SEED": str(args.seed),
           "RUN_DURATION_SEC": str(args.duration), "LOAD_MULTIPLIER": str(args.multiplier),
           "TRACE_DIR": str(folder), "MAX_CONCURRENT": str(args.max_concurrent),
           "PROFILE_CELL_JSON": json.dumps({"execution_id": args.attempt_id,
                                               "abort_rules": args.abort_rules})}
    locust = HERE.parent / ".venv" / "bin" / "locust"
    if not locust.is_file(): raise RemoteError("locust_missing")
    command = [str(locust), "-f", str(HERE / "locustfile.py"), "--headless", "--users", "1",
               "--spawn-rate", "1", "--run-time", f"{args.duration+args.drain}s",
               "--stop-timeout", "5", "--host", args.frontend_url]
    with (folder / "locust.log").open("w") as log:
        child = subprocess.Popen(command, cwd=HERE, env=env, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        owner = {"pid": child.pid, "pgid": child.pid, "uid": os.getuid(),
                 "start_ticks": proc_start_ticks(child.pid), "nonce": args.nonce,
                 "argv_sha256": hashlib.sha256(json.dumps(command).encode()).hexdigest(),
                 "started_epoch": time.time()}
        atomic(folder / "owner.json", owner)
        try:
            marker = folder / "driver_started.json"
            deadline = time.monotonic() + args.startup_timeout
            while time.monotonic() < deadline:
                if child.poll() is not None: raise RemoteError("driver_exited_before_start")
                if marker.exists():
                    observed = json.loads(marker.read_text(encoding="utf-8"))
                    if observed.get("trace_sha256") != args.trace_identity:
                        raise RemoteError("driver_marker_identity")
                    start_iso = dt.datetime.fromtimestamp(float(observed["trace_start_epoch"]),
                                                          dt.timezone.utc).isoformat()
                    adapter.write_start_receipt(folder, args.attempt_id, args.attempt_id,
                                                args.family, args.seed, trace, args.multiplier,
                                                verified_start_utc=start_iso)
                    atomic(folder / "r30_start_receipt.json", {"attempt_id": args.attempt_id,
                          "driver_start_epoch": observed["trace_start_epoch"],
                          "marker_sha256": sha(marker), "owner": owner})
                    print("START_READY", flush=True)
                    break
                time.sleep(.2)
            else: raise RemoteError("driver_start_timeout")
            code = child.wait(timeout=args.duration + args.drain + args.startup_timeout + 60)
            if code: raise RemoteError("locust_nonzero:" + str(code))
            start_receipt = json.loads((folder / "start_receipt.json").read_text())
            final = write_final_from_csv(folder / "final_receipt.json", start_receipt,
                                         folder / "client_requests.csv", code,
                                         int(owner["started_epoch"] * 1e9), time.time_ns())
            atomic(folder / "completion.json", {"attempt_id": args.attempt_id,
                   "returncode": code, "final_receipt_sha256": sha(folder / "final_receipt.json"),
                   "operation_count": final["actual_client_operation_count"]})
        finally:
            if child.poll() is None:
                stop_owned(folder, args.nonce)


def verify_source(manifest_path):
    expected = {x["path"]: x["sha256"] for x in json.loads(Path(manifest_path).read_text())["files"]}
    for relative, value in expected.items():
        path = HERE / relative
        if not path.is_file() or sha(path) != value:
            raise RemoteError("source_hash_mismatch:" + relative)
    print(json.dumps({"status": "SOURCE_HASHES_PASS", "files": len(expected)}), flush=True)


def verify_trace(family, seed, duration, multiplier, trace_identity, event_hash, event_count):
    trace = adapter.build_trace_from_registration(family, seed, duration, multiplier)
    actual = {"trace_identity": adapter.am.trace_identity(trace),
              "event_hash": adapter.planned_event_hash(trace), "event_count": len(trace["events"])}
    if actual != {"trace_identity": trace_identity, "event_hash": event_hash,
                  "event_count": event_count}:
        raise RemoteError("native_trace_mismatch")
    print(json.dumps({"status": "TRACE_PASS", **actual}), flush=True)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("run")
    for name in ("attempt-id", "nonce", "family", "trace-identity", "event-hash",
                 "frontend-url", "out-base", "source-manifest"):
        a.add_argument("--" + name, required=True)
    a.add_argument("--seed", type=int, required=True)
    a.add_argument("--duration", type=int, required=True)
    a.add_argument("--drain", type=int, required=True)
    a.add_argument("--multiplier", type=float, required=True)
    a.add_argument("--event-count", type=int, required=True)
    a.add_argument("--max-concurrent", type=int, required=True)
    a.add_argument("--startup-timeout", type=int, default=60)
    a.add_argument("--abort-rules", type=json.loads, required=True)
    b = sub.add_parser("stop-owned")
    b.add_argument("--folder", required=True)
    b.add_argument("--nonce", required=True)
    c = sub.add_parser("status")
    c.add_argument("--folder", required=True)
    c.add_argument("--nonce", required=True)
    d = sub.add_parser("verify-source")
    d.add_argument("--source-manifest", required=True)
    e = sub.add_parser("verify-trace")
    e.add_argument("--family", required=True)
    e.add_argument("--seed", type=int, required=True)
    e.add_argument("--duration", type=int, required=True)
    e.add_argument("--multiplier", type=float, required=True)
    e.add_argument("--trace-identity", required=True)
    e.add_argument("--event-hash", required=True)
    e.add_argument("--event-count", type=int, required=True)
    args = p.parse_args()
    if args.mode == "stop-owned": stop_owned(args.folder, args.nonce)
    elif args.mode == "status": print(json.dumps(status_owned(args.folder, args.nonce), allow_nan=False))
    elif args.mode == "verify-source": verify_source(args.source_manifest)
    elif args.mode == "verify-trace": verify_trace(args.family, args.seed, args.duration,
        args.multiplier, args.trace_identity, args.event_hash, args.event_count)
    else: run(args)


if __name__ == "__main__": main()
