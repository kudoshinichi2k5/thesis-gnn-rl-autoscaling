import copy,datetime,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'SOURCE'))
from campaign_executor import *

def fixture(tmp):
    trace=Path(tmp)/'trace.csv';trace.write_text('t,kind,source,size\n0,session,0,1\n')
    names=['frontend','currencyservice','adservice','cartservice','checkoutservice','emailservice','paymentservice','productcatalogservice','recommendationservice','shippingservice'];deployments={}
    for n in names:
        deployments[n]={'metadata':{'uid':'uid-'+n,'resourceVersion':'1','generation':1},'spec':{'replicas':1,'template':{'metadata':{'labels':{'app':n}},'spec':{'containers':[{'name':n,'resources':{'requests':{'cpu':'100m','memory':'16Mi'},'limits':{'cpu':'500m','memory':'64Mi'}}}]}}},'status':{'observedGeneration':1,'replicas':1,'readyReplicas':1,'availableReplicas':1,'updatedReplicas':1}}
    s=dict(context='thesis',namespace='shop',server='https://k3s.example',namespace_uid='ns-uid',deployments=deployments,pods=[],all_pods=[],nodes=[{'metadata':{'name':'node','labels':{}},'spec':{},'status':{'allocatable':{'cpu':'8','memory':'8Gi','pods':'100'},'conditions':[{'type':'Ready','status':'True'}]}}],hpas=[],controllers_unknown=False)
    redis=copy.deepcopy(deployments['adservice']);redis['metadata']['uid']='uid-redis';redis['spec']['template']['metadata']['labels']['app']='redis-cart';deployments['redis-cart']=redis
    m=dict(campaign_id='test',context='thesis',namespace='shop',server='https://k3s.example',namespace_uid='ns-uid',services=names,baseline={n:1 for n in names},fixed_replicas={'redis-cart':1},deployment_uids={n:'uid-'+n for n in names},max_replicas=3,pod_budget=18,readiness_timeout_seconds=3,stabilization_seconds=0,poll_seconds=1,completion_grace_seconds=1,template_fingerprint=fingerprint(s,names+['redis-cart']),safety={'max_error_fraction':.01,'max_p95_ms':1000})
    arm=dict(arm_id='arm',block_id='b',family='nhpp',seed=1,load_level=.5,frontend=2,currencyservice=2,trace_path=str(trace),trace_hash=filehash(trace),duration_seconds=2)
    m['arms']=[arm];auth=dict(approved=True,manifest_sha256=digest(m),approved_by='offline mock',expires_utc=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),allow_workload=True,allow_rollback=True,**{k:m[k] for k in ['context','namespace','server','namespace_uid']})
    return m,auth,arm,s
class Mock:
    def __init__(self,s,mode='ok'):self.s=s;self.mode=mode;self.t=0;self.mutations=0;self.owner=None;self.stopped=False;self.sync()
    def sync(self):
        pods=[]
        for n,d in self.s['deployments'].items():
            count=d['spec']['replicas'];d['status']={k:count for k in ['replicas','readyReplicas','availableReplicas','updatedReplicas']};d['status']['observedGeneration']=1
            for i in range(count):pods.append({'metadata':{'labels':{'app':n},'uid':n+str(i)},'spec':dict(copy.deepcopy(d['spec']['template']['spec']),nodeName='node'),'status':{'phase':'Running','conditions':[{'type':'Ready','status':'True'}]}})
        self.s['pods']=pods;self.s['all_pods']=copy.deepcopy(pods)
    def snapshot(self):return copy.deepcopy(self.s)
    def scale(self,name,target,expected):
        if self.mode=='rv' and self.mutations==0:self.mutations+=1;raise GateError('resource_version_conflict')
        if self.mode=='partial' and self.mutations==1:self.mutations+=1;raise GateError('injected_second_patch_failure')
        d=self.s['deployments'][name]
        if expected['deployments'][name]['metadata']['resourceVersion']!=d['metadata']['resourceVersion']:raise GateError('resource_version_conflict')
        d['spec']['replicas']=target;d['metadata']['resourceVersion']=str(int(d['metadata']['resourceVersion'])+1);self.mutations+=1;self.sync()
        if self.mode=='readiness':d['status']['readyReplicas']=0
    def launch(self,arm,attempt):
        self.owner=attempt;self.arm=arm
        if self.mode=='interrupt':raise KeyboardInterrupt('injected')
        if self.mode=='start_uncertain':raise GateError('injected_after_start')
        return {'owner':attempt,'pid':123}
    def poll(self):return None if self.mode in ['timeout','safety'] else (1 if self.mode=='nonzero' else 0)
    def health(self,attempt):
        if self.mode=='safety':raise GateError('live_safety_error_fraction')
    def stop(self,attempt):self.stopped=True
    def receipt(self,attempt):
        return dict(attempt_id=attempt,trace_hash='wrong' if self.mode=='hash' else self.arm['trace_hash'],quality_pass=self.mode!='quality',failed_count=0,censored_count=1 if self.mode=='censor' else 0,elapsed_seconds=0 if self.mode=='early' else 2,metrics={'throughput':float('nan') if self.mode=='nan' else 10,'p95_ms':10,'error_fraction':0})
    def sleep(self,t):self.t+=t
class Tests(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp);b=Mock(s);e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t);result=e.run_arm(arm)
            self.assertEqual(result['status'],'COMPLETED');self.assertTrue(stable(b.s,m['baseline']));self.assertTrue(b.stopped)
            with self.assertRaises(GateError):e.run_arm(arm)
    def test_failure_matrix(self):
        for mode in ['rv','partial','start_uncertain','interrupt','nonzero','timeout','safety','hash','quality','censor','nan','early']:
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                m,a,arm,s=fixture(tmp);b=Mock(s,mode);e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
                with self.assertRaises(GateError):e.run_arm(arm)
                self.assertEqual(e.state['attempts'][-1]['status'],'FAILED_RESTORED');self.assertTrue(stable(b.s,m['baseline']));self.assertTrue(b.stopped)
    def test_pre_mutation_rejections(self):
        for mode in ['auth','context','namespace','uid','hpa','resources','pending','hash','template']:
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                m,a,arm,s=fixture(tmp);b=Mock(s)
                if mode=='auth':a['approved']=False
                if mode=='context':b.s['context']='other'
                if mode=='namespace':b.s['namespace']='other'
                if mode=='uid':b.s['deployments']['frontend']['metadata']['uid']='replacement'
                if mode=='hpa':b.s['hpas']=[{}]
                if mode=='resources':b.s['nodes'][0]['status']['allocatable']['cpu']='1m'
                if mode=='pending':b.s['all_pods'][0]['spec'].pop('nodeName')
                if mode=='hash':Path(arm['trace_path']).write_text('tampered')
                if mode=='template':b.s['deployments']['frontend']['spec']['template']['spec']['containers'][0]['resources']['requests']['cpu']='1'
                e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
                with self.assertRaises(GateError):e.run_arm(arm)
                self.assertEqual(b.mutations,0)
    def test_namespace_and_resource_version_fail_closed(self):
        for kind in ['namespace','resourceVersion']:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
                m,a,arm,s=fixture(tmp);b=Mock(s)
                if kind=='namespace':b.s['namespace']='wrong'
                else:
                    m['deployment_resource_versions']={n:d['metadata']['resourceVersion'] for n,d in b.s['deployments'].items()}
                    b.s['deployments']['frontend']['metadata']['resourceVersion']='999'
                e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
                with self.assertRaises(GateError):e.run_arm(arm)
                self.assertEqual(b.mutations,0)
    def test_retry_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp);b=Mock(s,'quality');out=Path(tmp)/'out';e=Executor(m,a,b,out,b.sleep,lambda:b.t)
            with self.assertRaises(GateError):e.run_arm(arm)
            prior=e.state['attempts'][0]['attempt_id'];a['retry_authorizations']={prior:'explicit-mock-approval'};b.mode='ok';e2=Executor(m,a,b,out,b.sleep,lambda:b.t);r=e2.run_arm(arm,retry_of=prior);self.assertEqual(r['status'],'COMPLETED');self.assertNotEqual(prior,r['attempt_id'])
            e2.state['attempts'][-1]['status']='RUNNING';e2.save()
            with self.assertRaises(GateError):Executor(m,a,b,out)
    def test_restore_uid_replacement_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp);b=Mock(s);e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
            def bad_receipt(attempt):b.s['deployments']['frontend']['metadata']['uid']='replacement';raise GateError('changed')
            b.receipt=bad_receipt
            with self.assertRaises(GateError):e.run_arm(arm)
            self.assertEqual(e.state['attempts'][-1]['status'],'RESTORE_UNCERTAIN')
    def test_readiness_timeout_and_restore_uncertain(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp);b=Mock(s,'readiness');e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
            with self.assertRaises(GateError):e.run_arm(arm)
            self.assertEqual(e.state['attempts'][-1]['status'],'RESTORE_UNCERTAIN')
    def test_finalize_binding(self):
        from finalize_registration import finalize
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp);b=Mock(s)
            cfg=dict(workload_host='http://example.invalid',prometheus='http://metrics.invalid',pod_budget=18,max_replicas=3,readiness_timeout_seconds=30,stabilization_seconds=1,completion_grace_seconds=15,drain_seconds=10,poll_seconds=1,safety=dict(max_error_fraction=.01,max_p95_ms=1000,max_scheduler_lag_ms=100,max_concurrency=500,max_metric_age_seconds=10,progress_start_grace_seconds=5,max_progress_age_seconds=5),native_abort_rules={},required_metrics=['cpu_seconds_raw'],workload_argv=['python','bridge.py'],workload_source_sha256={arm['trace_path']:filehash(arm['trace_path'])})
            result=finalize(m,b.snapshot(),cfg,tmp)
            expected=digest({'baseline':{k:v for k,v in result['baseline'].items() if k not in ['frontend','currencyservice']},'template_fingerprint':result['template_fingerprint']})
            self.assertEqual(result['initial_state_hash'],expected);self.assertFalse(result['live_authorized']);self.assertEqual(len(result['services']),10)
if __name__=='__main__':unittest.main()
