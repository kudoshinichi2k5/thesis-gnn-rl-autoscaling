import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'research/r30_physical_qualification'))
import integrated_pipeline as r30
HERE=Path(__file__).resolve().parent

class R31UpSafetyTests(unittest.TestCase):
 def snapshot(self):
  pre=HERE/'postflight_20261201'
  load=lambda name:json.loads((pre/(name+'.json')).read_text(encoding='utf-8-sig'))
  m=json.loads((HERE/'R31_FIRST_HOLD_REGISTERED.json').read_text())
  pods=load('pods_all')['items']
  s={'context':(pre/'context.txt').read_text().strip(),'server':m['server'],
     'namespace':m['namespace'],'namespace_uid':load('namespace')['metadata']['uid'],
     'deployments':{d['metadata']['name']:d for d in load('deployments')['items']},
     'pods':[p for p in pods if p['metadata']['namespace']==m['namespace']],
     'all_pods':pods,'hpas':load('hpa')['items'],'controllers_unknown':False}
  return s,m
 def test_restore_allows_owned_pending_pod(self):
  s,m=self.snapshot();s=copy.deepcopy(s)
  s['deployments']['frontend']['spec']['replicas']=2
  s['pods'].append({'metadata':{'name':'frontend-pending','labels':{'app':'frontend'}},
                    'spec':{'nodeName':None},'status':{'phase':'Pending'}})
  r30.validate_restore_ownership(s,m,'frontend',m['deployment_uids']['frontend'],2)
 def test_restore_rejects_unowned_uid(self):
  s,m=self.snapshot();s=copy.deepcopy(s)
  s['deployments']['frontend']['spec']['replicas']=2
  s['deployments']['frontend']['metadata']['uid']='other-owner'
  with self.assertRaisesRegex(r30.GateError,'restore_template_drift|restore_deployment_uid_frontend'):
   r30.validate_restore_ownership(s,m,'frontend',m['deployment_uids']['frontend'],2)

if __name__=='__main__':unittest.main()
