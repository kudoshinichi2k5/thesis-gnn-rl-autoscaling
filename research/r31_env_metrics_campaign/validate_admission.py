import json,sys,hashlib,copy
from pathlib import Path
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'research/r30_physical_qualification'))
import integrated_pipeline as r30
import time
here=Path(__file__).resolve().parent
pre=here/'preflight_20261201'
load=lambda n: json.loads((pre/(n+'.json')).read_text())
manifest=json.loads((here/'registration_seed/Q_HOLD_ONLY_DRAFT.json').read_text())
manifest['max_replicas']=3;manifest['pod_budget']=17
pods=load('pods_all')['items']
missing=[p for p in pods if p['metadata']['name'].startswith(('local-path-provisioner','svclb-frontend-external'))]
manifest['r31_campaign']={'admission_mode':'EXACT_UID_SCHEDULER_ZERO_PROPOSED',
  'admission_protocol_sha256':r30.e24.filehash(here/'ADMISSION_PROTOCOL_PROPOSED.md'),
  'missing_request_pod_uids':[p['metadata']['uid'] for p in missing]}
snapshot={'context':(pre/'context.txt').read_text().strip(),'server':manifest['server'],
 'namespace':manifest['namespace'],'namespace_uid':load('namespace')['metadata']['uid'],
 'deployments':{x['metadata']['name']:x for x in load('deployments')['items']},
 'pods':[p for p in pods if p['metadata']['namespace']==manifest['namespace']],
 'all_pods':pods,'nodes':load('nodes')['items'],'hpas':load('hpa')['items'],'controllers_unknown':False}
results={}
node_metrics=json.loads((pre/'node_metrics_fresh.json').read_text(encoding='utf-8-sig'))
class ReadOnlyMetrics:
 def node_metrics(self): return node_metrics
try:
 r30.q_validate_snapshot(snapshot,manifest,ReadOnlyMetrics(),time.time())
 results['operational_safety_snapshot']='PASS'
except Exception as exc: results['operational_safety_snapshot']=str(exc)
for service in ('frontend','cartservice','productcatalogservice'):
 t=dict(manifest['baseline']);t[service]+=1
 try:
  placement=r30.validate_admission(snapshot,manifest,t)
  headroom=r30.validate_operational_headroom(snapshot,node_metrics,placement,manifest)
  results[service]={'status':'ADMITTED','placement':placement,'operational_headroom':headroom}
 except Exception as exc:results[service]={'status':'BLOCKED','reason':str(exc)}
changed=copy.deepcopy(snapshot);changed['all_pods'][next(i for i,p in enumerate(changed['all_pods']) if p['metadata']['uid']==missing[0]['metadata']['uid'])]['metadata']['uid']='drift'
try:r30.validate_admission(changed,manifest,manifest['baseline']);results['uid_drift']='INCORRECTLY_ADMITTED'
except Exception as exc:results['uid_drift']=str(exc)
high=copy.deepcopy(node_metrics)
for item in high['items']:
 if item['metadata']['name']=='node-app-worker-1': item['usage']['memory']='3200000Ki'
try:
 t=dict(manifest['baseline']);t['frontend']+=1
 r30.validate_operational_headroom(snapshot,high,r30.validate_admission(snapshot,manifest,t),manifest)
 results['high_usage']='INCORRECTLY_ADMITTED'
except Exception as exc:results['high_usage']=str(exc)
(here/'ADMISSION_VALIDATION.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
print(json.dumps(results))
