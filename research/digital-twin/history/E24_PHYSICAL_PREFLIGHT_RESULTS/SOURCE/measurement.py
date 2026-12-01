"""Raw telemetry preservation and strict offline client ingestion. No import-time network."""
import argparse,csv,json,math,statistics,time,urllib.parse,urllib.request
from pathlib import Path

def finite(value):
    x=float(value)
    if not math.isfinite(x):raise ValueError('nonfinite measurement')
    return x

def queries(namespace,window='40s'):
    if not namespace or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in namespace):raise ValueError('namespace')
    selector='namespace="'+namespace+'",container!="",container!="POD"'
    counters={'cpu_seconds':'container_cpu_usage_seconds_total','throttled_periods':'container_cpu_cfs_throttled_periods_total','total_periods':'container_cpu_cfs_periods_total','throttled_seconds':'container_cpu_cfs_throttled_seconds_total'}
    q={}
    for name,metric in counters.items():
        q[name+'_raw']=metric+'{'+selector+'}'
        q[name+'_rate']='rate('+metric+'{'+selector+'}['+window+'])'
    for name,metric in {'memory_working_set':'container_memory_working_set_bytes','restarts':'kube_pod_container_status_restarts_total','requests':'kube_pod_container_resource_requests','limits':'kube_pod_container_resource_limits','pod_info':'kube_pod_info','pod_ready':'kube_pod_status_ready','pod_phase':'kube_pod_status_phase','oom':'kube_pod_container_status_last_terminated_reason','desired':'kube_deployment_spec_replicas','ready':'kube_deployment_status_replicas_ready','available':'kube_deployment_status_replicas_available','http_counter':'istio_requests_total','latency_bucket':'istio_request_duration_milliseconds_bucket'}.items():
        # Istio has destination_workload_namespace, not namespace.
        label='destination_workload_namespace' if name in ('http_counter','latency_bucket') else 'namespace'
        q[name]=metric+'{'+label+'="'+namespace+'"}'
    q.update(node_cpu='node_cpu_seconds_total',node_memory='node_memory_MemAvailable_bytes',node_allocatable='kube_node_status_allocatable',node_pressure='kube_node_status_condition')
    return q

def collect(base,namespace,start,end,step=10,window='40s',fetch=None):
    if end<=start or step<=0:raise ValueError('time range')
    if fetch is None:
        def fetch(url):
            with urllib.request.urlopen(url,timeout=30) as response:return json.load(response)
    result={'namespace':namespace,'start':start,'end':end,'step_s':step,'rate_window':window,'series':{},'missing':{},'collected_at':time.time()}
    for name,query in queries(namespace,window).items():
        try:
            payload=fetch(base.rstrip('/')+'/api/v1/query_range?'+urllib.parse.urlencode(dict(query=query,start=start,end=end,step=step)))
            if payload.get('status')!='success':raise ValueError('query failed')
            series=payload['data']['result']
            if not series:raise ValueError('no series')
            for s in series:
                for ts,v in s['values']:finite(ts);finite(v)
            result['series'][name]=series
        except Exception as exc:result['missing'][name]=str(exc)
    return result

def rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def ingest(directory,start,end,max_lag_ms=100,max_concurrency=None,measurement_start=None,measurement_end=None,arrival_stop=None,drain_end=None):
    directory=Path(directory);requests=rows(directory/'client_requests.csv');sessions=rows(directory/'sessions.csv');flights=rows(directory/'in_flight.csv')
    if not end>start or not requests or not sessions or not flights:raise ValueError('missing population or invalid window')
    measurement_start=start if measurement_start is None else measurement_start
    measurement_end=end if measurement_end is None else measurement_end
    arrival_stop=measurement_end if arrival_stop is None else arrival_stop
    drain_end=end if drain_end is None else drain_end
    if not (start<=measurement_start<measurement_end<=arrival_stop<=drain_end):raise ValueError('window ordering')
    ids=[r['request_id'] for r in requests]
    if any(not x for x in ids):raise ValueError('missing request_id')
    if len(ids)!=len(set(ids)):raise ValueError('duplicate request_id')
    for r in requests:
        begin=finite(r['t_start'])
        if r.get('t_end') and finite(r['t_end'])<begin:raise ValueError('end before start')
        if r.get('latency_ms') and finite(r['latency_ms'])<0:raise ValueError('negative latency')
    sid=[s['session_id'] for s in sessions]
    if len(sid)!=len(set(sid)):raise ValueError('duplicate session_id')
    session_ids=set(sid)
    violations=[]
    for r in requests:
        if r.get('session_id') and r['session_id'] not in session_ids:violations.append('orphan_request_session')
    if any(s.get('outcome') in ('driver_exception','failed') or s.get('driver_error') for s in sessions):violations.append('driver_failure')
    for f in flights:
        if any(finite(f[k])<0 for k in ['requests_started','requests_completed','requests_in_flight','sessions_in_flight']):raise ValueError('negative counter')
        if finite(f['requests_started'])-finite(f['requests_completed'])!=finite(f['requests_in_flight']):raise ValueError('inflight conservation')
    cohort=[r for r in requests if measurement_start<=finite(r['t_start'])<arrival_stop]
    window_completed=[r for r in requests if r.get('t_end') and not r.get('censored_at') and measurement_start<=finite(r['t_end'])<measurement_end]
    completed=[r for r in cohort if r.get('t_end') and not r.get('censored_at') and finite(r['t_end'])<drain_end]
    window_successes=[r for r in window_completed if not (r.get('error') or not r.get('status') or not 0<int(r['status'])<400)]
    errors=[r for r in completed if r.get('error') or not r.get('status') or not 0<int(r['status'])<400]
    successes=[r for r in completed if r not in errors]
    censored=[r for r in cohort if r.get('censored_at') or not r.get('t_end') or finite(r['t_end'])>=drain_end]
    dropped=[s for s in sessions if s.get('outcome')=='dropped'];unfinished=[s for s in sessions if s.get('censored_at') or s.get('outcome') in ('running','right_censored')]
    # New native bundles record dispatch before worker creation. Historical
    # attempts lack this file and retain their original worker-start semantics.
    dispatch_path=directory/'dispatch_events.csv'
    if dispatch_path.exists():
        dispatches=rows(dispatch_path)
        if len(dispatches)!=len(sessions) or {r['session_id'] for r in dispatches}!=session_ids:
            raise ValueError('dispatch_population_mismatch')
        lags=[finite(s['lag_ms']) for s in dispatches if s.get('lag_ms') and s.get('dispatch_ts') and s.get('dropped') not in ('1',1)]
        lag_semantics='dispatch_monotonic_minus_scheduled_monotonic_ms'
    else:
        lags=[finite(s['lag_ms']) for s in sessions if s.get('actual_start_ts')]
        lag_semantics='legacy_worker_start_ms'
    maxlag=max(lags,default=None)
    if maxlag is None or maxlag>max_lag_ms:violations.append('scheduler_lag')
    if dropped:violations.append('missed_arrivals')
    if censored or unfinished:violations.append('censoring')
    maxsessions=max(finite(f['sessions_in_flight']) for f in flights)
    if max_concurrency is None:violations.append('concurrency_limit_unregistered')
    elif maxsessions>=max_concurrency:violations.append('client_concurrency_cap_reached')
    terminal=flights[-1] if flights else {}
    if terminal:
        if int(float(terminal.get('requests_started',0)))!=len(requests):violations.append('terminal_request_start_count')
        completed_rows=sum(bool(r.get('t_end')) for r in requests)
        if int(float(terminal.get('requests_completed',0)))!=completed_rows:violations.append('terminal_request_completion_count')
    latency=sorted(finite(r['latency_ms']) for r in completed)
    if not latency:violations.append('no_completions')
    p95=latency[min(len(latency)-1,math.ceil(.95*len(latency))-1)] if latency else None
    endpoints={}
    for r in cohort:endpoints[r['endpoint']]=endpoints.get(r['endpoint'],0)+1
    return dict(quality_pass=not violations,violations=sorted(set(violations)),metrics=dict(throughput=len(window_successes)/(measurement_end-measurement_start),p95_ms=p95,error_fraction=len(errors)/len(completed) if completed else None),http_starts=len(cohort),window_completions=len(window_completed),window_successful_completions=len(window_successes),completions=len(completed),successful_completions=len(successes),http_error_count=len(errors),timeout_count=sum('timeout' in r.get('error','').lower() for r in completed),censored_count=len(censored),planned_sessions=len(sessions),actual_session_starts=sum(bool(s.get('actual_start_ts')) for s in sessions),missed_arrivals=len(dropped),unfinished_sessions=len(unfinished),max_scheduler_lag_ms=maxlag,scheduler_lag_semantics=lag_semantics,max_concurrent_sessions=maxsessions,endpoint_composition=endpoints,window={'warmup_end':measurement_start,'measurement_start':measurement_start,'measurement_end':measurement_end,'arrival_stop':arrival_stop,'drain_end':drain_end,'completion_population':'throughput: completion window only; latency/error: start cohort observed through drain'},unit='HTTP operations/s')

def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('ingest');a.add_argument('--directory',required=True);a.add_argument('--start',type=float,required=True);a.add_argument('--end',type=float,required=True);a.add_argument('--max-concurrency',type=int,required=True);a.add_argument('--out',required=True)
    a=sub.add_parser('collect');a.add_argument('--authorize-read-only',action='store_true');a.add_argument('--prometheus',required=True);a.add_argument('--namespace',required=True);a.add_argument('--start',type=float,required=True);a.add_argument('--end',type=float,required=True);a.add_argument('--out',required=True)
    a=p.parse_args()
    if a.command=='collect':
        if not a.authorize_read_only:p.error('requires separate explicit read-only authorization')
        result=collect(a.prometheus,a.namespace,a.start,a.end)
    else:result=ingest(a.directory,a.start,a.end,max_concurrency=a.max_concurrency)
    Path(a.out).write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
if __name__=='__main__':main()
