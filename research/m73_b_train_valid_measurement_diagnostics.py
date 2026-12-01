#!/usr/bin/env python3
"""M7.3-B: evidence-only paired TRAIN/VALID stage-vs-Jaeger diagnostics.

Cannot estimate actual Jaeger sampling probability from modeled stage counts.
Never fits/validates a causal observation model and never authorizes PPO 105D.
Refuses a TEST split, duplicate time/entity bins, absent source reports and
non-finite or negative rates. No in-place modification of any input artifact.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


NODE_FILE = 'observation_windows.csv'
EDGE_FILE = 'real_edge_telemetry_separate_domain.csv'
SPLIT_FILE = 'replay_report.json'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(value):
    if value is None or value == '':
        return None
    value = float(value)
    if not math.isfinite(value):
        raise ValueError('Non-finite measurement')
    return value


def summarise(values):
    values = sorted(values)
    if not values:
        return {'n': 0, 'median': None, 'mean': None, 'p10': None, 'p90': None}
    def percentile(p):
        idx = (len(values)-1) * p
        lo = int(idx)
        return values[lo] + (idx-lo)*(values[min(lo+1,len(values)-1)]-values[lo])
    return {'n': len(values), 'median': statistics.median(values),
            'mean': statistics.mean(values), 'p10': percentile(.1), 'p90': percentile(.9)}


def rows(path, expected_columns):
    with Path(path).open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        absent = set(expected_columns) - set(reader.fieldnames or ())
        if absent:
            raise ValueError(f'{path}: missing columns {sorted(absent)}')
        return list(reader)


def valid_bin(r, entity):
    start = number(r['start_sec'])
    end = number(r['end_sec'])
    if start is None or end is None or start < 0 or not math.isclose(end-start,10.,rel_tol=0,abs_tol=1e-6):
        raise ValueError(f'Invalid 10-second bin for {entity}')
    return (start,end,*entity)


def audit_one(folder, expected_split):
    folder=Path(folder)
    raw=json.loads((folder/SPLIT_FILE).read_text(encoding='utf-8'))
    if raw.get('split') != expected_split or expected_split not in ('train','validation'):
        raise PermissionError(f'Expected D1 {expected_split}; found {raw.get("split")}')
    nodepath=folder/NODE_FILE
    edgepath=folder/EDGE_FILE
    nodes=rows(nodepath, ('start_sec','end_sec','service','sim_invocations_per_second_NOT_JAEGER',
                        'real_Jaeger_sampled_span_rate','sim_stage_p95_ms_NOT_JAEGER',
                        'real_Jaeger_span_latency_p95_ms','sim_cpu_cores_40s',
                        'real_cpu_cores','sim_ready_replicas','real_available_replicas',
                        'sim_mem_mib','sim_net_rx_kBps','sim_net_tx_kBps', 'dl_10x3_ready'))
    edges=rows(edgepath,('start_sec','end_sec','source','target',
                         'real_Jaeger_sampled_call_rate','sim_caller_callee_count',
                         'sim_edge_latency_p95_ms','parity_valid',
                         'declared_stage_starts_DIAGNOSTIC_NOT_JAEGER'))
    if not nodes or not edges:
        raise ValueError('Empty paired telemetry CSV')
    if any(str(r['dl_10x3_ready']).strip().lower() not in ('false','0') for r in nodes):
        raise ValueError('Unexpected certified 10+3 rows; re-audit contract')
    if any(str(r['parity_valid']).strip().lower() not in ('false','0') for r in edges):
        raise ValueError('Unexpected certified edge rows; re-audit contract')
    keys=set(); per_service=defaultdict(list)
    for r in nodes:
        service=r['service']
        key=valid_bin(r,(service,))
        if key in keys:raise ValueError(f'Duplicate node bin {key}')
        keys.add(key)
        per_service[service].append(r)
    keys=set(); per_edge=defaultdict(list)
    for r in edges:
        pair=(r['source'],r['target'])
        key=valid_bin(r,pair)
        if key in keys:raise ValueError(f'Duplicate edge bin {key}')
        keys.add(key)
        per_edge[pair].append(r)
    services={}
    for service,records in sorted(per_service.items()):
        paired_ratios=[]; stage_positive=0; jaeger_zero=0; jaeger_missing=0
        sim_zero=0; cpu_delta=[]; ready_delta=[]; latency_pairs=[]
        for r in records:
            st=number(r['sim_invocations_per_second_NOT_JAEGER'])
            ja=number(r['real_Jaeger_sampled_span_rate'])
            if st is not None and st < 0 or ja is not None and ja < 0:
                raise ValueError('Negative invocation/rpc rates')
            if st is not None and st > 0:stage_positive+=1
            if st == 0:sim_zero+=1
            if ja is None:jaeger_missing+=1
            elif ja == 0:jaeger_zero+=1
            if st is not None and st > 0 and ja is not None and ja > 0:
                paired_ratios.append(st / ja)
            a=number(r['sim_cpu_cores_40s']);b=number(r['real_cpu_cores'])
            if a is not None and b is not None:cpu_delta.append(abs(a-b))
            a=number(r['sim_ready_replicas']);b=number(r['real_available_replicas'])
            if a is not None and b is not None:ready_delta.append(abs(a-b))
            a=number(r['sim_stage_p95_ms_NOT_JAEGER']);b=number(r['real_Jaeger_span_latency_p95_ms'])
            if a is not None and b is not None and a>=0 and b>=0:latency_pairs.append(a-b)
        services[service]={
            'bins':len(records),'stage_positive_bins':stage_positive,
            'stage_zero_bins':sim_zero, 'jaeger_missing_bins':jaeger_missing,
            'jaeger_zero_bins':jaeger_zero,
            'stage_over_jaeger_rate_ratio_DESCRIPTIVE_NOT_SAMPLING':summarise(paired_ratios),
            'cpu_absolute_error_cores':summarise(cpu_delta),
            'ready_absolute_error_replicas':summarise(ready_delta),
            'stage_minus_jaeger_p95_ms_NOT_COMPARABLE':summarise(latency_pairs),
            'mem_available_bins':sum(number(r['sim_mem_mib']) is not None for r in records),
            'net_rx_available_bins':sum(number(r['sim_net_rx_kBps']) is not None for r in records),
            'net_tx_available_bins':sum(number(r['sim_net_tx_kBps']) is not None for r in records),
        }
    edge_stats={}
    for (source,target),records in sorted(per_edge.items()):
        real_nonmissing=0;diagnostic_nonmissing=0;paired=[]
        for r in records:
            real=number(r['real_Jaeger_sampled_call_rate'])
            diagnostic_count=number(r['declared_stage_starts_DIAGNOSTIC_NOT_JAEGER'])
            diagnostic=diagnostic_count / 10.0 if diagnostic_count is not None else None
            if real is not None and real < 0 or diagnostic is not None and diagnostic < 0:
                raise ValueError('Negative edge rate/count')
            if real is not None:real_nonmissing+=1
            if diagnostic is not None:diagnostic_nonmissing+=1
            if real is not None and real>0 and diagnostic is not None and diagnostic>0:
                paired.append(diagnostic/real)
        edge_stats[f'{source}->{target}']={
            'bins':len(records),'real_span_rate_present_bins':real_nonmissing,
            'source_guided_stage_rate_present_bins':diagnostic_nonmissing,
            'stage_over_sampled_edge_rate_DESCRIPTIVE_NOT_SAMPLING':summarise(paired),
        }
    return {'split':expected_split,'run_id':raw.get('run_id'),
            'node_bins':len(nodes),'edge_bins':len(edges),
            'source_guided_diagnostics_enabled':raw.get('source_guided_stage_diagnostic_enabled',False),
            'services':services,'edges':edge_stats,
            'sha256':{name:sha(folder/name) for name in (SPLIT_FILE,NODE_FILE,EDGE_FILE)}}


def audit(train_dir,valid_dir):
    train=audit_one(train_dir,'train')
    valid=audit_one(valid_dir,'validation')
    return {'schema':'m73_b_paired_measurement_domain_diagnostics_v1',
            'method':'run-separated, bin-paired, descriptive only',
            'ppo_105d_training_authorized':False,'sampling_probability_identified':False,
            'causal_action_conditioned_observer_validated':False,
            'reason':'Stage starts and durations are not Jaeger observed-span rates or latencies; memory/network missing',
            'train':train,'valid':valid}


def discover(root):
    root=Path(root)
    ignored={'.git','.venv','venv','node_modules','.m73_backups'}
    import os
    paths=[]
    for here,dirs,files in os.walk(root):
        dirs[:]=[x for x in dirs if x not in ignored]
        if SPLIT_FILE in files and NODE_FILE in files and EDGE_FILE in files:
            p=Path(here)
            try:
                report=json.loads((p/SPLIT_FILE).read_text())
                split=report.get('split')
                if split in ('train','validation'):paths.append({'split':split,'path':str(p),'run_id':report.get('run_id')})
            except (OSError,ValueError):pass
    return sorted(paths,key=lambda d:(d['split'],d['path']))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--discover',type=Path,help='List existing replay folders only (no TEST)')
    ap.add_argument('--train-dir',type=Path)
    ap.add_argument('--valid-dir',type=Path)
    ap.add_argument('--out',type=Path)
    a=ap.parse_args()
    if a.discover is not None:
        print(json.dumps(discover(a.discover),indent=2,ensure_ascii=False))
        return
    if any(x is None for x in (a.train_dir,a.valid_dir,a.out)):
        ap.error('Both TRAIN and VALID replay folders, plus --out, are required')
    result=audit(a.train_dir,a.valid_dir)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('WROTE',a.out, '| training_authorized=False',
          '|',result['train']['node_bins'],'TRAIN node rows',
          '|',result['valid']['node_bins'],'VALID node rows')

if __name__=='__main__':main()
