"""Profiling entry point for calibrating the Kubernetes digital twin.

Named configurations live in profiling-plan.json: main and smoke.
Default only previews. --collect-only collects immutable raw data;
--analyze-collected runs the offline analyzer separately; --export writes a manifest.
All collection/integrity code is here; run-profile-loadgen.sh runs on the loadgen.
"""
import argparse
import copy
import csv
import hashlib
import importlib.util
import inspect
import itertools
import json
import math
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import time
import uuid
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path, PurePosixPath


# ---- Within-run capacity schedule and capture ----

TWIN_PROTOCOL = 'digital_twin_calibration_v2'
PROTOCOL_VERSION = 'collection_v6_2'
_DESIGNED_PEAK_CACHE = {}
PRIOR_VALIDATOR_ONLY_RUNNER_SHA256 = (
    'cad613f63a4c5f505f95b3b9e7c8a20cbba97c2985a7e2b38348f31c8d541f2b'
)
VALIDATOR_V61_SHA256 = (
    '301088bc6bbc4d04c9a8f360ab0580d406cb6148cf0a2513fe57bb6813385148'
)
def collection_lock_hashes(plan_path=None):
    """Hashes that freeze collection, intentionally excluding offline analysis."""
    root = Path(__file__).parent
    paths = {
        'run-profiling.py': Path(__file__),
        'locustfile.py': root / 'locustfile.py',
        'collect_metrics.py': root / 'collect_metrics.py',
        'profiling-plan.json': Path(plan_path) if plan_path else root / 'profiling-plan.json',
    }
    return {name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in paths.items()}


def collection_lock_sha256(plan_path=None):
    return digest(collection_lock_hashes(plan_path))


def trace_definition_hashes():
    """Provenance locked in campaign order, separate from the four-file collection lock."""
    root = Path(__file__).parent
    paths = [root / 'arrival_models.py'] + sorted(
        path for path in (root / 'scenarios').glob('*.py')
        if path.name != '__init__.py'
    )
    return {str(path.relative_to(root)).replace('\\', '/'):
            hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def _load_local_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f'cannot load collection module: {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def designed_peak_rps(cell, code_root=None):
    """Return the seed-specific designed frontend HTTP-operation peak.

    This is generated from the same pure arrival model used by the load driver.
    It is 100% designed frontend RPS, not sampled Jaeger RPS and not a statistic
    from any collected campaign run.
    """
    root = Path(code_root) if code_root else Path(__file__).parent
    key = (str(root.resolve()), cell['scenario'], float(cell['load_multiplier']),
           int(cell['duration_sec']), int(cell['seed']))
    if key in _DESIGNED_PEAK_CACHE:
        return _DESIGNED_PEAK_CACHE[key]
    arrivals = _load_local_module('envelope_arrival_models', root / 'arrival_models.py')
    scenario = cell['scenario']
    scenario_module = _load_local_module(
        f'envelope_scenario_{scenario}', root / 'scenarios' / f'{scenario}.py'
    )
    config = arrivals.scaled_config(scenario_module.CONFIG, cell['load_multiplier'])
    trace = arrivals.build_trace(config, cell['duration_sec'], cell['seed'])
    rates = [float(row['expected_rps']) for row in trace['rate']]
    if not rates or any(not math.isfinite(value) or value < 0 for value in rates):
        raise ValueError(f'invalid designed rate trace for {cell.get("cell_id", scenario)}')
    peak = max(rates)
    _DESIGNED_PEAK_CACHE[key] = peak
    return peak


def planned_trace_identity(scenario, load_multiplier, duration_sec, seed, code_root=None):
    """Build the canonical trace and return its exact deterministic identity."""
    root = Path(code_root) if code_root else Path(__file__).parent
    arrivals = _load_local_module('pilot_arrival_models', root / 'arrival_models.py')
    scenario_module = _load_local_module(
        f'pilot_scenario_{scenario}', root / 'scenarios' / f'{scenario}.py'
    )
    config = arrivals.scaled_config(scenario_module.CONFIG, float(load_multiplier))
    trace = arrivals.build_trace(config, int(duration_sec), int(seed))
    return arrivals.trace_identity(trace)


def pilot_configuration_hash(plan, scenario, load_multiplier, seed):
    """Hash the workload and phase contract used by a matched pilot pair."""
    fields = {
        'scenario': scenario,
        'load_multiplier': float(load_multiplier),
        'seed': int(seed),
        'duration_sec': int(plan['duration_sec']),
        'max_concurrent': int(plan['max_concurrent']),
        'window_sec': int(plan['window_sec']),
        'warmup_sec': int(plan['warmup_sec']),
        'stable_ready_sec': int(plan['stable_ready_sec']),
        'valid_window_count': int(plan['valid_window_count']),
        'washout_sec': int(plan['washout_sec']),
        'recovery_sec': int(plan['recovery_sec']),
        'sampling_percentage': int(plan['sampling_percentage']),
    }
    return digest(fields)


def cell_envelope_evidence(plan, cell, code_root=None):
    """Compute and enforce the registered v6.2 physical admission envelope."""
    gate = plan.get('envelope_gate')
    if not isinstance(gate, dict):
        raise ValueError('missing envelope_gate')
    peak = designed_peak_rps(cell, code_root)
    max_peak = float(gate['max_frontend_peak_rps'])
    max_rho = float(gate['max_rho_peak'])
    if not all(math.isfinite(value) and value > 0 for value in (max_peak, max_rho)):
        raise ValueError('invalid envelope thresholds')

    costs = gate['cost_real_cpu_core_per_rps']
    fanouts = gate['effective_fanout_from_frontend']
    limits = gate['cpu_limit_cores_per_pod']
    focus_services = ([cell['focus_service']] if cell.get('focus_service') else
                      list(plan['controlled_services']))
    rho_by_service = {}
    all_targets = [cell['replicas']] + [event['replicas'] for event in cell['schedule']]
    for service in focus_services:
        if service not in costs or service not in fanouts or service not in limits:
            raise ValueError(f'missing envelope coefficient for {service}')
        minimum_replicas = min(int(target[service]) for target in all_targets)
        cost = float(costs[service])
        fanout = float(fanouts[service])
        limit = float(limits[service])
        if (minimum_replicas < 1 or
                not all(math.isfinite(value) and value > 0 for value in (cost, fanout, limit))):
            raise ValueError(f'invalid envelope coefficient for {service}')
        rho_by_service[service] = (
            peak * cost * fanout / (limit * minimum_replicas)
        )
    worst_service = max(rho_by_service, key=rho_by_service.get)
    evidence = dict(
        designed_peak_frontend_rps=peak,
        peak_limit_rps=max_peak,
        rho_peak_by_service=rho_by_service,
        worst_rho_peak=rho_by_service[worst_service],
        worst_rho_service=worst_service,
        rho_limit=max_rho,
        rate_unit='designed 100% frontend HTTP operations/second',
    )
    if peak > max_peak + 1e-12:
        raise ValueError(
            f'envelope rejected {cell.get("cell_id", "cell")}: designed frontend peak '
            f'{peak:.6g} RPS exceeds {max_peak:.6g} RPS'
        )
    if evidence['worst_rho_peak'] > max_rho + 1e-12:
        raise ValueError(
            f'envelope rejected {cell.get("cell_id", "cell")}: rho_peak '
            f'{evidence["worst_rho_peak"]:.6g} for {worst_service} exceeds {max_rho:.6g}'
        )
    return evidence


def validator_only_order_compatible(registered, candidate):
    """Allow the frozen v6 campaign to adopt only the reviewed v6.1 validator fix.

    Acquisition inputs, execution order and plan must remain byte-identical.  The
    sole permitted difference is the controller file hash recorded by v6 before
    transport validation was corrected.  Fingerprinting the validator source keeps
    this exception one-way and prevents later controller edits from silently using it.
    """
    if (registered.get('protocol_version') != 'collection_v6'
            or candidate.get('protocol_version') != 'collection_v6'):
        return False
    current_validator = hashlib.sha256(
        inspect.getsource(validate_execution_artifacts).encode()
    ).hexdigest()
    if current_validator != VALIDATOR_V61_SHA256:
        return False
    old_hashes = registered.get('collection_code_sha256', {})
    new_hashes = candidate.get('collection_code_sha256', {})
    if old_hashes.get('run-profiling.py') != PRIOR_VALIDATOR_ONLY_RUNNER_SHA256:
        return False
    if any(old_hashes.get(name) != new_hashes.get(name) for name in
           ('locustfile.py', 'collect_metrics.py', 'profiling-plan.json')):
        return False
    stable_fields = ('plan_sha256', 'seed', 'max_concurrent', 'block_max_sec',
                     'protocol_version', 'executions')
    return all(registered.get(field) == candidate.get(field) for field in stable_fields)


def baseline_for_focus(plan, focus_service=None):
    base = dict(plan['configurations'][0])
    if focus_service is not None:
        for service, replicas in plan.get('focus_guard_replicas', {}).get(focus_service, {}).items():
            if service not in base or type(replicas) is not int or replicas < 1:
                raise ValueError('invalid focus guard replica configuration')
            base[service] = replicas
    if sum(base.values()) > plan['max_total_app_pods']:
        raise ValueError('focus baseline exceeds pod budget')
    return base


def schedule_for(plan, seed, repeat, arm, salt='', focus_service=None):
    if arm != 'calibrate':
        raise ValueError("digital-twin profiling only supports arm='calibrate'")
    base = baseline_for_focus(plan, focus_service)
    controls = plan['controlled_services']
    if len(plan['configurations']) != 1 or len(set(controls)) != len(controls) or not controls:
        raise ValueError('transition plan requires one baseline and unique controlled services')
    levels = plan['replica_levels']
    if (not levels or levels[0] != 1 or levels != list(range(1, levels[-1] + 1))
            or any(type(level) is not int or not 1 <= level <= 10 for level in levels)):
        raise ValueError('replica_levels must be contiguous integers starting at 1')
    nominal = plan['configurations'][0]
    if any(s not in nominal or nominal[s] != 1 or levels[-1] > plan['replica_limits'][s] for s in controls):
        raise ValueError('controlled service does not support the calibration replica levels')
    if any(type(plan['replica_limits'][s]) is not int or not 1 <= plan['replica_limits'][s] <= 10 for s in controls):
        raise ValueError('replica limits must be integers in 1..10')
    if plan['action_interval_sec'] < 60 or plan['warmup_sec'] < 180:
        raise ValueError('retain >=180s initial history and >=60s between interventions')
    configured_dwell = plan.get('scale_up_dwell_sec_by_service', {})
    if (any(s not in base for s in configured_dwell)
            or any(type(v) is not int or v < plan['action_interval_sec'] or v % 10
                   for v in configured_dwell.values())):
        raise ValueError('per-service scale-up dwell must name an application service, be >= action interval and align to 10s')
    # Inherited profiles may control a subset (for example smoke controls only
    # frontend); dwell overrides for services outside that subset are inert.
    dwell_by_service = {s: v for s, v in configured_dwell.items() if s in controls}
    if focus_service is not None and focus_service not in controls:
        raise ValueError('focus service must be one of controlled_services')
    order = [focus_service] if focus_service else list(controls)
    random.Random(f'{seed}:{repeat}:{arm}:{salt}:actions').shuffle(order)
    targets = []
    for service in order:
        dwell = dwell_by_service.get(service, plan['action_interval_sec'])
        targets.extend((dict(base, **{service: level}), dwell) for level in levels[1:])
        targets.append((dict(base), plan['recovery_dwell_sec']))
    # The legacy all-service schedule retains one joint probe. Study cells pass a
    # focus service and deliberately isolate it; otherwise 35 minutes divided by
    # five services leaves replica 2/3 structurally unidentifiable.
    if focus_service is None and len(order) >= 2:
        joint = order[:2]
        joint_level = levels[min(1, len(levels) - 1)]
        targets.extend([(dict(base, **{s: joint_level for s in joint}),
                         max(dwell_by_service.get(s, plan['action_interval_sec']) for s in joint)),
                        (dict(base), plan['recovery_dwell_sec'])])
    events = []
    at_sec = plan['warmup_sec']
    for target, dwell_sec in targets:
        events.append(dict(at_sec=at_sec, replicas=target))
        at_sec += dwell_sec
    if events[-1]['at_sec'] + plan['action_interval_sec'] >= plan['duration_sec']:
        raise ValueError('duration must retain a recovery interval after final action')
    if any(sum(k.values()) > plan['max_total_app_pods'] for k, _ in targets):
        raise ValueError('intervention exceeds pod budget')
    return events


def joint_schedule_for(plan, seed, repeat, salt=''):
    """Deterministic constrained random walk for validation/test interaction coverage."""
    base = dict(plan['configurations'][0])
    controls = list(plan['controlled_services'])
    rng = random.Random(f'{seed}:{repeat}:{salt}:joint-walk')
    current = {s: base[s] for s in controls}
    events = []
    at_sec = plan['warmup_sec']
    dwell = plan.get('joint_dwell_sec', 510)
    for _ in range(3):
        candidates = []
        for _attempt in range(256):
            proposal = {s: max(1, min(3, current[s] + rng.choice((-1, 0, 1)))) for s in controls}
            changed = sum(proposal[s] != current[s] for s in controls)
            target = dict(base, **proposal)
            if changed >= 2 and sum(target.values()) <= plan['max_total_app_pods']:
                candidates.append(target)
        if not candidates:
            raise ValueError('cannot construct joint schedule under pod budget')
        # Prefer a state that has not reused the same marginal vector.
        target = max(candidates, key=lambda k: (len({k[s] for s in controls}),
                                                sum(abs(k[s]-current[s]) for s in controls),
                                                rng.random()))
        events.append(dict(at_sec=at_sec, replicas=target, transition_mode='joint'))
        current = {s: target[s] for s in controls}
        at_sec += dwell
    events.append(dict(at_sec=at_sec, replicas=base, transition_mode='recovery'))
    if at_sec + plan['recovery_dwell_sec'] >= plan['duration_sec']:
        raise ValueError('duration must retain recovery after joint schedule')
    return events


def observe(kubectl, services, include_pod_inventory=False, max_total=17):
    data = json.loads(subprocess.check_output(kubectl + ['get', 'deployments', '-o', 'json'],
                                              text=True, timeout=15))
    by_name = {d['metadata']['name']: d for d in data['items']}
    inventory = None
    if include_pod_inventory:
        pods = json.loads(subprocess.check_output(
            kubectl + ['get', 'pods', '-o', 'json'], text=True, timeout=15
        ))
        replicasets = json.loads(subprocess.check_output(
            kubectl + ['get', 'replicasets', '-o', 'json'], text=True, timeout=15
        ))
        inventory = build_pilot_pod_inventory(pods, replicasets, max_total=max_total)
    observed = {}
    for service in services:
        deployment = by_name[service]
        status = deployment.get('status', {})
        ready = int(status.get('readyReplicas', 0))
        total = int(status.get('replicas', 0))
        physical = total
        pending = max(0, total - ready)
        terminating = 0
        if inventory is not None:
            physical = inventory['physical'][service]
            ready = inventory['ready'][service]
            pending = inventory['pending'][service]
            terminating = inventory['terminating'][service]
        observed[service] = dict(
            desired=int(deployment['spec']['replicas']),
            ready=ready,
            available=int(status.get('availableReplicas', 0)),
            total=total,
            physical=physical,
            pending=pending,
            terminating=terminating,
        )
    return observed


def confirm_remote_stopped(ssh, remote, process, abort=False):
    """Verify the recorded Linux process group; never equate SSH exit with remote exit."""
    script='''import json,os,pathlib,signal,time
p=pathlib.Path(MARKER)
if not p.exists(): raise RuntimeError('missing process identity; inspect remote host')
m=json.loads(p.read_text()); pg=int(m['pgid'])
def members():
    found=[]
    for entry in pathlib.Path('/proc').iterdir():
        if not entry.name.isdigit(): continue
        try:
            fields=(entry/'stat').read_text().split(') ',1)[1].split()
            if int(fields[2])==pg and fields[0]!='Z': found.append(entry.name)
        except (OSError,ValueError,IndexError): continue
    return found
live=members()
if live and ABORT:
    stat=pathlib.Path('/proc')/str(pg)/'stat'
    if not stat.exists() or stat.read_text().split(') ',1)[1].split()[19]!=m['start_ticks']:
        raise RuntimeError('group identity changed or leader missing; manual recovery required')
    os.killpg(pg,signal.SIGTERM)
for _ in range(20):
    if not members(): break
    time.sleep(.5)
if members() and ABORT:
    os.killpg(pg,signal.SIGKILL)
    time.sleep(1)
if members(): raise RuntimeError('remote process group still active')
print('REMOTE_STOP_CONFIRMED')
'''.replace('MARKER',repr(remote+'/process_identity.json')).replace('ABORT',repr(abort))
    result=command(ssh+[shlex.join(['python3','-c',script])])
    if result!='REMOTE_STOP_CONFIRMED': raise RuntimeError('remote stop not confirmed')
    if process is None:
        return
    try: process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.terminate()
        try: process.wait(timeout=5)
        except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)


def execute_capture(process, ssh, remote, kubectl, plan, profile, journal,
                    clock_measurement, health_check=None):
    """Run concurrently with the loadgen SSH process; return after collection ends.

    On controller failure stop issuing actions, retain journal, and let the bounded
    loadgen finish before the outer runner restores capacity. No cluster is launched here.
    """
    services = sorted(profile['replicas'])
    pilot_capture = profile.get('pilot_id') == PILOT_ID
    snapshot_services = services + ([PILOT_REDIS_SERVICE] if pilot_capture else [])
    observe_kwargs = dict(include_pod_inventory=pilot_capture,
                          max_total=plan.get('max_total_app_pods', 17))
    with Path(journal).open('x', encoding='utf-8', buffering=1) as stream:
        def emit(kind, **fields):
            stream.write(json.dumps(dict(kind=kind, epoch=time.time(), **fields)) + '\n')

        try:
            # This measurement is taken immediately before the loadgen process
            # is launched. Keeping the gate outside execute_capture prevents a
            # failed clock probe from starting an uncontrolled workload.
            clock_bound, skew, uncertainty = clock_measurement
            deadline = time.monotonic() + 90
            marker = None
            while marker is None:
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('loadgen did not publish a start marker')
                script = ("import json,pathlib; p=pathlib.Path(" + repr(remote + '/driver_started.json')
                          + "); print(json.dumps(json.loads(p.read_text()) if p.exists() else None))")
                result = subprocess.check_output(ssh + [shlex.join(['python3', '-c', script])],
                                                 text=True, timeout=15)
                marker = json.loads(result)
                if marker is None:
                    time.sleep(1)
            origin = float(marker['trace_start_epoch'])
            if marker['seed'] != profile['seed'] or marker['scenario'] != profile['scenario']:
                raise ValueError('driver start identity mismatch')
            emit('start', origin=origin, profile=profile, clock_error_bound_sec=clock_bound,
                 clock_offset_sec=skew, clock_uncertainty_sec=uncertainty)
            index = 0
            next_health=0
            while time.time() < origin + plan['duration_sec']:
                if process.poll() is not None:
                    raise RuntimeError('loadgen exited before scheduled duration')
                elapsed = time.time() - origin
                if index < len(profile['schedule']) and elapsed >= profile['schedule'][index]['at_sec']:
                    event = profile['schedule'][index]
                    if elapsed - event['at_sec'] > plan['max_action_lateness_sec']:
                        raise RuntimeError('missed action deadline')
                    before_state = observe(kubectl, services, **observe_kwargs)
                    emit('action_start', index=index, planned_sec=event['at_sec'],
                         target=event['replicas'], before=before_state)
                    commands=[]
                    for s in services:
                        if before_state[s]['desired'] != event['replicas'][s]:
                            started=time.time()
                            child=subprocess.Popen(kubectl + ['scale',f'deployment/{s}',
                                f'--replicas={event["replicas"][s]}'],stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,text=True)
                            commands.append((s,started,child))
                    for s,started,child in commands:
                        stdout,stderr=child.communicate(timeout=15)
                        if child.returncode:
                            raise RuntimeError(f'joint scale failed for {s}: {stderr.strip()}')
                        emit('command',index=index,service=s,desired=event['replicas'][s],
                             started_epoch=started,completed_epoch=time.time(),stdout=stdout.strip())
                    emit('action_end', index=index)
                    index += 1
                emit('snapshot', state=observe(kubectl, snapshot_services, **observe_kwargs))
                if health_check is not None and elapsed>=next_health:
                    emit('health',metrics=health_check())
                    next_health=elapsed+30
                time.sleep(plan['capacity_poll_sec'])
            if index != len(profile['schedule']):
                raise RuntimeError('not all interventions executed')
            emit('complete', actions=index)
        except BaseException as exc:
            emit('failure', error=repr(exc))
            # Outer finally stops and verifies the remote process group before restore.
            raise
    timeout = plan['drain_sec'] + plan['collection_timeout_sec']
    print(f'Intervention window complete; waiting up to {timeout}s for drain and telemetry export...',
          flush=True)
    deadline = time.monotonic() + timeout
    while process.poll() is None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout)
        try:
            process.wait(timeout=min(60, remaining))
        except subprocess.TimeoutExpired:
            print(f'  loadgen/collector still running; {max(0, int(remaining))}s timeout budget remains',
                  flush=True)
    return process.returncode


def validate_capture(root, profile, duration):
    rows = [json.loads(line) for line in (Path(root) / 'capacity_events.jsonl').read_text().splitlines()]
    if not rows or rows[0]['kind'] != 'start' or rows[-1]['kind'] != 'complete':
        raise ValueError('incomplete capacity journal')
    if rows[0]['profile'] != profile or any(r['kind'] == 'failure' for r in rows):
        raise ValueError('failed or mismatched capacity journal')
    times = [r['epoch'] for r in rows]
    if not all(math.isfinite(t) for t in times) or any(b < a for a, b in zip(times, times[1:])):
        raise ValueError('non-monotonic journal clock')
    origin = rows[0]['origin']
    if rows[-1]['epoch'] < origin + duration:
        raise ValueError('capacity capture ended early')
    starts = [r for r in rows if r['kind'] == 'action_start']
    ends = [r for r in rows if r['kind'] == 'action_end']
    expected = profile['schedule']
    if [r['index'] for r in starts] != list(range(len(expected))) or [r['index'] for r in ends] != list(range(len(expected))):
        raise ValueError('missing/duplicate capacity action')
    for start, end, event in zip(starts, ends, expected):
        if start['target'] != event['replicas'] or start['planned_sec'] != event['at_sec']:
            raise ValueError('executed action differs from planned intervention')
        if not 0 <= start['epoch']-origin-event['at_sec'] <= profile['max_action_lateness_sec']:
            raise ValueError('action outside timing tolerance')
        if end['epoch'] < start['epoch']:
            raise ValueError('action ended before it started')
        changed = {s for s,k in event['replicas'].items() if start['before'][s]['desired'] != k}
        commands = [r for r in rows if r['kind']=='command' and r['index']==start['index']]
        if {r['service'] for r in commands} != changed or len(commands) != len(changed):
            raise ValueError('missing/duplicate scale command')
        for command in commands:
            if (command['desired'] != event['replicas'][command['service']]
                    or not start['epoch'] <= command['started_epoch'] <= command['epoch'] <= end['epoch']):
                raise ValueError('command target/timing mismatch')
    snapshots = [r for r in rows if r['kind'] == 'snapshot']
    if not snapshots or snapshots[0]['epoch']-origin > 30:
        raise ValueError('missing initial capacity observation')
    gaps = [b['epoch']-a['epoch'] for a, b in zip(snapshots, snapshots[1:])]
    gaps.append(rows[-1]['epoch']-snapshots[-1]['epoch'])
    if max(gaps) > 30:
        raise ValueError('capacity capture gap exceeds 30s')
    services = set(profile['replicas'])
    if profile.get('pilot_id') == PILOT_ID:
        services.add(PILOT_REDIS_SERVICE)
    for snapshot in snapshots:
        if set(snapshot['state']) != services:
            raise ValueError('missing capacity service')
        for value in snapshot['state'].values():
            required_counts = ('desired', 'ready', 'available', 'total')
            if any(type(value[k]) is not int or value[k] < 0 for k in required_counts):
                raise ValueError('invalid capacity count')
            if (profile.get('pilot_id') != PILOT_ID and 'pending' in value
                    and (type(value['pending']) is not int
                         or value['pending'] != max(0, value['total']-value['ready']))):
                raise ValueError('invalid pending capacity count')
            if 'physical' in value and (
                    type(value['physical']) is not int or value['physical'] < value['ready']):
                raise ValueError('invalid physical capacity count')
            if profile.get('pilot_id') == PILOT_ID:
                if type(value.get('pending')) is not int or type(value.get('terminating')) is not int:
                    raise ValueError('pilot capacity observation lacks Pod lifecycle counts')
                if value['pending'] < 0 or value['terminating'] < 0:
                    raise ValueError('invalid pilot Pod lifecycle count')
    # Confirm each plateau was actually attained; a successful scale command alone is insufficient.
    plateaus = [(origin, profile['replicas'])] + [(e['epoch'], e['target']) for e in starts]
    for i, (begin, target) in enumerate(plateaus):
        end = plateaus[i+1][0] if i+1 < len(plateaus) else origin+duration
        if not any(begin <= r['epoch'] < end and all(
                r['state'][s]['desired'] == k and r['state'][s]['available'] == k
                for s,k in target.items()) for r in snapshots):
            changed = {s: k for s, k in target.items()
                       if i == 0 or plateaus[i-1][1].get(s) != k}
            raise ValueError(f'intervention plateau {i} never became available '
                             f'during {end-begin:.1f}s; changed targets={changed}')
    return rows


# ---- Plan resolution and dataset validation/export ----

SERVICES = tuple(sorted(("adservice", "cartservice", "checkoutservice", "currencyservice",
                        "emailservice", "frontend", "paymentservice", "productcatalogservice",
                        "recommendationservice", "shippingservice")))
PILOT_REDIS_SERVICE = 'redis-cart'
PILOT_TREATMENT_SERVICES = ('frontend',)
PILOT_COMPONENTS = frozenset((*SERVICES, PILOT_REDIS_SERVICE))
PILOT_ID = 'k3s-causal-pilot-v1'
PILOT_RECOVERY_STATES = (
    'CREATED', 'SNAPSHOTTED', 'PREFLIGHT_PASSED', 'MUTATING',
    'RESTORING', 'RESTORED_VERIFIED',
)
PILOT_RECOVERY_TRANSITIONS = {
    'CREATED': {'SNAPSHOTTED'},
    'SNAPSHOTTED': {'PREFLIGHT_PASSED'},
    'PREFLIGHT_PASSED': {'MUTATING'},
    'MUTATING': {'RESTORING'},
    'RESTORING': {'RESTORED_VERIFIED'},
}
PILOT_PROVENANCE_FIELDS = (
    'pilot_id', 'pair_id', 'independent_run_id', 'scenario', 'load_multiplier',
    'workload_seed', 'arrival_trace_hash', 'mix_id', 'randomized_order', 'period',
    'treatment_service', 'desired', 'ready', 'pending', 'terminating', 'node_placement',
    'stable_from', 'stable_to', 'valid_window_count', 'offered_rps', 'achieved_rps',
    'client_completed_requests', 'client_p95_ms', 'error_rate', 'censor_count',
    'pod_seconds', 'other_replicas_unchanged', 'HPA_ownership_verified',
    'source_hashes', 'configuration_hash', 'trace_definition_hashes',
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def atomic_json_write(path, payload):
    """Persist a recovery checkpoint before exposing the replacement file."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f'.{destination.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
    )
    encoded = json.dumps(payload, indent=2, sort_keys=True) + '\n'
    try:
        with temporary.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        if os.name != 'nt':
            directory_fd = os.open(str(destination.parent), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temporary.exists():
            temporary.unlink()


def _pilot_deployment_identity(item):
    metadata = item.get('metadata', {})
    spec = item.get('spec', {})
    status = item.get('status', {})
    name = metadata.get('name')
    if not name or not metadata.get('uid'):
        raise ValueError('pilot deployment identity is incomplete')
    replicas = spec.get('replicas')
    if type(replicas) is not int or replicas < 1:
        raise ValueError(f'invalid desired replicas for {name}')
    return {
        'name': name,
        'uid': metadata['uid'],
        'generation': metadata.get('generation'),
        'resourceVersion': metadata.get('resourceVersion'),
        'desired': replicas,
        'selector': copy.deepcopy(spec.get('selector', {})),
        'strategy': copy.deepcopy(spec.get('strategy', {})),
        'template_generation': metadata.get('generation'),
        'observed_generation': status.get('observedGeneration'),
        'ready': int(status.get('readyReplicas', 0)),
        'available': int(status.get('availableReplicas', 0)),
        'updated': int(status.get('updatedReplicas', 0)),
    }


def build_pilot_recovery_snapshot(
    deployments_payload, hpa_payload, pod_inventory, namespace, context, run_id,
    config_hash=None, trace_hash=None, observed_at=None,
):
    """Build the immutable pre-mutation identity and ownership snapshot."""
    if not namespace or not context or not run_id:
        raise ValueError('pilot snapshot requires namespace, context and run_id')
    items = deployments_payload.get('items', []) if isinstance(deployments_payload, dict) else None
    hpas = hpa_payload.get('items', []) if isinstance(hpa_payload, dict) else None
    if not isinstance(items, list) or not isinstance(hpas, list):
        raise ValueError('pilot snapshot requires Deployment and HPA lists')
    by_name = {}
    for item in items:
        identity = _pilot_deployment_identity(item)
        if identity['name'] in PILOT_COMPONENTS:
            if identity['name'] in by_name:
                raise ValueError(f'duplicate pilot Deployment: {identity["name"]}')
            by_name[identity['name']] = identity
    if set(by_name) != PILOT_COMPONENTS:
        missing = sorted(PILOT_COMPONENTS - set(by_name))
        raise ValueError(f'incomplete pilot Deployment inventory: {missing}')
    if by_name[PILOT_REDIS_SERVICE]['desired'] != 1:
        raise ValueError('pilot Redis desired replicas must remain 1')
    hpa_records = []
    targeting = []
    for item in hpas:
        metadata = item.get('metadata', {})
        spec = item.get('spec', {})
        name = metadata.get('name')
        uid = metadata.get('uid')
        target = spec.get('scaleTargetRef', {})
        if not name or not uid:
            raise ValueError('pilot HPA identity is incomplete')
        record = {
            'name': name, 'uid': uid,
            'resourceVersion': metadata.get('resourceVersion'),
            'generation': metadata.get('generation'),
            'scaleTargetRef': copy.deepcopy(target),
            'spec': copy.deepcopy(spec),
        }
        hpa_records.append(record)
        if target.get('kind') == 'Deployment' and target.get('name') in PILOT_COMPONENTS:
            targeting.append(name)
    if targeting:
        raise ValueError(f'HPA targets pilot Deployment(s): {sorted(targeting)}')
    scaling_actors = detect_pilot_scaling_actors(items)
    if scaling_actors:
        raise ValueError(f'other scaling actor detected: {sorted(scaling_actors)}')
    if not isinstance(pod_inventory, dict) or 'physical_total' not in pod_inventory:
        raise ValueError('pilot snapshot requires authoritative Pod inventory')
    snapshot = {
        'schema': 'k3s-pilot-recovery-v1',
        'run_id': run_id,
        'namespace': namespace,
        'context': context,
        'observed_at': time.time() if observed_at is None else observed_at,
        'deployments': by_name,
        'hpas': hpa_records,
        'hpa_hash': digest(_pilot_hpa_semantic_records(hpa_records)),
        'scaling_actors': sorted(scaling_actors),
        'pod_inventory': copy.deepcopy(pod_inventory),
        'config_hash': config_hash,
        'trace_hash': trace_hash,
    }
    snapshot['snapshot_hash'] = digest(snapshot)
    return snapshot


def detect_pilot_scaling_actors(deployments):
    """Detect known external replica writers from Deployment managed fields."""
    allowed = {
        'kube-controller-manager', 'deployment-controller', 'replicaset-controller',
        'horizontal-pod-autoscaler', 'k3s',
    }
    actor_markers = ('autoscal', 'keda', 'operator', 'scaler', 'hpa')
    actors = set()
    for item in deployments:
        if item.get('metadata', {}).get('name') not in PILOT_COMPONENTS:
            continue
        for field in item.get('metadata', {}).get('managedFields', []):
            manager = str(field.get('manager', '')).lower()
            fields = json.dumps(field.get('fieldsV1', {}), sort_keys=True).lower()
            if ('f:replicas' not in fields or not manager
                    or manager in allowed):
                continue
            if any(marker in manager for marker in actor_markers):
                actors.add(manager)
    return actors


def _pilot_hpa_records(hpa_payload):
    items = hpa_payload.get('items', []) if isinstance(hpa_payload, dict) else []
    records = []
    for item in items:
        metadata = item.get('metadata', {})
        records.append({
            'name': metadata.get('name'), 'uid': metadata.get('uid'),
            'resourceVersion': metadata.get('resourceVersion'),
            'generation': metadata.get('generation'),
            'scaleTargetRef': copy.deepcopy(item.get('spec', {}).get('scaleTargetRef', {})),
            'spec': copy.deepcopy(item.get('spec', {})),
        })
    return records


def _pilot_hpa_semantic_records(records):
    """Exclude status-only resourceVersion churn from ownership comparisons."""
    return sorted([
        {key: value for key, value in record.items() if key != 'resourceVersion'}
        for record in records
    ], key=lambda record: (record.get('name') or '', record.get('uid') or ''))


def validate_pilot_restore_guard(snapshot, live, owned_targets=None, max_total=17):
    """Reject stale identities or external changes before a guarded scale write."""
    if live.get('ownership_ok') is not True:
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: ownership guard failed')
    if live.get('namespace') is not None and live['namespace'] != snapshot['namespace']:
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: namespace changed')
    if live.get('context') is not None and live['context'] != snapshot['context']:
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: Kubernetes context changed')
    deployments = live.get('deployments', {})
    if isinstance(deployments, dict) and 'items' in deployments:
        deployments = {
            item.get('metadata', {}).get('name'): item for item in deployments['items']
        }
    if not isinstance(deployments, dict):
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: deployment inventory unavailable')
    owned_targets = owned_targets or {}
    for name, original in snapshot['deployments'].items():
        item = deployments.get(name)
        if item is None:
            raise RuntimeError(f'MANUAL_RECOVERY_REQUIRED: missing Deployment {name}')
        live_identity = _pilot_deployment_identity(item)
        if live_identity['uid'] != original['uid']:
            raise RuntimeError(f'MANUAL_RECOVERY_REQUIRED: Deployment UID changed: {name}')
        allowed = {original['desired']}
        if name in owned_targets:
            registered = owned_targets[name]
            registered = registered if isinstance(registered, (list, tuple, set)) else [registered]
            if any(type(value) is not int or value < 1 for value in registered):
                raise RuntimeError(f'MANUAL_RECOVERY_REQUIRED: invalid registered target: {name}')
            allowed.update(registered)
        if live_identity['desired'] not in allowed:
            raise RuntimeError(f'MANUAL_RECOVERY_REQUIRED: external replica change: {name}')
        if not live_identity['resourceVersion']:
            raise RuntimeError(f'MANUAL_RECOVERY_REQUIRED: missing resourceVersion: {name}')
    if digest(_pilot_hpa_semantic_records(_pilot_hpa_records(
            live.get('hpas', {})))) != snapshot['hpa_hash']:
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: HPA state changed')
    inventory = live.get('pod_inventory', {})
    if int(inventory.get('physical_total', max_total + 1)) > max_total:
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: physical Pod budget exceeded')
    return {
        name: {
            'uid': original['uid'],
            'resourceVersion': deployments[name]['metadata']['resourceVersion'],
            'desired': original['desired'],
        }
        for name, original in snapshot['deployments'].items()
    }


def guarded_scale_command(kubectl, service, replicas, guard):
    """Build a scale-subresource command bound to the observed identity/version."""
    if not guard or not guard.get('uid') or not guard.get('resourceVersion'):
        raise RuntimeError('MANUAL_RECOVERY_REQUIRED: incomplete scale guard')
    if service not in PILOT_COMPONENTS or type(replicas) is not int or replicas < 1:
        raise ValueError('invalid guarded scale target')
    return list(kubectl) + [
        'scale', f'deployment/{service}', f'--replicas={replicas}',
        f'--resource-version={guard["resourceVersion"]}',
    ]


class PilotRecoveryStore:
    """Atomic, exclusive, resume-safe recovery checkpoint store."""

    def __init__(self, root, run_id, owner_token=None):
        self.root = Path(root)
        self.run_id = run_id
        self.owner_token = owner_token or uuid.uuid4().hex
        self.path = self.root / f'{run_id}.json'
        self.lock = self.root / f'.{run_id}.lock'

    def _read(self):
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError as exc:
            raise RuntimeError(f'missing recovery checkpoint: {self.run_id}') from exc
        except (json.JSONDecodeError, OSError) as exc:
            raise RuntimeError(f'corrupted recovery checkpoint: {self.run_id}') from exc
        if payload.get('run_id') != self.run_id or payload.get('state') not in PILOT_RECOVERY_STATES:
            raise RuntimeError('invalid recovery checkpoint identity or state')
        return payload

    def create(self, namespace, context, metadata=None):
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            self.lock.mkdir()
        except FileExistsError as exc:
            raise RuntimeError('recovery run already owned') from exc
        payload = {
            'schema': 'k3s-pilot-recovery-v1', 'run_id': self.run_id,
            'owner_token': self.owner_token, 'namespace': namespace,
            'context': context, 'state': 'CREATED',
            'created_at': time.time(), 'metadata': metadata or {},
        }
        try:
            if self.path.exists():
                raise RuntimeError('recovery checkpoint already exists')
            atomic_json_write(self.path, payload)
            atomic_json_write(self.lock / 'owner.json', {
                'run_id': self.run_id, 'owner_token': self.owner_token,
                'owner_pid': os.getpid(), 'created_at': payload['created_at'],
            })
        except BaseException:
            if self.lock.exists():
                shutil.rmtree(self.lock)
            raise
        return payload

    def assert_owner(self, payload=None):
        payload = self._read() if payload is None else payload
        if payload.get('owner_token') != self.owner_token:
            raise RuntimeError('recovery run is owned by another operator')
        return payload

    def transition(self, expected, target, **fields):
        payload = self.assert_owner()
        if payload['state'] != expected or target not in PILOT_RECOVERY_TRANSITIONS.get(expected, set()):
            raise RuntimeError(f'invalid recovery transition {payload["state"]} -> {target}')
        payload.update(fields)
        payload['state'] = target
        payload['updated_at'] = time.time()
        atomic_json_write(self.path, payload)
        return payload

    def load(self):
        return self._read()

    def snapshot(self, snapshot):
        return self.transition('CREATED', 'SNAPSHOTTED', snapshot=snapshot)

    def preflight_passed(self, live_guard_hash):
        return self.transition('SNAPSHOTTED', 'PREFLIGHT_PASSED',
                               preflight_guard_hash=live_guard_hash)

    def begin_mutation(self, live_guard, mutation_targets=None):
        if not callable(live_guard) or not live_guard():
            raise RuntimeError('pilot mutation guard failed')
        return self.transition('PREFLIGHT_PASSED', 'MUTATING',
                               mutation_started_at=time.time(),
                               mutation_targets=mutation_targets or {})

    def take_over(self, process_terminated, metadata=None):
        """Transfer ownership only with explicit proof that the old process died."""
        payload = self._read()
        if payload['state'] not in ('MUTATING', 'RESTORING'):
            raise RuntimeError(f'run is not recoverable: {payload["state"]}')
        if not self.lock.exists():
            raise RuntimeError('MANUAL_RECOVERY_REQUIRED: recovery lock is missing')
        if not callable(process_terminated) or process_terminated(payload) is not True:
            raise RuntimeError('MANUAL_RECOVERY_REQUIRED: previous owner liveness is uncertain')
        old_token = payload.get('owner_token')
        if self.owner_token == old_token:
            raise RuntimeError('takeover requires a distinct owner token')
        payload.update({
            'previous_owner_token': old_token,
            'owner_token': self.owner_token,
            'owner_epoch': int(payload.get('owner_epoch', 0)) + 1,
            'takeover_at': time.time(),
            'takeover_metadata': metadata or {},
        })
        atomic_json_write(self.path, payload)
        atomic_json_write(self.lock / 'owner.json', {
            'run_id': self.run_id, 'owner_token': self.owner_token,
            'owner_epoch': payload['owner_epoch'], 'takeover_at': payload['takeover_at'],
        })
        return payload

    def begin_restore(self):
        payload = self.assert_owner()
        if payload['state'] == 'RESTORING':
            return payload
        return self.transition('MUTATING', 'RESTORING',
                               restore_started_at=time.time())


def verify_pilot_restore(snapshot, deployments_payload, hpa_payload, pod_inventory,
                         stable_from, now=None, stable_ready_sec=120, max_total=17,
                         observed_at=None, minimum_observation_epoch=None,
                         ready_observations=None, poll_interval_sec=5,
                         max_observation_gap_sec=None):
    """Verify fresh cluster state with a continuous, bounded READY interval.

    The collector polls capacity every ``poll_interval_sec``. Two missed polls
    invalidate continuity; elapsed wall time alone cannot establish stability.
    """
    now = time.time() if now is None else now
    if observed_at is None:
        raise ValueError('restore verification requires a fresh observation timestamp')
    if minimum_observation_epoch is not None and observed_at <= minimum_observation_epoch:
        raise ValueError('restore verification observation is stale')
    if not isinstance(ready_observations, list) or len(ready_observations) < 2:
        raise ValueError('restore verification requires repeated READY observations')
    if poll_interval_sec <= 0:
        raise ValueError('restore polling interval must be positive')
    max_gap = (2 * float(poll_interval_sec) if max_observation_gap_sec is None
               else float(max_observation_gap_sec))
    if max_gap <= 0:
        raise ValueError('restore observation gap must be positive')
    try:
        normalized = [
            dict(item, observed_at=float(item['observed_at']))
            for item in ready_observations
        ]
    except (KeyError, TypeError, ValueError):
        raise ValueError('restore READY observations have invalid timestamps') from None
    observation_times = [item['observed_at'] for item in normalized]
    if any(b <= a for a, b in zip(observation_times, observation_times[1:])):
        raise ValueError('restore READY observations are not ordered')
    if normalized[-1]['observed_at'] != float(observed_at):
        raise ValueError('restore verification does not use the freshest observation')
    stable_start = None
    stable_end = None
    previous = None
    for item in normalized:
        valid = (
            item.get('ready') is True
            and item.get('health_ok') is True
            and item.get('state_valid') is True
            and int(item.get('pending', 0)) == 0
            and int(item.get('terminating', 0)) == 0
            and item.get('unexpected_replicas') is not True
        )
        if (previous is None or item['observed_at'] - previous > max_gap or not valid):
            stable_start = item['observed_at'] if valid else None
        if valid and stable_start is not None:
            stable_end = item['observed_at']
        else:
            stable_end = None
        previous = item['observed_at']
    if stable_start is None or stable_end is None or stable_end - stable_start < stable_ready_sec:
        raise ValueError('pilot restore has no continuous stable READY interval')
    if stable_start < float(stable_from):
        stable_start = float(stable_from)
    if stable_end - stable_start < stable_ready_sec:
        raise ValueError('pilot restore stable interval began before restore boundary')
    items = deployments_payload.get('items', []) if isinstance(deployments_payload, dict) else []
    current = {item.get('metadata', {}).get('name'): item for item in items}
    for name, original in snapshot['deployments'].items():
        if name not in current:
            raise ValueError(f'restored Deployment missing: {name}')
        live = _pilot_deployment_identity(current[name])
        if live['uid'] != original['uid']:
            raise ValueError(f'Deployment UID changed: {name}')
        if live['desired'] != original['desired'] or live['available'] < original['desired']:
            raise ValueError(f'Deployment restore not healthy: {name}')
        if live['observed_generation'] is not None and live['generation'] is not None:
            if live['observed_generation'] < live['generation']:
                raise ValueError(f'Deployment rollout incomplete: {name}')
    hpas = hpa_payload.get('items', []) if isinstance(hpa_payload, dict) else []
    current_hpa_records = []
    for item in hpas:
        metadata = item.get('metadata', {})
        current_hpa_records.append({
            'name': metadata.get('name'), 'uid': metadata.get('uid'),
            'resourceVersion': metadata.get('resourceVersion'),
            'generation': metadata.get('generation'),
            'scaleTargetRef': copy.deepcopy(item.get('spec', {}).get('scaleTargetRef', {})),
            'spec': copy.deepcopy(item.get('spec', {})),
        })
    if digest(_pilot_hpa_semantic_records(current_hpa_records)) != snapshot['hpa_hash']:
        raise ValueError('HPA state changed during pilot')
    if int(pod_inventory.get('physical_total', max_total + 1)) > max_total:
        raise ValueError('restored physical Pod inventory exceeds budget')
    if sum(pod_inventory.get('pending', {}).values()) or sum(pod_inventory.get('terminating', {}).values()):
        raise ValueError('restored Pod inventory still has pending or terminating Pods')
    return {
        'verified': True, 'status': 'RESTORED_VERIFIED',
        'stable_ready_sec': stable_end - stable_start,
        'physical_total': int(pod_inventory['physical_total']),
        'hpa_hash': snapshot['hpa_hash'],
        'verified_at': now,
        'observation_at': observed_at,
        'authoritative': True,
        'ready_observations': ready_observations,
    }


def fresh_restore_ready_observations(snapshot, live, history):
    """Append the authoritative post-restore inspect used by verification."""
    if not isinstance(history, list) or not history:
        raise ValueError('restore has no READY history')
    observed_at = float(live.get('observed_at', 0))
    if observed_at <= float(history[-1]['observed_at']):
        raise ValueError('restore final observation is not fresh')
    deployments = live.get('deployments', {})
    items = deployments.get('items', []) if isinstance(deployments, dict) else []
    current = {item.get('metadata', {}).get('name'): item for item in items}
    inventory = live.get('pod_inventory', {})
    state_valid = live.get('ownership_ok') is True and all(
        name in current
        and _pilot_deployment_identity(current[name])['uid'] == original['uid']
        and _pilot_deployment_identity(current[name])['desired'] == original['desired']
        and _pilot_deployment_identity(current[name])['ready'] >= original['desired']
        and _pilot_deployment_identity(current[name])['available'] >= original['desired']
        for name, original in snapshot['deployments'].items()
    )
    pending = sum(inventory.get('pending', {}).values())
    terminating = sum(inventory.get('terminating', {}).values())
    result = list(history)
    result.append({
        'observed_at': observed_at, 'ready': state_valid, 'health_ok': state_valid,
        'state_valid': state_valid, 'pending': pending, 'terminating': terminating,
        'unexpected_replicas': not state_valid,
    })
    return result


def recover_pilot_run(store, inspect_live, apply_scale, verify, authorize=False, dry_run=True):
    """Recover an interrupted run; never resumes workload execution."""
    payload = store.load()
    store.assert_owner(payload)
    if payload['state'] not in ('MUTATING', 'RESTORING'):
        raise RuntimeError(f'run is not interrupted: {payload["state"]}')
    if not callable(inspect_live) or not callable(apply_scale) or not callable(verify):
        raise ValueError('recovery requires live inspection, guarded scale and verification callbacks')
    live = inspect_live(payload)
    if not isinstance(live, dict) or live.get('ownership_ok') is not True:
        return {'status': 'MANUAL_RECOVERY_REQUIRED', 'reason': 'ownership or live identity conflict'}
    if dry_run:
        try:
            validate_pilot_restore_guard(
                payload['snapshot'], live, payload.get('mutation_targets', {})
            )
        except (RuntimeError, ValueError, KeyError) as exc:
            return {'status': 'MANUAL_RECOVERY_REQUIRED', 'reason': str(exc)}
        return {'status': 'DRY_RUN_RESTORE_READY', 'run_id': store.run_id,
                'desired': payload['snapshot']['deployments'],
                'observation_at': live.get('observed_at')}
    if not authorize:
        raise PermissionError('live restore requires explicit operator authorization')
    store.begin_restore()
    try:
        store.assert_owner()
        guarded = validate_pilot_restore_guard(
            payload['snapshot'], live, payload.get('mutation_targets', {})
        )
        apply_scale(payload['snapshot']['deployments'], guarded)
        fresh = inspect_live(payload)
        restore_started_at = store.load().get('restore_started_at', 0)
        if not fresh.get('observed_at') or fresh['observed_at'] <= restore_started_at:
            raise RuntimeError('restore verification observation is stale')
        if (fresh.get('authoritative') is not True
                or not isinstance(fresh.get('ready_observations'), list)
                or len(fresh['ready_observations']) < 2):
            raise RuntimeError('restore verification lacks authoritative READY observations')
        try:
            freshest_ready_at = float(fresh['ready_observations'][-1]['observed_at'])
            fresh_observed_at = float(fresh['observed_at'])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError('restore verification has invalid READY observation timestamp') from None
        if freshest_ready_at != fresh_observed_at:
            try:
                fresh = dict(fresh)
                fresh['ready_observations'] = fresh_restore_ready_observations(
                    payload['snapshot'], fresh, fresh['ready_observations']
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(
                    f'restore verification cannot append fresh READY observation: {exc}'
                ) from exc
        store.assert_owner()
        result = verify(payload['snapshot'], fresh)
        if (not isinstance(result, dict) or result.get('verified') is not True
                or result.get('authoritative') is not True
                or result.get('observation_at') != fresh['observed_at']):
            raise RuntimeError('restore verification did not pass')
        store.assert_owner()
        store.transition('RESTORING', 'RESTORED_VERIFIED', verification=result)
        return result
    except BaseException as exc:
        return {'status': 'MANUAL_RECOVERY_REQUIRED', 'reason': repr(exc)}


def pilot_budget(plan, desired, actual=None):
    """Validate the new-pilot budget, including the fixed Redis pod.

    Desired replicas and observed physical pods are separate gates: a rollout
    may temporarily exceed the desired budget, but that surplus is never
    silently accepted as a valid treatment window.
    """
    expected = set(SERVICES)
    if set(desired) != expected or any(type(v) is not int or v < 1 for v in desired.values()):
        raise ValueError('new_pilot desired state must specify every stateless service exactly once')
    if desired.get('redis-cart', 1) != 1:
        raise ValueError('new_pilot Redis must remain fixed at one pod')
    desired_total = sum(desired.values()) + 1
    if desired_total > plan['max_total_app_pods']:
        raise ValueError(f'new_pilot desired budget exceeded: {desired_total} > {plan["max_total_app_pods"]}')
    result = dict(redis=1, desired_total=desired_total, budget=plan['max_total_app_pods'])
    if actual is not None:
        required = ('ready', 'pending', 'terminating', 'physical')
        expected_services = set(SERVICES) | {PILOT_REDIS_SERVICE}
        if any(set(actual.get(key, {})) != expected_services for key in required):
            raise ValueError('new_pilot actual state contains unidentified services')
        values = {key: actual[key] for key in required}
        if any(type(value) is not int or value < 0 for group in values.values()
               for value in group.values()):
            raise ValueError('new_pilot actual state contains invalid pod counts')
        physical_total = sum(values['physical'].values())
        result.update(
            ready_total=sum(values['ready'].values()),
            pending_total=sum(values['pending'].values()),
            terminating_total=sum(values['terminating'].values()),
            physical_total=physical_total,
            actual_budget_valid=physical_total <= plan['max_total_app_pods'],
        )
        if not result['actual_budget_valid']:
            raise ValueError(f'new_pilot physical budget exceeded: {physical_total} > {plan["max_total_app_pods"]}')
    return result


def build_pilot_pod_inventory(pods_payload, replicasets_payload, max_total=17, observed_at=None):
    """Resolve the complete Online Boutique Pod inventory from Kubernetes API objects."""
    pods = pods_payload.get('items', []) if isinstance(pods_payload, dict) else None
    replicasets = replicasets_payload.get('items', []) if isinstance(replicasets_payload, dict) else None
    if not isinstance(pods, list) or not isinstance(replicasets, list):
        raise ValueError('new_pilot Pod inventory requires Kubernetes Pod and ReplicaSet lists')

    referenced_rs_names = {
        owner.get('name')
        for pod in pods
        for owner in pod.get('metadata', {}).get('ownerReferences', [])
        if owner.get('kind') == 'ReplicaSet'
    }
    rs_services = {}
    for replica_set in replicasets:
        metadata = replica_set.get('metadata', {})
        name = metadata.get('name')
        if not name:
            raise ValueError('new_pilot ReplicaSet is missing metadata.name')
        if name not in referenced_rs_names:
            continue
        owners = [
            owner for owner in metadata.get('ownerReferences', [])
            if owner.get('controller') is True or len(metadata.get('ownerReferences', [])) == 1
        ]
        deployment_owners = [
            owner.get('name') for owner in owners if owner.get('kind') == 'Deployment'
        ]
        if len(deployment_owners) != 1 or deployment_owners[0] not in PILOT_COMPONENTS:
            raise ValueError(f'new_pilot ReplicaSet ownership is ambiguous: {name}')
        rs_services[name] = deployment_owners[0]

    counts = {key: {service: 0 for service in PILOT_COMPONENTS}
              for key in ('ready', 'pending', 'terminating', 'physical')}
    records = []
    seen_uids = set()
    placement = {service: [] for service in PILOT_COMPONENTS}

    for pod in pods:
        metadata = pod.get('metadata', {})
        uid = metadata.get('uid')
        name = metadata.get('name')
        if not uid or not name or uid in seen_uids:
            raise ValueError(f'new_pilot Pod identity is missing or duplicated: {name or uid}')
        seen_uids.add(uid)
        labels = metadata.get('labels', {})
        label_services = {
            labels.get('app'),
            labels.get('app.kubernetes.io/name'),
            labels.get('app.kubernetes.io/component'),
        } & PILOT_COMPONENTS
        owner_refs = metadata.get('ownerReferences', [])
        controllers = [
            owner for owner in owner_refs
            if owner.get('controller') is True or len(owner_refs) == 1
        ]
        owner_services = set()
        for owner in controllers:
            if owner.get('kind') == 'ReplicaSet':
                service = rs_services.get(owner.get('name'))
                if service is None:
                    raise ValueError(f'new_pilot Pod references unknown ReplicaSet: {name}')
                owner_services.add(service)
            elif owner.get('kind') == 'Deployment' and owner.get('name') in PILOT_COMPONENTS:
                owner_services.add(owner['name'])
        candidates = label_services | owner_services
        if len(candidates) != 1:
            raise ValueError(f'new_pilot Pod ownership is ambiguous: {name}')
        service = next(iter(candidates))
        if label_services and owner_services and label_services != owner_services:
            raise ValueError(f'new_pilot Pod label/owner mismatch: {name}')

        status = pod.get('status', {})
        phase = status.get('phase')
        deletion_timestamp = metadata.get('deletionTimestamp')
        container_statuses = status.get('containerStatuses', [])
        ready_condition = any(
            condition.get('type') == 'Ready' and condition.get('status') == 'True'
            for condition in status.get('conditions', [])
        )
        containers_ready = bool(container_statuses) and all(
            item.get('ready') is True for item in container_statuses
        )
        ready = phase == 'Running' and ready_condition and containers_ready and not deletion_timestamp
        terminating = bool(deletion_timestamp)
        pending = not ready and not terminating
        node_name = pod.get('spec', {}).get('nodeName')
        if ready and not node_name:
            raise ValueError(f'new_pilot Ready Pod has no nodeName: {name}')

        counts['physical'][service] += 1
        if ready:
            counts['ready'][service] += 1
        if pending:
            counts['pending'][service] += 1
        if terminating:
            counts['terminating'][service] += 1
        placement[service].append(node_name or '')
        records.append({
            'uid': uid, 'name': name, 'service': service, 'node_name': node_name or '',
            'phase': phase, 'ready': ready, 'pending': pending,
            'terminating': terminating, 'deletion_timestamp': deletion_timestamp,
            'owner_references': owner_refs,
        })

    physical_total = sum(counts['physical'].values())
    if physical_total > max_total:
        raise ValueError(f'new_pilot physical budget exceeded: {physical_total} > {max_total}')
    return {
        **counts,
        'physical_total': physical_total,
        'pods': records,
        'node_placement': placement,
        'node_placement_verified': all(
            record['node_name'] for record in records if record['ready']
        ),
        'observed_at': observed_at,
    }


def new_pilot_pairs(plan):
    """Create deterministic AB/BA pair metadata without touching a cluster."""
    seeds = plan['pilot_seeds']
    if len(seeds) < plan['minimum_pairs']:
        raise ValueError('new_pilot needs unique seeds for every independent pair')
    pairs = []
    for load_multiplier in plan['load_multipliers']:
        load_tag = str(load_multiplier).replace('.', 'p')
        for service in plan['treatment_services']:
            assignments = ['A', 'B'] * (plan['minimum_pairs'] // 2)
            if len(assignments) != plan['minimum_pairs']:
                raise ValueError('new_pilot minimum_pairs must be even for balanced AB/BA')
            random.Random(f'{plan["pilot_id"]}:{service}:{load_multiplier}:assignment').shuffle(assignments)
            for index in range(plan['minimum_pairs']):
                first = assignments[index]
                second = 'B' if first == 'A' else 'A'
                trace_hash = planned_trace_identity(
                    plan['scenarios'][0], load_multiplier, plan['duration_sec'], seeds[index]
                )
                pairs.append(dict(
                    pilot_id=plan['pilot_id'],
                    pair_id=f'{service}-{load_tag}-pair-{index + 1:02d}',
                    independent_run_id=f'{service}-{load_tag}-ind-{index + 1:02d}',
                    scenario=plan['scenarios'][0], treatment_service=service,
                    load_multiplier=load_multiplier,
                    randomized_order=[first, second], workload_seed=seeds[index],
                    arrival_trace_hash=trace_hash,
                    configuration_hash=pilot_configuration_hash(
                        plan, plan['scenarios'][0], load_multiplier, seeds[index]
                    ),
                    phase_timing={
                        key: plan[key] for key in (
                            'warmup_sec', 'stable_ready_sec', 'valid_window_count',
                            'window_sec', 'washout_sec', 'recovery_sec'
                        )
                    },
                    treatment_levels={'A': 1, 'B': 2},
                    trace_replay='canonical_arrival_models.build_trace',
                    trace_definition_hashes=trace_definition_hashes(),
                    placebo=False,
                ))
        for index in range(plan['minimum_pairs']):
            trace_hash = planned_trace_identity(
                plan['scenarios'][0], load_multiplier, plan['duration_sec'], seeds[index]
            )
            pairs.append(dict(
                pilot_id=plan['pilot_id'], pair_id=f'aa-{load_tag}-pair-{index + 1:02d}',
                independent_run_id=f'aa-{load_tag}-ind-{index + 1:02d}',
                scenario=plan['scenarios'][0], treatment_service=None,
                load_multiplier=load_multiplier,
                randomized_order=['A', 'A'], workload_seed=seeds[index], placebo=True,
                arrival_trace_hash=trace_hash,
                configuration_hash=pilot_configuration_hash(
                    plan, plan['scenarios'][0], load_multiplier, seeds[index]
                ),
                phase_timing={
                    key: plan[key] for key in (
                        'warmup_sec', 'stable_ready_sec', 'valid_window_count',
                        'window_sec', 'washout_sec', 'recovery_sec'
                    )
                },
                treatment_levels={'A': 1, 'B': 1},
                trace_replay='canonical_arrival_models.build_trace',
                trace_definition_hashes=trace_definition_hashes(),
            ))
    return pairs


def new_pilot_plan(plan):
    """Return a dry-run-only causal protocol with explicit timing estimates."""
    if plan.get('mode') != 'new_pilot':
        raise ValueError('not a new_pilot plan')
    if plan.get('pilot_id') != PILOT_ID:
        raise ValueError('unexpected new_pilot identifier')
    if plan.get('max_total_app_pods') != 17:
        raise ValueError('new_pilot budget must remain 17 including redis-cart')
    if plan.get('window_sec') != 30 or plan.get('stable_ready_sec') != 120:
        raise ValueError('new_pilot gate contract requires 30s windows and 120s READY stability')
    if plan.get('valid_window_count') < 15 or plan.get('minimum_pairs') < 4:
        raise ValueError('new_pilot gate minimums were weakened')
    if plan.get('scenarios') != ['mmpp']:
        raise ValueError('new_pilot diagnostic is exactly frontend x MMPP')
    if plan.get('load_multipliers') != [0.5]:
        raise ValueError('new_pilot load grid must be exactly MMPP x0.5')
    if plan.get('treatment_services') != list(PILOT_TREATMENT_SERVICES):
        raise ValueError('new_pilot treatment must be frontend only')
    if not plan.get('trace_replay_supported', False):
        raise ValueError('new_pilot requires exact canonical trace replay support')
    base = dict(plan['configurations'][0])
    pilot_budget(plan, base)
    states = []
    for frontend in (1, 2):
        state = dict(base, frontend=frontend)
        pilot_budget(plan, state)
        states.append(state)
    pairs = new_pilot_pairs(plan)
    if sum(p['randomized_order'] == ['A', 'B'] for p in pairs if not p['placebo']) == 0:
        raise ValueError('new_pilot randomization produced no AB assignment')
    if sum(p['randomized_order'] == ['B', 'A'] for p in pairs if not p['placebo']) == 0:
        raise ValueError('new_pilot randomization produced no BA assignment')
    phase_sec = plan['stable_ready_sec'] + plan['valid_window_count'] * plan['window_sec']
    # The actual adapter replays TWO complete duration_sec workloads, not just
    # valid measurement windows. The fourth READY interval is the restore gate;
    # recovery_sec is enforced during restore when longer than stable_ready_sec.
    restore_ready_sec = max(plan['stable_ready_sec'], plan['recovery_sec'])
    pair_minimum_sec = (2 * plan['duration_sec'] + 3 * plan['stable_ready_sec']
                        + restore_ready_sec + plan['washout_sec'])
    # Draining is bounded separately from time spent exporting/SSH/validation.
    # This is a lower-bound planning value, NOT a guaranteed finish estimate.
    pair_estimate = pair_minimum_sec + 2 * plan['drain_sec']
    return dict(
        pilot_id=plan['pilot_id'], budget_scope='all 10 stateless services + redis-cart',
        budget=plan['max_total_app_pods'], states=states, pairs=pairs,
        phase_sec=phase_sec,
        minimum_pair_duration_sec_excluding_drain=pair_minimum_sec,
        estimated_pair_duration_sec=pair_estimate,
        estimated_total_duration_sec=pair_estimate * len(pairs),
        timing_interpretation=('estimated_pair_duration_sec is a lower-bound plan '
                               'including drain but excluding remote export, SSH, '
                               'rollout overhead and retries'),
        execution_default='dry-run',
        source_hashes={
            'collection': collection_lock_hashes(plan.get('_path')),
            'trace_definitions': trace_definition_hashes(),
        },
    )


def validate_pilot_pair_evidence(record):
    """Reject hand-authored or incomplete evidence before v9 validation."""
    missing = [field for field in PILOT_PROVENANCE_FIELDS if field not in record]
    if missing:
        raise ValueError(f'new_pilot evidence missing fields: {missing}')
    if record['pilot_id'] != PILOT_ID or record['scenario'] != 'mmpp':
        raise ValueError('new_pilot evidence identity mismatch')
    if record.get('placebo', False):
        raise ValueError('A/A placebo cannot be promoted to treatment evidence')
    if record['randomized_order'] not in (['A', 'B'], ['B', 'A']):
        raise ValueError('treatment evidence must have AB or BA assignment')
    if (record.get('scenario') != 'mmpp' or float(record.get('load_multiplier', -1)) != 0.5
            or not isinstance(record.get('arrival_trace_hash'), str)
            or len(record['arrival_trace_hash']) != 64
            or not isinstance(record.get('configuration_hash'), str)
            or len(record['configuration_hash']) != 64):
        raise ValueError('new_pilot evidence has invalid workload or trace identity')
    if record['valid_window_count'] < 15 or record['stable_to'] - record['stable_from'] < 120:
        raise ValueError('new_pilot evidence does not meet stable/window minimums')
    if record['censor_count'] != 0 or record['client_completed_requests'] < 100:
        raise ValueError('new_pilot evidence is censored or below request minimum')
    if record['HPA_ownership_verified'] is not True or record['other_replicas_unchanged'] is not True:
        raise ValueError('new_pilot ownership/isolated-treatment evidence is not verified')
    for key in ('desired', 'ready', 'pending', 'terminating'):
        if not isinstance(record[key], dict):
            raise ValueError(f'new_pilot {key} must come from capacity records')
    return True


def validate_pilot_placebo_evidence(record):
    """Keep A/A evidence as a drift/control record, never as treatment evidence."""
    missing = [field for field in PILOT_PROVENANCE_FIELDS if field not in record]
    if missing:
        raise ValueError(f'new_pilot A/A evidence missing fields: {missing}')
    if (record.get('pilot_id') != PILOT_ID or record.get('scenario') != 'mmpp'
            or float(record.get('load_multiplier', -1)) != 0.5
            or record.get('placebo') is not True
            or record.get('randomized_order') != ['A', 'A']
            or record.get('treatment_service') is not None
            or not isinstance(record.get('arrival_trace_hash'), str)
            or len(record['arrival_trace_hash']) != 64
            or not isinstance(record.get('configuration_hash'), str)
            or len(record['configuration_hash']) != 64):
        raise ValueError('new_pilot A/A control evidence identity mismatch')
    if (record.get('valid_window_count', 0) < 15
            or record.get('stable_to', 0) - record.get('stable_from', 0) < 120
            or record.get('client_completed_requests', 0) < 100
            or record.get('censor_count') != 0
            or record.get('HPA_ownership_verified') is not True
            or record.get('other_replicas_unchanged') is not True):
        raise ValueError('new_pilot A/A evidence lacks valid stable/control windows')
    for key in ('desired', 'ready', 'pending', 'terminating'):
        if not isinstance(record[key], dict):
            raise ValueError(f'new_pilot A/A evidence missing {key} capacity')
    # Enforce baseline-only; no accidental B exposure in the placebo analysis.
    if record['desired'].get('frontend') != 1:
        raise ValueError('new_pilot A/A is not baseline replica 1')
    return True


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def csv_rows(path):
    with Path(path).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def validate_driver_counters(driver, trace_count, max_unstarted_fraction=0):
    """Validate that every open-loop arrival was emitted and reached an outcome."""
    keys = ('planned', 'started', 'completed', 'dropped', 'failed', 'unfinished',
            'trace_events_total')
    for key in keys:
        if type(driver.get(key)) is not int or driver[key] < 0:
            raise ValueError(f'invalid driver counter {key}')
    minimum = math.ceil((1 - max_unstarted_fraction) * trace_count)
    if (driver['trace_events_total'] != trace_count
            or driver['planned'] > trace_count
            or driver['planned'] < minimum
            or driver['started'] != driver['planned']
            or driver['dropped'] != 0
            or driver['unfinished'] != 0
            or driver['completed'] + driver['failed'] != driver['started']):
        raise ValueError('incomplete or invalid offered workload')


def frontend_span_coverage(rows, origin, duration, warmup, window):
    """Return total frontend spans and empty complete windows after warm-up."""
    if window <= 0 or warmup < 0 or duration <= warmup:
        raise ValueError('invalid frontend coverage window')
    windows = (duration - warmup) // window
    if windows <= 0:
        raise ValueError('no complete frontend coverage window')
    counts = [0] * windows
    for row in rows:
        if row.get('service') != 'frontend':
            continue
        timestamp = float(row['timestamp'])
        if not math.isfinite(timestamp):
            raise ValueError('nonfinite raw span timestamp')
        index = math.floor((timestamp - (origin + warmup)) / window)
        if 0 <= index < windows:
            counts[index] += 1
    return sum(counts), sum(value == 0 for value in counts), windows


def _profile_cell(plan, split, scenario, scale, seed, repeat, focus_service,
                  joint_mode=False, canary=False):
    focus_base = (dict(plan['configurations'][0]) if joint_mode
                  else baseline_for_focus(plan, focus_service))
    schedule = (joint_schedule_for(plan, seed, repeat, f'{split}:{scenario}:{scale}')
                if joint_mode else schedule_for(
                    plan, seed, repeat, 'calibrate', f'{split}:{scenario}:{scale}', focus_service
                ))
    cell = dict(
        protocol=plan['protocol'], plan_sha256=digest(plan), split=split,
        scenario=scenario, load_multiplier=scale, seed=seed, repeat=repeat,
        replicas=focus_base, config_id=digest(focus_base)[:12], arm='calibrate',
        focus_service=None if joint_mode else focus_service,
        transition_design=('joint_constrained_random_walk' if joint_mode
                           else 'isolating_focus'),
        schedule=schedule, warmup_sec=plan['warmup_sec'], window_sec=plan['window_sec'],
        min_frontend_spans=plan['min_frontend_spans'],
        max_empty_frontend_window_fraction=plan['max_empty_frontend_window_fraction'],
        drain_sec=plan['drain_sec'], collection_timeout_sec=plan['collection_timeout_sec'],
        duration_sec=plan['duration_sec'],
        post_ready_warmup_sec=plan.get('post_ready_warmup_sec', 30),
        execution_schema_version=plan.get('schema_version', 1),
        abort_rules=plan.get('abort_rules', {}), role=plan.get('data_role', 'study'),
        max_action_lateness_sec=plan['max_action_lateness_sec'],
    )
    if canary:
        cell['safety_canary'] = True
    cell['cell_id'] = digest(cell)[:20]
    return cell


def safe_envelope_v62_cells(plan):
    """Build the pre-amended 11/8/8 study without consulting collected fits."""
    safe = plan.get('safe_scenario_multipliers', {})
    if set(safe) != set(plan['scenarios']):
        raise ValueError('safe_scenario_multipliers must cover every scenario')
    if any(type(value) not in (int, float) or not math.isfinite(value) or value <= 0
           for value in safe.values()):
        raise ValueError('safe scenario multipliers must be finite and positive')
    fractions = plan.get('evaluation_fractions')
    if fractions != [0.5, 1.0]:
        raise ValueError('v6.2 validation/test require evaluation fractions [0.5, 1.0]')
    identification = plan.get('identification_services')
    if identification != ['frontend', 'currencyservice']:
        raise ValueError('v6.2 identification services must be frontend and currencyservice')
    non_bottleneck = plan.get('non_bottleneck_workloads')
    if set(non_bottleneck or {}) != {
        'cartservice', 'productcatalogservice', 'recommendationservice'
    }:
        raise ValueError('v6.2 non-bottleneck services/workloads are incomplete')
    if any(scenario not in plan['scenarios'] for scenario in non_bottleneck.values()):
        raise ValueError('invalid non-bottleneck workload scenario')

    seeds = plan['seeds_by_split']
    cells = []
    train_seed = seeds['train'][0]
    repeat = 0
    for service in identification:
        for scenario in plan['scenarios']:
            cells.append(_profile_cell(
                plan, 'train', scenario, safe[scenario], train_seed, repeat, service
            ))
            repeat += 1
    for service, scenario in non_bottleneck.items():
        cells.append(_profile_cell(
            plan, 'train', scenario, safe[scenario], train_seed, repeat, service,
            canary=(service == 'productcatalogservice' and scenario == 'pareto'),
        ))
        repeat += 1
    for split in ('validation', 'test'):
        seed = seeds[split][0]
        for repeat, (scenario, fraction) in enumerate(itertools.product(
                plan['scenarios'], fractions)):
            cells.append(_profile_cell(
                plan, split, scenario, safe[scenario] * fraction,
                seed, repeat, None, joint_mode=True,
            ))
    if len(cells) != 27:
        raise AssertionError('v6.2 study must contain 27 non-control cells')
    pareto_target = float(plan.get('pareto_peak_target_rps', float('nan')))
    full_pareto = [cell for cell in cells if cell['scenario'] == 'pareto'
                   and cell['load_multiplier'] == safe['pareto']]
    if (not math.isfinite(pareto_target) or pareto_target <= 0 or not full_pareto
            or any(not math.isclose(designed_peak_rps(cell), pareto_target,
                                    rel_tol=0, abs_tol=1e-9)
                   for cell in full_pareto)):
        raise ValueError('Pareto safe multiplier must normalize every full-load seed to 50 RPS')
    for cell in cells:
        cell_envelope_evidence(plan, cell)
    return cells


def plan_cells(plan):
    if plan['protocol'] != TWIN_PROTOCOL or plan['sampling_percentage'] != 10:
        raise ValueError('unsupported digital-twin protocol or sampling != 10%')
    if type(plan.get('max_concurrent')) is not int or plan['max_concurrent'] <= 0:
        raise ValueError('profile max_concurrent must be a positive integer')
    for name in ('capacity_poll_sec', 'max_clock_error_sec', 'max_action_lateness_sec'):
        if not math.isfinite(plan[name]) or plan[name] <= 0:
            raise ValueError(f'invalid {name}')
    if plan['capacity_poll_sec'] > 5 or plan['max_clock_error_sec'] > 2 or plan['max_action_lateness_sec'] > 10:
        raise ValueError('capture timing exceeds 10s alignment budget')
    if (type(plan['recovery_dwell_sec']) is not int or plan['recovery_dwell_sec'] < 60
            or plan['recovery_dwell_sec'] % 10):
        raise ValueError('recovery_dwell_sec must be an integer >=60 aligned to 10s')
    schedule_for(plan, 0, 0, 'calibrate', focus_service=plan['controlled_services'][0])
    configurations = plan['configurations']
    if not configurations or len({digest(k) for k in configurations}) != len(configurations):
        raise ValueError('explicit configurations must be nonempty and unique')
    for k in configurations:
        if set(k) != set(SERVICES):
            raise ValueError('each configuration must specify every application service exactly once')
        if any(type(n) is not int or not 1 <= n <= 10 for n in k.values()):
            raise ValueError('replica counts must be integers in 1..10')
        if sum(k.values()) > plan['max_total_app_pods']:
            raise ValueError(f'configuration exceeds pod budget: {k}')
    if 'fixed_replicas' in plan:
        raise ValueError('fixed_replicas is a removed lookup-era option')
    seeds = list(itertools.chain.from_iterable(plan['seeds_by_split'].values()))
    expected_splits = {'train', 'validation', 'test'} if plan.get('data_role','study')=='study' else {'train'}
    if set(plan['seeds_by_split']) != expected_splits or len(set(seeds)) != len(seeds):
        raise ValueError('study splits must be disjoint; diagnostic/smoke use train only')
    if any(not x for x in plan['seeds_by_split'].values()):
        raise ValueError('each split needs a workload seed')
    if any(type(s) is not int or s < 0 for s in seeds):
        raise ValueError('nonnegative integer seeds required')
    for key in ('repeats', 'duration_sec', 'window_sec', 'min_frontend_spans'):
        if type(plan[key]) is not int or plan[key] <= 0:
            raise ValueError(f'{key} must be a positive integer')
    for key in ('warmup_sec', 'settle_sec', 'cooldown_sec', 'drain_sec'):
        if type(plan[key]) is not int or plan[key] < 0:
            raise ValueError(f'{key} must be a nonnegative integer')
    if type(plan['collection_timeout_sec']) is not int or plan['collection_timeout_sec'] < 300:
        raise ValueError('collection_timeout_sec must be an integer >=300')
    if plan['window_sec'] % 10 or plan['warmup_sec'] % plan['window_sec']:
        raise ValueError('use windows aligned to 10s and warmup aligned to window size')
    if not 0 <= plan['warmup_sec'] < plan['duration_sec'] - plan['window_sec']:
        raise ValueError('duration must leave complete windows after warmup')
    if plan['max_unstarted_fraction'] != 0:
        raise ValueError('digital-twin profiling requires every planned arrival to start')
    if (not 0 <= plan['max_empty_frontend_window_fraction'] < 1
            or type(plan['min_frontend_spans']) is not int
            or plan['min_frontend_spans'] <= 0):
        raise ValueError('invalid frontend trace coverage gate')
    if any(s not in ('nhpp', 'mmpp', 'onoff', 'pareto') for s in plan['scenarios']):
        raise ValueError('unsupported scenario')
    if not plan['scenarios'] or not plan['load_multipliers']:
        raise ValueError('empty workload grid')
    if len(set(plan['scenarios'])) != len(plan['scenarios']) or len(set(plan['load_multipliers'])) != len(plan['load_multipliers']):
        raise ValueError('duplicate workload grid values')
    if any(not math.isfinite(x) or x <= 0 for x in plan['load_multipliers']):
        raise ValueError('load multipliers must be positive and finite')
    scenario_loads = plan.get('scenario_load_multipliers')
    if scenario_loads is not None and (
            set(scenario_loads) != set(plan['scenarios'])
            or any(type(value) not in (int, float) or not math.isfinite(value)
                   or value <= 0 or value not in plan['load_multipliers']
                   for value in scenario_loads.values())):
        raise ValueError('scenario_load_multipliers must map every scenario to a configured load')
    if plan.get('design') == 'safe_envelope_v6_2':
        return safe_envelope_v62_cells(plan)
    cells = []
    focus_services = list(plan['controlled_services'])
    focus_cycle = plan.get('focus_cycle')
    expected_focus_cycle = (2 * len(plan['scenarios']) if plan.get('design') == 'focus_balanced_v2'
                            else len(plan['scenarios']) * len(plan['load_multipliers']))
    if focus_cycle is not None and (len(focus_cycle) != expected_focus_cycle
                                    or any(s not in focus_services for s in focus_cycle)):
        raise ValueError('focus_cycle must assign one controlled service to every workload cell')
    for split_index, (split, split_seeds) in enumerate(plan['seeds_by_split'].items()):
        if plan.get('design') == 'focus_balanced_v2':
            if len(split_seeds) != 1 or plan['repeats'] != 1:
                raise ValueError('focus_balanced_v2 requires one seed per split and repeats=1')
            seed = split_seeds[0]
            if split == 'train':
                focus_loads = plan.get('focus_loads_by_service', {})
                if set(focus_loads) != set(focus_services) or any(
                        len(focus_loads[s]) != len(plan['scenarios']) or
                        any(x not in plan['load_multipliers'] for x in focus_loads[s])
                        for s in focus_services):
                    raise ValueError('focus_loads_by_service must assign a valid load to every service/scenario')
                combinations = [
                    (scenario, focus_loads[service][scenario_index], seed,
                     scenario_index, service)
                    for service_index, service in enumerate(focus_services)
                    for scenario_index, scenario in enumerate(plan['scenarios'])]
            else:
                evaluation_loads = plan.get('evaluation_loads',
                                            [plan['load_multipliers'][0], plan['load_multipliers'][-1]])
                if len(evaluation_loads) != 2 or any(x not in plan['load_multipliers'] for x in evaluation_loads):
                    raise ValueError('focus_balanced_v2 requires two valid evaluation loads')
                combinations = [(scenario, scale, seed, index, None)
                    for index, (scenario, scale) in enumerate(itertools.product(plan['scenarios'], evaluation_loads))]
        elif scenario_loads is not None:
            combinations = [
                (scenario, scenario_loads[scenario], seed, repeat, None)
                for scenario, seed, repeat in itertools.product(
                    plan['scenarios'], split_seeds, range(plan['repeats']))
            ]
        else:
            combinations = [(scenario, scale, seed, repeat, None)
                for scenario, scale, seed, repeat in itertools.product(
                    plan['scenarios'], plan['load_multipliers'], split_seeds, range(plan['repeats']))]
        for combination_index, (scenario, scale, seed, repeat, assigned_focus) in enumerate(combinations):
            # Twelve cells per split are rotated over five services (2--3 focus
            # runs each). Rotation by split avoids coupling a service to one
            # scenario/load cell across train, validation and test.
            joint_mode = plan.get('design') == 'focus_balanced_v2' and split in ('validation', 'test')
            if assigned_focus:
                focus_service = assigned_focus
            elif focus_cycle:
                focus_service = focus_cycle[(combination_index + 2 * split_index) % len(focus_cycle)]
            else:
                focus_service = focus_services[(combination_index + 2 * split_index) % len(focus_services)]
            for k in configurations:
                focus_base = (dict(plan['configurations'][0]) if joint_mode
                              else baseline_for_focus(plan, focus_service))
                schedule = (joint_schedule_for(plan, seed, repeat, f'{split}:{scenario}:{scale}')
                            if joint_mode else schedule_for(plan, seed, repeat, 'calibrate',
                                                           f'{split}:{scenario}:{scale}', focus_service))
                cell = dict(protocol=plan['protocol'], plan_sha256=digest(plan), split=split,
                            scenario=scenario, load_multiplier=scale, seed=seed, repeat=repeat,
                            replicas=focus_base, config_id=digest(focus_base)[:12], arm='calibrate',
                            focus_service=None if joint_mode else focus_service,
                            transition_design='joint_constrained_random_walk' if joint_mode else 'isolating_focus',
                            schedule=schedule,
                            warmup_sec=plan['warmup_sec'], window_sec=plan['window_sec'],
                            min_frontend_spans=plan['min_frontend_spans'],
                            max_empty_frontend_window_fraction=plan['max_empty_frontend_window_fraction'],
                            drain_sec=plan['drain_sec'],
                            collection_timeout_sec=plan['collection_timeout_sec'],
                            duration_sec=plan['duration_sec'],
                            post_ready_warmup_sec=plan.get('post_ready_warmup_sec',30),
                            execution_schema_version=plan.get('schema_version',1),
                            abort_rules=plan.get('abort_rules',{}), role=plan.get('data_role','study'),
                            max_action_lateness_sec=plan['max_action_lateness_sec'])
                cell['cell_id'] = digest(cell)[:20]
                cells.append(cell)
    return cells


def execution_cells(plan):
    """Three randomized waves balance scenario/load while rotating split assignment.

    One run per block; 90 min is a hard execution budget, not a Jaeger TTL theorem.
    Control repeats use identical seed/schedule and are excluded from all model splits.
    """
    cells=plan_cells(plan)
    rng=random.Random(plan.get('order_seed',20261105))
    groups={}
    for c in cells:
        groups.setdefault((c['scenario'],c['load_multiplier'],c['repeat']),[]).append(c)
    for values in groups.values(): rng.shuffle(values)
    ordered=[]
    for wave in range(max(map(len,groups.values()))):
        batch=[values[wave] for values in groups.values() if wave<len(values)]
        rng.shuffle(batch); ordered.extend(batch)
    canaries = [cell for cell in ordered if cell.get('safety_canary')]
    if len(canaries) > 1:
        raise ValueError('at most one safety canary is allowed')
    if canaries:
        ordered.remove(canaries[0])
        ordered.insert(0, canaries[0])
    spec=plan.get('control_cell')
    if spec:
        base=next(c for c in cells if c['scenario']==spec['scenario'] and c['load_multiplier']==spec['load_multiplier'])
        controls=[]
        for repeat in range(3):
            c=copy.deepcopy(base); c.pop('cell_id')
            c.update(split='control',seed=spec['seed'],repeat=repeat,role='drift_control')
            c['focus_service']=spec.get('focus_service', plan['controlled_services'][0])
            c['replicas']=baseline_for_focus(plan,c['focus_service'])
            c['config_id']=digest(c['replicas'])[:12]
            c['schedule']=schedule_for(plan,spec['seed'],0,'calibrate','drift-control',c['focus_service'])
            c['cell_id']=digest(c)[:20]; controls.append(c)
        if canaries:
            first, remaining = ordered[0], ordered[1:]
            mid=len(remaining)//2
            ordered=[first,controls[0]]+remaining[:mid]+[controls[1]]+remaining[mid:]+[controls[2]]
        else:
            mid=len(ordered)//2
            ordered=[controls[0]]+ordered[:mid]+[controls[1]]+ordered[mid:]+[controls[2]]
    for cell in ordered:
        cell_envelope_evidence(plan, cell)
    return ordered


def registered_order(plan, max_concurrent, plan_path=None):
    body=dict(plan_sha256=digest(plan),seed=plan.get('order_seed',20261105),
        max_concurrent=max_concurrent,block_max_sec=plan.get('block_max_sec',5400),
        protocol_version=PROTOCOL_VERSION,
        collection_lock_sha256=collection_lock_sha256(plan_path),
        collection_code_sha256=collection_lock_hashes(plan_path),
        trace_definition_sha256=trace_definition_hashes(),
        executions=[dict(block=i,cell_id=c['cell_id'],scenario=c['scenario'],split=c['split'],
                         load_multiplier=c['load_multiplier'],seed=c['seed'],role=c.get('role','study'),
                         envelope=cell_envelope_evidence(plan,c))
                    for i,c in enumerate(execution_cells(plan))])
    return dict(body,order_sha256=digest(body))


def validate_v62_canary_checkpoint(plan, all_cells, selected_cells,
                                   completed_ids, max_new):
    """Require the registered Pareto canary to complete as a one-cell checkpoint."""
    if plan.get('design') != 'safe_envelope_v6_2':
        return
    canaries = [cell for cell in all_cells if cell.get('safety_canary')]
    if len(canaries) != 1 or not all_cells or all_cells[0] != canaries[0]:
        raise ValueError('v6.2 requires exactly one first-position safety canary')
    canary_id = canaries[0]['cell_id']
    if canary_id in completed_ids:
        return
    if max_new != 1:
        raise ValueError('first v6.2 collection must use --max-new 1 for the safety canary')
    if not selected_cells or selected_cells[0]['cell_id'] != canary_id:
        raise ValueError('v6.2 safety canary cannot be skipped by collection filters')


def analyze_collected(root, plan, report_path=None):
    """Incrementally analyze collected runs without cluster access or raw mutation."""
    from calibration import analyze
    root = Path(root)
    cells = {cell['cell_id']: cell for cell in execution_cells(plan)}
    results = []
    for meta_path in sorted(root.glob('*/meta.json')):
        folder = meta_path.parent
        expected = cells.get(folder.name)
        if expected is None:
            results.append(dict(cell_id=folder.name, status='foreign', error='not in plan'))
            continue
        actual = read_json(meta_path).get('profiling')
        try:
            validate_run(folder, actual, plan['max_unstarted_fraction'])
            analysis = analyze(folder)
            results.append(dict(cell_id=folder.name, status='analyzed',
                                analyzer_sha256=analysis['code_sha256']))
        except Exception as exc:
            results.append(dict(cell_id=folder.name, status='analysis_failed', error=repr(exc)))
    for censored in plan.get('safety_censored_cells', []):
        results.append(dict(cell_id=censored['cell_id'], status='safety_censored',
                            exclude_from_fit=True, reason=censored['reason']))
    payload = dict(schema_version=1, protocol_version=PROTOCOL_VERSION,
                   analyzed_root=str(root), results=results,
                   analyzed=sum(row['status']=='analyzed' for row in results),
                   failed=sum(row['status']=='analysis_failed' for row in results),
                   safety_censored=sum(row['status']=='safety_censored' for row in results))
    target = Path(report_path) if report_path else root / 'analysis_progress.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + '.tmp')
    temporary.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    temporary.replace(target)
    print(json.dumps(payload, indent=2))
    return payload


def collected_run_ids(root, cells, expected_profile, max_unstarted_fraction):
    """Return cells with complete immutable raw artifacts.

    This scan intentionally knows nothing about calibration outputs.  A failed or
    stale analyzer therefore cannot turn a collected run back into an incomplete
    run, trigger archival, or make resume send workload again.
    """
    root = Path(root)
    completed = set()
    for cell in cells:
        folder = root / cell['cell_id']
        if not folder.exists():
            continue
        try:
            validate_run(folder, expected_profile(cell), max_unstarted_fraction)
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            continue
        completed.add(cell['cell_id'])
    return completed


def validate_execution_artifacts(root, driver):
    """Phase-1 integrity only; no unmeasured performance thresholds are invented."""
    if driver.get('execution_schema_version') != 1 or driver.get('execution_logging_error'):
        raise ValueError('execution logger missing or failed')
    schemas = {
        'sessions.csv': ('session_id', 'scheduled_ts', 'actual_start_ts', 'planned_size',
                         'actual_size', 'end_ts', 'dropped', 'outcome', 'lag_ms'),
        'client_requests.csv': ('request_id', 'session_id', 'endpoint', 't_start', 't_end',
                                'status', 'latency_ms', 'redirect_count', 'error', 'censored_at'),
        'in_flight.csv': ('timestamp', 'sessions_in_flight', 'requests_in_flight'),
        'loadgen_resources.csv': ('timestamp', 'node_cpu_busy_pct', 'node_mem_available_bytes',
                                  'process_rss_bytes'),
    }
    for name, fields in schemas.items():
        validate_csv_contract(Path(root) / name, fields)
    sessions = csv_rows(Path(root) / 'sessions.csv')
    requests = csv_rows(Path(root) / 'client_requests.csv')
    session_ids = {row['session_id'] for row in sessions}
    if len(session_ids) != len(sessions) or len(sessions) != driver['planned']:
        raise ValueError('execution session count/identity mismatch')
    if (len({row['request_id'] for row in requests}) != len(requests)
            or len(requests) != driver['requests_started']
            or any(row['session_id'] not in session_ids for row in requests)):
        unique_requests=len({row['request_id'] for row in requests})
        unknown_sessions=sum(row['session_id'] not in session_ids for row in requests)
        raise ValueError(
            'execution request count/identity mismatch: '
            f'rows={len(requests)}, unique_ids={unique_requests}, '
            f'driver_started={driver.get("requests_started")}, '
            f'unknown_sessions={unknown_sessions}'
        )
    if driver['requests_started'] != driver['requests_completed'] or driver['request_censored']:
        raise ValueError('unfinished client requests in execution log')
    for row in requests:
        values = [float(row[key]) for key in ('t_start', 't_end', 'latency_ms')]
        if not all(math.isfinite(v) for v in values) or values[1] < values[0] or values[2] < 0:
            raise ValueError('invalid client request timing')
    if driver['driver_exceptions'] != driver['failed']:
        raise ValueError('driver exception counter mismatch')
    exception_rows = {
        row['session_id']: row
        for row in sessions if row.get('outcome') == 'driver_exception'
    }
    transport_requests = [
        row for row in requests
        if row.get('status') in ('', '0')
        and row.get('error') not in ('', 'right_censored')
    ]
    transport_by_session = defaultdict(list)
    for row in transport_requests:
        transport_by_session[row['session_id']].append(row)
    unexplained = []
    for session_id, session in exception_rows.items():
        candidates = transport_by_session.get(session_id, ())
        driver_error = session.get('driver_error', '')
        if not candidates or (driver_error and not any(
                request.get('error') in (driver_error, 'transport_error')
                for request in candidates)):
            unexplained.append(session_id)
    # A Locust response can carry status=0/error without raising to the session
    # greenlet.  Such a request is still a valid measured transport outcome and
    # the session may finish normally.  The required relation is therefore
    # driver-exception sessions ⊆ transport-error sessions, not equality.
    if (len(exception_rows) != driver['driver_exceptions']
            or len(transport_requests) != driver.get('transport_errors')
            or unexplained):
        raise ValueError(
            'driver/transport evidence mismatch: '
            f'exception_sessions={len(exception_rows)}, '
            f'driver_exceptions={driver.get("driver_exceptions")}, '
            f'transport_rows={len(transport_requests)}, '
            f'transport_errors={driver.get("transport_errors")}, '
            f'unexplained_sessions={unexplained}'
        )


def loadgen_failure_with_evidence(failure, root):
    """Attach the driver's fail-closed reason to an early-exit controller error."""
    if not (isinstance(failure, RuntimeError)
            and str(failure) == 'loadgen exited before scheduled duration'):
        return failure
    try:
        driver = read_json(Path(root) / 'driver_report.json')
    except (OSError, ValueError, json.JSONDecodeError):
        return failure
    reason = driver.get('execution_logging_error')
    if not reason:
        return failure
    details = []
    for key in ('planned', 'started', 'dropped', 'max_in_flight', 'max_concurrent'):
        if key in driver:
            details.append(f'{key}={driver[key]}')
    suffix = f" ({', '.join(details)})" if details else ''
    return RuntimeError(f'loadgen aborted before scheduled duration: {reason}{suffix}')


def validate_locust_process(meta, driver):
    """Separate Locust process health from measured HTTP failures.

    Locust normally exits with status 1 when any request is marked failed.  HTTP
    5xx responses are an observed system outcome in a saturation experiment, not
    evidence that the load generator crashed.  New wrappers disable that exit
    policy.  Status 1 is accepted only for artifacts produced before that change
    and only when the independent execution journal proves a complete run.
    """
    sampling = meta.get('trace_sampling_percentage')
    try:
        sampling = float(sampling)
    except (TypeError, ValueError):
        raise ValueError(f'invalid trace sampling percentage: {sampling!r}') from None
    if not math.isfinite(sampling) or sampling != 10:
        raise ValueError(f'trace sampling percentage is {sampling!r}, expected 10')

    exit_code = meta.get('locust_exit_code')
    if exit_code == 0:
        return
    legacy_complete = (
        exit_code == 1
        and driver.get('execution_schema_version') == 1
        and not driver.get('execution_logging_error')
        and all(type(driver.get(key)) is int for key in (
            'planned', 'started', 'completed', 'dropped', 'failed', 'unfinished',
            'trace_events_total'))
        and driver['trace_events_total'] == driver['planned']
        and driver['planned'] == driver['started']
        and driver['completed'] + driver['failed'] == driver['started']
        and driver['dropped'] == driver['unfinished'] == 0
    )
    if not legacy_complete:
        raise ValueError(
            f'Locust process exit code {exit_code!r} without a complete execution journal'
        )


def validate_run(root, expected=None, max_unstarted_fraction=0):
    """Fail closed; sampled empty windows are distinct from failed API queries."""
    root = Path(root)
    meta, report, driver = (read_json(root / name) for name in
                            ('meta.json', 'collect_report.json', 'driver_report.json'))
    profile = meta.get('profiling')
    if not profile or (expected is not None and profile != expected):
        raise ValueError(f'{root}: profiling identity mismatch')
    if any(meta[k] != profile[k] for k in ('scenario', 'seed', 'load_multiplier')):
        raise ValueError(f'{root}: workload metadata mismatch')
    if meta.get('duration_sec') != profile['duration_sec']:
        raise ValueError(f'{root}: measurement duration mismatch')
    expected_lock = profile.get('collection_lock_sha256')
    if expected_lock is not None and meta.get('collection_lock_sha256') != expected_lock:
        raise ValueError(f'{root}: collection lock hash mismatch')
    try:
        validate_locust_process(meta, driver)
    except ValueError as exc:
        raise ValueError(f'{root}: {exc}') from exc
    if meta.get('execution_schema_version') == 1:
        validate_execution_artifacts(root, driver)
    if profile.get('execution_schema_version',1)>=2:
        if meta.get('calibration_schema_version')!=2 or meta.get('execution_schema_version')!=1:
            raise ValueError('v2 profile requires new execution and calibration schemas')
        validate_csv_contract(root/'node_windows_30s.csv',('window_end','service','cpu_cores','replicas'))
        validate_csv_contract(root/'cpu_counter_10s.csv',('timestamp','series_id','service','cpu_seconds_total'))
        validate_csv_contract(root/'jaeger_server_spans.csv',
                              ('timestamp','end_timestamp','trace_id','span_id','latency_ms'))
    if any(report.get(k, None) != [] for k in ('jaeger_failed_queries', 'prometheus_query_failures')):
        raise ValueError(f'{root}: missing query status or failed telemetry queries')
    if report.get('jaeger_truncated_windows') != 0 or report.get('raw_server_spans', 0) <= 0:
        raise ValueError(f'{root}: truncated/missing Jaeger data')
    required = ('cpu_cores', 'mem_bytes', 'replicas', 'replicas_desired')
    if any(report.get('prometheus_series', {}).get(k, 0) <= 0 for k in required):
        raise ValueError(f'{root}: missing required Prometheus metric')
    if set(report.get('jaeger_services', {})) != set(SERVICES):
        raise ValueError(f'{root}: missing traced service registry')
    validate_csv_contract(
        root / 'service_metrics.csv',
        ('timestamp', 'service', 'request_count', 'error_count', 'latency_p50_ms', 'latency_p95_ms'),
    )
    validate_csv_contract(root / 'locust_stats_history.csv', ('Timestamp', 'Name'))
    trace = csv_rows(root / 'arrival_trace.csv')
    if hashlib.sha256((root / 'arrival_trace.csv').read_bytes()).hexdigest() != meta['trace_sha256']:
        raise ValueError(f'{root}: trace hash mismatch')
    if not trace:
        raise ValueError(f'{root}: empty offered workload')
    try:
        validate_driver_counters(driver, len(trace), max_unstarted_fraction)
    except ValueError as exc:
        raise ValueError(f'{root}: {exc}') from exc
    origin = float(driver['trace_start_epoch'])
    if not math.isfinite(origin) or not meta['start'] <= origin <= meta['end']:
        raise ValueError(f'{root}: invalid arrival clock')
    if (meta.get('drain_sec') != profile['drain_sec']
            or not 0 <= origin - meta['start'] < 1
            or not 0 <= meta['end'] - (origin + meta['duration_sec']) < 1):
        raise ValueError(f'{root}: measurement/drain boundary mismatch')
    raw_spans = csv_rows(root / 'jaeger_server_spans.csv')
    if not raw_spans:
        raise ValueError(f'{root}: empty raw span export')
    # Capture density is a scientific analysis result, not collection integrity.
    # A sparse-but-complete raw run remains collected and can correctly produce
    # capture_valid=False or mu=None during offline analysis.
    dynamic = profile.get('protocol') == TWIN_PROTOCOL
    if dynamic:
        journal = validate_capture(root, profile, meta['duration_sec'])
        if abs(journal[0]['origin'] - origin) > 0.01:
            raise ValueError('journal and driver clocks differ')
    nodes = csv_rows(root / 'node_metrics.csv')
    by_tick = {}
    step = int(report['step'])
    for row in nodes:
        if row['service'] in SERVICES:
            key = (int(row['timestamp']), row['service'])
            if key in by_tick:
                raise ValueError(f'{root}: duplicate node row')
            by_tick[key] = row
    for tick in range(int(report['start']), int(report['end']) + 1, step):
        for service in SERVICES:
            row = by_tick.get((tick, service))
            if row is None:
                raise ValueError(f'{root}: missing node tick {tick}/{service}')
            for field in required:
                if not math.isfinite(float(row[field])) or float(row[field]) < 0:
                    raise ValueError(f'{root}: nonfinite {field}')
            expected_count = profile['replicas'][service]
            if dynamic:
                # Preserve transient ready/desired differences. Bounds are not proof of tracking;
                # the independent journal checks each commanded plateau was reached.
                upper = max([expected_count] + [e['replicas'][service] for e in profile['schedule']])
                if float(row['replicas']) > upper or not 1 <= float(row['replicas_desired']) <= upper:
                    raise ValueError(f'{root}: capacity outside intervention bounds')
            elif float(row['replicas']) != expected_count or float(row['replicas_desired']) != expected_count:
                raise ValueError(f'{root}: replica mismatch at {tick}/{service}')
    if dynamic:
        starts = [r for r in journal if r['kind']=='action_start']
        plateaus = [(origin,profile['replicas'])] + [(r['epoch'],r['target']) for r in starts]
        for index,(begin,target) in enumerate(plateaus):
            end = plateaus[index+1][0] if index+1<len(plateaus) else origin+meta['duration_sec']
            for service,count in target.items():
                if not any(begin <= tick < end and name==service
                           and float(row['replicas'])==count and float(row['replicas_desired'])==count
                           for (tick,name),row in by_tick.items()):
                    raise ValueError(f'{root}: Prometheus never observed target plateau for {service}')
    return meta, driver


def build_twin_manifest(root, plan):
    """Portable, hashed raw-run manifest; never synthesizes or joins observations."""
    if plan['protocol'] != TWIN_PROTOCOL:
        raise ValueError('digital-twin manifest requires the calibration protocol')
    root = Path(root)
    cells = {c['cell_id']: c for c in execution_cells(plan)}
    entries, contexts, traces = [], set(), {}
    files = ('meta.json', 'collect_report.json', 'driver_report.json', 'driver_started.json',
             'capacity_events.jsonl', 'node_metrics.csv', 'service_metrics.csv',
             'edge_metrics.csv', 'locust_stats_history.csv', 'arrival_trace.csv',
             'designed_rate.csv', 'jaeger_server_spans.csv')
    if plan.get('schema_version', 1) >= 2:
        files += ('sessions.csv', 'client_requests.csv', 'in_flight.csv',
                  'loadgen_resources.csv', 'cpu_counter_10s.csv', 'node_windows_30s.csv',
                  'process_identity.json')
    for folder in sorted(p.parent for p in root.glob('*/meta.json')):
        actual = read_json(folder/'meta.json')['profiling']
        runtime_fields = {'cluster_context_sha256', 'collection_protocol_version',
                          'collection_lock_sha256'}
        if {k:v for k,v in actual.items() if k not in runtime_fields} != cells.get(folder.name):
            raise ValueError(f'foreign or changed profile: {folder}')
        meta, driver = validate_run(folder, actual, plan['max_unstarted_fraction'])
        if meta['duration_sec'] != plan['duration_sec']:
            raise ValueError('duration differs from plan')
        contexts.add(actual['cluster_context_sha256'])
        group = (actual['scenario'], actual['seed'], actual['load_multiplier'])
        traces.setdefault(group, set()).add(meta['trace_sha256'])
        journal = validate_capture(folder,actual,meta['duration_sec'])
        delay_audit=[]
        for command in (r for r in journal if r['kind']=='command'):
            service=command['service'];target=command['desired']
            next_action=min([r['epoch'] for r in journal if r['kind']=='action_start' and r['epoch']>command['epoch']]
                            +[journal[-1]['epoch']])
            attained=next((r for r in journal if r['kind']=='snapshot' and command['epoch']<=r['epoch']<next_action
                           and r['state'][service]['available']==target and r['state'][service]['desired']==target),None)
            delay_audit.append(dict(service=service,desired=target,command_epoch=command['epoch'],
                                    first_observed_available_delay_sec=attained['epoch']-command['epoch'] if attained else None))
        entries.append(dict(key='profiling/'+folder.name, directory=folder.name,
                            role=actual.get('role', 'study'),
                            split={'validation':'val'}.get(actual['split'], actual['split']),
                            scenario=actual['scenario'], seed=actual['seed'], arm=actual['arm'],
                            repeat=actual['repeat'], load_multiplier=actual['load_multiplier'],capacity_delay_audit=delay_audit,
                            raw_sha256={f:hashlib.sha256((folder/f).read_bytes()).hexdigest() for f in files}))
    if not entries or len(contexts) != 1 or any(len(v) != 1 for v in traces.values()):
        raise ValueError('empty, mixed context or unpaired arrival traces')
    return dict(protocol=TWIN_PROTOCOL, schema_version=plan.get('schema_version',1), plan=plan,
                runs=[r for r in entries if r['role']=='study'],
                excluded_runs=[r for r in entries if r['role']!='study'],
                missing_cells=sorted(set(cells)-{r['directory'] for r in entries}),
                context_sha256=next(iter(contexts)),
                interpretation='request-level service times plus measured replica lifecycle for digital-twin calibration')


def load_plan(path, profile="main"):
    """Resolve one named plan. Inheritance is shallow and explicit; never mutates defaults."""
    bundle = read_json(path)
    profiles = bundle["profiles"]
    def resolve(name, visited):
        if name in visited:
            raise ValueError("cycle in profiling plan inheritance")
        if name not in profiles:
            raise ValueError(f"unknown profiling profile: {name}")
        value = profiles[name]
        if "extends" in value:
            plan = resolve(value["extends"], visited | {name})
            plan.update(copy.deepcopy(value.get("overrides", {})))
            return plan
        return copy.deepcopy(value)
    return resolve(profile, set())


# ---- Cluster orchestration and CLI ----

def command(argv):
    return subprocess.check_output(argv, text=True, timeout=30).strip()


def new_pilot_read_only_preflight(args, plan):
    """Inspect ownership and current capacity without changing cluster state."""
    observed_at = time.time()
    safe_commands = [
        f'kubectl --context <context> -n <namespace> get deployments,rs,pods,hpa -o json',
        f'kubectl --context <context> get nodes -o json',
        f'kubectl --context <context> auth can-i list deployments,hpa,rs,pods -n <namespace>',
        f'kubectl --context <context> auth can-i list nodes; '
        f'kubectl --context <context> auth can-i get namespaces',
    ]
    if not getattr(args, 'kube_context', None):
        return {
            'status': 'BLOCKED', 'reason_codes': ['EXPLICIT_CONTEXT_REQUIRED'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'safe_commands': safe_commands,
        }
    cluster = ['kubectl', '--context', args.kube_context, '--request-timeout=15s']
    kubectl = cluster + ['-n', args.namespace]
    try:
        version = json.loads(command(cluster + ['version', '-o', 'json']))
        namespace_payload = json.loads(command(cluster + ['get', 'namespace', args.namespace, '-o', 'json']))
        hpa = json.loads(command(kubectl + ['get', 'hpa', '-o', 'json']))
        deployments = json.loads(command(kubectl + ['get', 'deployments', '-o', 'json']))
        replicasets = json.loads(command(kubectl + ['get', 'replicasets', '-o', 'json']))
        pods = json.loads(command(kubectl + ['get', 'pods', '-o', 'json']))
        nodes = json.loads(command(cluster + ['get', 'nodes', '-o', 'json']))
        rbac = {}
        for resource in ('deployments', 'horizontalpodautoscalers', 'replicasets', 'pods'):
            rbac[resource] = command(
                cluster + ['auth', 'can-i', 'list', resource, '-n', args.namespace]
            ).lower() == 'yes'
        rbac['nodes'] = command(
            cluster + ['auth', 'can-i', 'list', 'nodes']
        ).lower() == 'yes'
        rbac['namespace_get'] = command(
            cluster + ['auth', 'can-i', 'get', 'namespaces']
        ).lower() == 'yes'
        if not all(rbac.values()):
            return {
                'status': 'BLOCKED', 'reason_codes': ['RBAC_READ_INCOMPLETE'],
                'observed_at': observed_at, 'namespace': args.namespace,
                'context': args.kube_context, 'rbac': rbac, 'safe_commands': safe_commands,
            }
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError,
            json.JSONDecodeError) as exc:
        return {
            'status': 'BLOCKED', 'reason_codes': ['READ_FAILED'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'error_type': type(exc).__name__,
            'safe_commands': safe_commands,
        }
    payloads = {
        'deployments': deployments, 'hpa': hpa, 'replicasets': replicasets,
        'pods': pods, 'nodes': nodes,
    }
    if any(not isinstance(payload, dict) or not isinstance(payload.get('items'), list)
           for payload in payloads.values()):
        return {
            'status': 'BLOCKED', 'reason_codes': ['INCOMPLETE_LIST_RESPONSE'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'safe_commands': safe_commands,
        }
    if namespace_payload.get('metadata', {}).get('name') != args.namespace:
        return {
            'status': 'BLOCKED', 'reason_codes': ['NAMESPACE_IDENTITY_MISMATCH'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'safe_commands': safe_commands,
        }
    if not version.get('serverVersion', {}).get('gitVersion'):
        return {
            'status': 'UNKNOWN', 'reason_codes': ['API_VERSION_UNAVAILABLE'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'safe_commands': safe_commands,
        }
    by_name = {item.get('metadata', {}).get('name'): item
               for item in deployments.get('items', [])}
    if (set(SERVICES) | {PILOT_REDIS_SERVICE}) - set(by_name):
        return {
            'status': 'BLOCKED', 'reason_codes': ['INCOMPLETE_DEPLOYMENT_INVENTORY'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'safe_commands': safe_commands,
        }
    desired = {service: int(by_name[service]['spec']['replicas']) for service in SERVICES}
    try:
        inventory = build_pilot_pod_inventory(
            pods, replicasets, max_total=plan['max_total_app_pods'],
            observed_at=time.time(),
        )
    except ValueError as exc:
        return {
            'status': 'BLOCKED', 'reason_codes': ['INCOMPLETE_POD_INVENTORY'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'error_type': type(exc).__name__,
            'safe_commands': safe_commands,
        }
    try:
        snapshot = build_pilot_recovery_snapshot(
            deployments, hpa, inventory, args.namespace, args.kube_context,
            f'preflight-{int(observed_at)}', observed_at=observed_at,
        )
    except ValueError as exc:
        return {
            'status': 'BLOCKED', 'reason_codes': ['OWNERSHIP_OR_SCALER_CONFLICT'],
            'observed_at': observed_at, 'namespace': args.namespace,
            'context': args.kube_context, 'error_type': type(exc).__name__,
            'safe_commands': safe_commands,
        }
    node_records = []
    node_names = {item.get('metadata', {}).get('name') for item in nodes.get('items', [])}
    for node in nodes.get('items', []):
        metadata = node.get('metadata', {})
        allocatable = node.get('status', {}).get('allocatable', {})
        if not allocatable.get('cpu') or not allocatable.get('memory'):
            return {
                'status': 'BLOCKED', 'reason_codes': ['NODE_ALLOCATABLE_UNAVAILABLE'],
                'observed_at': observed_at, 'namespace': args.namespace,
                'context': args.kube_context, 'safe_commands': safe_commands,
            }
        conditions = node.get('status', {}).get('conditions', [])
        condition_map = {item.get('type'): item.get('status') for item in conditions}
        pressure = {
            item.get('type'): item.get('status')
            for item in conditions if item.get('type') in ('MemoryPressure', 'DiskPressure', 'PIDPressure')
        }
        node_records.append({
            'name': metadata.get('name'),
            'uid': metadata.get('uid'),
            'ready': condition_map.get('Ready') == 'True',
            'allocatable': copy.deepcopy(allocatable),
            'pressure': pressure,
        })
    placement_nodes = {
        record['node_name'] for record in inventory['pods'] if record['node_name']
    }
    node_mismatch = sorted(placement_nodes - node_names)
    desired_budget = sum(desired.values()) + 1
    physical_budget = inventory['physical_total']
    baseline_restorable = (
        desired_budget <= plan['max_total_app_pods']
        and physical_budget <= plan['max_total_app_pods']
        and not sum(inventory['pending'].values())
        and not sum(inventory['terminating'].values())
    )
    dependencies = {
        'locust': {'status': 'UNKNOWN', 'reason': 'existing probe requires loadgen SSH'},
        'metrics': {'status': 'UNKNOWN', 'reason': 'existing probe requires observability SSH'},
        'tracing': {'status': 'UNKNOWN', 'reason': 'existing probe requires observability SSH'},
    }
    reason_codes = []
    if node_mismatch:
        reason_codes.append('POD_NODE_MAPPING_MISMATCH')
    if not all(record['ready'] for record in node_records):
        reason_codes.append('NODE_NOT_READY')
    if any(value == 'True' for record in node_records for value in record['pressure'].values()):
        reason_codes.append('NODE_RESOURCE_PRESSURE')
    if not baseline_restorable:
        reason_codes.append('BASELINE_NOT_RESTORABLE')
    if node_mismatch or reason_codes:
        status = 'BLOCKED'
    else:
        status = 'UNKNOWN' if any(value['status'] == 'UNKNOWN' for value in dependencies.values()) else 'PASS'
    actual = {
        key: inventory[key] for key in ('ready', 'pending', 'terminating', 'physical')
    }
    budget = pilot_budget(plan, desired, actual)
    return dict(
        status=status, reason_codes=reason_codes, observed_at=observed_at,
        namespace=args.namespace, context=args.kube_context,
        api_version={
            'client': version.get('clientVersion', {}).get('gitVersion'),
            'server': version.get('serverVersion', {}).get('gitVersion'),
        },
        namespace_identity={
            key: namespace_payload.get('metadata', {}).get(key)
            for key in ('name', 'uid', 'resourceVersion')
        },
        rbac=rbac, hpa_count=len(hpa.get('items', [])),
        hpas=_pilot_hpa_records(hpa), desired=desired, budget=budget,
        baseline_restorable=baseline_restorable,
        hpa_ownership_verified=True,
        scaling_actors=snapshot['scaling_actors'],
        nodes=node_records, node_mapping_mismatch=node_mismatch,
        dependencies=dependencies,
        node_placement_verified=inventory['node_placement_verified'],
        node_placement=inventory['node_placement'],
        pod_inventory=inventory['pods'],
        inventory_observed_at=inventory['observed_at'],
        safe_commands=safe_commands,
    )


def execute_new_pilot_guarded(plan, protocol, preflight, runtime, recovery_root,
                              selected_pair_id):
    """Execute registered pairs through a guarded, recoverable runtime adapter."""
    required = ('probe_dependencies', 'snapshot', 'inspect', 'scale', 'wait_ready',
                'run_period', 'validate_period', 'washout', 'apply_restore', 'verify_restore')
    missing = [name for name in required if not callable(runtime.get(name))]
    if missing:
        raise ValueError(f'new_pilot runtime missing callbacks: {missing}')
    if preflight.get('status') not in ('UNKNOWN', 'PASS'):
        raise RuntimeError('new_pilot preflight is BLOCKED or invalid')
    dependencies = runtime['probe_dependencies']()
    required_dependencies = ('locust', 'prometheus', 'jaeger', 'clock', 'instrumentation')
    if (set(dependencies) != set(required_dependencies)
            or any(dependencies[name].get('status') != 'PASS'
                   for name in required_dependencies)):
        raise RuntimeError('new_pilot dependencies are not all PASS')

    baseline = dict(plan['configurations'][0])
    pilot_budget(plan, baseline)
    selected = [pair for pair in protocol['pairs']
                if pair['pair_id'] == selected_pair_id]
    if len(selected) != 1:
        raise ValueError('execution requires exactly one registered pair_id')
    results = []
    for pair in selected:
        run_id = pair['independent_run_id']
        store = PilotRecoveryStore(recovery_root, run_id)
        store.create(preflight['namespace'], preflight['context'], metadata={
            'pair_id': pair['pair_id'], 'arrival_trace_hash': pair['arrival_trace_hash'],
        })
        snapshot = runtime['snapshot'](pair)
        store.snapshot(snapshot)
        store.preflight_passed(digest({
            'preflight': preflight, 'dependencies': dependencies,
            'snapshot_hash': snapshot['snapshot_hash'],
        }))
        targets = {'A': dict(baseline), 'B': dict(baseline, frontend=2)}
        mutation_targets = {
            name: sorted({target[name] for target in targets.values()})
            for name in baseline
        }
        store.begin_mutation(
            lambda: validate_pilot_restore_guard(
                snapshot, runtime['inspect'](pair), mutation_targets
            ) is not None,
            mutation_targets=mutation_targets,
        )
        pair_results = []
        failure = None
        def guarded_scale(target):
            live = runtime['inspect'](pair)
            guards = validate_pilot_restore_guard(snapshot, live, mutation_targets)
            actual = live.get('pod_inventory')
            required_inventory = ('ready', 'pending', 'terminating', 'physical')
            if not isinstance(actual, dict) or any(key not in actual for key in required_inventory):
                raise RuntimeError('new_pilot fresh Pod inventory is incomplete')
            pilot_budget(plan, target, actual)
            runtime['scale'](target, guards, pair)
        try:
            guarded_scale(baseline)
            runtime['wait_ready'](baseline, plan['stable_ready_sec'], pair, 'baseline')
            for period, level in enumerate(pair['randomized_order'], 1):
                target = targets[level]
                pilot_budget(plan, target)
                guarded_scale(target)
                ready = runtime['wait_ready'](
                    target, plan['stable_ready_sec'], pair, f'period-{period}'
                )
                raw_period = runtime['run_period'](pair, period, level, target, ready)
                evidence = runtime['validate_period'](raw_period, target, pair, period)
                if pair.get('placebo'):
                    validate_pilot_placebo_evidence(evidence)
                else:
                    validate_pilot_pair_evidence(evidence)
                pair_results.append(evidence)
                if period < len(pair['randomized_order']):
                    runtime['washout'](plan['washout_sec'], pair, period)
            results.append({'pair_id': pair['pair_id'], 'periods': pair_results})
        except BaseException as exc:
            failure = exc
        finally:
            restored = recover_pilot_run(
                store, lambda payload: runtime['inspect'](pair),
                lambda deployments, guards: runtime['apply_restore'](
                    deployments, guards, pair
                ),
                lambda recovery_snapshot, live: runtime['verify_restore'](
                    recovery_snapshot, live, pair
                ), authorize=True, dry_run=False,
            )
            if restored.get('verified') is not True:
                raise RuntimeError(f'new_pilot restore failed: {restored}') from failure
        if failure is not None:
            raise failure
    return {'status': 'COMPLETE_RESTORED', 'pairs': results, 'dependencies': dependencies}


def validate_pilot_raw_period(raw_period, target, pair, period, plan):
    """Bind P2 evidence to validated raw acquisition, not hand-authored summaries."""
    if not isinstance(raw_period, dict) or set(('root', 'profile', 'ready')) - set(raw_period):
        raise ValueError('pilot period lacks raw root/profile/READY evidence')
    root = Path(raw_period['root'])
    profile = raw_period['profile']
    if (profile.get('replicas') != target or profile.get('seed') != pair['workload_seed']
            or profile.get('duration_sec') != plan['duration_sec']):
        raise ValueError('pilot raw profile target, seed or registered duration mismatch')
    meta, driver = validate_run(root, profile, plan['max_unstarted_fraction'])
    started = read_json(root / 'driver_started.json')
    expected_trace = planned_trace_identity(
        pair['scenario'], pair['load_multiplier'], profile['duration_sec'],
        pair['workload_seed'],
    )
    if expected_trace != pair['arrival_trace_hash']:
        raise ValueError('registered trace identity does not match registered duration')
    if started.get('trace_sha256') != expected_trace:
        raise ValueError('pilot emitted trace differs from registered arrival trace')
    requests = csv_rows(root / 'client_requests.csv')
    if not requests or driver['requests_completed'] != len(requests):
        raise ValueError('pilot raw client completion mismatch')
    journal = [json.loads(line) for line in (root / 'capacity_events.jsonl').read_text().splitlines()]
    snapshots = [row for row in journal if row.get('kind') == 'snapshot']
    origin = float(driver['trace_start_epoch'])
    expected_state = dict(target, **{PILOT_REDIS_SERVICE: 1})
    max_gap = max(2 * float(plan['capacity_poll_sec']), 1.0)
    if plan['warmup_sec'] + plan['valid_window_count'] * plan['window_sec'] > profile['duration_sec']:
        raise ValueError('pilot warmup plus valid windows exceeds workload duration')
    snapshot_times = [float(row['epoch']) for row in snapshots]
    if any(not math.isfinite(value) for value in snapshot_times):
        raise ValueError('pilot raw capacity observation has invalid timestamp')
    if any(b <= a for a, b in zip(snapshot_times, snapshot_times[1:])):
        raise ValueError('pilot raw capacity observations are not strictly ordered')
    valid_windows = []
    for index in range((profile['duration_sec'] - plan['warmup_sec']) // plan['window_sec']):
        start = origin + plan['warmup_sec'] + index * plan['window_sec']
        end = start + plan['window_sec']
        rows = [row for row in snapshots if start <= float(row['epoch']) < end]
        if not rows:
            continue
        # Every interval, including interior gaps, needs bounded observations.
        observed_epochs = [float(row['epoch']) for row in rows]
        coverage_gaps = ([observed_epochs[0] - start]
                         + [right - left for left, right in
                            zip(observed_epochs, observed_epochs[1:])]
                         + [end - observed_epochs[-1]])
        if any(not math.isfinite(gap) or gap < 0 or gap > max_gap
               for gap in coverage_gaps):
            continue
        if any(end > float(item['epoch']) > start
               for item in journal
               if item.get('kind') in ('action_start', 'action_end')):
            continue
        if rows and any(
                set(row.get('state', {})) != set(expected_state)
                or any(set(state) < {
                    'desired', 'ready', 'available', 'total', 'physical',
                    'pending', 'terminating'
                } for state in row['state'].values())
                for row in rows):
            raise ValueError('pilot raw capacity observation lacks READY/Pending/Terminating evidence')
        if len(rows) < 2:
            continue
        if rows and all(
            all(
                state['desired'] == expected_state[name] and state['ready'] == expected_state[name]
                and state['available'] == expected_state[name] and state['total'] == expected_state[name]
                and state['physical'] == expected_state[name]
                and state['pending'] == 0 and state['terminating'] == 0
                for name, state in row['state'].items()
            ) for row in rows
        ):
            valid_windows.append((start, end, rows))
    if len(valid_windows) < plan['valid_window_count']:
        raise ValueError('pilot raw data has insufficient stable 30s windows')
    selected_windows = valid_windows[:plan['valid_window_count']]
    selected_requests = [row for row in requests if any(
        start <= float(row['t_start']) < end for start, end, _ in selected_windows
    )]
    if len(selected_requests) < 100:
        raise ValueError('pilot stable windows have insufficient client outcomes')
    latencies = sorted(float(row['latency_ms']) for row in selected_requests)
    p95 = latencies[max(0, math.ceil(.95 * len(latencies)) - 1)]
    failures = sum(
        bool(row.get('error')) or int(row.get('status') or 0) >= 400
        for row in selected_requests
    )
    timeouts = sum('timeout' in str(row.get('error', '')).lower()
                   for row in selected_requests)
    capacity = csv_rows(root / 'node_metrics.csv')
    observed = {row['service'] for row in capacity
                if int(float(row['replicas_desired'])) == target.get(row['service'])
                and int(float(row['replicas'])) == target.get(row['service'])}
    if observed != set(target):
        raise ValueError('pilot raw capacity never observed the complete target')
    ready = raw_period['ready']
    before = raw_period.get('live_before')
    after = raw_period.get('live_after')
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError('pilot period lacks before/after ownership observations')
    before_inventory = before.get('pod_inventory', {})
    after_inventory = after.get('pod_inventory', {})
    required = ('ready', 'pending', 'terminating', 'physical')
    if any(key not in before_inventory or key not in after_inventory for key in required):
        raise ValueError('pilot period lacks complete Pod inventory evidence')
    hpa_verified = (
        before.get('ownership_ok') is True and after.get('ownership_ok') is True
        and digest(_pilot_hpa_semantic_records(_pilot_hpa_records(before.get('hpas', {}))))
        == digest(_pilot_hpa_semantic_records(_pilot_hpa_records(after.get('hpas', {}))))
    )
    window_states = [row['state'] for _, _, rows in selected_windows for row in rows]
    other_unchanged = all(
        state[field] == expected_state[name] if field != 'pending' and field != 'terminating'
        else state[field] == 0
        for state in window_states
        for name, state in state.items() if name != pair['treatment_service']
        for field in ('desired', 'ready', 'available', 'total', 'physical',
                      'pending', 'terminating')
    )
    if not hpa_verified or not other_unchanged:
        raise ValueError('pilot ownership or isolated-treatment evidence is invalid')
    window_ready = {
        name: min(state[name]['ready'] for state in window_states)
        for name in target
    }
    window_pending = {
        name: max(state[name]['pending'] for state in window_states)
        for name in target
    }
    window_terminating = {
        name: max(state[name]['terminating'] for state in window_states)
        for name in target
    }
    pod_seconds = 0.0
    for start, end, rows in selected_windows:
        # Disjoint, time-weighted intervals. All rows in a valid window have
        # matching physical counts and gaps <= max_gap; no overlap is allowed.
        boundaries = [start] + [float(row['epoch']) for row in rows[1:]] + [end]
        for row, left, right in zip(rows, boundaries, boundaries[1:]):
            if not (math.isfinite(left) and math.isfinite(right) and 0 <= left < right):
                raise ValueError('pilot Pod-seconds interval invalid')
            physical = sum(row['state'][name]['physical'] for name in expected_state)
            pod_seconds += physical * (right - left)
    evidence = {
        'pilot_id': PILOT_ID, 'pair_id': pair['pair_id'],
        'independent_run_id': pair['independent_run_id'], 'scenario': pair['scenario'],
        'load_multiplier': pair['load_multiplier'], 'workload_seed': pair['workload_seed'],
        'arrival_trace_hash': pair['arrival_trace_hash'],
        'mix_id': digest({'scenario': pair['scenario'], 'seed': pair['workload_seed']}),
        'randomized_order': pair['randomized_order'], 'period': period,
        'treatment_service': pair['treatment_service'], 'desired': dict(target),
        'ready': window_ready,
        'pending': window_pending,
        'terminating': window_terminating,
        'node_placement': ready.get('node_placement', {}),
        'stable_from': ready['stable_from'], 'stable_to': ready['stable_to'],
        'valid_window_count': len(selected_windows),
        'offered_rps': driver['planned'] / profile['duration_sec'],
        'achieved_rps': len(selected_requests) / (len(selected_windows) * plan['window_sec']),
        'client_completed_requests': len(selected_requests), 'client_p95_ms': p95,
        'error_rate': failures / len(selected_requests), 'timeout_count': timeouts,
        'censor_count': (driver.get('dropped', 0) + driver.get('unfinished', 0)
                         + driver.get('request_censored', 0)),
        'pod_seconds': pod_seconds,
        'other_replicas_unchanged': other_unchanged,
        'HPA_ownership_verified': hpa_verified,
        'source_hashes': {
            'collection': collection_lock_hashes(plan.get('_path')),
            'trace_definitions': trace_definition_hashes(),
        },
        'configuration_hash': pair['configuration_hash'],
        'trace_definition_hashes': pair['trace_definition_hashes'],
        'placebo': bool(pair.get('placebo', False)),
    }
    return evidence


class ProbeUnverified(RuntimeError):
    """A read-only capability probe could not establish evidence either way."""


def envoy_random_sampling_percentages(config_dump):
    """Extract configured HCM random-sampling percentages from an Envoy dump."""
    values = []
    stack = [config_dump]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            tracing = current.get('tracing')
            if not isinstance(tracing, dict):
                tracing = current.get('Tracing')
            if isinstance(tracing, dict):
                random_sampling = tracing.get('randomSampling', tracing.get('random_sampling'))
                if isinstance(random_sampling, dict):
                    random_sampling = random_sampling.get('value')
                if isinstance(random_sampling, (int, float)) and not isinstance(random_sampling, bool):
                    values.append(float(random_sampling))
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    if not values:
        raise ProbeUnverified('Envoy config dump has no HCM random-sampling evidence')
    if any(not math.isfinite(value) or not 0 <= value <= 100 for value in values):
        raise RuntimeError('Envoy config dump contains invalid sampling percentages')
    return values


def envoy_tracing_provider_names(config_dump):
    names = []
    stack = [config_dump]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            tracing = current.get('tracing')
            if not isinstance(tracing, dict):
                tracing = current.get('Tracing')
            if isinstance(tracing, dict):
                provider = tracing.get('provider', tracing.get('Provider'))
                if isinstance(provider, dict):
                    name = provider.get('name') or provider.get('Name')
                    typed = provider.get('typedConfig', provider.get('typed_config', {}))
                    type_name = typed.get('@type', '') if isinstance(typed, dict) else ''
                    if name:
                        names.append(str(name))
                    if type_name:
                        names.append(str(type_name))
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return names


def prometheus_job_names(config_text):
    """Extract scrape job names from the checked-in Prometheus config."""
    jobs = set(re.findall(
        r"(?m)^\s*-\s*job_name:\s*['\"]?([^'\"\s]+)", config_text
    ))
    if not jobs:
        raise ValueError('Prometheus config has no scrape jobs')
    return jobs


def probe_new_pilot_dependencies(args, plan):
    """Fail-closed SSH probes used only immediately before approved execution."""
    names = ('locust', 'prometheus', 'jaeger', 'clock', 'instrumentation')
    result = {name: {'status': 'UNVERIFIED', 'reason': 'missing SSH configuration'}
              for name in names}
    if (not args.ssh_target or not args.observability_ssh_target
            or not args.k3s_ssh_target or not args.ssh_key):
        return result
    ssh = ['ssh', '-i', str(Path(args.ssh_key).expanduser()), '-o', 'BatchMode=yes',
           '-o', 'ConnectTimeout=10', '-o', 'ControlMaster=auto',
           '-o', 'ControlPersist=120', '-o', 'ControlPath=/tmp/twin-pilot-%C']
    loadgen = ssh + [args.ssh_target]
    observability = ssh + [args.observability_ssh_target]
    k3s = ssh + [args.k3s_ssh_target]

    def command(argv):
        return subprocess.check_output(
            argv, stderr=subprocess.STDOUT, text=True, timeout=30
        ).strip()

    def run_gate(name, callback):
        try:
            details = callback()
            if details is None:
                details = {}
            if not isinstance(details, dict):
                raise RuntimeError(f"{name}: unexpected probe result type: {type(details).__name__}")
            if 'status' in details:
                raise RuntimeError(f"{name}: probe must not override status")
            result[name] = dict(status='PASS', **details)
        except ProbeUnverified as exc:
            result[name] = {'status': 'UNVERIFIED',
                            'reason': str(exc) or type(exc).__name__}
        except subprocess.CalledProcessError as exc:
            output = str(exc.output or '').lower()
            if 'connection timed out' in output or 'operation timed out' in output:
                failure_class = 'ssh_timeout'
            elif ('could not open a connection to your authentication agent' in output
                  or 'agent refused operation' in output):
                failure_class = 'ssh_agent_unavailable'
            elif 'permission denied' in output:
                failure_class = 'ssh_authentication_failure'
            elif 'could not resolve hostname' in output:
                failure_class = 'ssh_name_resolution_or_route_failure'
            else:
                failure_class = 'remote_command_failure'
            result[name] = {
                'status': 'UNVERIFIED', 'failure_class': failure_class,
                'reason': 'remote probe command exited unsuccessfully',
            }
        except (OSError, subprocess.TimeoutExpired) as exc:
            result[name] = {'status': 'UNVERIFIED',
                            'reason': str(exc) or type(exc).__name__}
        except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
            result[name] = {'status': 'FAIL',
                            'reason': str(exc) or type(exc).__name__}

    def check_locust():
        command(loadgen + [shlex.join([
            'test', '-r', f'{args.remote_dir}/run-profile-loadgen.sh'
        ])])
        command(loadgen + [shlex.join(['test', '-x', f'{args.remote_dir}/.venv/bin/locust'])])

    def check_prometheus():
        """Verify fresh, complete Istio + Kubernetes metric coverage (fail closed).

        Uses a SINGLE shell-quoted remote command per PromQL request.  An absence
        of 4xx/5xx time series is legitimate, as long as the response_code label
        is present on the actual request counter series.
        """
        base = 'http://127.0.0.1:9090'

        def prom_api(path):
            remote_cmd = shlex.join(['curl', '-fsS', '--max-time', '10', base + path])
            data = json.loads(command(observability + [remote_cmd]))
            if data.get('status') != 'success':
                raise RuntimeError(f'Prometheus API request failed: {path}')
            return data

        def query(expression):
            remote_cmd = shlex.join([
                'curl', '-fsSG', '--max-time', '10',
                '--data-urlencode', f'query={expression}', base + '/api/v1/query',
            ])
            payload = json.loads(command(observability + [remote_cmd]))
            if payload.get('status') != 'success':
                raise RuntimeError(f'Prometheus query failed: {expression}')
            return payload.get('data', {}).get('result', [])

        ready = command(observability + [
            shlex.join(['curl', '-fsS', '--max-time', '10', base + '/-/ready'])
        ])
        if 'ready' not in ready.lower():
            raise RuntimeError('Prometheus is not ready')

        prom_config_path = Path(__file__).parent.parent / 'monitoring-stack' / 'prometheus.yml'
        expected_config = prom_config_path.read_text(encoding='utf-8')
        required_jobs = prometheus_job_names(expected_config)
        prom_config = prom_api('/api/v1/status/config').get('data', {}).get('yaml', '')
        if not prom_config or prometheus_job_names(prom_config) != required_jobs:
            raise RuntimeError('live Prometheus scrape-job configuration differs from source')
        build_info = prom_api('/api/v1/status/buildinfo').get('data', {})
        expected_version = re.search(
            r'(?m)^\s*image:\s*prom/prometheus:v?([0-9][0-9.]+)\s*$',
            (Path(__file__).parent.parent / 'monitoring-stack' / 'docker-compose.yml')
            .read_text(encoding='utf-8')
        )
        if (not expected_version
                or str(build_info.get('version', '')).lstrip('v') != expected_version.group(1)):
            raise RuntimeError('running Prometheus version differs from pinned deployment image')

        targets = prom_api('/api/v1/targets?state=active').get('data', {}).get('activeTargets', [])
        up_jobs = {item.get('labels', {}).get('job') for item in targets
                   if item.get('health') == 'up'}
        if not required_jobs <= up_jobs:
            raise RuntimeError(f'Prometheus target coverage missing: {sorted(required_jobs - up_jobs)}')
        for item in targets:
            if item.get('labels', {}).get('job') in required_jobs and item.get('health') != 'up':
                raise RuntimeError(f'Prometheus required target DOWN: '
                                   f'{item.get("labels", {}).get("job")}/'
                                   f'{item.get("labels", {}).get("pod", "unknown")}: '
                                   f'{item.get("lastError", "")}')

        # Target jobs being UP does not imply all application Pods are scraped.
        istio_job = next(
            (job for job in required_jobs if job.startswith('istio-envoy-')), None
        )
        if not istio_job:
            raise RuntimeError('Prometheus config has no Istio Envoy scrape job')
        istio_targets = [item for item in targets
                         if item.get('labels', {}).get('job') == istio_job]
        if not istio_targets:
            raise RuntimeError(f'Prometheus has no {istio_job} targets')
        kubelet_job = next((job for job in required_jobs if job.startswith('kubelet-')), None)
        kubelet_targets = [item for item in targets
                           if item.get('labels', {}).get('job') == kubelet_job]
        node_payload = json.loads(command([
            'kubectl', '--context', args.kube_context, '--request-timeout=15s',
            'get', 'nodes', '-o', 'json',
        ]))
        expected_nodes = {
            item.get('metadata', {}).get('name') for item in node_payload.get('items', [])
        }
        actual_nodes = {item.get('labels', {}).get('node') for item in kubelet_targets}
        if (not kubelet_job or not expected_nodes or actual_nodes != expected_nodes
                or len(kubelet_targets) != len(actual_nodes)
                or any(item.get('health') != 'up' for item in kubelet_targets)):
            raise RuntimeError('Prometheus kubelet target/node label coverage differs from Kubernetes')
        expected_payload = json.loads(command([
            'kubectl', '--context', args.kube_context, '--request-timeout=15s',
            '-n', args.namespace, 'get', 'pods', '-o', 'json',
        ]))
        expected_pods = {
            pod.get('metadata', {}).get('name')
            for pod in expected_payload.get('items', [])
            if (pod.get('metadata', {}).get('labels', {}).get('app') in PILOT_COMPONENTS
                and (pod.get('metadata', {}).get('annotations', {}).get(
                    'sidecar.istio.io/status')
                     or any(container.get('name') == 'istio-proxy'
                            for container in pod.get('spec', {}).get('containers', []))))
            and not pod.get('metadata', {}).get('deletionTimestamp')
        }
        actual_pods = set()
        for item in istio_targets:
            labels = item.get('discoveredLabels', {})
            if labels.get('__meta_kubernetes_namespace') != args.namespace:
                continue
            pod_name = labels.get('__meta_kubernetes_pod_name')
            if pod_name:
                actual_pods.add(pod_name)
        if (not expected_pods or actual_pods != expected_pods
                or len(istio_targets) != len(actual_pods)):
            raise RuntimeError('Istio scrape pod coverage differs from Kubernetes inventory: '
                               f'expected={len(expected_pods)}, scraped={len(actual_pods)}, '
                               f'missing={sorted(expected_pods - actual_pods)}, '
                               f'extra={sorted(str(x) for x in actual_pods - expected_pods)}')

        # PromQL values are based on the CURRENT exporter labels, not legacy
        # "namespace" on Istio service request counters.
        ns = args.namespace
        metric_queries = {
            'istio_request_count': (
                f'count(istio_requests_total{{job="{istio_job}",'
                f'destination_workload_namespace="{ns}"}})'
            ),
            'istio_response_code_label': (
                f'count(istio_requests_total{{job="{istio_job}",'
                f'destination_workload_namespace="{ns}",response_code=~".+"}})'
            ),
            'istio_latency_histogram': (
                f'count(istio_request_duration_milliseconds_bucket{{'
                f'job="{istio_job}",destination_workload_namespace="{ns}"}})'
            ),
            'cpu': (f'count(container_cpu_usage_seconds_total{{namespace="{ns}",'
                    'pod=~".+",container!~"istio-proxy|istio-init|POD|"})'),
            'memory': (f'count(container_memory_working_set_bytes{{namespace="{ns}",'
                       'pod=~".+",container!~"istio-proxy|istio-init|POD|"})'),
            'network_rx': (f'count(container_network_receive_bytes_total{{namespace="{ns}",'
                           'pod=~".+",interface="eth0"})'),
            'network_tx': (f'count(container_network_transmit_bytes_total{{namespace="{ns}",'
                           'pod=~".+",interface="eth0"})'),
            'cpu_throttle': (f'count(container_cpu_cfs_throttled_periods_total{{namespace="{ns}",'
                             'pod=~".+",container!~"istio-proxy|istio-init|POD|"})'),
            'cpu_periods': (f'count(container_cpu_cfs_periods_total{{namespace="{ns}",'
                            'pod=~".+",container!~"istio-proxy|istio-init|POD|"})'),
            'cpu_requests': (f'count(kube_pod_container_resource_requests{{namespace="{ns}",'
                             'pod=~".+",container!="istio-proxy",resource="cpu"})'),
            'cpu_limits': (f'count(kube_pod_container_resource_limits{{namespace="{ns}",'
                           'pod=~".+",container!="istio-proxy",resource="cpu"})'),
            'restarts': (f'count(kube_pod_container_status_restarts_total{{namespace="{ns}",'
                         'pod=~".+",container!="istio-proxy"})'),
            'replicas_available': (
                f'count(kube_deployment_status_replicas_available{{namespace="{ns}",deployment=~".+"}})'
            ),
            'replicas_desired': (
                f'count(kube_deployment_spec_replicas{{namespace="{ns}",deployment=~".+"}})'
            ),
        }
        missing = []
        for name, expression in metric_queries.items():
            samples = query(expression)
            if not samples:
                missing.append(name)
            else:
                try:
                    count_value = float(samples[0]['value'][1])
                except (TypeError, ValueError, IndexError, KeyError):
                    raise RuntimeError(f'Prometheus metric query value malformed: {name}') from None
                if not math.isfinite(count_value) or count_value <= 0:
                    missing.append(name)
        if 'istio_request_count' in missing:
            raise ProbeUnverified(
                'Prometheus is healthy but has no retained frontend request series to '
                'verify request labels before workload'
            )
        if missing:
            raise RuntimeError(f'Prometheus raw metric coverage missing: {missing}')

        # Scrapes must be CURRENT, not merely backed by old retained time series.
        freshness_queries = {
            'target': 'max(time()-timestamp(up))',
            'istio': f'max(time()-timestamp(up{{job="{istio_job}"}}))',
            'cpu': f'max(time()-timestamp(container_cpu_usage_seconds_total{{namespace="{ns}"}}))',
            'replicas': f'max(time()-timestamp(kube_deployment_status_replicas_available{{namespace="{ns}"}}))',
        }
        interval_pattern = (
            r'(?m)^\s*scrape_interval:\s*([0-9]+(?:\.[0-9]+)?)(ms|s|m|h)?\s*$'
        )
        expected_interval = re.search(interval_pattern, expected_config)
        active_interval = re.search(interval_pattern, prom_config)
        if not expected_interval or not active_interval:
            raise RuntimeError('Prometheus scrape interval cannot be parsed')
        if expected_interval.groups() != active_interval.groups():
            raise RuntimeError('live Prometheus scrape interval differs from source')
        interval_value = float(active_interval.group(1))
        interval_scale = {'ms': .001, 's': 1.0, 'm': 60.0, 'h': 3600.0,
                          None: 1.0}[active_interval.group(2)]
        maximum_sample_age = interval_value * interval_scale * 3
        observed_ages = {}
        for label, expression in freshness_queries.items():
            samples = query(expression)
            if not samples:
                raise RuntimeError(f'Prometheus scrape freshness unavailable: {expression}')
            try:
                age = float(samples[0]['value'][1])
            except (TypeError, ValueError, KeyError, IndexError):
                raise RuntimeError('Prometheus scrape freshness malformed') from None
            if not math.isfinite(age) or age < 0 or age > maximum_sample_age:
                raise RuntimeError(f'Prometheus {label} samples are stale: age={age:.3f}s')
            observed_ages[label] = age

        token_path_match = re.search(
            r'(?m)^\s*bearer_token_file:\s*([^\s#]+)', prom_config
        )
        if not token_path_match:
            raise ProbeUnverified('Prometheus live config exposes no bearer_token_file lifetime')
        token_path = token_path_match.group(1)
        token_info_script = (
            'import base64,json,subprocess,sys; '
            'token=subprocess.check_output(["docker","exec","prometheus","cat",sys.argv[1]],'
            'stderr=subprocess.DEVNULL).decode().strip(); '
            'parts=token.split("."); '
            'payload=json.loads(base64.urlsafe_b64decode(parts[1]+"="*((4-len(parts[1])%4)%4))) '
            'if len(parts)==3 else {}; '
            'print(json.dumps({"exp":payload.get("exp")}))'
        )
        token_info_cmd = shlex.join(['python3', '-c', token_info_script, token_path])
        token_info = json.loads(command(observability + [token_info_cmd]))
        token_expiration = token_info.get('exp')
        if (isinstance(token_expiration, bool)
                or not isinstance(token_expiration, (int, float))
                or not math.isfinite(token_expiration)):
            raise ProbeUnverified('Prometheus bearer token has no verifiable expiry claim')
        required_ttl = getattr(args, 'required_monitoring_ttl_sec', None)
        if required_ttl is None:
            required_ttl = plan.get('duration_sec', 0)
        if isinstance(required_ttl, bool) or not isinstance(required_ttl, (int, float)) or required_ttl <= 0:
            raise ProbeUnverified('required monitoring credential lifetime is unavailable')
        token_ttl = token_expiration - time.time()
        if token_ttl < required_ttl:
            raise RuntimeError(
                f'Prometheus bearer token expires in {token_ttl:.0f}s, '
                f'below required {required_ttl:.0f}s'
            )

        # Diagnostic only: HTTP error series can legitimately be absent when there
        # were no errors. Don't turn zero application errors into a fake failure.
        error_series = query(
            f'count(istio_requests_total{{job="{istio_job}",'
            f'destination_workload_namespace="{ns}",response_code=~"4..|5.."}})'
        )
        return {
            'targets_up': len(istio_targets),
            'pods_covered': len(expected_pods),
            'metric_groups': sorted(metric_queries),
            'freshness_age_sec': observed_ages,
            'token_expiration_epoch': token_expiration,
            'token_ttl_sec': token_ttl,
            'required_token_ttl_sec': required_ttl,
            'observed_http_error_series': int(float(error_series[0]['value'][1]))
            if error_series else 0,
        }

    def check_jaeger():
        jaeger_compose = (
            Path(__file__).parent.parent / 'monitoring-stack' / 'docker-compose.yml'
        ).read_text(encoding='utf-8')
        expected_jaeger_version = re.search(
            r'(?m)^\s*image:\s*jaegertracing/all-in-one:v?([0-9][0-9.]+)\s*$',
            jaeger_compose
        )
        actual_image = command(observability + [
            shlex.join(['docker', 'inspect', '--format', '{{.Config.Image}}', 'jaeger'])
        ])
        if not expected_jaeger_version or actual_image.split(':')[-1] != expected_jaeger_version.group(1):
            raise RuntimeError('running Jaeger version differs from pinned deployment image')
        services = json.loads(command(observability + [
            'curl -fsS --max-time 10 http://127.0.0.1:16686/api/services'
        ]))
        if not isinstance(services.get('data'), list):
            raise RuntimeError('Jaeger services API malformed')
        frontend_service = next(
            (name for name in (f'frontend.{args.namespace}', 'frontend')
             if name in services['data']),
            None,
        )
        if frontend_service is None:
            raise ProbeUnverified('Jaeger API is reachable but has no registered frontend service')
        traces = json.loads(command(observability + [
            'curl -fsS --max-time 10 '
            + shlex.quote(
                f'http://127.0.0.1:16686/api/traces?service={frontend_service}&limit=1&lookback=1h'
            )
        ]))
        if not traces.get('data'):
            raise ProbeUnverified('Jaeger API is reachable but has no recent frontend trace')

        telemetry = json.loads(command([
            'kubectl', '--context', args.kube_context, '--request-timeout=15s',
            'get', 'telemetry', '-A', '-o', 'json',
        ]))
        telemetry_items = telemetry.get('items', [])
        if (len(telemetry_items) != 1
                or telemetry_items[0].get('metadata', {}).get('name') != 'mesh-default'
                or telemetry_items[0].get('metadata', {}).get('namespace') != 'istio-system'):
            raise RuntimeError('effective tracing policy has unreviewed Telemetry overrides')
        tracing = telemetry_items[0].get('spec', {}).get('tracing', [])
        if (len(tracing) != 1
                or tracing[0].get('randomSamplingPercentage') != 10
                or [item.get('name') for item in tracing[0].get('providers', [])]
                != ['external-jaeger']):
            raise RuntimeError('mesh Telemetry is not configured for external Jaeger at 10%')

        pods = json.loads(command([
            'kubectl', '--context', args.kube_context, '--request-timeout=15s',
            '-n', args.namespace, 'get', 'pods', '-o', 'json',
        ])).get('items', [])
        app_pods = [
            pod for pod in pods
            if pod.get('metadata', {}).get('labels', {}).get('app') in PILOT_COMPONENTS
            and not pod.get('metadata', {}).get('deletionTimestamp')
        ]
        if not app_pods:
            raise RuntimeError('Kubernetes inventory has no application Pods for tracing checks')
        sampling_by_pod = {}
        providers_by_pod = {}
        for pod in app_pods:
            metadata = pod.get('metadata', {})
            name = metadata.get('name')
            containers = pod.get('spec', {}).get('containers', [])
            if not any(item.get('name') == 'istio-proxy' for item in containers):
                raise RuntimeError(f'{name}: application Pod has no Istio proxy')
            statuses = pod.get('status', {}).get('containerStatuses', [])
            proxy_ready = any(item.get('name') == 'istio-proxy' and item.get('ready') is True
                              for item in statuses)
            if not proxy_ready:
                raise ProbeUnverified(f'{name}: Istio proxy is not Ready for runtime sampling inspection')
            config_text = command([
                'kubectl', '--context', args.kube_context, '--request-timeout=15s',
                '-n', args.namespace, 'exec', name, '-c', 'istio-proxy', '--',
                'pilot-agent', 'request', 'GET', 'config_dump',
            ])
            config_dump = json.loads(config_text)
            percentages = envoy_random_sampling_percentages(config_dump)
            providers = envoy_tracing_provider_names(config_dump)
            if any(not math.isclose(value, 10.0, rel_tol=0, abs_tol=.01)
                   for value in percentages):
                raise RuntimeError(f'{name}: effective Envoy sampling is not 10%: {percentages}')
            if not any('zipkin' in value.lower() for value in providers):
                raise RuntimeError(f'{name}: effective Envoy tracing provider is not Zipkin/Jaeger')
            sampling_by_pod[name] = percentages
            providers_by_pod[name] = sorted(set(providers))
        return {
            'services': services['data'],
            'frontend_service': frontend_service,
            'frontend_traces': len(traces['data']),
            'sampling_by_pod': sampling_by_pod,
            'providers_by_pod': providers_by_pod,
        }

    def check_clock():
        """Check synchronized clock, actual NTP server and conservative SSH bound.

        `timedatectl show -p NTPService` is NOT a portable proof of the NTP
        source.  For the observed Ubuntu systemd-timesyncd nodes, show-timesync
        exposes ServerName / ServerAddress.  Chrony is a supported fallback.
        """
        maximum = min(args.max_clock_skew_ms / 1000.0, plan['max_clock_error_sec'])
        measurements = {}
        sources = {}
        def host_command(target, command_text):
            return command(target + [command_text] if target else shlex.split(command_text))

        clock_targets = [
            ('controller', []), ('loadgen', loadgen),
            ('observability', observability), ('k3s-control-plane', k3s),
        ]
        node_payload = json.loads(command([
            'kubectl', '--context', args.kube_context, '--request-timeout=15s',
            'get', 'nodes', '-o', 'json',
        ]))
        k3s_user = args.k3s_ssh_target.split('@', 1)[0] if '@' in args.k3s_ssh_target else ''
        if not k3s_user:
            raise RuntimeError('K3s SSH target must include a user to inspect worker clocks')
        for node in node_payload.get('items', []):
            labels = node.get('metadata', {}).get('labels', {})
            if labels.get('node-role') == 'control-plane':
                continue
            addresses = {item.get('type'): item.get('address')
                         for item in node.get('status', {}).get('addresses', [])}
            internal_ip = addresses.get('InternalIP')
            name = node.get('metadata', {}).get('name')
            if not internal_ip or not name:
                raise RuntimeError('Kubernetes worker lacks an identity or InternalIP')
            worker = ssh + ['-J', args.k3s_ssh_target, f'{k3s_user}@{internal_ip}']
            clock_targets.append((f'worker-{name}', worker))

        def ntp_error_bound(target):
            try:
                status_text = host_command(target, 'timedatectl timesync-status')
                offset_match = re.search(
                    r'(?im)^\s*Offset:\s*([+-]?[0-9.]+)\s*(ns|us|ms|s)\s*$', status_text
                )
                delay_match = re.search(
                    r'(?im)^\s*Delay:\s*([+-]?[0-9.]+)\s*(ns|us|ms|s)\s*$', status_text
                )
                if offset_match and delay_match:
                    scales = {'ns': 1e-9, 'us': 1e-6, 'ms': 1e-3, 's': 1.0}
                    offset = float(offset_match.group(1)) * scales[offset_match.group(2).lower()]
                    delay = abs(float(delay_match.group(1))) * scales[delay_match.group(2).lower()]
                    return abs(offset) + delay / 2
            except (OSError, ValueError, subprocess.CalledProcessError,
                    subprocess.TimeoutExpired):
                pass
            try:
                tracking = host_command(target, 'chronyc tracking')
                system_match = re.search(
                    r'(?im)^System time\s*:\s*([0-9.eE+-]+)\s+seconds\s+(?:fast|slow)',
                    tracking
                )
                dispersion_match = re.search(
                    r'(?im)^Root dispersion\s*:\s*([0-9.eE+-]+)\s+seconds', tracking
                )
                if system_match and dispersion_match:
                    return abs(float(system_match.group(1))) + float(dispersion_match.group(1))
            except (OSError, ValueError, subprocess.CalledProcessError,
                    subprocess.TimeoutExpired):
                pass
            raise ProbeUnverified('NTP source error bound is unavailable')

        for label, target in clock_targets:
            synchronized = host_command(
                target, 'timedatectl show -p NTPSynchronized --value'
            ).strip().lower()
            if synchronized not in ('yes', 'true'):
                raise RuntimeError(f'{label}: NTP is not synchronized')

            # Prefer source-backed timesync data instead of NTPService property,
            # which is empty on this deployment even when sync is healthy.
            source = ''
            try:
                timesync_data = host_command(
                    target, 'timedatectl show-timesync -p ServerName -p ServerAddress'
                )
                values = dict(
                    line.split('=', 1) for line in timesync_data.splitlines()
                    if '=' in line
                )
                source = values.get('ServerAddress') or values.get('ServerName') or ''
            except (OSError, ValueError, subprocess.CalledProcessError,
                    subprocess.TimeoutExpired):
                pass
            if not source:
                # Common fallback for active systemd-timesyncd with older versions.
                try:
                    status_text = host_command(target, 'timedatectl timesync-status')
                    match = re.search(r'(?m)^\s*Server:\s*(\S+)', status_text)
                    if match:
                        source = match.group(1)
                except (OSError, ValueError, subprocess.CalledProcessError,
                        subprocess.TimeoutExpired):
                    pass
            if not source:
                # Chrony-managed nodes can report NTP synchronization without
                # running systemd-timesyncd. Keep the source test fail-closed.
                try:
                    tracking = host_command(target, 'chronyc tracking')
                    reference = re.search(r'(?m)^Reference ID\s*:\s*(\S+)', tracking)
                    leap = re.search(r'(?m)^Leap status\s*:\s*Normal\s*$', tracking)
                    if reference and leap:
                        source = 'chrony:' + reference.group(1)
                except (OSError, ValueError, subprocess.CalledProcessError,
                        subprocess.TimeoutExpired):
                    pass
            if not source:
                raise ProbeUnverified(f'{label}: synchronized NTP source cannot be established')

            ntp_bound = ntp_error_bound(target)
            if not math.isfinite(ntp_bound) or ntp_bound > maximum:
                raise RuntimeError(f'{label}: NTP error bound {ntp_bound * 1000:.1f}ms '
                                   f'exceeds {maximum * 1000:.1f}ms')
            if label == 'controller':
                bound, offset, uncertainty = ntp_bound, 0.0, ntp_bound
            else:
                bound, offset, uncertainty = remote_clock_error_bound(target, samples=15)
                bound = max(bound, ntp_bound)
            measurements[label] = {
                'bound_sec': bound, 'offset_sec': offset,
                'uncertainty_sec': uncertainty, 'ntp_bound_sec': ntp_bound,
            }
            sources[label] = source
            if not all(math.isfinite(v) for v in (bound, offset, uncertainty)) or bound > maximum:
                raise RuntimeError(f'{label}: clock bound {bound * 1000:.1f}ms exceeds '
                                   f'{maximum * 1000:.1f}ms; synchronize both the '
                                   'controller clock and the remote node before profiling')
        return {'measurements': measurements, 'ntp_sources': sources,
                'max_clock_error_sec': maximum}

    def check_instrumentation():
        # The collector imports calibration.py at runtime. Checking only
        # collect_metrics.py missed the previously observed `inspectx` import
        # fault on an out-of-sync loadgen VM.
        files = ('locustfile.py', 'arrival_models.py', 'collect_metrics.py',
                 'calibration.py', 'run-profile-loadgen.sh', 'scenarios/mmpp.py')
        local = Path(__file__).parent
        for name in files:
            expected = hashlib.sha256((local / name).read_bytes()).hexdigest()
            actual = command(loadgen + [shlex.join([
                'sha256sum', f'{args.remote_dir}/{name}'
            ])]).split()[0]
            if actual != expected:
                raise RuntimeError(f'instrumentation hash mismatch: {name}')
        # The same Python environment used by the loadgen must be able to
        # import calibration.py, otherwise the collector aborts after mutation.
        python_check = (f'cd {shlex.quote(args.remote_dir)} && '
                        + shlex.join(['.venv/bin/python', '-c', 'import calibration']))
        command(loadgen + [python_check])

    for name, callback in (
            ('locust', check_locust), ('prometheus', check_prometheus),
            ('jaeger', check_jaeger), ('clock', check_clock),
            ('instrumentation', check_instrumentation)):
        run_gate(name, callback)
    return result


def make_new_pilot_runtime(args, plan):
    """Concrete adapter over the reviewed Kubernetes/SSH acquisition primitives."""
    if not args.kube_context:
        raise ValueError('new_pilot live runtime requires --kube-context')
    if not all((args.ssh_target, args.observability_ssh_target,
                args.k3s_ssh_target, args.ssh_key)):
        raise ValueError('new_pilot live runtime requires all SSH targets and --ssh-key')
    kubectl = ['kubectl', '--context', args.kube_context, '--request-timeout=15s',
               '-n', args.namespace]
    ssh_base = ['ssh', '-i', str(Path(args.ssh_key).expanduser()), '-o', 'BatchMode=yes',
                '-o', 'ConnectTimeout=10', '-o', 'ControlMaster=auto',
                '-o', 'ControlPersist=120', '-o', 'ControlPath=/tmp/twin-pilot-%C']
    loadgen_ssh = ssh_base + [args.ssh_target]
    snapshots = {}
    ready_history = {}

    def inspect(pair):
        deployments = json.loads(command(kubectl + ['get', 'deployments', '-o', 'json']))
        hpas = json.loads(command(kubectl + ['get', 'hpa', '-o', 'json']))
        replicasets = json.loads(command(kubectl + ['get', 'replicasets', '-o', 'json']))
        pods = json.loads(command(kubectl + ['get', 'pods', '-o', 'json']))
        inventory = build_pilot_pod_inventory(
            pods, replicasets, max_total=plan['max_total_app_pods'], observed_at=time.time()
        )
        items = deployments.get('items', [])
        ownership_ok = not any(
            item.get('spec', {}).get('scaleTargetRef', {}).get('kind') == 'Deployment'
            and item.get('spec', {}).get('scaleTargetRef', {}).get('name') in PILOT_COMPONENTS
            for item in hpas.get('items', [])
        ) and not detect_pilot_scaling_actors(items)
        return {
            'ownership_ok': ownership_ok, 'namespace': args.namespace,
            'context': args.kube_context, 'deployments': deployments, 'hpas': hpas,
            'pod_inventory': inventory, 'observed_at': inventory['observed_at'],
            'authoritative': True,
            'ready_observations': list(ready_history.get(pair['pair_id'], [])),
        }

    def snapshot(pair):
        live = inspect(pair)
        value = build_pilot_recovery_snapshot(
            live['deployments'], live['hpas'], live['pod_inventory'], args.namespace,
            args.kube_context, pair['independent_run_id'],
            config_hash=pair['configuration_hash'], trace_hash=pair['arrival_trace_hash'],
            observed_at=live['observed_at'],
        )
        snapshots[pair['pair_id']] = value
        return value

    def registered_targets():
        base = dict(plan['configurations'][0])
        return {name: ([1, 2] if name == 'frontend' else [base[name]]) for name in base}

    def scale(target, _guards, pair):
        snap = snapshots[pair['pair_id']]
        pilot_budget(plan, target)
        for service in SERVICES:
            live = inspect(pair)
            guards = validate_pilot_restore_guard(snap, live, registered_targets())
            inventory = live.get('pod_inventory')
            if not isinstance(inventory, dict) or any(
                    key not in inventory for key in ('ready', 'pending', 'terminating', 'physical')):
                raise RuntimeError('new_pilot scale lacks complete Pod inventory')
            pilot_budget(plan, target, inventory)
            current = _pilot_deployment_identity(
                next(item for item in live['deployments']['items']
                     if item.get('metadata', {}).get('name') == service)
            )['desired']
            if current == target[service]:
                continue
            subprocess.run(
                guarded_scale_command(kubectl, service, target[service], guards[service]),
                check=True, timeout=30,
            )

    def wait_ready(target, seconds, pair, label):
        # Every missed poll or ownership drift resets the complete READY clock.
        observations = []
        stable_from = None
        deadline = time.monotonic() + seconds + 300
        max_gap = 2 * float(plan['capacity_poll_sec'])
        while time.monotonic() <= deadline:
            live = inspect(pair)
            by_name = {item.get('metadata', {}).get('name'): item
                       for item in live['deployments'].get('items', [])}
            inventory = live['pod_inventory']
            expected = dict(target, **{PILOT_REDIS_SERVICE: 1})
            healthy = (live.get('ownership_ok') is True
                and all(
                    name in by_name
                    and _pilot_deployment_identity(by_name[name])['desired'] == count
                    and _pilot_deployment_identity(by_name[name])['ready'] == count
                    and _pilot_deployment_identity(by_name[name])['available'] == count
                    and inventory['ready'].get(name) == count
                    and inventory['physical'].get(name) == count
                    for name, count in expected.items()
                ) and not sum(inventory['pending'].values())
                and not sum(inventory['terminating'].values()))
            observed_at = float(live['observed_at'])
            observation = {
                'observed_at': observed_at, 'ready': healthy, 'health_ok': healthy,
                'state_valid': live['ownership_ok'],
                'pending': sum(inventory['pending'].values()),
                'terminating': sum(inventory['terminating'].values()),
                'unexpected_replicas': not healthy,
            }
            gap_ok = (not observations or
                      0 < observed_at - observations[-1]['observed_at'] <= max_gap)
            observations.append(observation)
            if not healthy or not gap_ok:
                stable_from = observed_at if healthy and gap_ok else None
            elif stable_from is None:
                stable_from = observed_at
            if stable_from is not None and observed_at - stable_from >= seconds:
                ready_history[pair['pair_id']] = observations
                return {'stable_from': stable_from, 'stable_to': observed_at,
                        'observations': observations, 'inventory': inventory,
                        'node_placement': live['pod_inventory'].get('node_placement', {})}
            time.sleep(plan['capacity_poll_sec'])
        raise RuntimeError(f'new_pilot READY stability timeout: {label}')

    def run_period(pair, period, level, target, ready):
        # Pair registration hashes the canonical full-duration trace. Replaying a
        # shorter period would silently change both arrivals and trace identity.
        duration = plan['duration_sec']
        period_plan = dict(plan, duration_sec=duration)
        live_before = inspect(pair)
        profile = {
            'pilot_id': plan['pilot_id'], 'pair_id': pair['pair_id'],
            'independent_run_id': pair['independent_run_id'], 'period': period,
            'level': level, 'protocol': TWIN_PROTOCOL, 'scenario': pair['scenario'],
            'seed': pair['workload_seed'], 'load_multiplier': pair['load_multiplier'],
            'duration_sec': duration, 'drain_sec': plan['drain_sec'],
            'replicas': dict(target), 'schedule': [],
            'max_action_lateness_sec': plan['max_action_lateness_sec'],
            'execution_schema_version': plan.get('schema_version', 1),
            'collection_lock_sha256': collection_lock_sha256(plan.get('_path')),
        }
        root = Path(args.output) / pair['pair_id'] / f'period-{period}-{level}'
        if root.exists():
            raise RuntimeError(f'pilot raw period already exists: {root}')
        root.mkdir(parents=True)
        remote = f'{args.remote_results}/{pair["pair_id"]}/period-{period}-{level}'
        remote_command = [
            'env', f'TRACE_SAMPLING_PERCENTAGE={plan["sampling_percentage"]}',
            f'NAMESPACE={args.namespace}', f'LOAD_MULTIPLIER={pair["load_multiplier"]}',
            f'DRAIN_SEC={plan["drain_sec"]}',
            f'COLLECTION_PROTOCOL_VERSION={PROTOCOL_VERSION}',
            'COLLECTION_LOCK_JSON=' + json.dumps(collection_lock_hashes(plan.get('_path')),
                                                 separators=(',', ':')),
            'PROFILE_CELL_JSON=' + json.dumps(profile, separators=(',', ':')),
            'setsid', 'timeout', '--signal=TERM', '--kill-after=15s',
            str(duration + plan['drain_sec'] + plan['collection_timeout_sec'] + 120),
            'bash', f'{args.remote_dir}/run-profile-loadgen.sh', pair['scenario'],
            str(pair['workload_seed']), str(duration), str(plan['sampling_percentage']),
            str(args.max_concurrent or plan['max_concurrent']), remote,
        ]
        clock_measurement = remote_clock_error_bound(loadgen_ssh)
        max_clock_error = min(args.max_clock_skew_ms / 1000.0, plan['max_clock_error_sec'])
        if (not all(math.isfinite(value) for value in clock_measurement)
                or clock_measurement[0] > max_clock_error):
            raise RuntimeError('new_pilot period clock drift exceeds permitted bound')
        failure = None
        process = None
        with (root / 'loadgen.log').open('x', encoding='utf-8') as log:
            try:
                process = subprocess.Popen(
                    loadgen_ssh + [shlex.join(remote_command)], stdout=log, stderr=log
                )
                returncode = execute_capture(
                    process, loadgen_ssh, remote, kubectl, period_plan, profile,
                    root / 'capacity_events.jsonl', clock_measurement,
                )
            except BaseException as exc:
                failure = exc
                returncode = process.poll() if process is not None else None
            finally:
                if process is not None:
                    confirm_remote_stopped(loadgen_ssh, remote, process, abort=failure is not None)
        transport = shlex.join(loadgen_ssh[:-1])
        subprocess.run([
            'rsync', '-a', '--timeout=120', '-e', transport,
            f'{args.ssh_target}:{shlex.quote(remote)}/', str(root) + '/',
        ], check=True, timeout=600)
        if failure is not None:
            raise loadgen_failure_with_evidence(failure, root)
        if returncode:
            raise RuntimeError(f'pilot loadgen/collector failed ({returncode})')
        live_after = inspect(pair)
        return {'root': root, 'profile': profile, 'pair': pair, 'period': period,
                'level': level, 'target': target, 'ready': ready,
                'live_before': live_before, 'live_after': live_after}

    def washout(seconds, pair, period):
        # Observe Pod stability during the registered no-load interval. This
        # catches state drift; it does NOT establish zero statistical carryover.
        if seconds <= 0:
            raise ValueError('new_pilot washout interval must be positive')
        initial = inspect(pair)
        expected = {
            name: _pilot_deployment_identity(item)['desired']
            for item in initial['deployments']['items']
            if item.get('metadata', {}).get('name') in PILOT_COMPONENTS
        }
        if set(expected) != PILOT_COMPONENTS:
            raise RuntimeError('washout inventory is incomplete')
        deadline = time.monotonic() + seconds
        while True:
            live = inspect(pair)
            inventory = live['pod_inventory']
            current = {
                name: _pilot_deployment_identity(item)
                for item in live['deployments']['items']
                if (name := item.get('metadata', {}).get('name')) in PILOT_COMPONENTS
            }
            if (live.get('ownership_ok') is not True or set(current) != PILOT_COMPONENTS
                    or any(current[name]['desired'] != target
                           or current[name]['ready'] != target
                           or current[name]['available'] != target
                           or inventory['physical'].get(name) != target
                           or inventory['ready'].get(name) != target
                           for name, target in expected.items())
                    or sum(inventory['pending'].values())
                    or sum(inventory['terminating'].values())):
                raise RuntimeError(f'new_pilot washout state drift: period={period}')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(float(plan['capacity_poll_sec']), remaining))
        return {'elapsed_sec_at_least': seconds,
                'pod_state_stable': True, 'carryover_eliminated': 'NOT_ESTABLISHED'}

    def apply_restore(deployments, guards, pair):
        target = {name: identity['desired'] for name, identity in deployments.items()
                  if name in SERVICES}
        scale(target, guards, pair)
        wait_ready(target, max(plan['stable_ready_sec'], plan['recovery_sec']),
                   pair, 'restore')

    def verify_restore(snapshot_value, live, pair):
        history = ready_history.get(pair['pair_id'], [])
        history = fresh_restore_ready_observations(snapshot_value, live, history)
        stable_from = history[0]['observed_at'] if history else time.time()
        return verify_pilot_restore(
            snapshot_value, live['deployments'], live['hpas'], live['pod_inventory'],
            stable_from=stable_from, observed_at=live['observed_at'],
            minimum_observation_epoch=None, ready_observations=history,
            stable_ready_sec=plan['stable_ready_sec'], max_total=plan['max_total_app_pods'],
            poll_interval_sec=plan['capacity_poll_sec'],
        )

    return {
        'probe_dependencies': lambda: probe_new_pilot_dependencies(args, plan),
        'snapshot': snapshot, 'inspect': inspect, 'scale': scale,
        'wait_ready': wait_ready, 'run_period': run_period,
        'validate_period': lambda raw, target, pair, period: validate_pilot_raw_period(
            raw, target, pair, period, plan
        ),
        'washout': washout, 'apply_restore': apply_restore,
        'verify_restore': verify_restore,
    }


def run_new_pilot(args, runtime=None):
    plan = load_plan(args.plan, args.profile)
    plan['_path'] = args.plan
    protocol = new_pilot_plan(plan)
    print(json.dumps(protocol, indent=2, sort_keys=True))
    if args.pilot_execute:
        if not args.approved_pilot_execution:
            raise RuntimeError(
                'new_pilot execution is fail-closed: pass --approved-pilot-execution '
                'only after protocol review and explicit user approval'
            )
        preflight = new_pilot_read_only_preflight(args, plan)
        # The read-only inventory probe reports UNKNOWN solely because its
        # SSH dependencies have not yet been checked. Only that narrow UNKNOWN
        # is eligible for the separately gated live execution path.
        if (preflight.get('status') not in ('UNKNOWN', 'PASS')
                or preflight.get('reason_codes') != []
                or preflight.get('baseline_restorable') is not True
                or preflight.get('hpa_ownership_verified') is not True
                or preflight.get('budget', {}).get('actual_budget_valid') is not True
                or preflight.get('budget', {}).get('ready_total') != preflight.get('budget', {}).get('desired_total')
                or preflight.get('budget', {}).get('physical_total') != preflight.get('budget', {}).get('desired_total')
                or preflight.get('hpa_count') != 0
                or preflight.get('node_mapping_mismatch') != []
                or any(node.get('ready') is not True for node in preflight.get('nodes', []))
                or not preflight.get('nodes')):
            raise RuntimeError('new_pilot execution read-only preflight did not satisfy admission')
        if not args.pilot_pair_id:
            raise RuntimeError('--pilot-pair-id is required for one-pair execution')
        if runtime is None:
            runtime = make_new_pilot_runtime(args, plan)
        runtime = dict(runtime)
        runtime['probe_dependencies'] = lambda: probe_new_pilot_dependencies(args, plan)
        runtime['validate_period'] = lambda raw, target, pair, period: validate_pilot_raw_period(
            raw, target, pair, period, plan
        )
        return execute_new_pilot_guarded(
            plan, protocol, preflight, runtime, Path(args.output) / '_recovery',
            args.pilot_pair_id,
        )
    if args.preflight_only:
        result = new_pilot_read_only_preflight(args, plan)
        dependencies = probe_new_pilot_dependencies(args, plan)
        result['dependencies'] = dependencies
        statuses = {value['status'] for value in dependencies.values()}
        if result['status'] != 'BLOCKED':
            if 'BLOCKED' in statuses:
                result['status'] = 'BLOCKED'
                result.setdefault('reason_codes', []).append('DEPENDENCY_BLOCKED')
            elif statuses == {'PASS'}:
                result['status'] = 'PASS'
            else:
                result['status'] = 'UNKNOWN'
        print(json.dumps(result, indent=2, sort_keys=True))
        if result.get('status') != 'PASS':
            raise SystemExit(2)  # Avoid false-positive success in shell automation.
    else:
        print('new_pilot dry-run PASS: no workload, scaling, HPA mutation, or data collection started.')


def span_drop_counters(payload):
    counters={}
    for line in payload.splitlines():
        if not line or line.startswith('#'): continue
        parts=line.rsplit(None,1)
        if len(parts)!=2: continue
        name=parts[0].split('{',1)[0]
        if re.search(r'(spans_dropped|spans_rejected|refused_spans)(?:_total)?$',name):
            value=float(parts[1])
            if not math.isfinite(value) or value<0: raise ValueError('invalid Jaeger drop counter')
            counters[parts[0]]=value
    return counters


def parse_df_available_kib(output):
    """Parse the final POSIX `df -Pk` data row."""
    rows = [line.split() for line in output.splitlines() if line.strip()]
    if len(rows) < 2 or len(rows[-1]) < 4:
        raise ValueError('cannot parse df -Pk output')
    value = int(rows[-1][3])
    if value < 0:
        raise ValueError('negative available disk reported')
    return value


def cpu_quantity_cores(value):
    """Parse the Kubernetes CPU quantity forms used by the deployment templates."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        cores = float(value)
    elif isinstance(value, str):
        text = value.strip()
        units = {'n': 1e-9, 'u': 1e-6, 'm': 1e-3}
        suffix = text[-1:] if text else ''
        try:
            cores = float(text[:-1]) * units[suffix] if suffix in units else float(text)
        except ValueError:
            raise ValueError(f'invalid Kubernetes CPU quantity: {value!r}') from None
    else:
        raise ValueError(f'invalid Kubernetes CPU quantity: {value!r}')
    if not math.isfinite(cores) or cores <= 0:
        raise ValueError(f'invalid Kubernetes CPU quantity: {value!r}')
    return cores


def validate_envelope_cpu_limits(plan, deployments):
    """Bind rho_peak denominators to the live application-container CPU limits."""
    expected = plan['envelope_gate']['cpu_limit_cores_per_pod']
    for service, registered_limit in expected.items():
        if service not in deployments:
            raise RuntimeError(f'envelope service deployment missing: {service}')
        containers = deployments[service]['spec']['template']['spec'].get('containers', [])
        application = [container for container in containers
                       if container.get('name') != 'istio-proxy']
        if len(application) != 1:
            raise RuntimeError(
                f'{service}: expected exactly one application container for envelope validation'
            )
        actual_value = application[0].get('resources', {}).get('limits', {}).get('cpu')
        actual = cpu_quantity_cores(actual_value)
        expected_value = float(registered_limit)
        if not math.isclose(actual, expected_value, rel_tol=0, abs_tol=1e-12):
            raise RuntimeError(
                f'{service}: live CPU limit {actual:g} cores differs from '
                f'registered envelope {expected_value:g} cores'
            )


def remote_clock_error_bound(ssh, samples=15):
    """Return the lowest-delay midpoint clock bound from repeated samples.

    The SSH base enables ControlPersist, so these probes reuse an established
    connection. Including a fresh SSH handshake in a single sample can add
    hundreds of milliseconds of uncertainty and falsely fail a 100 ms gate.
    GNU date is used instead of starting a Python interpreter for every sample;
    the latter adds avoidable process-start latency to the uncertainty interval.
    Each sample yields a conservative error bound. Selecting the smallest
    complete bound across repeated probes remains conservative while avoiding
    a false failure caused by one asymmetric SSH round trip.
    """
    if samples < 1:
        raise ValueError('clock probe requires at least one sample')
    measured = []
    for _ in range(samples):
        before = time.time_ns()
        remote_ns = int(command(ssh + ['date +%s%N']))
        after = time.time_ns()
        midpoint = (before + after) / 2
        offset = (remote_ns - midpoint) / 1e9
        uncertainty = (after - before) / 2e9
        measured.append((abs(offset) + uncertainty, offset, uncertainty))
    return min(measured, key=lambda item: item[0])


def directory_bytes(path):
    return sum(item.stat().st_size for item in Path(path).rglob('*') if item.is_file())


def storage_estimate(smoke_root, plan):
    """Extrapolate exported artifacts from validated smoke runs.

    Jaeger Badger is bounded by the configured 3h TTL, so the estimate reports
    peak store input rather than incorrectly multiplying Badger by all 21h.
    """
    samples = []
    for meta_path in Path(smoke_root).glob('*/meta.json'):
        folder = meta_path.parent
        try:
            meta = read_json(meta_path)
            validate_run(folder)
            if meta['duration_sec'] <= 0:
                continue
            profile = meta['profiling']
            multiplier = float(profile['load_multiplier'])
            if multiplier <= 0 or profile['scenario'] not in plan['scenarios']:
                continue
            total_rate = directory_bytes(folder) / meta['duration_sec']
            spans = folder / 'jaeger_server_spans.csv'
            node = folder / 'node_metrics.csv'
            samples.append(dict(
                scenario=profile['scenario'],
                multiplier=multiplier,
                total=total_rate,
                spans=spans.stat().st_size / meta['duration_sec'] if spans.is_file() else 0,
                prometheus=node.stat().st_size / meta['duration_sec'] if node.is_file() else 0,
            ))
        except (KeyError, OSError, ValueError, json.JSONDecodeError):
            continue
    if not samples:
        return None
    by_scenario = {
        scenario: [sample for sample in samples if sample['scenario'] == scenario]
        for scenario in plan['scenarios']
    }
    cells = execution_cells(plan)

    def projected_rate(cell, key, scale_with_load):
        candidates = by_scenario[cell['scenario']]
        if not candidates:
            return 0
        if scale_with_load:
            # Smoke is intentionally collected at load 0.5. Scale trace/client
            # volume to each main cell instead of treating that low-load byte
            # rate as representative of the 1.0/1.5 cells. max() is deliberate:
            # storage is a safety guard, not an unbiased statistical estimate.
            return max(sample[key] / sample['multiplier'] * cell['load_multiplier']
                       for sample in candidates)
        return max(sample[key] for sample in candidates)

    exported = sum(projected_rate(cell, 'total', True) * plan['duration_sec']
                   for cell in cells)
    prometheus = sum(projected_rate(cell, 'prometheus', False) * plan['duration_sec']
                     for cell in cells)
    spans = sum(projected_rate(cell, 'spans', True) * plan['duration_sec']
                for cell in cells)
    max_main_multiplier = max(cell['load_multiplier'] for cell in cells)
    peak_span_rate = max(
        sample['spans'] / sample['multiplier'] * max_main_multiplier
        for sample in samples
    )
    return dict(
        smoke_samples=len(samples),
        covered_scenarios=sorted(scenario for scenario, values in by_scenario.items() if values),
        exported_bytes=exported,
        prometheus_export_bytes=prometheus,
        client_and_other_bytes=max(0, exported - spans - prometheus),
        # Conservative Badger overhead factor; TTL is pinned to 3h in Compose.
        jaeger_peak_bytes=peak_span_rate * 3 * 3600 * 3.0,
    )


def write_progress(path, plan, context_hash, completed, total, status, current=None, error=None):
    payload = dict(
        schema_version=1,
        plan_sha256=digest(plan),
        cluster_context_sha256=context_hash,
        status=status,
        completed_cell_ids=sorted(completed),
        completed_count=len(completed),
        total_count=total,
        current_cell_id=current,
        error=error,
        updated_epoch=time.time(),
        note='Validated run directories are the resume source of truth; this file is an atomic checkpoint.',
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def validate_csv_contract(path, required_columns):
    path = Path(path)
    with path.open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or ())
        if not set(required_columns) <= fields:
            raise ValueError(f'{path}: missing CSV columns {sorted(set(required_columns)-fields)}')
        if next(reader, None) is None:
            raise ValueError(f'{path}: CSV contains no data rows')


def validate_app_pod(pod):
    """Validate application readiness and either legacy or native Istio sidecar.

    Kubernetes native sidecars are restartable init containers, so inspecting
    only spec.containers/containerStatuses incorrectly reports them as missing.
    Ordinary completed init containers are not required to remain Ready.
    """
    metadata = pod.get('metadata', {})
    status = pod.get('status', {})
    spec = pod.get('spec', {})
    name = metadata.get('name', '<unknown>')
    app_statuses = status.get('containerStatuses', [])
    init_statuses = status.get('initContainerStatuses', [])
    declared = {
        container.get('name')
        for key in ('containers', 'initContainers')
        for container in spec.get(key, [])
    }
    status_by_name = {
        item.get('name'): item
        for item in (*app_statuses, *init_statuses)
    }
    if status.get('phase') != 'Running' or not app_statuses or not all(
            item.get('ready') for item in app_statuses):
        raise RuntimeError(f'{name}: pod/application containers are not Ready')
    proxy = status_by_name.get('istio-proxy')
    if 'istio-proxy' not in declared or proxy is None or not proxy.get('ready'):
        raise RuntimeError(f'{name}: Istio proxy is missing or not Ready')


@contextmanager
def campaign_lock(args):
    """Atomic create, no TTL-based takeover of a potentially active experiment."""
    import fcntl  # Live controller is Linux; offline preview/tests stay portable.
    local=Path('/tmp/digital-twin-profiling-controller.lock')
    with local.open('a+') as stream:
        try: fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('another local profiling controller holds the lock')
        token=uuid.uuid4().hex
        kube=['kubectl','--request-timeout=15s','-n',args.namespace]
        name='digital-twin-profiling-lock'
        obj=dict(apiVersion='v1',kind='ConfigMap',metadata=dict(name=name,namespace=args.namespace),
                 data=dict(holder=token,output=str(Path(args.output).resolve()),created_epoch=str(time.time())))
        subprocess.run(kube+['create','-f','-'],input=json.dumps(obj),text=True,check=True,timeout=30)
        try:
            yield
        finally:
            if getattr(args,'_remote_unconfirmed',False):
                print('Remote stop unconfirmed: cluster lock retained. Inspect remote process before manual unlock.',flush=True)
            else:
                current=json.loads(command(kube+['get','configmap',name,'-o','json']))
                if current.get('data',{}).get('holder')==token:
                    subprocess.run(kube+['delete','configmap',name],check=True,timeout=30)


def run(args):
    if args.profile == 'new_pilot':
        return run_new_pilot(args)
    if args.analyze_collected:
        plan = load_plan(args.plan, args.profile)
        result = analyze_collected(args.output, plan, args.analysis_report)
        if result['failed']:
            raise RuntimeError(
                f"offline analysis failed for {result['failed']} collected run(s); raw runs remain collected"
            )
        return
    if args.audit_diagnostic:
        plan=load_plan(args.plan,'main')
        diagnostic_plan=load_plan(args.plan,'diagnostic')
        expected_cells={cell['cell_id']:cell for cell in execution_cells(diagnostic_plan)}
        diagnostic_roots=[Path(args.output),*(Path(path) for path in args.diagnostic_input)]
        roots=sorted(
            (meta for root in diagnostic_roots for meta in root.glob('*/meta.json')),
            key=lambda path:(path.parent.name,str(path)),
        )
        duplicate_ids=sorted({path.parent.name for path in roots
                              if sum(other.parent.name==path.parent.name for other in roots)>1})
        if duplicate_ids:
            raise ValueError(f'duplicate diagnostic run ids across inputs: {duplicate_ids}')
        lag_pass=True; pressure={'frontend':0,'currencyservice':0}; unit_total=unit_valid=0
        contract_runs=[]; trace_overlap=[]
        def finite_csv(row,key):
            try: value=float(row.get(key,''))
            except (TypeError,ValueError): return None
            return value if math.isfinite(value) and value>=0 else None
        for meta_path in roots:
            folder=meta_path.parent
            if folder.name not in expected_cells:
                raise ValueError(f'foreign diagnostic run directory: {folder}')
            meta=read_json(meta_path)
            actual=meta.get('profiling')
            if not actual:
                raise ValueError(f'missing profiling identity: {folder}')
            identity={k:v for k,v in actual.items() if k!='cluster_context_sha256'}
            if identity!=expected_cells[folder.name]:
                raise ValueError(f'diagnostic profile changed or mismatched: {folder}')
            validate_run(folder,actual,diagnostic_plan['max_unstarted_fraction'])
            diagnostics=read_json(folder/'calibration_diagnostics.json')
            contract=diagnostics.get('observation_contract',{})
            sampling_services=contract.get('sampling',{}).get('services',{})
            trace_overlap.append(dict(cell_id=folder.name,
                frontend=sampling_services.get('frontend'),
                cartservice=sampling_services.get('cartservice'),
                currencyservice=sampling_services.get('currencyservice')))
            contract_runs.append(dict(cell_id=folder.name,
                actual_contract_pass=contract.get('actual_contract_pass') is True,
                services=contract.get('services',{})))
            report=read_json(folder/'driver_report.json')
            lag=float(report.get('scheduling_lag_ms',{}).get('p99',float('inf')))
            lag_pass &= math.isfinite(lag) and lag<=1000
            feature_path=folder/'calibration_features_30s.csv'
            if feature_path.exists():
                for row in csv_rows(feature_path):
                    service=row['service']; replicas=float(row['replicas'])
                    if service in pressure and replicas==1 and row['stable']=='True':
                        limit=finite_csv(row,'cpu_limit_cores')
                        used=finite_csv(row,'cpu_cores')
                        throttle=finite_csv(row,'cpu_throttle_ratio')
                        if ((throttle is not None and throttle>=.10)
                                or (limit is not None and limit>0 and used is not None
                                    and used/limit>=.90)):
                            pressure[service]+=1
                    if service=='frontend' and row.get('R_real') and float(row['R_real'])>0:
                        unit_total+=1
                        expected_capture=float(row['R_obs'])/float(row['R_real'])
                        unit_valid+=abs(float(row['p_dynamic'])-expected_capture)<=1e-9
        missing=sorted(set(expected_cells)-{path.parent.name for path in roots})
        if missing:
            raise ValueError(f'missing diagnostic runs: {missing}')
        cells=plan_cells(plan)
        joint_pass=all(c.get('transition_design')=='joint_constrained_random_walk'
                       for c in cells if c['split'] in ('validation','test'))
        stress=read_json(args.stress_report)
        stress_pass=stress.get('stress_acceptance',{}).get('graceful_degradation_pass') is True
        criteria=dict(scheduling_lag_p99_le_1s=lag_pass and bool(roots),
            frontend_currency_cpu_pressure=all(v>=4 for v in pressure.values()),
            joint_validation_test=joint_pass,misspecification_stress=stress_pass,
            observable_unit_identity=(unit_total>0 and unit_valid==unit_total))
        actual_contract_pass=(len(contract_runs)==len(expected_cells) and
                              all(row['actual_contract_pass'] for row in contract_runs))
        result=dict(schema_version=2,main_plan_sha256=digest(plan),
            diagnostic_plan_sha256=digest(diagnostic_plan),
            diagnostic_runs=len(roots),raw_artifacts_validated=True,criteria=criteria,
            all_pass=all(criteria.values()),pressure_windows=pressure,
            unit_windows=dict(total=unit_total,valid=unit_valid),
            observation_contract_runs=contract_runs,
            trace_overlap_audit=trace_overlap,
            promotable_to_main=False,
            actual_contract_pass=actual_contract_pass,
            reason=(None if actual_contract_pass else
                    'Dynamic capture, Effective Service Latency or downstream-normal '
                    'evidence is insufficient in one or more diagnostic runs. Diagnostic '
                    'data remains protocol-selection evidence and is never merged into train.'))
        target=Path(args.audit_diagnostic);target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps(result,indent=2,allow_nan=False));return
    if args.confirm or args.collect_only:
        # Protocol v6 collection is gated only by operational integrity. Scientific
        # identifiability/capture results are offline outputs and may validly be None.
        with campaign_lock(args):
            return run_impl(args)
    return run_impl(args)


def run_impl(args):
    plan = load_plan(args.plan, args.profile)
    if args.max_concurrent is None:
        args.max_concurrent = plan['max_concurrent']
    all_cells = execution_cells(plan)
    candidate_order=registered_order(plan,args.max_concurrent,args.plan)
    order=candidate_order
    if args.register_order:
        target=Path(args.output)/'campaign_order.json'; target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            if read_json(target)!=candidate_order:
                raise ValueError('registered order differs; choose a new output')
        else:
            with target.open('x',encoding='utf-8') as stream:
                json.dump(candidate_order,stream,indent=2)
        print(f'Registered {len(all_cells)} executions: {target}; SHA256={order["order_sha256"]}')
        return
    if args.export:
        if any(value is not None for value in
               (args.scenario, args.split, args.load_multiplier, args.repeat)):
            raise ValueError('collection filters cannot be used with --export')
        value = build_twin_manifest(args.output, plan)
        with Path(args.export).open('x', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2)
        print(f"Validated export: {args.export}")
        return
    filters = dict(scenario=args.scenario, split=args.split,
                   load_multiplier=args.load_multiplier, repeat=args.repeat)
    for key, value in filters.items():
        if value is not None and value not in {cell[key] for cell in all_cells}:
            raise ValueError(f'filter {key}={value!r} is not present in profile {args.profile}')
    cells = [cell for cell in all_cells
             if all(value is None or cell[key] == value for key, value in filters.items())]
    if not cells:
        raise ValueError('collection filters selected no cells')
    active_filters = ', '.join(f'{key}={value}' for key, value in filters.items() if value is not None)
    print(f"Selected {len(cells)}/{len(all_cells)} cells"
          f"{f' ({active_filters})' if active_filters else ''}, "
          f"{len(cells) * plan['duration_sec'] / 3600:.1f} load hours, "
          f"plus settle/cooldown/collection; max {args.max_new} NEW cells this invocation")
    print(f"Plan SHA256: {digest(plan)}; explicit configurations: {len(plan['configurations'])}; "
          f"sampling 10%; max concurrent {args.max_concurrent}")
    for c in cells:
        print(c['cell_id'], c['split'], c['scenario'], c['load_multiplier'], c['seed'],
              c['repeat'], c['arm'], c['replicas'])
    if not (args.confirm or args.collect_only or args.preflight_only):
        return
    if args.confirm or args.collect_only:
        registered=read_json(Path(args.output)/'campaign_order.json')
        if registered == candidate_order:
            order=registered
        elif validator_only_order_compatible(registered,candidate_order):
            order=registered
            print('Using registered v6 acquisition order with reviewed v6.1 '
                  'validator-only compatibility; no workload definition changed.')
        else:
            raise ValueError('plan/code/concurrency/order changed since registration')
    if (not args.ssh_target or not args.observability_ssh_target or not args.k3s_ssh_target
            or not args.ssh_key or ((args.confirm or args.collect_only) and args.max_new <= 0)):
        raise ValueError('live preflight requires loadgen/observability/K3s SSH targets and --ssh-key; collection also requires positive --max-new')
    if args.max_concurrent <= 0:
        raise ValueError('--max-concurrent must be a positive integer')
    if args.min_free_disk_gib < 10:
        raise ValueError('--min-free-disk-gib cannot weaken the 10 GiB safety floor')
    if not 0 < args.max_clock_skew_ms <= 100:
        raise ValueError('--max-clock-skew-ms must be in (0,100]')
    if not args.remote_dir.startswith('/') or not args.remote_results.startswith('/'):
        raise ValueError('remote paths must be absolute')
    kubectl = ['kubectl', '--request-timeout=15s', '-n', args.namespace]
    ssh = ['ssh', '-i', str(Path(args.ssh_key).expanduser()), '-o', 'BatchMode=yes',
           '-o', 'ConnectTimeout=10', '-o', 'StrictHostKeyChecking=accept-new',
           '-o', 'ControlMaster=auto', '-o', 'ControlPersist=60',
           '-o', 'ControlPath=/tmp/twin-profile-%C', args.ssh_target]
    observability_ssh = ssh[:-1] + [args.observability_ssh_target]
    k3s_ssh = ssh[:-1] + [args.k3s_ssh_target]

    def get(resource):
        return json.loads(command(kubectl + ['get', resource, '-o', 'json']))

    def check_app_health():
        current = {d['metadata']['name']: d for d in get('deployments')['items']}
        if (not set(SERVICES) <= current.keys()
                or current.get('redis-cart', {}).get('spec', {}).get('replicas') != 1):
            raise ValueError('missing app deployments or redis-cart is not fixed at 1')
        for service in (*SERVICES, 'redis-cart'):
            deployment = current[service]
            desired = int(deployment['spec']['replicas'])
            if deployment.get('status', {}).get('availableReplicas', 0) != desired:
                raise RuntimeError(f'{service}: available replicas do not match desired before profiling')
        pods = [
            pod for pod in get('pods')['items']
            if (pod.get('metadata', {}).get('labels', {}).get('app')
                in {*SERVICES, 'redis-cart'}
                and not pod.get('metadata', {}).get('deletionTimestamp'))
        ]
        if not pods:
            raise RuntimeError('no Online Boutique pods found')
        for pod in pods:
            validate_app_pod(pod)
        return current

    def check_control():
        if get('hpa')['items']:
            raise ValueError('disable HPA before profiling')
        telemetry = json.loads(command(['kubectl', '--request-timeout=15s', '-n', 'istio-system', 'get',
                                        'telemetry', 'mesh-default', '-o', 'json']))
        if telemetry['spec']['tracing'][0].get('randomSamplingPercentage') != 10:
            raise ValueError('mesh-default must declare sampling 10%')
        # Record all policies: scoped overrides must be reviewed with actual proxy config.
        policies = json.loads(command(['kubectl', '--request-timeout=15s', 'get', 'telemetry', '-A', '-o', 'json']))
        if len(policies['items']) != 1:
            raise ValueError('additional Telemetry overrides require review before collection')

    check_control()
    if command(kubectl + ['get', '--raw=/readyz']) != 'ok':
        raise RuntimeError('K3s API /readyz is not ok')
    deployments = check_app_health()
    validate_envelope_cpu_limits(plan, deployments)

    print('Operational preflight: clocks, memory, disk, Prometheus and Jaeger...')
    max_clock_error = min(args.max_clock_skew_ms / 1000.0, plan['max_clock_error_sec'])
    k3s_nodes = get('nodes')['items']
    k3s_user = args.k3s_ssh_target.split('@', 1)[0] if '@' in args.k3s_ssh_target else None
    if not k3s_user:
        raise ValueError('--k3s-ssh-target must include user@host so worker ProxyJump can be built')
    clock_targets = [('loadgen', ssh), ('observability', observability_ssh),
                     ('k3s-control-plane', k3s_ssh)]
    for node in k3s_nodes:
        labels = node.get('metadata', {}).get('labels', {})
        if labels.get('node-role') == 'control-plane':
            continue
        addresses = {item['type']: item['address'] for item in node.get('status', {}).get('addresses', [])}
        internal_ip = addresses.get('InternalIP')
        if not internal_ip:
            raise RuntimeError(f"{node['metadata']['name']}: missing InternalIP")
        if args.direct_worker_ssh:
            # A controller running on the K3s control-plane can reach worker
            # private IPs directly. ProxyJumping through itself is both
            # unnecessary and may fail because the jump connection has its
            # own SSH identity selection.
            worker_ssh = ssh[:-1] + [f'{k3s_user}@{internal_ip}']
        else:
            worker_ssh = ssh[:-1] + ['-J', args.k3s_ssh_target, f'{k3s_user}@{internal_ip}']
        clock_targets.append((f"k3s-{node['metadata']['name']}", worker_ssh))
    def check_clocks(prefix='clock'):
        measurements = {}
        for label, remote_ssh in clock_targets:
            synchronized = command(remote_ssh + ['timedatectl show -p NTPSynchronized --value']).lower()
            if synchronized not in ('yes', 'true'):
                raise RuntimeError(f'{label}: NTP is not synchronized')
            measurement = remote_clock_error_bound(remote_ssh)
            bound, offset, uncertainty = measurement
            measurements[label] = measurement
            print(f'  {prefix} {label}: offset={offset*1000:.1f}ms '
                  f'uncertainty={uncertainty*1000:.1f}ms bound={bound*1000:.1f}ms')
            if bound > max_clock_error:
                raise RuntimeError(
                    f'{label}: clock error bound exceeds {max_clock_error*1000:g}ms; '
                    'synchronize both the controller clock and the remote node '
                    'before profiling'
                )
        return measurements

    check_clocks()

    minimum_kib = int(args.min_free_disk_gib * 1024 * 1024)
    remote_results_path = PurePosixPath(args.remote_results)
    loadgen_disk_path = '/home/ubuntu' if str(remote_results_path).startswith('/home/ubuntu/') else '/'
    remote_disks = (
        ('loadgen', ssh, loadgen_disk_path),
        ('observability', observability_ssh, '/var/lib/docker'),
    )
    for label, remote_ssh, path in remote_disks:
        available = parse_df_available_kib(command(remote_ssh + [shlex.join(['df', '-Pk', path])]))
        print(f'  disk {label}: {available/1024/1024:.1f} GiB free at {path}')
        if available < minimum_kib:
            raise RuntimeError(f'{label}: less than {args.min_free_disk_gib:g} GiB free disk')
        mem_kib = int(command(remote_ssh + ["awk '/MemAvailable:/ {print $2}' /proc/meminfo"]))
        print(f'  memory {label}: {mem_kib/1024:.0f} MiB available')
        if mem_kib < 512 * 1024:
            raise RuntimeError(f'{label}: less than 512 MiB available memory')

    def check_observability():
        prometheus_ready = command(observability_ssh + [
            'curl -fsS --max-time 10 http://127.0.0.1:9090/-/ready'
        ])
        if 'ready' not in prometheus_ready.lower():
            raise RuntimeError('Prometheus is not ready')
        targets = json.loads(command(observability_ssh + [
            'curl -fsS --max-time 10 http://127.0.0.1:9090/api/v1/targets'
        ])).get('data', {}).get('activeTargets', [])
        required_jobs = {'kubelet-cadvisor', 'kube-state-metrics'}
        jobs = {target.get('labels', {}).get('job') for target in targets
                if target.get('health') == 'up'}
        if not required_jobs <= jobs:
            raise RuntimeError('required Prometheus cAdvisor/KSM targets are not healthy')
        unhealthy_required = [
            target for target in targets
            if target.get('labels', {}).get('job') in required_jobs
            and target.get('health') != 'up'
        ]
        if unhealthy_required:
            raise RuntimeError('one or more required Prometheus targets are down')
        jaeger_services = json.loads(command(observability_ssh + [
            'curl -fsS --max-time 10 http://127.0.0.1:16686/api/services'
        ]))
        if not isinstance(jaeger_services.get('data'), list):
            raise RuntimeError('Jaeger services API returned malformed data')
        containers = json.loads(command(observability_ssh + ['docker inspect prometheus jaeger']))
        if len(containers) != 2 or not all(item.get('State', {}).get('Running') for item in containers):
            raise RuntimeError('Prometheus/Jaeger containers are not both running')
        jaeger = next(item for item in containers if item.get('Name') == '/jaeger')
        jaeger_args = jaeger.get('Args', []) + jaeger.get('Config', {}).get('Cmd', [])
        if '--badger.span-store-ttl=3h0m0s' not in jaeger_args:
            raise RuntimeError('Jaeger must use the reviewed 3h Badger TTL before the long campaign')

    check_observability()

    health_baseline={}
    jaeger_restart_baseline=[None]
    def runtime_health():
        pods=get('pods')['items']
        for pod in pods:
            if pod.get('metadata',{}).get('labels',{}).get('app') not in (*SERVICES,'redis-cart'): continue
            for status in pod.get('status',{}).get('containerStatuses',[])+pod.get('status',{}).get('initContainerStatuses',[]):
                if any(status.get(k,{}).get('terminated',{}).get('reason')=='OOMKilled' for k in ('state','lastState')):
                    raise RuntimeError('OOMKilled: '+pod['metadata']['name'])
        container=json.loads(command(observability_ssh+['docker inspect jaeger']))[0]
        if not container.get('State',{}).get('Running') or container.get('State',{}).get('OOMKilled'):
            raise RuntimeError('Jaeger stopped or OOMKilled')
        restarts=int(container.get('RestartCount',0))
        if jaeger_restart_baseline[0] is None:
            jaeger_restart_baseline[0]=restarts
        elif restarts!=jaeger_restart_baseline[0]:
            raise RuntimeError('Jaeger restarted during the campaign')
        addresses=[n.get('IPAddress') for n in container.get('NetworkSettings',{}).get('Networks',{}).values() if n.get('IPAddress')]
        if not addresses: raise RuntimeError('Jaeger container IP missing for admin metrics')
        address=addresses[0]
        if not re.fullmatch(r'[0-9.]+',address): raise RuntimeError('unsupported Jaeger admin address')
        payload=command(observability_ssh+[shlex.join(['curl','-fsS','--max-time','10',f'http://{address}:14269/metrics'])])
        counters=span_drop_counters(payload)
        if not counters:
            raise RuntimeError('Jaeger dropped/refused span counter unavailable: inspect admin metrics before collection')
        if health_baseline and (any(k not in counters or counters[k]!=value for k,value in health_baseline.items())
                                or any(value>0 for k,value in counters.items() if k not in health_baseline)):
            raise RuntimeError('Jaeger drop counter increased/reset or disappeared during run')
        health_baseline.update(counters)
        return dict(jaeger_drop_counters=counters,oom_checked=True)

    runtime_health()

    local_probe = Path(args.output).resolve()
    while not local_probe.exists() and local_probe != local_probe.parent:
        local_probe = local_probe.parent
    local_free = shutil.disk_usage(local_probe).free
    print(f'  disk controller: {local_free/2**30:.1f} GiB free at {local_probe}')
    if local_free < args.min_free_disk_gib * 2**30:
        raise RuntimeError(f'controller: less than {args.min_free_disk_gib:g} GiB free disk')

    estimate = storage_estimate(args.smoke_output, plan) if args.profile == 'main' else None
    if args.profile == 'main':
        if estimate is None:
            raise RuntimeError('no completed smoke artifact for storage estimate; run --profile smoke first')
        missing_smoke = sorted(set(plan['scenarios']) - set(estimate['covered_scenarios']))
        if missing_smoke:
            raise RuntimeError(f'storage estimate lacks validated smoke scenarios: {missing_smoke}')
        gib = lambda value: value / 2**30
        print(f"  storage estimate from {estimate['smoke_samples']} smoke run(s): "
              f"exports={gib(estimate['exported_bytes']):.2f}GiB, "
              f"Prometheus CSV={gib(estimate['prometheus_export_bytes']):.2f}GiB, "
              f"client/other={gib(estimate['client_and_other_bytes']):.2f}GiB, "
              f"Jaeger peak with 3h TTL and 3x overhead={gib(estimate['jaeger_peak_bytes']):.2f}GiB")
        if local_free < estimate['exported_bytes'] + args.min_free_disk_gib * 2**30:
            raise RuntimeError('controller disk cannot hold estimated exports plus 10 GiB reserve')
    original = {s: deployments[s]['spec']['replicas'] for s in SERVICES}
    # Hash templates (images, resources, pod configuration), namespace, and node inventory.
    context = dict(namespace=args.namespace, sampling=10,
                   driver_max_concurrent=args.max_concurrent,
                   templates={s: deployments[s]['spec']['template'] for s in (*SERVICES, 'redis-cart')},
                   nodes=json.loads(command(['kubectl', 'get', 'nodes', '-o', 'json'])))
    # Use the acquisition hash from the registered order.  A reviewed offline
    # validator-only correction must not make an unchanged cluster context appear
    # different or force an already collected run to be replayed.
    context['controller_sha256'] = {
        'run-profiling.py': order['collection_code_sha256']['run-profiling.py']
    }
    context['nodes'] = [{"name": n['metadata']['name'], "capacity": n['status']['capacity'],
                         "nodeInfo": n['status']['nodeInfo']} for n in context['nodes']['items']]
    context['nodes'].sort(key=lambda n: n['name'])
    context_hash = digest(context)

    def expected_profile(cell):
        return dict(cell, cluster_context_sha256=context_hash,
                    collection_protocol_version=order['protocol_version'],
                    collection_lock_sha256=order['collection_lock_sha256'])

    def set_capacity(k):
        for s in SERVICES:
            subprocess.run(kubectl + ['scale', f'deployment/{s}', f'--replicas={k[s]}'], check=True,timeout=30)
        for s in SERVICES:
            subprocess.run(kubectl + ['rollout', 'status', f'deployment/{s}', '--timeout=300s'], check=True,timeout=330)
        current = {d['metadata']['name']: d for d in get('deployments')['items']}
        for s in SERVICES:
            if current[s]['spec']['replicas'] != k[s] or current[s]['status'].get('readyReplicas', 0) != k[s]:
                raise ValueError(f'replica not ready: {s}')

    files = ['locustfile.py', 'arrival_models.py', 'collect_metrics.py', 'run-profile-loadgen.sh']
    files += [f'scenarios/{s}.py' for s in plan['scenarios']]
    code_root = Path(__file__).parent
    local_hashes = {Path(f).name: hashlib.sha256((code_root / f).read_bytes()).hexdigest() for f in files}
    for f in files:
        remote_hash = command(ssh + [shlex.join(['sha256sum', f'{args.remote_dir}/{f}'])]).split()[0]
        if remote_hash != local_hashes[Path(f).name]:
            raise ValueError(f'loadgen code mismatch: {f}; sync before collection')

    if args.preflight_only:
        print('Operational preflight PASS; no workload or scaling action was started.')
        return

    # A read-only preflight must not pin a study context. Persist provenance only
    # when collection is actually authorized; otherwise a later code-only safety
    # fix would make an empty preflight directory reject the real campaign.
    root = Path(args.output)
    root.mkdir(parents=True, exist_ok=True)
    study_path = root / 'study.json'
    study = dict(plan=plan, cluster_context=context, cluster_context_sha256=context_hash)
    if study_path.exists():
        if read_json(study_path) != study:
            has_run_data = any(root.glob('*/meta.json')) or (root / 'profiling_progress.json').exists()
            if has_run_data:
                raise ValueError('study/context changed: use a new output and remote-results directory')
            archived = root / f'study.preflight-stale.{int(time.time())}.json'
            study_path.replace(archived)
            print(f'Archived stale preflight-only study context to {archived}')
    if not study_path.exists():
        with study_path.open('x', encoding='utf-8') as stream:
            json.dump(study, stream, indent=2)

    count = 0
    changed = False
    completed_ids = collected_run_ids(
        root, all_cells, expected_profile, plan['max_unstarted_fraction']
    )
    validate_v62_canary_checkpoint(
        plan, all_cells, cells, completed_ids, args.max_new
    )
    progress_path = root / 'profiling_progress.json'
    write_progress(progress_path, plan, context_hash, completed_ids, len(all_cells), 'scanning')
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        for cell in cells:
            profile = expected_profile(cell)
            dest = root / cell['cell_id']
            if cell['cell_id'] in completed_ids:
                print(f"Resume: validated and skipped completed cell {cell['cell_id']}")
                continue
            if dest.exists():
                try:
                    validate_run(dest, profile, plan['max_unstarted_fraction'])
                    completed_ids.add(cell['cell_id'])
                    write_progress(progress_path, plan, context_hash, completed_ids,
                                   len(all_cells), 'running')
                    print(f"Resume: validated and skipped completed cell {cell['cell_id']}")
                    continue
                except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
                    if not args.resume:
                        raise RuntimeError(
                            f'incomplete/invalid run {dest}; rerun with --resume to archive and restart this cell'
                        ) from exc
                    archive_root = root / '_incomplete'
                    archive_root.mkdir(exist_ok=True)
                    archive = archive_root / f'{cell["cell_id"]}-{int(time.time())}'
                    dest.rename(archive)
                    print(f'Resume: archived incomplete local run to {archive}')
            if count >= args.max_new:
                print('Batch complete. Verify saved data/Jaeger storage before resuming same plan.')
                break
            envelope = cell_envelope_evidence(plan, cell)
            print(
                f'Envelope PASS {cell["cell_id"]}: peak='
                f'{envelope["designed_peak_frontend_rps"]:.3f} RPS, '
                f'worst rho_peak={envelope["worst_rho_peak"]:.3f} '
                f'({envelope["worst_rho_service"]})'
            )
            for label, remote_ssh, path in remote_disks:
                available = parse_df_available_kib(command(remote_ssh + [shlex.join(['df', '-Pk', path])]))
                if available < minimum_kib:
                    raise RuntimeError(f'{label}: disk fell below {args.min_free_disk_gib:g} GiB before {cell["cell_id"]}')
                mem_kib = int(command(remote_ssh + ["awk '/MemAvailable:/ {print $2}' /proc/meminfo"]))
                if mem_kib < 512 * 1024:
                    raise RuntimeError(f'{label}: memory fell below 512 MiB before {cell["cell_id"]}')
            controller_free = shutil.disk_usage(root).free
            if controller_free < args.min_free_disk_gib * 2**30:
                raise RuntimeError(
                    f'controller: disk fell below {args.min_free_disk_gib:g} GiB '
                    f'before {cell["cell_id"]}'
                )
            check_control()
            check_observability()
            validate_envelope_cpu_limits(plan, check_app_health())
            remote = f'{args.remote_results}/{cell["cell_id"]}'
            remote_exists = subprocess.run(
                ssh + [shlex.join(['test', '-e', remote])],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            ).returncode == 0
            if remote_exists:
                if not args.resume:
                    raise RuntimeError(f'remote run exists: {remote}; use --resume to archive and restart it')
                confirm_remote_stopped(ssh,remote,None,abort=False)
                remote_archive = f'{remote}.incomplete.{int(time.time())}'
                command(ssh + [shlex.join(['mv', remote, remote_archive])])
                print(f'Resume: archived incomplete remote run to {remote_archive}')
            changed = True
            block_started=time.monotonic()
            write_progress(progress_path, plan, context_hash, completed_ids,
                           len(all_cells), 'running', current=cell['cell_id'])
            set_capacity(cell['replicas'])
            check_app_health()
            time.sleep(plan['settle_sec'])
            # Recheck every clock domain at every run boundary. A 25+ hour
            # campaign cannot rely on the single preflight measurement because
            # Prometheus, Jaeger, K3s and the load generator timestamp different
            # pieces of the same transition.
            boundary_clocks = check_clocks(prefix='run-boundary clock')
            health_baseline.clear()
            runtime_health()
            clock_measurement = boundary_clocks['loadgen']
            remote_command = ['env', 'TRACE_SAMPLING_PERCENTAGE=10', f'NAMESPACE={args.namespace}',
                              f'LOAD_MULTIPLIER={cell["load_multiplier"]}',
                              f'DRAIN_SEC={plan["drain_sec"]}',
                              f'COLLECTION_PROTOCOL_VERSION={order["protocol_version"]}',
                              'COLLECTION_LOCK_JSON=' + json.dumps(
                                  order['collection_code_sha256'], separators=(',', ':')),
                              'PROFILE_CELL_JSON=' + json.dumps(profile, separators=(',', ':')),
                              'setsid','timeout','--signal=TERM','--kill-after=15s',
                              str(plan['duration_sec']+plan['drain_sec']+plan['collection_timeout_sec']+120),
                              'bash', f'{args.remote_dir}/run-profile-loadgen.sh',
                              cell['scenario'], str(cell['seed']), str(plan['duration_sec']), '10',
                              str(args.max_concurrent), remote]
            dest.mkdir()
            # Journal is local and survives SSH/collector failures. No pipe buffer can block SSH.
            with (dest/'loadgen.log').open('w', encoding='utf-8') as log:
                args._remote_unconfirmed=True
                process = subprocess.Popen(ssh + [shlex.join(remote_command)], stdout=log, stderr=log)
                failure = None
                try:
                    returncode = execute_capture(process, ssh, remote, kubectl, plan, profile,
                                                 dest/'capacity_events.jsonl', clock_measurement,runtime_health)
                except BaseException as exc:
                    failure = exc
                    returncode = process.poll()
                finally:
                    confirm_remote_stopped(ssh,remote,process,abort=failure is not None)
                    args._remote_unconfirmed=False
            transport = shlex.join(ssh[:-1])
            subprocess.run(['rsync', '-a','--timeout=120', '-e', transport,
                            f'{args.ssh_target}:{shlex.quote(remote)}/', str(dest) + '/'], check=True,timeout=600)
            if failure is not None:
                enriched = loadgen_failure_with_evidence(failure, dest)
                if enriched is failure:
                    raise failure
                raise enriched from failure
            runtime_health()
            validate_run(dest, profile, plan['max_unstarted_fraction'])
            if returncode:
                raise RuntimeError(f'loadgen/collector failed ({returncode}); preserved {dest}')
            completed_ids.add(cell['cell_id'])
            write_progress(progress_path, plan, context_hash, completed_ids,
                           len(all_cells), 'running')
            count += 1
            time.sleep(plan['cooldown_sec'])
            if time.monotonic()-block_started>plan.get('block_max_sec',5400):
                raise RuntimeError('execution block exceeded registered 90-minute budget')
        final_status = 'complete' if len(completed_ids) == len(all_cells) else 'paused'
        write_progress(progress_path, plan, context_hash, completed_ids,
                       len(all_cells), final_status)
    except BaseException as exc:
        write_progress(progress_path, plan, context_hash, completed_ids,
                       len(all_cells), 'failed', error=repr(exc))
        raise
    finally:
        if changed and not getattr(args,'_remote_unconfirmed',False):
            print('Restoring original replicas...')
            failed = []
            for s in SERVICES:
                result = subprocess.run(kubectl + ['scale', f'deployment/{s}', f'--replicas={original[s]}'], check=False,timeout=30)
                if result.returncode:
                    failed.append(s)
            for s in SERVICES:
                result = subprocess.run(kubectl + ['rollout', 'status', f'deployment/{s}', '--timeout=300s'], check=False,timeout=330)
                if result.returncode:
                    failed.append(s)
            if failed:
                raise RuntimeError(f'restore failed: {sorted(set(failed))}; inspect cluster manually')


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', default=str(Path(__file__).with_name('profiling-plan.json')))
    parser.add_argument('--profile', choices=('main', 'smoke', 'diagnostic', 'new_pilot'), default='main')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--confirm', action='store_true',
                      help='legacy alias for --collect-only')
    mode.add_argument('--collect-only', action='store_true',
                      help='collect and validate immutable raw artifacts; never run analyzer')
    mode.add_argument('--export', metavar='JSON', help='validate collected runs and write manifest/windows')
    mode.add_argument('--preflight-only', action='store_true', help='run live read-only operational checks, then exit')
    mode.add_argument('--register-order', action='store_true',help='write deterministic order/hash locally, no cluster calls')
    mode.add_argument('--audit-diagnostic',metavar='JSON',help='offline audit diagnostic artifacts and write evidence JSON')
    mode.add_argument('--analyze-collected', action='store_true',
                      help='offline incremental analysis of collected runs; never contacts cluster')
    parser.add_argument('--analysis-report', help='optional JSON report for --analyze-collected')
    parser.add_argument('--output', help='local raw-run directory; default depends on profile')
    parser.add_argument('--diagnostic-input', action='append', default=[], metavar='DIR',
                        help='additional raw diagnostic root used only by --audit-diagnostic')
    parser.add_argument('--ssh-target', help='user@loadgen-host')
    parser.add_argument('--observability-ssh-target', help='user@observability-host')
    parser.add_argument('--k3s-ssh-target', help='user@K3s control-plane host')
    parser.add_argument('--kube-context',
                        help='explicit Kubernetes context for read-only pilot preflight')
    parser.add_argument('--direct-worker-ssh', action='store_true',
                        help='reach K3s worker private IPs directly (controller runs inside the cluster network)')
    parser.add_argument('--ssh-key')
    parser.add_argument('--namespace', default='online-boutique')
    parser.add_argument('--remote-dir', default='/home/ubuntu/load-testing')
    parser.add_argument('--remote-results', help='remote raw-run directory; default depends on profile')
    parser.add_argument('--max-new', type=int, default=1, help='maximum new calibration runs')
    parser.add_argument('--max-concurrent', type=int, default=None,
                        help='override the versioned per-profile concurrency budget')
    parser.add_argument('--resume', action='store_true',
                        help='archive incomplete local/remote cell directories and restart that cell')
    parser.add_argument('--min-free-disk-gib', type=float, default=10.0)
    parser.add_argument('--max-clock-skew-ms', type=float, default=100.0)
    parser.add_argument('--smoke-output', default='dataset/digital-twin-smoke-v2',
                        help='validated smoke artifacts used to extrapolate main-campaign storage')
    parser.add_argument('--recovery-report',default='artifacts/rl/synthetic_recovery_v4.json',
                        help='local evidence gate for main collection; diagnostic/smoke do not need it')
    parser.add_argument('--stress-report',default='artifacts/rl/synthetic_stress_report.json')
    parser.add_argument('--contract-report',default='artifacts/rl/actual_contract_report.json')
    parser.add_argument('--scenario', choices=('nhpp', 'mmpp', 'onoff', 'pareto'),
                        help='collect/preview only this scenario; does not change the study plan')
    parser.add_argument('--split', choices=('train', 'validation', 'test'),
                        help='collect/preview only this split; does not change the study plan')
    parser.add_argument('--load-multiplier', type=float,
                        help='collect/preview only this configured load multiplier')
    parser.add_argument('--repeat', type=int,
                        help='collect/preview only this configured repeat index')
    parser.add_argument('--pilot-execute', action='store_true',
                        help='request new_pilot execution; always requires explicit approval and is fail-closed')
    parser.add_argument('--approved-pilot-execution', action='store_true',
                        help='explicit reviewed approval gate for new_pilot execution')
    parser.add_argument('--pilot-pair-id',
                        help='exact registered treatment pair selected for one-pair execution')
    args = parser.parse_args(argv)
    folder = {'main':'digital-twin-calibration-v2-official-v6-2', 'smoke':'digital-twin-smoke-v2',
              'diagnostic':'digital-twin-diagnostic-v5',
              'new_pilot':'new-pilot-causal-v1'}[args.profile]
    if args.output is None: args.output = f'dataset/{folder}'
    if args.remote_results is None: args.remote_results = f'/home/ubuntu/dataset/{folder}'
    return args


if __name__ == '__main__':
    run(parse_args())
