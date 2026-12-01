"""Exact current notebook core, embedded frozen calibration; no training/cell execution."""
import ast
import csv
import hashlib
import io
import json
import math
import zipfile
from collections import deque
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / 'EXPERIMENT_RESULTS'
NB = ROOT / 'notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb'
PRIOR = ROOT / 'artifacts/V42_ENV_CONTROL_VALIDATION/raw'

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')

class Runtime:
    def __init__(self):
        self.inputs = {str(NB.relative_to(ROOT)): sha(NB)}
        nb = json.loads(NB.read_text(encoding='utf-8'))
        trees = {i: ast.parse(''.join(nb['cells'][i]['source'])) for i in (2,13,15)}
        a = next(a for a in trees[15].body if isinstance(a, ast.Assign) and any(isinstance(t,ast.Name) and t.id=='REFERENCE_CALIBRATION' for t in a.targets))
        cal = json.loads(ast.literal_eval(a.value.args[0]))
        self.cal = cal
        old = PRIOR/'notebook_replay/reduced_calibration.json'
        self.inputs[str(old.relative_to(ROOT))] = sha(old)
        oldcal = json.loads(old.read_text())
        assert all(oldcal.get(k)==v for k,v in cal.items()), 'Prior calibration mismatch'
        g = dict(np=np, deque=deque)
        for a in trees[2].body:
            if isinstance(a,ast.Assign):
                try: v=ast.literal_eval(a.value)
                except (ValueError,TypeError): continue
                for t in a.targets:
                    if isinstance(t,ast.Name):g[t.id]=v
        # Import only literal constants, not the training or scope-acceptance cells.
        g['RUN_TRAINING']=False
        rep=cal['policy_representation']
        g.update(S=rep['all_services'],C=rep['service_order'],NODE=rep['node_features'],EDGE=rep['edge_features'],DT=10.,K=12)
        g['SI']={s:i for i,s in enumerate(g['S'])};g['CI']=np.array([g['SI'][s] for s in g['C']])
        g['EI']=np.array([(g['SI'][a],g['SI'][b]) for a,b in rep['graph_edges']])
        for var,key in [('LAG','lag'),('RATE','rate'),('EDGE_RATE','edge_rate'),('RESOURCE','resource'),('LAT_COEF','latency')]:g[var]={k:np.array(v) for k,v in cal[key].items()}
        for var,key in [('CPU_COEF','cpu'),('EDGE_LAT','edge_latency'),('QCOEF','qos'),('START','start'),('DRAIN_TIME','drain'),('LIMIT','capacity'),('REQUEST','request')]:g[var]=np.array(cal[key])
        g.update(IDLE=g['CPU_COEF'][:,0],WORK=g['CPU_COEF'][:,1],QUEUE_GAIN=cal['queue_delay_gain'],DEADLINE_MS=cal['deadline_ms'],BASE_OPS=cal['base_ops'],POD_BUDGET=cal['pod_budget'])
        names={'planned_counts','lag_matrix','pressure','qos_features','sensors','ReducedCore','build_action_mask'}
        defs=[a for a in trees[13].body if isinstance(a,(ast.FunctionDef,ast.ClassDef)) and a.name in names]
        assert {a.name for a in defs}==names
        self.definition_hashes={a.name:hashlib.sha256(ast.dump(a).encode()).hexdigest() for a in defs}
        priornb=ROOT/'GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb'
        self.inputs[str(priornb.relative_to(ROOT))]=sha(priornb)
        pt=ast.parse(''.join(json.loads(priornb.read_text(encoding='utf-8'))['cells'][13]['source']))
        for a in defs:
            b=next(x for x in pt.body if isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name==a.name)
            assert ast.dump(a)==ast.dump(b),a.name
        exec(compile(ast.Module(body=defs,type_ignores=[]),str(NB)+'#exact-definitions','exec'),g)
        cls=next(a for a in trees[13].body if isinstance(a,ast.ClassDef) and a.name=='ReducedPPOEnv')
        step=next(a for a in cls.body if isinstance(a,ast.FunctionDef) and a.name=='step')
        terms={'slo','cost','churn','reward'}
        reward=[a for a in step.body if isinstance(a,ast.Assign) and any(isinstance(t,ast.Name) and t.id in terms for t in a.targets)]
        assert len(reward)==4
        self.reward_code=compile(ast.Module(body=reward,type_ignores=[]),str(NB)+'#exact-reward','exec')
        self.reward_source='\n'.join(ast.unparse(a) for a in reward)
        self.g=g
        package=ROOT/'research/kaggle_packages/d1_train_only_v5_replay.zip'
        self.inputs[str(package.relative_to(ROOT))]=sha(package)
        self.z=zipfile.ZipFile(package)
        self.manifest=json.loads(self.z.read('package_manifest.json'))
        p=self.manifest['dataset_policy']
        assert p['permitted_split']=='D1 TRAIN' and p['permitted_role']=='study'
        assert not p['sealed_test_payloads_included'] and not p['validation_or_test_raw_payloads_included']
        self.allowed=set(p['execution_ids']);self.prefix='dataset/digital-twin-calibration-v2-official-v6-2-rsync/'
        self.items={}
        for rid in sorted(self.allowed):
            meta=json.loads(self.read(rid,'meta.json').decode('utf-8-sig'))
            assert meta.get('split','train').lower()=='train' and meta.get('role','study').lower()=='study'
            f=meta['scenario'].lower().replace('on/off','onoff')
            events=[dict(t=float(r['t']),kind=r['kind'].lower(),source=int(r['source']),size=int(r['size'])) for r in csv.DictReader(io.StringIO(self.read(rid,'arrival_trace.csv').decode('utf-8-sig')))]
            events.sort(key=lambda r:r['t'])
            self.items[rid]=dict(id=rid,family=f,events=events,initial={**meta['profiling']['replicas'],'redis-cart':1},meta=meta)
        assert self.allowed==set(cal['fit_ids']+cal['development_ids'])

    def read(self,rid,name):
        assert rid in self.allowed
        assert name in {'meta.json','arrival_trace.csv','node_metrics.csv','service_metrics.csv','client_requests.csv','capacity_events.jsonl'}
        key=self.prefix+rid+'/'+name; data=self.z.read(key)
        digest=hashlib.sha256(data).hexdigest();assert digest==self.manifest['files_sha256'][key],key
        self.inputs['train_only_zip::'+key]=digest
        return data

    def core(self,item,mode='recorded',warm=True,**kwargs):
        initial=item['initial'] if mode=='recorded' else dict.fromkeys(self.g['S'],1)
        c=self.g['ReducedCore'](item['family'],item['events'],17000,initial=initial,**kwargs)
        if warm:c.interval(self.g['WARMUP_SECONDS'])
        return c

    def reward(self,x,actions):
        # Single action: execute the four authoritative notebook assignments.
        local=dict(x=x,applied=actions[0] if actions else 0)
        exec(self.reward_code,self.g,local)
        n=len(actions)
        latency=self.g['SLO_WEIGHT']*x['qos_loss']/self.g['BASE_OPS']
        backlog=self.g['SLO_WEIGHT']*x['mean_backlog']/self.g['BASE_OPS']
        resource=self.g['COST_WEIGHT']*local['cost']
        churn=self.g['CHURN_WEIGHT']*n/10.
        reward=-(latency+backlog+resource+churn)
        if n<=1:assert abs(reward-local['reward'])<1e-12
        return dict(reward=reward,latency_penalty=latency,backlog_penalty=backlog,resource_penalty=resource,churn_penalty=churn,raw_latency_excess=x['qos_loss'],mean_backlog=x['mean_backlog'],cost_loss=local['cost'],churn=n/10.)

    def provenance(self,out):
        assert sha(NB)==self.inputs[str(NB.relative_to(ROOT))], 'Notebook changed during execution'
        save(out/'provenance.json',dict(inputs_sha256=self.inputs,definition_ast_sha256=self.definition_hashes,reward_source=self.reward_source,calibration_source='REFERENCE_CALIBRATION in current notebook; exact equality to prior replay export',training=False,sealed_test_accessed=False,source_modified=False,scope_acceptance_flag_changed=False))

def csvout(path,rows):
    pd.DataFrame(rows).to_csv(path,index=False)
