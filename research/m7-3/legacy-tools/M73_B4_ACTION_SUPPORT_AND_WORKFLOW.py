#!/usr/bin/env python3
"""M7.3-B4 — read-only TRAIN/VALID action-support, client-workflow, availability audit.

Usage (from the user's WSL repository root):
    python3 M73_B4_ACTION_SUPPORT_AND_WORKFLOW.py --repo "$PWD" \
      --b3 artifacts/m73_b3_timing_ready_report.json \
      --evidence artifacts/handoffs/m7-3/M73_FULL2100_EVIDENCE.zip \
      --out-dir artifacts/m73_b4_action_support

Optional additional independently labeled TRAIN executions (metadata verified first):
    --extra-train-run /path/to/an/actual/D1_TRAIN_run

No simulator changes, calibration, train/valid fitting, PPO training, TEST access,
clock shifts, Jaeger-proxy conversion, or claims of Kubernetes causal fidelity.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
import io
import json
import math
from pathlib import Path
from zipfile import ZipFile

KNOWN_D1 = {
    'train': 'dataset/digital-twin-calibration-v2-official-v6-2-rsync/294e916740b8975d3498',
    'valid': 'artifacts/handoffs/gatgru-ppo105d/D1_VALID_2d98c92cf406e07a4533_EVIDENCE/2d98c92cf406e07a4533',
}
DELTAS = (0, 10, 20, 30, 40, 60, 80, 120)


def as_num(value):
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def file_sha256(path):
    import hashlib
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_meta(run, split):
    p = run / 'meta.json'
    if not p.is_file():
        raise FileNotFoundError(f'Raw run missing meta.json: {run}')
    m = json.loads(p.read_text(encoding='utf-8-sig'))
    got = m.get('profiling', {}).get('split')
    if got != split or got not in ('train', 'validation'):
        raise PermissionError('Refusing non-authorized D1 split (do not open TEST payloads)')
    return m


def arrival_summary(path):
    if not path.is_file():
        return {'available': False}
    counts = Counter(); n = 0; first = None; last = None; invalid_t = 0
    with path.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            n += 1; counts[r.get('kind', '(blank)')] += 1
            t = as_num(r.get('t'))
            if t is None:
                invalid_t += 1
            else:
                first = t if first is None else min(t, first)
                last = t if last is None else max(t, last)
    return {'available': True, 'rows': n, 'kinds': dict(counts),
            'first_t': first, 'last_t': last, 'invalid_time_rows': invalid_t}


def client_summary(path):
    """Correctly inspect t_start/t_end. Never copy identifiable client/session rows."""
    if not path.is_file():
        return {'available': False, 'rows': 0, 'limitation': 'No client-operation file in this selected run'}
    count = 0; valid_starts = 0; invalid_starts = 0; min_t = None; max_t = None
    ends = 0; endpoints = Counter(); statuses = Counter(); samples = []
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        for r in reader:
            count += 1
            t = as_num(r.get('t_start'))
            if t is not None:
                valid_starts += 1
                min_t = t if min_t is None else min(t, min_t)
                max_t = t if max_t is None else max(t, max_t)
                if len(samples) < 20:
                    samples.append(t)
            else:
                invalid_starts += 1
            if as_num(r.get('t_end')) is not None:
                ends += 1
            endpoints[r.get('endpoint', '(missing)')] += 1
            statuses[r.get('status', '(missing)')] += 1
    if not count:
        semantics = 'EMPTY_FILE_OR_HEADER_ONLY'
    elif not valid_starts:
        semantics = 'T_START_NOT_PARSEABLE'
    elif samples and min(samples) > 1e8:
        semantics = 'EPOCH_SECONDS_LIKELY_REQUIRES_SCHEMA_CONFIRMATION'
    elif samples and 0 <= min(samples) < 1e8:
        semantics = 'ELAPSED_SECONDS_LIKELY_REQUIRES_SCHEMA_CONFIRMATION'
    else:
        semantics = 'UNKNOWN'
    return {'available': True, 'rows': count, 'headers': headers,
            'valid_t_start_rows': valid_starts, 'invalid_t_start_rows': invalid_starts,
            'valid_t_end_rows': ends, 'min_t_start': min_t, 'max_t_start': max_t,
            'start_time_semantics_hypothesis': semantics,
            'top_endpoints': endpoints.most_common(10), 'statuses': dict(statuses),
            'note': 'Client operations are response-dependent observations, NOT exogenous arrivals or legal PPO future input'}


def schedule_changes(meta):
    prev = meta.get('profiling', {}).get('replicas', {})
    if not isinstance(prev, dict):
        raise ValueError('Unexpected D1 initial replica schema')
    out = []
    for item in meta.get('replica_schedule', []):
        after = item.get('replicas', {})
        if not isinstance(after, dict):
            raise ValueError('Unexpected D1 action schema')
        changes = {s:{'from':prev.get(s), 'to':v, 'delta': (v-prev[s]) if s in prev and isinstance(v,(int,float)) else None}
                   for s,v in after.items() if prev.get(s) != v}
        out.append({'t_sec': item['at_sec'], 'changes': changes})
        prev = after
    return out


def read_real_nodes(path, epoch):
    result = defaultdict(list)
    with path.open(newline='', encoding='utf-8-sig') as f:
        rdr = csv.DictReader(f)
        for r in rdr:
            service = r.get('service')
            ts = as_num(r.get('timestamp'))
            if service is None or ts is None:
                continue
            result[service].append({'t_sec':ts-epoch,
                     'available':as_num(r.get('replicas')),
                     'desired':as_num(r.get('replicas_desired'))})
    for rows in result.values():
        rows.sort(key=lambda x: x['t_sec'])
    return result


def nearest(rows, t, max_dt=5.01):
    import bisect
    if not rows: return None
    times=[r['t_sec'] for r in rows]
    i=bisect.bisect_left(times,t)
    nearby=rows[max(i-1,0):min(i+1,len(rows))]
    if not nearby: return None
    found=min(nearby,key=lambda x:abs(x['t_sec']-t))
    return found if abs(found['t_sec']-t)<=max_dt else None


def read_zip_csv(z, name):
    return list(csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig'))))


def as_string(v):
    if v is None:return ''
    if isinstance(v, bool):return str(v).lower()
    return str(v)


def run(args):
    repo=args.repo.resolve()
    b3_path=(repo / args.b3) if not args.b3.is_absolute() else args.b3
    ev_path=(repo / args.evidence) if not args.evidence.is_absolute() else args.evidence
    out_dir=(repo / args.out_dir) if not args.out_dir.is_absolute() else args.out_dir
    b3=json.loads(b3_path.read_text(encoding='utf-8'))
    if b3.get('training_authorized') is not False:
        raise ValueError('B3 must remain fail-closed')
    output={'schema':'m73_b4_action_support_workflow_v1',
            'training_authorized':False, 'analysis_type':'READ_ONLY_NO_FITTING',
            'sources':{'b3_sha256':file_sha256(b3_path), 'evidence_sha256':file_sha256(ev_path)},
            'splits':{}, 'additional_train_support':[],
            'warnings':['Real replicas represent Deployment availableReplicas, NOT Pod Ready',
                        'Desired-vector schedule is not a timestamped K3s scale API audit',
                        'Simulator ready is not automatically equivalent to availableReplicas',
                        'Sampling p~0.1 from rate ratios is NOT demonstrated',
                        '20s shift remains diagnostic; do not modify any timestamps',
                        'Do not train 105D or adapt missing 10+3 fields until sensor parity is certified']}
    action_rows=[]
    with ZipFile(ev_path) as z:
        for key,expected_split in (('train','train'),('valid','validation')):
            raw=repo/KNOWN_D1[key]
            meta=safe_meta(raw,expected_split)
            b3run=b3['splits'][key]
            if meta.get('run_id')!=b3run['run_id']:
                raise ValueError(f'{key}: identity mismatch vs B3')
            replay=json.loads(z.read(f'{key}/replay_report.json'))
            if replay.get('split') != expected_split or replay.get('run_id') != meta.get('run_id'):
                raise ValueError(f'{key}: identity mismatch vs replay ZIP')
            simrows=read_zip_csv(z, f'{key}/observation_windows.csv')
            simidx={(r['service'],int(float(r['end_sec']))):r for r in simrows}
            epoch=float(meta['start'])
            real=read_real_nodes(raw/'node_metrics.csv',epoch)
            changes=schedule_changes(meta)
            match=Counter()
            for evt in changes:
                t=int(evt['t_sec'])
                for service,c in evt['changes'].items():
                    for dt in DELTAS:
                        sampled=nearest(real.get(service),t+dt)
                        sr=simidx.get((service,t+dt)) if dt>0 else None
                        available=sampled['available'] if sampled else None
                        desired=sampled['desired'] if sampled else None
                        sim=as_num(sr.get('sim_ready_replicas')) if sr is not None else None
                        expected=c['to']
                        if desired is not None:
                            match['desired_rows']+=1
                            if desired != expected: match['desired_mismatch']+=1
                        if available is not None and sim is not None:
                            match['comparable_available_vs_sim']+=1
                            if available != sim:match['available_vs_sim_mismatch']+=1
                        action_rows.append({'split':key,'run_id':meta['run_id'],
                            'action_at_sec':t, 'service':service,'scale_from':c['from'],
                            'scale_to':expected,'scale_delta':c['delta'],
                            'relative_sample_offset_sec':dt,
                            'real_sample_sec':sampled['t_sec'] if sampled else None,
                            'real_sample_offset_from_requested_sec':(sampled['t_sec']-t-dt) if sampled else None,
                            'real_desired':desired,'real_available':available,'sim_ready':sim,
                            'desired_equals_target':None if desired is None else desired==expected,
                            'real_available_minus_sim':None if available is None or sim is None else available-sim})
            output['splits'][key]={'run_id':meta['run_id'], 'expected_split':expected_split,
              'scenario':meta.get('scenario'), 'actions':changes,
              'distinct_changed_services':sorted(set(s for e in changes for s in e['changes'])),
              'changed_services_per_action':[len(e['changes']) for e in changes],
              'ready_mismatches_in_b3':b3run['n_ready_mismatches'],
              'replica_action_comparison':dict(match),
              'arrival_trace':arrival_summary(raw/'arrival_trace.csv'),
              'client_requests':client_summary(raw/'client_requests.csv'),
              'raw_fields':{'real_replicas':'Deployment availableReplicas',
                            'real_replicas_desired':'recorded desired count',
                            'sim_ready':'simulator ready replicas (not K3s availableReplicas)'}}
    for p in args.extra_train_run:
        run_dir=p if p.is_absolute() else repo/p
        meta=safe_meta(run_dir,'train')
        ch=schedule_changes(meta)
        output['additional_train_support'].append({'run_id':meta.get('run_id'),
          'scenario':meta.get('scenario'), 'n_action_times':len(ch),
          'distinct_changed_services':sorted(set(s for x in ch for s in x['changes'])),
          'action_types':dict(Counter('UP' if v['delta']>0 else 'DOWN' if v['delta']<0 else 'OTHER'
                         for x in ch for v in x['changes'].values() if v['delta'] is not None)),
          'max_concurrent_services':max([len(x['changes']) for x in ch] or [0])})
    out_dir.mkdir(parents=True,exist_ok=True)
    json_path=out_dir/'m73_b4_report.json'
    json_path.write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    csv_path=out_dir/'m73_b4_action_transitions.csv'
    with csv_path.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(action_rows[0]))
        writer.writeheader();writer.writerows(action_rows)
    for key,d in output['splits'].items():
        c=d['client_requests']; n=d['replica_action_comparison']
        print(f"{key.upper()}: {len(d['actions'])} action times; services={','.join(d['distinct_changed_services'])}; "
              f"client_requests rows={c['rows'] if c['available'] else 'MISSING'}; "
              f"available-vs-sim mismatches={n.get('available_vs_sim_mismatch',0)}/{n.get('comparable_available_vs_sim',0)}")
    if output['additional_train_support']:
        ss=set(output['splits']['train']['distinct_changed_services'])
        for x in output['additional_train_support']:ss.update(x['distinct_changed_services'])
        print('ADDITIONAL TRAIN SUPPORT: runs=',len(output['additional_train_support']),
              'union_changed_services=',','.join(sorted(ss)))
    print('WROTE:',json_path)
    print('WROTE:',csv_path)
    print('TRAINING_AUTHORIZED: False')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--b3',type=Path,default=Path('artifacts/m73_b3_timing_ready_report.json'))
    p.add_argument('--evidence',type=Path,default=Path('artifacts/handoffs/m7-3/M73_FULL2100_EVIDENCE.zip'))
    p.add_argument('--out-dir',type=Path,default=Path('artifacts/m73_b4_action_support'))
    p.add_argument('--extra-train-run',type=Path,action='append',default=[],
                   help='Optional explicitly selected D1 TRAIN-only raw run directory; NEVER TEST/VALID')
    args=p.parse_args()
    run(args)
if __name__=='__main__':main()
