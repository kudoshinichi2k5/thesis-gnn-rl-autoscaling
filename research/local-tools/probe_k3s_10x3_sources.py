#!/usr/bin/env python3
"""Read-only Prometheus/Jaeger capability probe for GAT-GRU observation planning.

No credentials are stored, no cluster state is changed, and a metric existing
is NEVER treated as proven feature parity or calibrated counterfactual dynamics.
"""
from __future__ import annotations
import argparse, datetime, json, urllib.parse, urllib.request
from pathlib import Path

METRICS={
 'istio_requests_total':'full-metric RPC counter (NOT Jaeger sampled spans)',
 'istio_request_duration_milliseconds_bucket':'destination/server latency histogram, NOT Jaeger sampled span p95',
 'container_cpu_usage_seconds_total':'pod/container CPU cumulative seconds',
 'container_memory_working_set_bytes':'pod/container working-set bytes; verify original training memory formula',
 'container_network_receive_bytes_total':'container network RX bytes; aggregation/sidecar mapping required',
 'container_network_transmit_bytes_total':'container network TX bytes; aggregation/sidecar mapping required',
 'kube_deployment_status_replicas_ready':'Deployment READY count (requires kube-state-metrics)',
 'kube_deployment_status_replicas_available':'Deployment AVAILABLE count (different semantic from READY)',
 'kube_pod_status_ready':'Pod condition Ready (requires kube-state-metrics)',
}

def get_json(base,endpoint,query=None,timeout=8):
    if not base.startswith(('http://','https://')):
        raise ValueError('HTTP(S) endpoint required')
    url=base.rstrip('/')+'/'+endpoint.lstrip('/')
    if query:url+='?'+urllib.parse.urlencode(query)
    with urllib.request.urlopen(url,timeout=timeout) as response:
        return json.load(response)

def probe(prometheus,jaeger,timeout=8,request=get_json):
    result={'schema':'gatgru_10x3_k3s_source_probe_v1',
     'runtime_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'prometheus':prometheus,'jaeger':jaeger,'metrics':{},'not_a_parity_certificate':True,
     'ppo_105d_training_authorized':False}
    for metric,semantics in METRICS.items():
        record={'metric':metric,'semantics':semantics,'present':False,'n_series':None}
        try:
            data=request(prometheus,'api/v1/query',{'query':f'count({metric})'},timeout)
            if data.get('status')!='success':raise ValueError('Prometheus returned non-success')
            items=data.get('data',{}).get('result',[])
            n=int(float(items[0]['value'][1])) if items else 0
            record.update(present=n>0,n_series=n)
        except Exception as exc:
            record['error']=type(exc).__name__+': '+str(exc)[:200]
        result['metrics'][metric]=record
    try:
        data=request(jaeger,'api/services',None,timeout)
        services=data.get('data',[])
        if not isinstance(services,list):raise ValueError('Jaeger services response invalid')
        result['jaeger_discovery']={'reachable':True,'n_services':len(services),
             'required_service_coverage_not_verified':True}
    except Exception as exc:
        result['jaeger_discovery']={'reachable':False,'error':type(exc).__name__+': '+str(exc)[:200]}
    result['next_steps']=[
      'Map which Istio metric labels identify true source/destination and reporter; avoid double counting',
      'Check Prometheus 40-second CPU rate, resource unit alignment, sidecar and service aggregation',
      'Check K3s desired/ready/available and Pod readiness event timing separately',
      'Reproduce the original Jaeger sampling/aggregation definition; Istio counters are not interchangeable',
      'Collect real caller-callee edges only from explicit identified spans/metrics',
      'Validate action-conditioned simulator observation model using TRAIN, then VALID',
    ]
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prometheus',default='http://127.0.0.1:9090')
    p.add_argument('--jaeger',default='http://127.0.0.1:16686')
    p.add_argument('--timeout',type=float,default=8)
    p.add_argument('--out',type=Path,default=Path('k3s_observation_probe.json'))
    a=p.parse_args()
    d=probe(a.prometheus,a.jaeger,a.timeout)
    a.out.parent.mkdir(exist_ok=True,parents=True)
    a.out.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
    print('READ-ONLY probe written to',a.out)
    print('Present metric families',sum(r['present'] for r in d['metrics'].values()),'of',len(d['metrics']))
    print('PPO 105D permission: NO_GO (metric presence never proves parity)')
