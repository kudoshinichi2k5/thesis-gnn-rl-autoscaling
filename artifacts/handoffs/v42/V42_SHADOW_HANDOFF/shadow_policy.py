"""Read-only policy inference on a validated snapshot. Never invokes Kubernetes APIs.
The caller owns telemetry provenance, freshness, acquisition and live safety checks.
"""
from pathlib import Path
import hashlib, io, json, zipfile
import numpy as np
import torch
from torch.nn.functional import linear
import shared_observation_functions as obs
from gatgru_inference import GATGRUPredictor
ROOT=Path(__file__).resolve().parent
POLICIES=('PREDICTIVE_PPO','REACTIVE_PPO','PERSISTENCE_PPO')

def verify_artifacts():
    for name, expected in json.loads((ROOT/'sha256.json').read_text()).items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Artifact hash mismatch: '+name)

class ShadowPolicy:
    def __init__(self, backend='sb3'):
        verify_artifacts()
        self.contract=json.loads((ROOT/'policy_representation.json').read_text())
        self.budget=int(json.loads((ROOT/'reduced_calibration.json').read_text())['pod_budget'])
        self.predictor=GATGRUPredictor(ROOT/'models/final_gatgru_finetuned.pt',edges_named=self.contract['graph_edges'],device='cpu')
        obs.configure(self.contract,self.predictor)
        self.models={};self.backend=backend
        for name in POLICIES:
            path=ROOT/'models'/f'{name}.zip';dim=65 if name=='REACTIVE_PPO' else 105
            if backend=='sb3':
                from sb3_contrib import MaskablePPO
                m=MaskablePPO.load(str(path),device='cpu')
                if m.observation_space.shape!=(dim,) or m.action_space.n!=21: raise ValueError('Policy shape mismatch')
            elif backend=='torch':
                # Independent numerical reference for the exact exported tanh MLP; not a generic SB3 loader.
                with zipfile.ZipFile(path) as z:
                    data=json.loads(z.read('data'))
                    if data['policy_kwargs']!={'net_arch':[128,128]}: raise ValueError('Unsupported actor architecture')
                    m=torch.load(io.BytesIO(z.read('policy.pth')),map_location='cpu',weights_only=True)
                for key,shape in [('mlp_extractor.policy_net.0.weight',(128,dim)),('mlp_extractor.policy_net.2.weight',(128,128)),('action_net.weight',(21,128))]:
                    if tuple(m[key].shape)!=shape:raise ValueError('Actor shape mismatch')
            else:raise ValueError('Unknown backend')
            self.models[name]=m
    def decide(self,name,snapshot):
        # Snapshot must already be aligned and causally collected, with an explicit validity decision.
        if snapshot.get('telemetry_valid') is not True:raise ValueError('Telemetry not validated; no decision')
        x=np.asarray(snapshot['node_history'],dtype=np.float32);e=np.asarray(snapshot['edge_history'],dtype=np.float32)
        desired,ready,physical,cooldown,request=[np.asarray(snapshot[k],dtype=float) for k in ('desired','ready','physical','cooldown','request_per_pod')]
        if any(a.shape!=(11,) or not np.isfinite(a).all() for a in (desired,ready,physical,cooldown,request)):raise ValueError('Invalid replica/resource fields')
        if any(np.any(a!=np.floor(a)) for a in (desired,ready,physical)) or np.any(desired<1) or np.any(ready<0) or np.any(physical<ready):raise ValueError('Invalid counts')
        if np.any(request<=0) or np.any(cooldown<0) or np.any(cooldown>1):raise ValueError('Invalid requests/cooldown')
        if not np.allclose(request,self.contract['request_per_pod'],rtol=0,atol=1e-6):raise ValueError('CPU requests differ from training contract')
        if any(a[9]!=1 for a in (desired,ready,physical)):raise ValueError('Redis is fixed at 1')
        if physical.sum()>self.budget or desired.sum()>self.budget:raise ValueError('Outside trained pod-budget domain')
        if name not in self.models:raise ValueError('Unknown policy')
        raw=obs.build_raw_observation(x,e,desired,ready,physical,cooldown,request,predictive=name=='PREDICTIVE_PPO')
        if name=='PERSISTENCE_PPO':
            h=x[-1];forecast=np.array([h[i,obs.NODE.index(k)] for i in obs.CI for _ in (2,5) for k in ('cpu_cores','rps_in')],dtype=np.float64)
            vec=np.r_[obs.policy_observation(raw,False),np.log1p(np.maximum(forecast,0.)/obs._OBS_SCALE_105[65:])].astype(np.float32)
        else:vec=obs.policy_observation(raw,name=='PREDICTIVE_PPO')
        mask=obs.build_action_mask(desired,ready,physical,cooldown,self.budget)
        if self.backend=='sb3':a=int(self.models[name].predict(vec,deterministic=True,action_masks=mask)[0])
        else:
            w=self.models[name];v=torch.tensor(vec)
            with torch.no_grad():
                for j in (0,2):v=torch.tanh(linear(v,w[f'mlp_extractor.policy_net.{j}.weight'],w[f'mlp_extractor.policy_net.{j}.bias']))
                logits=linear(v,w['action_net.weight'],w['action_net.bias']).numpy()
            if not np.isfinite(logits).all():raise ValueError('Nonfinite policy logits')
            a=int(np.argmax(np.where(mask,logits,-np.inf)))
        if not 0<=a<21 or not mask[a]:raise ValueError('Illegal policy action')
        service=None if a==0 else self.contract['service_order'][(a-1)//2]
        delta=0 if a==0 else (-1 if a%2 else 1)
        return {'policy':name,'action_id':a,'service':service,'delta':delta,'observation':vec.tolist(),'action_mask':mask.tolist(),'executed':False}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('snapshot',type=Path);p.add_argument('--backend',choices=['sb3','torch'],default='sb3');args=p.parse_args()
    torch.set_num_threads(1)
    s=ShadowPolicy(args.backend);snap=json.loads(args.snapshot.read_text())
    print(json.dumps([s.decide(n,snap) for n in POLICIES],indent=2))
