#!/usr/bin/env python3
"""Inspect availability (NOT predictive parity) of 10+3 fields in real D1 CSVs.

This checks the existing K3s observability data, not hypothetical simulator output.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, math
from collections import Counter

from pathlib import Path
GRAPH_FILE=Path(__file__).resolve().parents[1]/'configs/gatgru/graph_metadata.json'

NODE = ('cpu_cores','mem_bytes','net_rx_bps','net_tx_bps','replicas')
SERVICE = ('request_count','latency_p50_ms','latency_p95_ms')
EDGE = ('call_count','latency_p95_ms')

def coverage(path, required):
    with Path(path).open(newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        if not set(required).issubset(r.fieldnames or []):
            raise ValueError(f'{path} missing {sorted(set(required)-set(r.fieldnames or []))}')
        total=0; counts=Counter();zero=Counter(); per_key=Counter()
        for row in r:
            total+=1
            for key in required:
                txt=row[key]
                if txt is not None and txt.strip()!='':
                    try:v=float(txt)
                    except ValueError:continue
                    if math.isfinite(v):
                        counts[key]+=1
                        if v==0:zero[key]+=1
            per_key[row.get('service',row.get('source','unknown'))]+=1
        if not total:raise ValueError(f'{path} empty')
        return {'rows':total,'columns_covered':dict(counts),
                'fraction_present':{k:counts[k]/total for k in required},
                'zero_value_rows':dict(zero),
                'distinct_sources':len(per_key),
                'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()}

def audit(train,valid):
    graph=json.loads(GRAPH_FILE.read_text())
    services=graph['services'];edges=[tuple(x) for x in graph['edges']]
    runs={}
    for label,directory in [('train',Path(train)),('valid',Path(valid))]:
        runs[label]={}
        for kind,fields in [('node',NODE),('service',SERVICE),('edge',EDGE)]:
            runs[label][kind]=coverage(directory/f'{kind}_metrics.csv',fields)
        with (directory/'node_metrics.csv').open(newline='',encoding='utf-8-sig') as f:
            node_rows=list(csv.DictReader(f))
        timestamps={r['timestamp'] for r in node_rows}
        with (directory/'service_metrics.csv').open(newline='',encoding='utf-8-sig') as f:
            actual_services={(r['timestamp'],r['service']) for r in csv.DictReader(f)}
        with (directory/'edge_metrics.csv').open(newline='',encoding='utf-8-sig') as f:
            actual_edges={(r['timestamp'],r['source'],r['target']) for r in csv.DictReader(f)}
        expected_s=len(timestamps)*len(services);expected_e=len(timestamps)*len(edges)
        runs[label]['grid_coverage']={
          'timestamp_bins':len(timestamps),'expected_service_rows':expected_s,
          'observed_service_rows':len(actual_services),
          'service_grid_fraction':len(actual_services)/expected_s,
          'expected_edge_rows':expected_e,
          'observed_edge_rows':len(actual_edges),
          'edge_grid_fraction':len(actual_edges)/expected_e,
          'redis_cart_server_span_row_count':sum(r[1]=='redis-cart' for r in actual_services),
          'cart_to_redis_span_edge_row_count':sum(r[1:]==('cartservice','redis-cart') for r in actual_edges),
        }
    return {
      'schema':'gatgru_10x3_historical_real_telemetry_availability_v1',
      'scope':'one representative D1 TRAIN + one D1 VALID run; NOT all workload families',
      'real_source_fields_only':True,
      'not_simulator_parity':True,
      'ppo_105d_training_authorized':False,
      'feature_mapping':{
        'rps_in':'service.request_count / 10s; sampled Jaeger span count, not full RPC throughput',
        'rps_in_delta':'difference of completed sampled-span rate bins',
        'rps_per_replica':'sampled RPS / replica; must reproduce original denominator',
        'latency_p50_ms':'service.latency_p50_ms; sampled server spans',
        'latency_p95_ms':'service.latency_p95_ms; sampled server spans',
        'cpu_cores':'node.cpu_cores; verify exact 40s PromQL aggregation',
        'mem_mib':'node.mem_bytes / (1024*1024); verify aggregator',
        'net_rx_kBps':'node.net_rx_bps / 1024; verified forecast_data.py build_run_arrays',
        'net_tx_kBps':'node.net_tx_bps / 1024; verified forecast_data.py build_run_arrays',
        'replicas':'node.replicas = kube_deployment_status_replicas_available, NOT readyReplicas (collect_metrics.py)',
        'call_rate':'edge.call_count / 10s from observed sampled spans',
        'call_ratio':'edge.call_count / source sampled service request_count in same bin, or 0 when source count=0 (forecast_data.py)',
        'edge_latency_p95_ms':'edge.latency_p95_ms; sampled edge spans',
      },
      'historical_missing_grid_policy':'forecast_data.py reindexes all service/edge bins, then fills missing Jaeger values with zero; this is a recorded training preprocessing convention, not proof of a zero RPC rate.',
      'runs':runs,
    }

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--train-dir',type=Path,required=True)
    p.add_argument('--valid-dir',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    result=audit(a.train_dir,a.valid_dir)
    a.out.parent.mkdir(exist_ok=True,parents=True)
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    for s,d in result['runs'].items():
        print(s,{kind: {k:round(v,3) for k,v in d[kind]['fraction_present'].items()} for kind in ('node','service','edge')})
        print('grid',d['grid_coverage'])
    print('Not simulator parity; PPO remains NO_GO')
