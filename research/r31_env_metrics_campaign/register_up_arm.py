"""Register one R31 frontend UP arm using the existing descriptive HOLD reference."""
from __future__ import annotations
import hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'research/r30_physical_qualification'))
import integrated_pipeline as r30

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def build():
 pre=HERE/'up_preflight_20261201'; prior=load(HERE/'R31_FIRST_HOLD_REGISTERED.json')
 ref_path=HERE/'POSTHOC_REFERENCE_REVIEW.json';ref=load(ref_path)
 if ref['disposition']!='ELIGIBLE_DESCRIPTIVE_MATCHED_REFERENCE_ONLY':raise ValueError('reference not eligible')
 deployments={x['metadata']['name']:x for x in load(pre/'deployments.json')['items']}
 pods=load(pre/'pods_all.json')['items']
 special=[x for x in pods if x['metadata']['name'].startswith(('local-path-provisioner','svclb-frontend-external'))]
 if {x['metadata']['uid'] for x in special}!=set(prior['r31_campaign']['missing_request_pod_uids']):
  raise ValueError('admission exception drift')
 baseline={s:deployments[s]['spec']['replicas'] for s in r30.SERVICES}
 if baseline!=prior['baseline']:raise ValueError('allocation drift')
 m=dict(prior)
 m['status']='REGISTERED'
 m['deployment_uids']={s:deployments[s]['metadata']['uid'] for s in (*r30.SERVICES,'redis-cart')}
 m['deployment_resource_versions']={s:deployments[s]['metadata']['resourceVersion'] for s in r30.SERVICES}
 m['template_fingerprint']=r30.e24.fingerprint({'deployments':deployments},list(r30.SERVICES)+['redis-cart'])
 m['resource_admission']='EXACT_UID_SCOPE_WITH_INDEPENDENT_OPERATIONAL_HEADROOM'
 m['r31_campaign']=dict(prior['r31_campaign'])
 m['r31_campaign'].update(position=2,reference_review_sha256=sha(ref_path),
  reference_role='POSTHOC_DESCRIPTIVE_ONLY',
  fresh_preflight_receipts_sha256=sha(pre/'receipts.json'),
  fresh_preflight_pods_sha256=sha(pre/'pods_all.json'))
 m['controller_source_sha256']={rel:sha(r30.controller_source_path(rel)) for rel in (
  'research/r30_physical_qualification/integrated_pipeline.py',
  'research/r30_physical_qualification/r30_remote_backend.py',
  'research/r30_physical_qualification/aligned_export.py',
  'research/r30_physical_qualification/full_pod_accounting.py',
  'research/r30_physical_qualification/telemetry_native.py',
  'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py',
  'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py',
  'load-testing/collect_metrics.py')}
 arm=dict(prior['arms'][0]);arm.update(arm_id='R31-DEV-00-frontend-UP-low-02-UP',
  action='UP',block_role='ACTION',target_replicas=2,
  matched_reference={'role':'POSTHOC_DESCRIPTIVE_ONLY',
   'review_path':ref_path.relative_to(ROOT).as_posix(),'review_sha256':sha(ref_path),
   'protocol_sha256':sha(HERE/'POSTHOC_MATCHED_REFERENCE_PROTOCOL.md')})
 m['arms']=[arm]
 m['progression']='Exactly one owner-authorized UP arm; no automatic retry; stop on any failure; restore baseline'
 out=HERE/'R31_FRONTEND_UP_PROPOSED.json'
 out.write_text(json.dumps(m,indent=2,allow_nan=False),encoding='utf-8')
 print(json.dumps({'arm_id':arm['arm_id'],'file_sha256':sha(out),'canonical_digest':r30.digest(m),
  'reference_sha256':sha(ref_path),'target_replicas':2}))
if __name__=='__main__':build()
