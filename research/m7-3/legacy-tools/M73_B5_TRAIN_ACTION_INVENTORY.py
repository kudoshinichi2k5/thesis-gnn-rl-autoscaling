#!/usr/bin/env python3
"""M7.3-B5: inventory TRAIN-only *metadata* for D1 intervention support.

No model execution, no training, no metrics access. The only file opened in
candidate run directories is meta.json, to inspect the frozen split label.
For non-TRAIN entries no other fields are used or retained. Never reads sealed
TEST result/metrics payloads. Does not modify source files.

Usage from repository root:
  python3 M73_B5_TRAIN_ACTION_INVENTORY.py \
    --root dataset/digital-twin-calibration-v2-official-v6-2-rsync \
    --out artifacts/m73_b5_train_action_inventory.json
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path

SKIP_DIRS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', 'artifacts', '.m73_backups'}


def candidates(root: Path, max_depth: int):
    # Read the *names* of directories, never run data. No symlink traversal.
    pending = [(root, 0)]
    while pending:
        parent, depth = pending.pop()
        p = parent / 'meta.json'
        if p.is_file() and not p.is_symlink():
            yield p
        if depth >= max_depth:
            continue
        for child in parent.iterdir():
            if child.is_dir() and not child.is_symlink() and child.name not in SKIP_DIRS:
                pending.append((child, depth + 1))


def describe(meta: dict, meta_path: Path):
    run_id = str(meta.get('run_id') or meta_path.parent.name)
    initial = meta.get('profiling', {}).get('replicas', {})
    if not isinstance(initial, dict) or not initial:
        raise ValueError(f'{run_id}: missing initial replica mapping')
    prev = initial.copy()
    actions = []
    times = []
    for e in meta.get('replica_schedule', []):
        if not isinstance(e, dict):
            raise ValueError(f'{run_id}: malformed replica schedule entry')
        target = e.get('replicas')
        if not isinstance(target, dict) or set(target) != set(prev):
            raise ValueError(f'{run_id}: mismatched replica-vector keys')
        time = e.get('at_sec')
        if type(time) not in (int, float) or time < 0:
            raise ValueError(f'{run_id}: invalid schedule time')
        changes = {}
        for s, v in target.items():
            before = prev[s]
            if type(v) is not int or type(before) is not int or v < 1 or before < 1:
                raise ValueError(f'{run_id}: invalid replica value for {s}')
            if v != before:
                changes[s] = {'before': before, 'after': v, 'delta': v - before}
        actions.append({'at_sec': time, 'changes': changes,
                        'concurrent_changed_services': len(changes)})
        times.append(time)
        prev = target.copy()
    if times != sorted(set(times)):
        raise ValueError(f'{run_id}: schedule times duplicate / out of order')
    return {'run_id': run_id, 'scenario': meta.get('scenario'),
            'relative_metadata_path': str(meta_path),
            'n_scheduled_actions': len(actions),
            'services_changed': sorted({s for e in actions for s in e['changes']}),
            'max_concurrent_changed_services': max((e['concurrent_changed_services'] for e in actions), default=0),
            'actions': actions}


def analyze(root: Path, depth: int):
    if not root.is_dir():
        raise FileNotFoundError(f'TRAIN source root not found: {root}')
    train = []
    n_meta = 0
    for path in candidates(root, depth):
        n_meta += 1
        # Only metadata is accessed, for the minimal split gate.
        m = json.loads(path.read_text(encoding='utf-8-sig'))
        if m.get('profiling', {}).get('split') != 'train':
            continue
        train.append(describe(m, path.relative_to(root)))
    train.sort(key=lambda x: x['run_id'])
    ids = [r['run_id'] for r in train]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate TRAIN run IDs; choose narrower root(s)')
    per_service = Counter()
    per_direction = Counter()
    concurrency = Counter()
    large_jumps = []
    for run in train:
        for e in run['actions']:
            concurrency[e['concurrent_changed_services']] += 1
            for s, vals in e['changes'].items():
                per_service[s] += 1
                per_direction[(s, 'UP' if vals['delta'] > 0 else 'DOWN')] += 1
                if abs(vals['delta']) > 1:
                    large_jumps.append({'run_id': run['run_id'], 'time': e['at_sec'],
                                        'service': s, 'delta': vals['delta']})
    return {
        'schema': 'm73_b5_train_action_inventory_v1',
        'purpose': 'TRAIN-only intervention-support audit (metadata, not simulation accuracy)',
        'training_authorized': False,
        'n_metadata_entries_inspected_for_split_label_only': n_meta,
        'n_train_runs_found': len(train),
        'expected_d1_train_runs_from_historical_campaign': 11,
        'train_campaign_complete_in_scanned_root': len(train) == 11,
        'actions_across_discovered_train_runs': sum(r['n_scheduled_actions'] for r in train),
        'per_service_action_counts': dict(sorted(per_service.items())),
        'per_service_direction_counts': {f'{s}:{d}': n for (s,d),n in sorted(per_direction.items())},
        'concurrent_changed_services_histogram': {str(k):v for k,v in sorted(concurrency.items())},
        'bulk_replica_jumps_not_single_ppo_actions': large_jumps,
        'runs': train,
        'limitations': [
            'No TEST payload or outcome metric was read',
            'Split identification used the minimum necessary metadata field',
            'Schedule metadata is not an API-event timing source',
            'Action coverage is not evidence of counterfactual identification',
            'This report cannot authorize PPO 105D training'
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True, help='D1 campaign directory (search metadata only)')
    p.add_argument('--max-depth', type=int, default=3)
    p.add_argument('--out', type=Path, default=Path('artifacts/m73_b5_train_action_inventory.json'))
    args = p.parse_args()
    if args.max_depth < 1 or args.max_depth > 8:
        p.error('--max-depth must be 1..8')
    report = analyze(args.root, args.max_depth)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n', encoding='utf-8')
    print(f"TRAIN_RUNS_FOUND={report['n_train_runs_found']}/11")
    print(f"ACTION_TIMES={report['actions_across_discovered_train_runs']}")
    print(f"MAX_CONCURRENT={max([int(x) for x in report['concurrent_changed_services_histogram']] or [0])}")
    print(f"UP_DOWN_SERVICE_SUPPORT={report['per_service_direction_counts']}")
    print('CAMPAIGN_COMPLETE_IN_SCANNED_ROOT=',report['train_campaign_complete_in_scanned_root'])
    print('TRAINING_AUTHORIZED=False')
    print('WROTE=',args.out)

if __name__=='__main__':main()
