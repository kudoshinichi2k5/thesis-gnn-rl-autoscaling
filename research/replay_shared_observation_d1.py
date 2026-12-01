"""Read-only D1 factual-input replay + uncalibrated shared observation diagnostic.

NOT an action-conditioned Digital Twin validation and NOT a 10+3 observation bridge.
Replays recorded *intended* replica schedule + exogenous arrival trace using the
existing request-stage simulator; compares like-unit CPU/READY to node metrics.
Raw simulated stage invocation rates and Jaeger sampled-span counts are exported
in different columns and never treated as equivalent metrics.

No DL/PPO training, no TEST data, no K3s side effects, no parameter fitting.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as fp:
        for block in iter(lambda: fp.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def load_candidate(path, services):
    p=json.loads(Path(path).read_text(encoding='utf-8'))
    if p.get('fit_population') != 'D1_TRAIN_ONLY' or p.get('sealed_test_accessed') is not False:
        raise ValueError('Expected a frozen D1 TRAIN-only calibration candidate')
    for k in ('cpu_demand_core_seconds_per_invocation','effective_capacity_cores_per_ready_replica',
              'startup_seconds','termination_drain_seconds'):
        if set(p[k]) != set(services):
            raise ValueError(f'Candidate field {k} does not cover canonical services')
    return p


def load_run(run_dir, *, expected_split):
    run_dir=Path(run_dir)
    m=json.loads((run_dir/'meta.json').read_text(encoding='utf-8-sig'))
    split=m.get('profiling',{}).get('split')
    if split != expected_split or expected_split not in ('train','validation'):
        raise PermissionError(f'Run must be D1 {expected_split}, got {split}')
    if m.get('scenario') not in ('nhpp','mmpp','onoff','pareto'):
        raise ValueError('Unsupported workload scenario')
    if int(m.get('step_sec',-1)) != 10:
        raise ValueError('Requires 10-second D1 telemetry grid')
    required=['meta.json','arrival_trace.csv','node_metrics.csv','service_metrics.csv']
    if any(not (run_dir/x).is_file() for x in required):
        raise FileNotFoundError('Missing raw D1 files: '+str(run_dir))
    events=[]
    with (run_dir/'arrival_trace.csv').open(newline='',encoding='utf-8-sig') as fp:
        for row in csv.DictReader(fp):
            events.append({'t':float(row['t']),'kind':row['kind'],
                           'source':int(row['source']),'size':int(row['size'])})
    if not events or events[0]['t'] < 0 or any(events[i]['t']>events[i+1]['t'] for i in range(len(events)-1)):
        raise ValueError('Unordered/invalid workload arrivals')
    return m,events


def read_cpu_spec(train_run, services):
    by_service=defaultdict(lambda:defaultdict(list))
    with (Path(train_run)/'node_metrics.csv').open(newline='',encoding='utf-8-sig') as fp:
        for r in csv.DictReader(fp):
            if r['service'] not in services:continue
            for key in ('cpu_request_cores','cpu_limit_cores'):
                try: v=float(r.get(key,''))
                except ValueError:continue
                if math.isfinite(v) and v>0:by_service[r['service']][key].append(v)
    result={}
    for s in services:
        d=by_service[s]
        if not d['cpu_request_cores'] or not d['cpu_limit_cores']:
            raise ValueError(f'Missing TRAIN-only CPU resource specifications: {s}')
        req=statistics.median(d['cpu_request_cores'])
        lim=statistics.median(d['cpu_limit_cores'])
        if lim<req:raise ValueError(f'Invalid request/limit: {s}')
        result[s]={'request':req,'limit':lim}
    return result


def schedule_targets(meta, controlled):
    raw=meta.get('replica_schedule',[])
    result=[]
    for e in raw:
        when=int(e['at_sec'])
        if float(e['at_sec'])!=when or when<0:raise ValueError('Non-integer schedule event')
        if set(e['replicas'])!=set(controlled):raise ValueError('Missing service in recorded replica schedule')
        if any(type(v)!=int or v<1 for v in e['replicas'].values()):
            raise ValueError('Invalid replica target')
        result.append((when,dict(e['replicas'])))
    if any(result[i][0]>=result[i+1][0] for i in range(len(result)-1)):
        raise ValueError('Replica schedule is not strictly time sorted')
    return result


def apply_target(sim, target, controlled):
    """Recorded desired-vector replay, NOT an RL action (many ±1 calls at same t)."""
    before={s:sim.snapshot()['services'][s]['desired'] for s in controlled}
    remaining={s:target[s]-before[s] for s in controlled}
    events=[]
    # All per-service changes are issued at the same simulated timestamp.
    # Each simulator action accepts only ±1 per service. Repeated invocations
    # preserve *desired* targets; they don't reproduce K3s API/scheduler timings.
    rounds=max(abs(x) for x in remaining.values()) if remaining else 0
    for _ in range(rounds):
        action={s:(1 if remaining[s]>0 else -1 if remaining[s]<0 else 0) for s in controlled}
        applied=sim.scale(action)
        for s,delta in applied.items():remaining[s]-=delta
        events.append({'requested':action,'applied':applied})
        if any(action[s]!=0 and applied.get(s)!=action[s] for s in controlled):
            raise RuntimeError('Simulator refused recorded desired replica target')
    after={s:sim.snapshot()['services'][s]['desired'] for s in controlled}
    if after!=target or any(remaining.values()):
        raise RuntimeError('Recorded replica target mismatch after replay')
    return before,after,events


def measure_k3s_run(run_dir, start_epoch, duration, services):
    """Nearest source timestamp to each 10s simulated endpoint, <=5 seconds.

    This is deliberately not the same grid operation as the DL training
    preprocess; an explicit offset/match coverage report is required.
    """
    index=defaultdict(list)
    with (Path(run_dir)/'node_metrics.csv').open(newline='',encoding='utf-8-sig') as fp:
        for row in csv.DictReader(fp):
            if row['service'] not in services:continue
            timestamp=float(row['timestamp'])
            if timestamp<start_epoch-8 or timestamp>start_epoch+duration+8:continue
            try:cpu=float(row['cpu_cores']);ready=float(row['replicas'])
            except (ValueError,TypeError):continue
            if math.isfinite(cpu) and math.isfinite(ready):index[row['service']].append((timestamp,cpu,ready))
    for rows in index.values():rows.sort()
    return index


def nearest_metric(rows, target_time):
    if not rows:return None
    # Fast monotonic search, from bisect over timestamps.
    import bisect
    idx=bisect.bisect_left(rows,(target_time,))
    candidates=rows[max(0,idx-1):min(len(rows),idx+2)]
    closest=min(candidates,key=lambda x:abs(x[0]-target_time))
    return closest if abs(closest[0]-target_time)<=5.0 else None



def read_jaeger_sampled(run_dir, start_epoch, duration, services, edges):
    """Return RAW K3s Jaeger measurements by nearest 10-second timestamp.

    This is a *separate* domain from simulated stage invocations: never use
    these records as simulation observations or multiply by assumed sampling.
    """
    records={'nodes':defaultdict(list),'edges':defaultdict(list)}
    for filename,collection,keys in [('service_metrics.csv','nodes',('service',)),
                                     ('edge_metrics.csv','edges',('source','target'))]:
        path=Path(run_dir)/filename
        if not path.is_file():continue
        with path.open(newline='',encoding='utf-8-sig') as fp:
            for r in csv.DictReader(fp):
                ident=tuple(r[k] for k in keys)
                if collection=='nodes' and ident[0] not in services:continue
                if collection=='edges' and ident not in edges:continue
                try:
                    ts=float(r['timestamp']); count=int(float(r['request_count'] if collection=='nodes' else r['call_count']))
                    p50=float(r['latency_p50_ms']);p95=float(r['latency_p95_ms'])
                except (ValueError,TypeError):continue
                if ts<start_epoch-8 or ts>start_epoch+duration+8:continue
                records[collection][ident].append((ts,count,p50,p95))
    for collection in records.values():
        for rows in collection.values():rows.sort()
    return records

def replay(*, source_dir, train_run_dir, replay_run_dir, candidate_json, out_dir,
           expected_split, max_seconds=None, progress=False,
           source_guided_stage_diagnostic=False):
    source_dir=Path(source_dir)
    sys.path.insert(0,str(source_dir))
    from control_oriented_simulator import SERVICES,ServiceSpec,SERVICE_EDGES
    from request_queue_simulator import RequestQueueSimulator,CONTROLLED
    from session_workload import SessionWorkload
    from shared_observation_ledger import SharedObservationLedger

    if not hasattr(RequestQueueSimulator,'__init__'):
        raise RuntimeError('Missing request-stage simulator')
    meta,events=load_run(replay_run_dir,expected_split=expected_split)
    train_meta,_=load_run(train_run_dir,expected_split='train')
    candidate=load_candidate(candidate_json,SERVICES)
    resource=read_cpu_spec(train_run_dir,SERVICES)
    start_epoch=int(meta['start']);duration=int(meta['duration_sec'])
    stop=min(duration,int(max_seconds)) if max_seconds is not None else duration
    if stop%10 or stop<40:raise ValueError('stop must be a multiple of 10 and >=40 sec')
    if stop>duration:raise ValueError('Stop exceeds recorded duration')
    targets=schedule_targets(meta,CONTROLLED)
    init=meta.get('profiling',{}).get('replicas')
    if not isinstance(init,dict) or set(init)!=set(CONTROLLED):
        raise ValueError('Missing initial desired vector in D1 metadata')
    starts={s:int(init[s]) if s in CONTROLLED else 1 for s in SERVICES}
    if any(type(init[s])!=int or init[s]<1 for s in CONTROLLED):
        raise ValueError('Invalid initial replicas')
    caps={s:max(4,starts[s],*[v[s] for _,v in targets]) if s in CONTROLLED else 1 for s in SERVICES}
    specs={s:ServiceSpec(resource[s]['request'],resource[s]['limit']) for s in SERVICES}
    params=dict(specs=specs,
                demand_core_seconds=candidate['cpu_demand_core_seconds_per_invocation'],
                effective_capacity_cores={s:min(candidate['effective_capacity_cores_per_ready_replica'][s],resource[s]['limit']) for s in SERVICES},
                startup_seconds=candidate['startup_seconds'],drain_seconds=candidate['termination_drain_seconds'],
                initial_replicas=starts,min_replicas=dict.fromkeys(SERVICES,1),max_replicas=caps,
                tick_seconds=1.0,queue_limits=10000)
    ledger=SharedObservationLedger()
    sim=RequestQueueSimulator(**params,observation_ledger=ledger)
    if source_guided_stage_diagnostic:
        from m73_source_guided_stage_parents import source_guided_stage_parents
        stage_parent_provider = source_guided_stage_parents
    else:
        stage_parent_provider = None
    workload=SessionWorkload(simulator=sim,events=events,model=meta['scenario'],
                             seed=int(meta['seed']),think_mean_sec=1.0,
                             stage_parent_provider=stage_parent_provider)
    telemetry=measure_k3s_run(replay_run_dir,start_epoch,stop,SERVICES)
    real_jaeger=read_jaeger_sampled(replay_run_dir,start_epoch,stop,SERVICES,set(SERVICE_EDGES))
    out_dir=Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
    rows=[];edge_rows=[];applied_actions=[]
    ledger.capture_snapshot(sim.snapshot())
    schedule_index=0
    for second in range(stop):
        if schedule_index<len(targets) and targets[schedule_index][0]==second:
            before,after,commands=apply_target(sim,targets[schedule_index][1],CONTROLLED)
            applied_actions.append({'at_sec':second,'target':after,'before':before,
                                    'sim_scale_calls':commands,
                                    'semantic_warning':'replayed desired-vector at one second; not K3s READY timing'})
            schedule_index+=1
        workload.before_tick()
        sim.advance(1)
        workload.after_tick()
        if (second+1)%10==0:
            snap=sim.snapshot();ledger.capture_snapshot(snap)
            bin_data=ledger.window(second+1-10,snap)
            target_epoch=start_epoch+second+1
            for s,signal in bin_data['nodes'].items():
                actual=nearest_metric(telemetry[s],target_epoch)
                sampled=nearest_metric(real_jaeger['nodes'].get((s,),()),target_epoch)
                row={'start_sec':second+1-10,'end_sec':second+1,'service':s,
                     'sim_invocations_per_second_NOT_JAEGER':signal['simulated_invocations_per_second'],
                     'sim_stage_p50_ms_NOT_JAEGER':signal['simulated_stage_p50_ms'],
                     'sim_stage_p95_ms_NOT_JAEGER':signal['simulated_stage_p95_ms'],
                     'sim_cpu_cores_40s':signal['cpu_cores_trailing_40s'],
                     'sim_ready_replicas':signal['ready_replicas'],
                     'real_timestamp':actual[0] if actual else None,
                     'real_timestamp_offset_sec':actual[0]-target_epoch if actual else None,
                     'real_cpu_cores':actual[1] if actual else None,
                     'real_available_replicas':actual[2] if actual else None,
                     'real_Jaeger_sampled_span_count':sampled[1] if sampled else None,
                     'real_Jaeger_sampled_span_rate':sampled[1]/10.0 if sampled else None,
                     'real_Jaeger_span_latency_p50_ms':sampled[2] if sampled else None,
                     'real_Jaeger_span_latency_p95_ms':sampled[3] if sampled else None,
                     'sim_mem_mib':None,'sim_net_rx_kBps':None,'sim_net_tx_kBps':None,
                     'sim_jaeger_rps':None,'sim_edges':None,
                     'dl_10x3_ready':False}
                rows.append(row)
            # Declared-parent stage diagnostics are deliberately separate from
            # the still-unavailable Jaeger-equivalent model input columns.
            diag_edges=bin_data.get('attributed_stage_edges_diagnostic_only',{})
            for source,target in SERVICE_EDGES:
                sampled=nearest_metric(real_jaeger['edges'].get((source,target),()),target_epoch)
                diag=diag_edges.get(f'{source}->{target}')
                edge_rows.append({'start_sec':second+1-10,'end_sec':second+1,
                                  'source':source,'target':target,
                                  'real_Jaeger_sampled_call_count':sampled[1] if sampled else None,
                                  'real_Jaeger_sampled_call_rate':sampled[1]/10.0 if sampled else None,
                                  'real_Jaeger_edge_p95_ms':sampled[3] if sampled else None,
                                  'sim_caller_callee_count':None,
                                  'sim_edge_latency_p95_ms':None,
                                  'declared_stage_starts_DIAGNOSTIC_NOT_JAEGER':diag['started'] if diag else None,
                                  'declared_stage_p95_DIAGNOSTIC_NOT_JAEGER':diag['stage_enqueue_to_completion_p95_ms'] if diag else None,
                                  'declared_stage_parent_provenance':';'.join(diag['declared_parent_provenance']) if diag else None,
                                  'parity_valid':False})
            ledger.assert_conservation()
        if progress and (second+1)%300==0:
            print('replayed',second+1,'seconds; operations started',workload.counts['operations_started'],flush=True)

    summary=[]
    for s in SERVICES:
        sr=[r for r in rows if r['service']==s]
        cp=[r for r in sr if r['sim_cpu_cores_40s'] is not None and r['real_cpu_cores'] is not None]
        rp=[r for r in sr if r['sim_ready_replicas'] is not None and r['real_available_replicas'] is not None]
        cpu_mae=statistics.mean(abs(r['sim_cpu_cores_40s']-r['real_cpu_cores']) for r in cp) if cp else None
        replica_mae=statistics.mean(abs(r['sim_ready_replicas']-r['real_available_replicas']) for r in rp) if rp else None
        summary.append({'service':s,'cpu_matched':len(cp),'cpu_mae_cores':cpu_mae,
                        'ready_matched':len(rp),'ready_mae':replica_mae,
                        'service_time_distribution_match':None,'sim_10x3_available':False})
    recorded=meta['replica_schedule'];attempted=[x['at_sec'] for x in applied_actions]
    with (out_dir/'observation_windows.csv').open('w',newline='',encoding='utf-8') as fp:
        w=csv.DictWriter(fp,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    with (out_dir/'real_edge_telemetry_separate_domain.csv').open('w',newline='',encoding='utf-8') as fp:
        w=csv.DictWriter(fp,fieldnames=edge_rows[0].keys());w.writeheader();w.writerows(edge_rows)
    with (out_dir/'service_summary.csv').open('w',newline='',encoding='utf-8') as fp:
        w=csv.DictWriter(fp,fieldnames=summary[0].keys());w.writeheader();w.writerows(summary)
    report={'schema':'d1_shared_observation_factual_input_replay_v1',
            'run_id':meta['run_id'],'split':expected_split,'source_scenario':meta['scenario'],
            'train_source_run_id':train_meta['run_id'],
            'candidate_provenance':'V10 frozen D1 TRAIN-only approximate request-stage parameters',
            'source_sha256':{'candidate':sha256(candidate_json),
                             'run_arrival_trace':sha256(Path(replay_run_dir)/'arrival_trace.csv'),
                             'run_meta':sha256(Path(replay_run_dir)/'meta.json'),
                             'train_node_metrics':sha256(Path(train_run_dir)/'node_metrics.csv')},
            'seconds_replayed':stop,'recorded_trace_count':len(events),
            'emitted_arrival_events_by_end':workload.counts['arrivals_started'],
            'operations_started_by_end':workload.counts['operations_started'],
            'action_times_within_replay':[int(x['at_sec']) for x in recorded if x['at_sec']<stop],
            'recorded_targets_applied_at':[x['at_sec'] for x in applied_actions],
            'action_parity':'DESIRED_VECTOR_ONLY; simulator repeated +-1 service calls at same sim timestamp',
            'k3s_READY_parity':'UNVALIDATED; readiness dynamics from frozen nominal startup delay',
            'time_alignment':'nearest K3s resource sample to simulated bin endpoint (<=5s); offset exported per row',
            'paired_metrics':['CPU cores (both gauges are 40s rates only approximately aligned)','READY replicas'],
            'service_summary':summary,
            'raw_Jaeger_columns_added_for_provenance_only':True,
            'edge_telemetry_rows':len(edge_rows),
            'source_guided_stage_diagnostic_enabled':bool(source_guided_stage_diagnostic),
            'deployed_upstream_version_independently_verified':False,
            'source_guided_attributed_edge_bins_DIAGNOSTIC_ONLY':sum(
                r['declared_stage_starts_DIAGNOSTIC_NOT_JAEGER'] is not None for r in edge_rows),
            'unsupported_metric_parity':['simulated invocation counts vs sampled Jaeger server spans',
                                         'simulated stage latency vs Jaeger span latency',
                                         'service memory','network RX/TX','caller-to-callee edge metrics'],
            'dl_10x3_ready':False,'ppo_105d_training_authorized':False,
            'limitations':['One D1 execution; correlated 10s bins; no independent TEST',
                           'TRAIN-only candidate parameters are approximate, not fully calibrated K3s dynamics',
                           'SessionWorkload model and think_mean_sec=1 are approximations of observed Locust behavior',
                           'Recorded schedule uses desired replicas; actual action timing/readiness may differ',
                           'No end-to-end frozen 10+3 inference on simulated features due to unavailable channels']}
    (out_dir/'replay_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    (out_dir/'replayed_replica_actions.json').write_text(json.dumps(applied_actions,indent=2),encoding='utf-8')
    print(json.dumps({'replayed_seconds':stop,'run_id':meta['run_id'],
                      'services':len(summary),'metrics_rows':len(rows),
                      'model_input_ready':False,'outputs':str(out_dir)},ensure_ascii=False))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-dir',required=True,type=Path,help='Repo modeling-common folder, with shared_observation_ledger.py')
    p.add_argument('--train-run',required=True,type=Path,help='D1 TRAIN run directory (only for resource requests)')
    p.add_argument('--replay-run',required=True,type=Path,help='D1 TRAIN or D1 VALID run directory')
    p.add_argument('--expected-split',choices=['train','validation'],required=True)
    p.add_argument('--nominal-json',type=Path,default=Path(__file__).resolve().parent/'nominal_d1_train_v10_candidate.json')
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--max-seconds',type=int,help='10-second-aligned diagnostic prefix')
    p.add_argument('--progress',action='store_true')
    p.add_argument('--source-guided-stage-diagnostic',action='store_true',
                   help='Opt-in v0.10.7 source-guided stage labels; never Jaeger-equivalent')
    a=p.parse_args()
    replay(source_dir=a.source_dir,train_run_dir=a.train_run,replay_run_dir=a.replay_run,
           candidate_json=a.nominal_json,out_dir=a.out,expected_split=a.expected_split,
           max_seconds=a.max_seconds,progress=a.progress,
           source_guided_stage_diagnostic=a.source_guided_stage_diagnostic)

if __name__=='__main__':main()
