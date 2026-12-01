"""E22 campaign adapter. Không có thao tác live nếu thiếu authorization gắn manifest.

Thiết kế kế thừa D3: clock/receipts, optimistic identity, restore trong finally.
Không import D3 hoặc khởi tạo workload khi import module.
"""
from __future__ import annotations
import argparse, copy, datetime as dt, hashlib, json, math, os, signal, subprocess, time, uuid
from pathlib import Path

class GateError(RuntimeError): pass
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def filehash(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def atomic(path, obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8') as f: json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
def utc(): return dt.datetime.now(dt.timezone.utc).isoformat()
def authorize(manifest,auth):
    if auth.get('approved') is not True or auth.get('manifest_sha256')!=digest(manifest):raise GateError('authorization_manifest_mismatch')
    if not auth.get('approved_by') or dt.datetime.fromisoformat(auth['expires_utc'])<=dt.datetime.now(dt.timezone.utc):raise GateError('authorization_expired_or_missing')
    for k in ('context','namespace','server','namespace_uid'):
        if not manifest.get(k) or auth.get(k)!=manifest[k]:raise GateError('authorization_identity_'+k)
    if auth.get('allow_workload') is not True or auth.get('allow_rollback') is not True:raise GateError('authorization_scope')
def quantity(v):
    if isinstance(v,(int,float)):return float(v)
    for suffix,scale in [('Gi',2**30),('Mi',2**20),('Ki',2**10),('m',.001)]:
        if str(v).endswith(suffix):return float(str(v)[:-len(suffix)])*scale
    return float(v)
def request(spec):
    out={}
    if any(c.get('restartPolicy')=='Always' for c in spec.get('initContainers',[])):raise GateError('native_sidecar_request_unsupported')
    for resource in ('cpu','memory'):
        vals=[]
        for c in spec.get('containers',[]):
            value=c.get('resources',{}).get('requests',{}).get(resource)
            if value is None:raise GateError('missing_request_'+resource)
            vals.append(quantity(value))
        init=[quantity(c.get('resources',{}).get('requests',{}).get(resource,0)) for c in spec.get('initContainers',[])]
        out[resource]=max([sum(vals)]+init)+quantity(spec.get('overhead',{}).get(resource,0))
    return out
def stable(s,targets):
    for name,n in targets.items():
        d=s['deployments'].get(name)
        if not d:return False
        st=d.get('status',{})
        if d['spec'].get('replicas')!=n or st.get('observedGeneration',0)<d['metadata']['generation']:return False
        if any(st.get(k,0)!=n for k in ['readyReplicas','availableReplicas','updatedReplicas','replicas']):return False
        pods=[p for p in s['pods'] if p.get('metadata',{}).get('labels',{}).get('app')==name and p.get('status',{}).get('phase') not in ('Succeeded','Failed')]
        if len(pods)!=n or any(p['metadata'].get('deletionTimestamp') for p in pods):return False
        if any(not any(c.get('type')=='Ready' and c.get('status')=='True' for c in p.get('status',{}).get('conditions',[])) for p in pods):return False
    return True
def fingerprint(s,services):
    return digest({n:{'uid':s['deployments'][n]['metadata']['uid'],'template':s['deployments'][n]['spec']['template'],'strategy':s['deployments'][n]['spec'].get('strategy')} for n in services})
def validate_snapshot(s,m,targets,request_fn=None):
    request_fn = request if request_fn is None else request_fn
    for k in ('context','namespace','server','namespace_uid'):
        if s.get(k)!=m.get(k):raise GateError('identity_'+k)
    if s.get('hpas'):raise GateError('active_hpa')
    if s.get('controllers_unknown',True):raise GateError('controller_ownership_unknown')
    if set(m['baseline'])!=set(m['services']) or set(targets)!=set(m['services']):raise GateError('service_scope')
    for n in m['services']:
        d=s['deployments'].get(n)
        if not d or d['metadata'].get('uid')!=m['deployment_uids'].get(n):raise GateError('deployment_uid_'+n)
        if not d['metadata'].get('resourceVersion'):raise GateError('missing_resource_version')
        if d['spec']['template']['metadata'].get('labels',{}).get('app')!=n:raise GateError('unsupported_pod_selector')
        if targets[n]<1 or targets[n]>m['max_replicas']:raise GateError('replica_range')
    if fingerprint(s,m['services']+list(m.get('fixed_replicas',{})))!=m['template_fingerprint']:raise GateError('template_resources_or_placement_drift')
    if not stable(s,m.get('fixed_replicas',{})):raise GateError('fixed_service_not_stable')
    # Conservative first-fit reservation. DOWN is never credited until actual Pod deletion.
    free={}
    for node in s['nodes']:
        if node['spec'].get('unschedulable') or node['spec'].get('taints'):continue
        if not any(c.get('type')=='Ready' and c.get('status')=='True' for c in node['status'].get('conditions',[])):continue
        free[node['metadata']['name']]={r:quantity(node['status']['allocatable'][r]) for r in ('cpu','memory','pods')}
    for p in s['all_pods']:
        if p.get('status',{}).get('phase') in ('Succeeded','Failed'):continue
        node=p['spec'].get('nodeName')
        if not node:raise GateError('unassigned_pending_pod')
        if node in free:
            req=request_fn(p['spec'])
            for resource in ('cpu','memory'):free[node][resource]-=req[resource]
            free[node]['pods']-=1
    physical=sum(p.get('status',{}).get('phase') not in ('Succeeded','Failed') for p in s['pods'])
    additional=sum(max(0,targets[n]-s['deployments'][n]['spec'].get('replicas',0)) for n in targets)
    if physical+additional>m['pod_budget']:raise GateError('physical_pod_budget')
    placements=[]
    for name in sorted(targets):
        spec=s['deployments'][name]['spec']['template']['spec'];aff=spec.get('affinity',{})
        if any('requiredDuringSchedulingIgnoredDuringExecution' in v for v in aff.values()):raise GateError('required_affinity_needs_scheduler_proof')
        if spec.get('topologySpreadConstraints') or spec.get('volumes') or spec.get('hostNetwork') or any(c.get('ports') and any(p.get('hostPort') for p in c['ports']) for c in spec['containers']):raise GateError('placement_constraint_unsupported')
        req=request_fn(spec)
        for _ in range(max(0,targets[name]-s['deployments'][name]['spec'].get('replicas',0))):
            candidates=[node for node in s['nodes'] if node['metadata']['name'] in free and all(node['metadata'].get('labels',{}).get(k)==v for k,v in spec.get('nodeSelector',{}).items())]
            chosen=next((node['metadata']['name'] for node in candidates if free[node['metadata']['name']]['pods']>=1 and all(free[node['metadata']['name']][r]>=req[r] for r in ('cpu','memory'))),None)
            if chosen is None:raise GateError('insufficient_physical_resources')
            for resource in ('cpu','memory'):free[chosen][resource]-=req[resource]
            free[chosen]['pods']-=1;placements.append({'service':name,'node':chosen,'reservation':req})
    return placements
def validate_registered_resource_versions(s,m):
    expected=m.get('deployment_resource_versions',{})
    for n,v in expected.items():
        if s.get('deployments',{}).get(n,{}).get('metadata',{}).get('resourceVersion')!=v:
            raise GateError('deployment_resourceVersion_'+n)

class SubprocessBackend:
    def __init__(self,m,root):
        if os.name=='nt':raise GateError('live_backend_requires_POSIX_process_group_ownership')
        if not m.get('workload_source_sha256'):raise GateError('workload_source_unregistered')
        for p,h in m['workload_source_sha256'].items():
            if filehash(p)!=h:raise GateError('workload_source_hash_mismatch')
        self.m=m;self.root=Path(root);self.process=None;self.owner=None;self.handle=None;self.started=None
    def command(self,args,namespace=True):
        cmd=['kubectl','--context',self.m['context']]+(['-n',self.m['namespace']] if namespace else [])+args
        return json.loads(subprocess.check_output(cmd,text=True,timeout=30))
    def snapshot(self):
        cfg=self.command(['config','view','--minify','-o','json'],False)
        ns=self.command(['get','namespace',self.m['namespace'],'-o','json'],False)
        deployments=self.command(['get','deployments','-o','json'])['items'];pods=self.command(['get','pods','-o','json'])['items']
        # Known controller inventory is mandatory; reject GitOps ownership on controlled deployments.
        unknown=any(any(k in d['metadata'].get('labels',{}) for k in ['argocd.argoproj.io/instance','kustomize.toolkit.fluxcd.io/name','helm.toolkit.fluxcd.io/name']) or d['metadata'].get('ownerReferences') for d in deployments if d['metadata']['name'] in self.m['services'])
        return dict(context=cfg['current-context'],server=cfg['clusters'][0]['cluster']['server'],namespace=self.m['namespace'],namespace_uid=ns['metadata']['uid'],deployments={d['metadata']['name']:d for d in deployments},pods=pods,all_pods=self.command(['get','pods','-A','-o','json'],False)['items'],nodes=self.command(['get','nodes','-o','json'],False)['items'],hpas=self.command(['get','hpa','-o','json'])['items'],controllers_unknown=bool(unknown))
    def scale(self,name,target,expected):
        d=expected['deployments'][name]
        patch=[{'op':'test','path':'/metadata/uid','value':d['metadata']['uid']},{'op':'test','path':'/metadata/resourceVersion','value':d['metadata']['resourceVersion']},{'op':'test','path':'/spec/replicas','value':d['spec']['replicas']},{'op':'replace','path':'/spec/replicas','value':target}]
        return self.command(['patch','deployment',name,'--type=json','-p',json.dumps(patch),'-o','json'])
    def launch(self,arm,attempt):
        if self.process is not None:raise GateError('process_already_owned')
        self.owner=attempt;self.active_arm=copy.deepcopy(arm);out=self.root/attempt;out.mkdir(parents=True,exist_ok=False);self.handle=(out/'workload.log').open('w',encoding='utf-8')
        argv=self.m['workload_argv'];env=os.environ.copy();env.update(E22_ATTEMPT_ID=attempt,E22_TRACE_PATH=str(Path(arm['trace_path']).resolve()),E22_TRACE_SHA256=arm['trace_hash'],E22_OUTPUT_DIR=str(out.resolve()),E22_DURATION_SECONDS=str(arm['duration_seconds']),E22_FAMILY=arm['family'],E22_SEED=str(arm['seed']),E22_LOAD_LEVEL=str(arm['load_level']),E22_HOST=self.m['workload_host'],E22_MAX_CONCURRENT=str(self.m['safety']['max_concurrency']),E22_DRAIN_SECONDS=str(self.m['drain_seconds']),E22_NATIVE_ABORT_RULES=json.dumps(self.m['native_abort_rules']))
        self.started=time.time();self.process=subprocess.Popen(argv,stdout=self.handle,stderr=subprocess.STDOUT,env=env,start_new_session=True)
        return {'pid':self.process.pid,'owner':attempt,'argv_sha256':digest(argv),'started_utc':utc()}
    def poll(self):return self.process.poll()
    def receipt(self,attempt):
        from measurement import ingest,collect,queries
        import urllib.request,urllib.parse
        folder=self.root/attempt;r=json.loads((folder/'receipt.json').read_text(encoding='utf-8'))
        if not all(isinstance(r.get(k),(int,float)) and math.isfinite(r[k]) for k in ['start_epoch','end_epoch']):raise GateError('receipt_clock_missing')
        if r['start_epoch']<self.started-1 or r['end_epoch']>time.time()+1:raise GateError('receipt_clock_outside_owned_process')
        arm=self.active_arm
        start=r['start_epoch']; arrival_stop=start+arm['duration_seconds']; drain_end=arrival_stop+self.m['drain_seconds']
        if abs(r['end_epoch']-arrival_stop)>1e-3 or r.get('drain_seconds')!=self.m['drain_seconds']:raise GateError('receipt_window_mismatch')
        raw=ingest(folder,start,drain_end,max_lag_ms=self.m['safety']['max_scheduler_lag_ms'],max_concurrency=self.m['safety']['max_concurrency'],measurement_start=start+arm['steady_start_seconds'],measurement_end=arrival_stop,arrival_stop=arrival_stop,drain_end=drain_end)
        raw['failed_count']=len(raw['violations']);r.update(raw)
        r['elapsed_seconds']=r['end_epoch']-r['start_epoch']
        telemetry=collect(self.m['prometheus'],self.m['namespace'],r['start_epoch'],r['end_epoch'])
        atomic(folder/'telemetry_raw.json',telemetry)
        required=self.m['required_metrics']
        if any(k not in telemetry['series'] for k in required):raise GateError('required_metrics_missing')
        # Query timestamps do not prove scrape freshness; explicit timestamp() query source required.
        fresh={'attempt_id':attempt,'last_source_sample_epoch':{},'raw':{}}
        for k in required:
            query=queries(self.m['namespace'])[k]
            if query.startswith('rate('):raise GateError('freshness_requires_raw_counter_not_rate')
            url=self.m['prometheus'].rstrip('/')+'/api/v1/query?'+urllib.parse.urlencode({'query':'timestamp('+query+')','time':r['end_epoch']})
            with urllib.request.urlopen(url,timeout=30) as response:payload=json.load(response)
            fresh['raw'][k]=payload
            vals=[float(s['value'][1]) for s in payload.get('data',{}).get('result',[])]
            if payload.get('status')!='success' or not vals or not all(math.isfinite(x) for x in vals):raise GateError('metric_timestamp_query_failed')
            fresh['last_source_sample_epoch'][k]=min(vals)
        atomic(folder/'metric_freshness.json',fresh)
        if fresh.get('attempt_id')!=attempt or not all(k in fresh.get('last_source_sample_epoch',{}) and r['end_epoch']-fresh['last_source_sample_epoch'][k]<=self.m['safety']['max_metric_age_seconds'] for k in required):raise GateError('metric_freshness_unverified')
        r['raw_hashes']={n:filehash(folder/n) for n in ['client_requests.csv','sessions.csv','in_flight.csv','telemetry_raw.json','metric_freshness.json']}
        return r
    def health(self,attempt):
        p=self.root/attempt/'progress.json'
        if not p.exists():
            if time.time()-self.started<=self.m['safety']['progress_start_grace_seconds']:return
            raise GateError('progress_missing')
        h=json.loads(p.read_text(encoding='utf-8'))
        if h.get('attempt_id')!=attempt or time.time()-h.get('sample_epoch',0)>self.m['safety']['max_progress_age_seconds']:raise GateError('progress_stale_or_wrong_owner')
        for name,limit in [('error_fraction','max_error_fraction'),('p95_ms','max_p95_ms'),('scheduler_lag_ms','max_scheduler_lag_ms')]:
            value=h.get(name)
            if not isinstance(value,(float,int)) or not math.isfinite(value) or value<0 or value>self.m['safety'][limit]:raise GateError('live_safety_'+name)
        if h.get('dropped_arrivals',1)!=0:raise GateError('live_missed_arrivals')
    def stop(self,attempt):
        if self.process is None:return
        if self.owner!=attempt:raise GateError('process_owner_mismatch')
        if self.process.poll() is None:
            if os.name=='nt':self.process.send_signal(signal.CTRL_BREAK_EVENT)
            else:os.killpg(self.process.pid,signal.SIGTERM)
            try:self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                # Windows arbitrary descendants cannot be safely proved dead without job object.
                if os.name=='nt':raise GateError('windows_process_tree_stop_unverified')
                os.killpg(self.process.pid,signal.SIGKILL);self.process.wait(timeout=5)
        if self.handle:self.handle.close()
        self.process=None

class Executor:
    def __init__(self,m,auth,backend,out,sleep=time.sleep,clock=time.monotonic):
        self.m=m;self.auth=auth;self.b=backend;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.sleep=sleep;self.clock=clock
        self.state_path=self.out/'state.json';self.state=json.loads(self.state_path.read_text()) if self.state_path.exists() else {'manifest_sha256':digest(m),'attempts':[],'baseline_resource_versions':m.get('deployment_resource_versions',{})}
        self.state.setdefault('baseline_resource_versions',m.get('deployment_resource_versions',{}))
        if self.state['manifest_sha256']!=digest(m):raise GateError('resume_manifest_mismatch')
        if any(a['status'] not in ['COMPLETED','FAILED_RESTORED'] for a in self.state['attempts']):raise GateError('resume_uncertain_requires_manual_reconciliation')
    def journal(self,event,**kw):
        with (self.out/'journal.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(time=utc(),event=event,**kw),ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
    def save(self):atomic(self.state_path,self.state)
    def stage_gate(self,arm):
        stage=arm.get('stage');
        if not stage:return
        order={'QUALIFICATION':0,'BRACKET_QUALIFICATION':1,'REPLICATION':2}
        if stage not in order:raise GateError('unknown_campaign_stage')
        if arm.get('order') is None or int(arm['order'])<0:raise GateError('missing_campaign_order')
        completed={a.get('stage') for a in self.state['attempts'] if a.get('status')=='COMPLETED' and a.get('selected')}
        if stage=='BRACKET_QUALIFICATION' and 'QUALIFICATION' not in completed:raise GateError('qualification_not_completed')
        if stage=='REPLICATION' and not {'QUALIFICATION','BRACKET_QUALIFICATION'}.issubset(completed):raise GateError('bracket_not_completed')
        permitted=self.auth.get('permitted_arm_ids')
        if permitted is not None and arm.get('arm_id') not in permitted:raise GateError('arm_not_authorized')
    def settle(self,targets):
        deadline=self.clock()+self.m['readiness_timeout_seconds'];since=None
        while self.clock()<deadline:
            s=self.b.snapshot();validate_snapshot(s,self.m,targets)
            if stable(s,targets):
                if since is None:since=self.clock()
                if self.clock()-since>=self.m['stabilization_seconds']:return s
            else:since=None
            self.sleep(self.m.get('poll_seconds',1))
        raise GateError('readiness_timeout')
    def restore(self,baseline,attempt):
        # All changes include fresh UID/RV checks. Never overwrite unrelated replacement.
        self.b.stop(attempt)
        for name,target in baseline.items():
            s=self.b.snapshot();validate_snapshot(s,self.m,baseline)
            if s['deployments'][name]['spec']['replicas']!=target:self.b.scale(name,target,s);self.journal('ROLLBACK_ACK',attempt_id=attempt,service=name,target=target)
        self.settle(baseline)
    def run_arm(self,arm,retry_of=None):
        lock=self.out/'executor.lock'
        try:fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:raise GateError('concurrent_executor_or_stale_lock_requires_reconciliation')
        try:
            with os.fdopen(fd,'w') as f:f.write(json.dumps({'pid':os.getpid(),'created':utc()}));f.flush();os.fsync(f.fileno())
            if self.state_path.exists():
                self.state=json.loads(self.state_path.read_text())
                if self.state['manifest_sha256']!=digest(self.m) or any(a['status'] not in ['COMPLETED','FAILED_RESTORED'] for a in self.state['attempts']):raise GateError('resume_uncertain_requires_manual_reconciliation')
            return self._run_arm(arm,retry_of)
        finally:lock.unlink()
    def _run_arm(self,arm,retry_of=None):
        authorize(self.m,self.auth);self.stage_gate(arm)
        if filehash(arm['trace_path'])!=arm['trace_hash']:raise GateError('trace_hash_mismatch')
        previous=[a for a in self.state['attempts'] if a['arm_id']==arm['arm_id']]
        if previous and (previous[-1]['status']!='FAILED_RESTORED' or retry_of!=previous[-1]['attempt_id']):raise GateError('duplicate_arm_or_bad_retry')
        if not previous and retry_of is not None:raise GateError('orphan_retry')
        if retry_of:
            retry_id=self.auth.get('retry_authorizations',{}).get(retry_of)
            if not retry_id:raise GateError('retry_requires_explicit_authorization')
            previous[-1]['exclusion_reason']=previous[-1].get('error','failed_acquisition');previous[-1]['retry_authorization_id']=retry_id
        baseline=self.m['baseline'];s=self.b.snapshot()
        saved_versions=self.state.get('baseline_resource_versions',{}) or self.m.get('deployment_resource_versions',{})
        validation_m=copy.copy(self.m);validation_m['deployment_resource_versions']=saved_versions
        validate_snapshot(s,validation_m,baseline);validate_registered_resource_versions(s,validation_m)
        if not stable(s,baseline):raise GateError('baseline_not_restored')
        targets=dict(baseline,frontend=arm['frontend'],currencyservice=arm['currencyservice']);placements=validate_snapshot(s,self.m,targets)
        attempt=str(uuid.uuid4());record=dict(arm,attempt_id=attempt,retry_of=retry_of,status='PREPARED',selected=False,authorized=True,quality_pass=False,initial_state_hash=digest({'baseline':{k:v for k,v in baseline.items() if k not in ['frontend','currencyservice']},'template_fingerprint':self.m['template_fingerprint']}))
        if retry_of:record['retry_authorization_id']=retry_id
        self.state['attempts'].append(record);self.save();self.journal('PREPARED',attempt_id=attempt,placements=placements)
        error=None
        try:
            record['status']='MUTATING';self.save()
            for name,target in targets.items():
                s=self.b.snapshot();validate_snapshot(s,self.m,targets)
                if s['deployments'][name]['spec']['replicas']!=target:self.b.scale(name,target,s);self.journal('SCALE_ACK',attempt_id=attempt,service=name,target=target)
            self.settle(targets);record['status']='START_UNCERTAIN';self.save()
            owner=self.b.launch(arm,attempt);record['process']=owner;record['status']='RUNNING';self.save();self.journal('STARTED',attempt_id=attempt,process=owner)
            deadline=self.clock()+arm['duration_seconds']+self.m['completion_grace_seconds']
            while self.b.poll() is None:
                if self.clock()>deadline:raise GateError('workload_timeout')
                s=self.b.snapshot();validate_snapshot(s,self.m,targets)
                if not stable(s,targets):raise GateError('readiness_lost_during_workload')
                self.b.health(attempt)
                self.sleep(self.m.get('poll_seconds',1))
            if self.b.poll()!=0:raise GateError('workload_nonzero_exit')
            receipt=self.b.receipt(attempt)
            for key,value in [('attempt_id',attempt),('trace_hash',arm['trace_hash'])]:
                if receipt.get(key)!=value:raise GateError('receipt_'+key)
            if receipt.get('quality_pass') is not True or receipt.get('censored_count')!=0 or receipt.get('failed_count')!=0:raise GateError('receipt_quality')
            for k in ('throughput','p95_ms','error_fraction'):
                if not isinstance(receipt.get('metrics',{}).get(k),(int,float)) or not math.isfinite(receipt['metrics'][k]) or receipt['metrics'][k]<0:raise GateError('receipt_metric_'+k)
            if receipt['metrics']['error_fraction']>self.m['safety']['max_error_fraction'] or receipt['metrics']['p95_ms']>self.m['safety']['max_p95_ms']:raise GateError('safety_threshold')
            if receipt.get('elapsed_seconds',0)<arm['duration_seconds']:raise GateError('early_exit')
            record.update({k:receipt[k] for k in ['metrics','quality_pass','censored_count','failed_count']});record['receipt_sha256']=digest(receipt)
        except BaseException as exc:error=exc;record['error']=str(exc)
        finally:
            record['status']='RESTORING';self.save()
            try:
                self.restore(baseline,attempt)
                restored=self.b.snapshot();self.state['baseline_resource_versions']={n:restored['deployments'][n]['metadata']['resourceVersion'] for n in self.m['services']}
                record['status']='COMPLETED' if error is None else 'FAILED_RESTORED';record['selected']=error is None
            except BaseException as restore_error:record['status']='RESTORE_UNCERTAIN';record['restore_error']=str(restore_error);error=restore_error
            self.save();self.journal('FINISHED',attempt_id=attempt,status=record['status'])
        if error is not None:raise GateError(str(error)) from error
        return record

def main():
    p=argparse.ArgumentParser(description='E22: không chạy live nếu thiếu --execute và authorization.');p.add_argument('--manifest',required=True);p.add_argument('--authorization');p.add_argument('--out',required=True);p.add_argument('--execute',action='store_true');p.add_argument('--preflight',action='store_true');p.add_argument('--arm-id');p.add_argument('--retry-of');a=p.parse_args()
    m=json.loads(Path(a.manifest).read_text(encoding='utf-8'))
    if a.execute and a.preflight:p.error('chọn một chế độ')
    if not a.execute and not a.preflight:
        print(json.dumps({'status':'OFFLINE_PLAN_ONLY','manifest_sha256':digest(m),'arms':len(m['arms']),'live_calls':0}));return
    if not a.authorization or (a.execute and not a.arm_id):p.error('cần authorization; execute cần arm-id')
    auth=json.loads(Path(a.authorization).read_text(encoding='utf-8'));authorize(m,auth)
    backend=SubprocessBackend(m,Path(a.out)/'workloads')
    if a.preflight:
        snap=backend.snapshot();validate_snapshot(snap,m,m['baseline']);atomic(Path(a.out)/'preflight_snapshot.json',snap);print(json.dumps({'status':'READ_ONLY_PREFLIGHT','snapshot_sha256':digest(snap),'baseline_ready':stable(snap,m['baseline'])}));return
    executor=Executor(m,auth,backend,a.out)
    arm=next((x for x in m['arms'] if x['arm_id']==a.arm_id),None)
    if arm is None:raise GateError('unknown_arm')
    print(json.dumps(executor.run_arm(arm,a.retry_of),ensure_ascii=False))
if __name__=='__main__':main()
