#!/usr/bin/env python3
"""Run existing Locust on node-loadgen, export evidence. Requires --run-live.

No K8s access, mutation, or model training. Must be started by the authorized
D3 controller on node-app. Keep this separate from experimental approval.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import subprocess
import sys
import signal
import time
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import d3_locust_adapter as adapter
from d3_e2e_contract import EvidenceError, write_final_from_csv


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _handle_shutdown(signum, _frame):
    raise EvidenceError(f"controlled shutdown signal {signum}")

def main():
    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)
    p = argparse.ArgumentParser()
    p.add_argument('--run-live', action='store_true')
    p.add_argument('--run-id', required=True)
    p.add_argument('--pair-id', required=True)
    p.add_argument('--scenario', required=True, choices=['pareto','nhpp','mmpp','onoff'])
    p.add_argument('--seed', type=int, required=True)
    p.add_argument('--duration', type=int, required=True)
    p.add_argument('--multiplier', type=float, default=1.0)
    p.add_argument('--expected-trace-hash', required=True)
    p.add_argument('--expected-event-hash', required=True)
    p.add_argument('--expected-event-count', type=int, required=True)
    p.add_argument('--frontend-url', required=True)
    p.add_argument('--out-base', type=Path, required=True)
    p.add_argument('--locust-bin', default='.venv/bin/locust')
    p.add_argument('--drain-sec', type=int, default=10)
    p.add_argument('--startup-timeout', type=int, default=60)
    args=p.parse_args()
    if not args.run_live:
        p.error('real Locust execution requires explicit --run-live')
    if args.duration < 1 or args.startup_timeout < 1 or args.drain_sec < 0:
        p.error('invalid duration/drain/startup timeout')
    # Registered IDs become folder components; disallow path tricks.
    import re
    for value in (args.run_id, args.pair_id):
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', value) or value in {'.','..'}:
            p.error('unsafe run/pair ID')
    if not args.frontend_url.startswith('http://') and not args.frontend_url.startswith('https://'):
        p.error('frontend URL must be HTTP(S)')
    trace = adapter.build_trace_from_registration(
        args.scenario, args.seed, args.duration, args.multiplier)
    if (adapter.am.trace_identity(trace) != args.expected_trace_hash or
        adapter.planned_event_hash(trace) != args.expected_event_hash or
        len(trace['events']) != args.expected_event_count):
        raise EvidenceError('node-loadgen trace does not equal controller registration')
    out = adapter.run_directory(args.out_base, args.run_id, args.pair_id)
    if (out/'start_receipt.json').exists() or (out/'final_receipt.json').exists():
        raise EvidenceError('refusing duplicate run ID/receipt overwrite')
    locust = Path(args.locust_bin)
    if not locust.is_absolute():
        locust = HERE / locust
    if not locust.is_file():
        raise EvidenceError(f'Locust binary missing: {locust}')
    if not (HERE/'locustfile.py').is_file():
        raise EvidenceError('existing locustfile.py not found')
    # Let the proven existing producer generate driver_started.json and CSV.
    env={**os.environ, 'SCENARIO':args.scenario, 'SEED':str(args.seed),
         'RUN_DURATION_SEC':str(args.duration), 'TRACE_DIR':str(out)}
    command=[str(locust.resolve()), '-f', str(HERE/'locustfile.py'),
             '--headless', '--users','1','--spawn-rate','1',
             '--run-time',f'{args.duration+args.drain_sec}s',
             '--stop-timeout','5','--host',args.frontend_url]
    wall_start_ns = time.time_ns()
    with (out/'locust.log').open('w') as log:
        process = subprocess.Popen(command, cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            marker=out/'driver_started.json'
            deadline=time.monotonic()+args.startup_timeout
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise EvidenceError('Locust exited before driver_started marker')
                if marker.is_file():
                    data=json.loads(marker.read_text(encoding='utf-8'))
                    if not isinstance(data,dict):
                        raise EvidenceError('driver_started marker malformed')
                    # START reflects detection, not an assumed precise remote t0.
                    marker_mtime_ns = marker.stat().st_mtime_ns
                    if marker_mtime_ns < wall_start_ns - 2_000_000_000:
                        raise EvidenceError('driver marker predates Locust launch')
                    driver_started_utc = datetime.fromtimestamp(
                        marker_mtime_ns / 1e9, timezone.utc
                    ).isoformat()
                    start=adapter.write_start_receipt(
                        out, args.run_id,args.pair_id,args.scenario,args.seed,
                        trace,args.multiplier,verified_start_utc=driver_started_utc)
                    (out/'driver_marker_sha256.txt').write_text(sha256(marker)+'\n',encoding='ascii')
                    print('START_READY',flush=True)
                    break
                time.sleep(0.25)
            else:
                raise EvidenceError('driver_started marker timeout')
            returncode=process.wait(timeout=args.duration+args.drain_sec+args.startup_timeout+60)
            end_ns=time.time_ns()
            if returncode != 0:
                raise EvidenceError(f'Locust failed with exit_code={returncode}')
            start_receipt=json.loads(start.read_text(encoding='utf-8'))
            csv_path=out/'client_requests.csv'
            final=write_final_from_csv(out/'final_receipt.json',start_receipt,csv_path,
                                       returncode,wall_start_ns,end_ns)
            print('FINAL_READY',final['actual_client_operation_count'],flush=True)
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired: process.kill()
    return 0

if __name__=='__main__':
    try: raise SystemExit(main())
    except (EvidenceError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'D3_REMOTE_ABORT: {exc}',file=sys.stderr)
        raise SystemExit(1)
