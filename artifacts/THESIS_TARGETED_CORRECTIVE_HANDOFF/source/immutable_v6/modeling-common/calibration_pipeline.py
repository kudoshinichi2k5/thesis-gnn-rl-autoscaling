"""D1 TRAIN-only calibration and provenance diagnostics for request-stage simulator.

NOTE: Jaeger request_count is sampled, not a full invocation census.
Every inferred CPU-work coefficient remains a sampling-dependent *candidate*.
This module deliberately does NOT claim validated simulator QoS/dynamics.
"""
from __future__ import annotations

import bisect
import csv
import hashlib
import io
import json
import math
import statistics
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Mapping

SERVICES = (
    'frontend', 'adservice', 'cartservice', 'checkoutservice',
    'currencyservice', 'emailservice', 'paymentservice',
    'productcatalogservice', 'recommendationservice', 'redis-cart',
    'shippingservice',
)
RAW_PREFIX = 'dataset/digital-twin-calibration-v2-official-v6-2-rsync'
REQUIRED = ('meta.json', 'node_metrics.csv', 'service_metrics.csv')


def _num(v, *, allow_missing=False):
    if v is None or str(v).strip() == '':
        if allow_missing:
            return None
        raise ValueError('required numeric measurement missing')
    x = float(v)
    if not math.isfinite(x) or x < 0:
        raise ValueError('measurement must be finite, nonnegative')
    return x


def _epoch(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = datetime.fromisoformat(str(v).replace('Z', '+00:00')).timestamp()
    if not math.isfinite(x):
        raise ValueError('invalid timestamp')
    return x


def _rows(lines):
    reader = csv.DictReader(io.StringIO('\n'.join(lines)))
    if reader.fieldnames is None:
        raise ValueError('CSV header missing')
    return list(reader)


def _weighted_median(pairs):
    vals = sorted((float(x), float(w)) for x, w in pairs if math.isfinite(x) and math.isfinite(w) and w > 0)
    if not vals:
        return None
    stop = sum(w for _, w in vals) / 2
    acc = 0.0
    for x, w in vals:
        acc += w
        if acc >= stop:
            return x
    return vals[-1][0]


def read_d1_train_zip(package: Path):
    """Verify nested manifest and members; never read non-TRAIN payloads."""
    package = Path(package)
    result = {}
    with zipfile.ZipFile(package) as arc:
        manifest = json.loads(arc.read('package_manifest.json'))
        if manifest.get('schema') != 'kaggle-thesis-kienle-additions-v2':
            raise ValueError('unsupported D1 TRAIN archive schema')
        policy = manifest.get('dataset_policy', {})
        if policy.get('permitted_split') != 'D1 TRAIN' or policy.get('validation_or_test_raw_payloads_included') is not False:
            raise PermissionError('only explicitly authorized D1 TRAIN data may be fitted')
        ids = policy.get('execution_ids')
        if not isinstance(ids, list) or len(ids) != 11 or len(set(ids)) != 11:
            raise ValueError('D1 TRAIN archive needs 11 unique execution IDs')
        checksums = manifest.get('files_sha256', {})
        for rid in sorted(ids):
            result[rid] = {}
            for fn in REQUIRED:
                name = f'{RAW_PREFIX}/{rid}/{fn}'
                if name not in checksums:
                    raise ValueError(f'missing content hash for {name}')
                data = arc.read(name)
                if hashlib.sha256(data).hexdigest() != checksums[name]:
                    raise ValueError(f'SHA mismatch for {name}')
                result[rid][fn] = data.decode('utf-8-sig').splitlines()
            meta = json.loads('\n'.join(result[rid]['meta.json']))
            if meta.get('run_id') not in (None, rid):
                raise ValueError('execution ID contradicts meta.json')
            profiling = meta.get('profiling') or {}
            if profiling.get('split') not in (None, 'train'):
                raise PermissionError('non-TRAIN meta.json inside TRAIN package')
    return result, {'D1_TRAIN_ids': sorted(result), 'nested_input_sha256': hashlib.sha256(package.read_bytes()).hexdigest(),
                    'raw_member_hashes_verified': len(result) * len(REQUIRED), 'sealed_test_accessed': False}


def _aligned_pairs(node, spans, *, tolerance_sec=2.0):
    """Nearest unique per-service timestamp matching, never row-position matching."""
    span_by_svc = defaultdict(list)
    for row in spans:
        svc = row.get('service')
        if svc in SERVICES and row.get('timestamp') not in (None, ''):
            span_by_svc[svc].append((_epoch(row['timestamp']), row))
    for svc in span_by_svc:
        span_by_svc[svc].sort(key=lambda p: p[0])
    used = set()
    for row in node:
        svc = row.get('service')
        if svc not in SERVICES or row.get('timestamp') in (None, ''):
            continue
        t = _epoch(row['timestamp'])
        seq = span_by_svc[svc]
        if not seq:
            yield svc, row, None, None
            continue
        # Closest timestamp in the same service; disallow reuse and time-travel matching.
        epochs = [z[0] for z in seq]
        ix = bisect.bisect_left(epochs, t)
        choices = [i for i in (ix-1, ix) if 0 <= i < len(seq) and (svc, i) not in used]
        if not choices:
            yield svc, row, None, None
            continue
        chosen = min(choices, key=lambda i: abs(seq[i][0] - t))
        lag = abs(seq[chosen][0] - t)
        if lag > tolerance_sec:
            yield svc, row, None, None
        else:
            used.add((svc, chosen))
            yield svc, row, seq[chosen][1], lag


def fit_nominal_parameters(data: Mapping, *, sampled_fraction=0.10, bin_seconds=10.0):
    """Candidate CPU-work parameters from aligned measurements, not causal fit."""
    if not 0 < sampled_fraction <= 1:
        raise ValueError('invalid sampled_fraction')
    support = {svc: {'pairs': [], 'executions': set(), 'node_rows': 0,
                     'aligned_rows': 0, 'usable_rows': 0, 'missing_rate_rows': 0,
                     'lag_seconds': [], 'limits': [], 'zero_sample_rows': 0}
               for svc in SERVICES}
    for rid, files in sorted(data.items()):
        node = _rows(files['node_metrics.csv'])
        sampled = _rows(files['service_metrics.csv'])
        for svc, nr, sr, lag in _aligned_pairs(node, sampled):
            state = support[svc]
            state['node_rows'] += 1
            limit = _num(nr.get('cpu_limit_cores'), allow_missing=True)
            if limit is not None and limit > 0:
                state['limits'].append(limit)
            if sr is None:
                state['missing_rate_rows'] += 1
                continue
            state['aligned_rows'] += 1
            state['lag_seconds'].append(lag)
            count = _num(sr.get('request_count'), allow_missing=True)
            if count is None or count == 0:
                state['zero_sample_rows'] += 1
                continue
            cpu = _num(nr.get('cpu_cores'), allow_missing=True)
            replicas = _num(nr.get('replicas'), allow_missing=True)
            throttle = _num(nr.get('cpu_throttle_ratio'), allow_missing=True)
            if cpu is None or replicas is None or replicas == 0 or (throttle is not None and throttle >= 0.10):
                continue
            # Sampled server spans only. The fraction is an ASSUMPTION, not observed coverage.
            core_seconds_per_true_invocation = cpu * bin_seconds * sampled_fraction / count
            if core_seconds_per_true_invocation > 0:
                state['pairs'].append((core_seconds_per_true_invocation, count))
                state['usable_rows'] += 1
                state['executions'].add(rid)
    demand, capacity, evidence = {}, {}, {}
    for svc in SERVICES:
        s = support[svc]
        candidate = _weighted_median(s['pairs'])
        # Conservative positive placeholder only when sample evidence is absent.
        demand[svc] = candidate if candidate is not None else (0.0005 if svc == 'redis-cart' else 0.001)
        limit = statistics.median(s['limits']) if s['limits'] else None
        # The raw limit field is not proven per-Pod; if absent, 1 core is an assumption.
        capacity[svc] = 0.8 * (limit if limit is not None else 1.0)
        evidence[svc] = {
            'node_rows': s['node_rows'], 'time_aligned_rows': s['aligned_rows'],
            'usable_sampled_span_rows': s['usable_rows'],
            'independent_execution_count_upper_bound': len(s['executions']),
            'max_alignment_lag_sec': max(s['lag_seconds']) if s['lag_seconds'] else None,
            'sampled_span_count_missing_or_zero': s['missing_rate_rows'] + s['zero_sample_rows'],
            'estimated_cpu_core_seconds_per_invocation': candidate,
            'cpu_demand_status': 'SAMPLED_FRACTION_ASSUMED_NOT_VALIDATED' if candidate is not None else 'ENGINEERING_PLACEHOLDER',
            'cpu_limit_cores_observed_median': limit,
            'capacity_status': '0.8x_REPORTED_LIMIT_UNVERIFIED_PER_POD_SEMANTICS' if limit is not None else '0.8_CORE_ASSUMPTION_NO_LIMIT_COLUMN',
        }
    return {
        'schema': 'simulation-calibration-candidate-v2',
        'fit_population': 'D1_TRAIN_ONLY',
        'sealed_test_accessed': False,
        'sampled_span_fraction_assumption': sampled_fraction,
        'cpu_demand_core_seconds_per_invocation': demand,
        'effective_capacity_cores_per_ready_replica': capacity,
        'startup_seconds': dict.fromkeys(SERVICES, 25.0),
        'termination_drain_seconds': dict.fromkeys(SERVICES, 5.0),
        'fixed_rpc_network_overhead_ms': 0.0,
        'sensitivity': {'sampling_fraction': [0.05, 0.10, 0.20],
                        'capacity_efficiency': [0.60, 0.80, 1.00],
                        'startup_seconds': [15, 25, 35],
                        'drain_seconds': [2, 5, 10],
                        'rpc_network_overhead_ms': [0, 5, 10]},
        'service_evidence': evidence,
        'limitations': [
            'Jaeger service_metrics request_count is sampled; sampling fraction is assumed, not verified per service.',
            'Aggregate CPU cannot identify per-invocation demand and idle/sidecar overhead uniquely.',
            'Reported CPU limit may not be a per-pod limit; capacity coefficient is an assumption.',
            'D1 TRAIN time windows are correlated; count of matched rows is not independent sample size.',
            'Client p95 and action-conditioned QoS not calibrated in this step.',
            'No factual simulation replay has been performed by the CPU-proxy fit.',
        ],
    }


def make_diagnostics(candidate, d1_data):
    """Descriptive support diagnostics only; no simulated-versus-real claim."""
    rows = []
    for svc in SERVICES:
        evidence = candidate['service_evidence'][svc]
        rows.append({'service': svc, 'matched': evidence['time_aligned_rows'],
                     'node_rows': evidence['node_rows'],
                     'cpu_candidate_available': evidence['estimated_cpu_core_seconds_per_invocation'] is not None,
                     'assumption_flags': [evidence['cpu_demand_status'], evidence['capacity_status']]})
    return {
        'schema': 'calibration-support-diagnostics-v2',
        'population': 'D1_TRAIN_ONLY',
        'measured_vs_simulated_comparison_performed': False,
        'independent_validation_performed': False,
        'status': 'LIMITED_NEEDS_TRACE_REPLAY_AND_MEASUREMENT_CONTRACT',
        'service_rows': rows,
        'note': 'These statistics cannot be used as empirical simulator validation or PPO authorization.',
    }


def run_calibration(package: Path):
    d1_data, provenance = read_d1_train_zip(package)
    nominal = fit_nominal_parameters(d1_data)
    return {'nominal': nominal, 'validation': make_diagnostics(nominal, d1_data),
            'provenance': provenance, 'mode': 'CALIBRATION_ONLY',
            'readiness': 'CALIBRATION_EXECUTED_LIMITED_NOT_VALIDATED'}
