#!/usr/bin/env python3
"""Evidence-only audit: simulated *stage* events vs sampled Jaeger spans.

The domains differ. This script does not certify PPO or construct 10+3 tensors.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, math, statistics
from collections import defaultdict
from pathlib import Path

NODE_COLS = ('start_sec','end_sec','service','sim_invocations_per_second_NOT_JAEGER',
 'sim_stage_p95_ms_NOT_JAEGER','sim_cpu_cores_40s','sim_ready_replicas',
 'real_cpu_cores','real_available_replicas','real_Jaeger_sampled_span_rate',
 'real_Jaeger_span_latency_p95_ms','sim_mem_mib','sim_net_rx_kBps',
 'sim_net_tx_kBps','sim_jaeger_rps','sim_edges','dl_10x3_ready')
EDGE_COLS = ('start_sec','end_sec','source','target',
 'real_Jaeger_sampled_call_rate','sim_caller_callee_count',
 'sim_edge_latency_p95_ms','parity_valid')

def read_csv(path, required):
    with Path(path).open('r',newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        missing=set(required)-set(r.fieldnames or [])
        if missing: raise ValueError(f'{path}: missing {sorted(missing)}')
        return list(r)

def number(x):
    if x is None or x=='': return None
    try: value=float(x)
    except (TypeError,ValueError): return None
    return value if math.isfinite(value) else None

def describe(xs):
    vals=[x for x in xs if x is not None and math.isfinite(x)]
    return {'n':len(vals),'mean':statistics.mean(vals) if vals else None,
            'median':statistics.median(vals) if vals else None}

def analyze(node_file,edge_file,split):
    rows=read_csv(node_file,NODE_COLS)
    edges=read_csv(edge_file,EDGE_COLS)
    if not rows or not edges: raise ValueError('Missing evidence')
    if any(r['dl_10x3_ready'].strip().lower() not in ('false','0') for r in rows):
        raise ValueError('Expected fail-closed replay rows')
    if any(r['parity_valid'].strip().lower() not in ('false','0') for r in edges):
        raise ValueError('Expected no fabricated edge parity')
    groups=defaultdict(list)
    for r in rows:
        if number(r['start_sec']) is None or number(r['end_sec']) is None:raise ValueError('Bad time')
        groups[r['service']].append(r)
    services={}
    for s,rr in sorted(groups.items()):
        vals=lambda k:[number(r[k]) for r in rr]
        coverage=lambda k:sum(v is not None for v in vals(k))
        paired=lambda a,b:[abs(x-y) for x,y in zip(vals(a),vals(b)) if x is not None and y is not None]
        cpu=paired('sim_cpu_cores_40s','real_cpu_cores')
        ready=paired('sim_ready_replicas','real_available_replicas')
        services[s]={
            'n':len(rr),'paired_cpu_n':len(cpu),'paired_ready_n':len(ready),
            'cpu_mae_cores':statistics.mean(cpu) if cpu else None,
            'ready_mae':statistics.mean(ready) if ready else None,
            'sim_stage_rps':describe(vals('sim_invocations_per_second_NOT_JAEGER')),
            'real_sampled_jaeger_rps':describe(vals('real_Jaeger_sampled_span_rate')),
            'sim_stage_p95_coverage':coverage('sim_stage_p95_ms_NOT_JAEGER'),
            'real_jaeger_p95_coverage':coverage('real_Jaeger_span_latency_p95_ms'),
            'sim_mem_coverage':coverage('sim_mem_mib'),
            'sim_net_rx_coverage':coverage('sim_net_rx_kBps'),
            'sim_net_tx_coverage':coverage('sim_net_tx_kBps'),
            'sim_jaeger_rps_coverage':coverage('sim_jaeger_rps'),
            'sim_attributed_edge_coverage':coverage('sim_edges'),
        }
    macro=lambda col:statistics.mean(v[col] for v in services.values() if v[col] is not None)
    return {'split':split,'node_rows':len(rows),'edge_rows':len(edges),
        'n_services':len(services),'n_edges':len(set((r['source'],r['target']) for r in edges)),
        'macro_cpu_mae_cores':macro('cpu_mae_cores'),
        'macro_ready_mae':macro('ready_mae'),
        'sim_edge_attributed_rows':sum(number(r['sim_caller_callee_count']) is not None for r in edges),
        'sim_edge_latency_rows':sum(number(r['sim_edge_latency_p95_ms']) is not None for r in edges),
        'services':services,
        'input_sha256':{Path(p).name:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (node_file,edge_file)}}

def audit(train_nodes,train_edges,valid_nodes,valid_edges):
    a=analyze(train_nodes,train_edges,'TRAIN')
    b=analyze(valid_nodes,valid_edges,'VALID')
    if any(x['n_services']!=11 or x['n_edges']!=15 for x in (a,b)):
        raise ValueError('Must cover 11 services, 15 edges')
    return {'schema':'gatgru_10x3_replay_domain_audit_v1',
            'ppo_105d_training_authorized':False,
            'status':'NO_GO','reason':'No action-conditioned sampled-Jaeger-equivalent 10+3 sensor',
            'incomparable_domains':['simulated stage RPS vs sampled Jaeger spans',
                'simulated enqueue-to-finish stage latency vs Jaeger server-span latency',
                'dynamic caller-callee edge attribution absent'],
            'train':a,'valid':b,
            'warning':'These descriptive diagnostics are NOT parity, and VALID is not for calibration.'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('train_nodes','train_edges','valid_nodes','valid_edges','out'):
        p.add_argument('--'+k.replace('_','-'),type=Path,required=True)
    a=p.parse_args()
    data=audit(a.train_nodes,a.train_edges,a.valid_nodes,a.valid_edges)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    for split in ('train','valid'):
        x=data[split]
        print(f'{split.upper()}: CPU_MAE={x["macro_cpu_mae_cores"]:.6f} cores; READY_MAE={x["macro_ready_mae"]:.6f}; simulated attributed edge rows={x["sim_edge_attributed_rows"]}/{x["edge_rows"]}')
    print('105D gate = NO_GO')
