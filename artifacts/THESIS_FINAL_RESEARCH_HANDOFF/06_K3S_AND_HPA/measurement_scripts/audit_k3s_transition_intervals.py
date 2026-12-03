#!/usr/bin/env python3
"""Extract interval-censored desired->READY/AVAILABLE delays from K3s action logs.

Uses real action command completion and later Kubernetes snapshots. Delays
are not precise startup times; no TRAIN candidate is mutated by this script.
"""
from __future__ import annotations
import argparse,hashlib,json,statistics
from pathlib import Path

def transition_intervals(events,lookahead=120.0):
    cmds=sorted((e for e in events if e.get('kind')=='command'),key=lambda x:x['completed_epoch'])
    acts={int(e['index']):e for e in events if e.get('kind')=='action_start'}
    snaps=sorted((e for e in events if e.get('kind')=='snapshot'),key=lambda x:x['epoch'])
    result=[]
    for i,command in enumerate(cmds):
        index=int(command['index']);action=acts[index]
        name=command['service'];target=int(command['desired'])
        old=int(action['before'][name]['desired'])
        if old==target:continue
        t0=float(command['completed_epoch'])
        next_t=min([float(c['completed_epoch']) for c in cmds[i+1:] if c['service']==name]+[t0+lookahead])
        e={'service':name,'action_index':index,'old_desired':old,'new_desired':target,
           'direction':'UP' if target>old else 'DOWN','command_completed_epoch':t0,
           'command_duration_sec':float(command['completed_epoch'])-float(command['started_epoch']),
           'readiness':{}}
        for field in ('ready','available'):
            before=action['before'][name][field]
            reached=lambda v:(v>=target if target>old else v<=target)
            # Clocks measure first observation after command, not exact Pod event.
            lower=0.0;upper=None
            for snap in snaps:
                ts=float(snap['epoch'])
                if ts<=t0 or ts>next_t:continue
                data=snap.get('state',{}).get(name,{})
                if field not in data:continue
                delta=ts-t0
                if reached(int(data[field])):
                    upper=delta;break
                lower=delta
            e['readiness'][field]={'lower_exclusive_s':round(lower,3),
                     'upper_inclusive_s':round(upper,3) if upper is not None else None,
                     'interval_censored':True,'observed':upper is not None}
        result.append(e)
    return result

def audit(path):
    raw=Path(path).read_bytes()
    events=[json.loads(s) for s in raw.decode().splitlines() if s.strip()]
    intervals=transition_intervals(events)
    return {'schema':'d1_k3s_desired_ready_available_interval_audit_v1',
      'source_sha256':hashlib.sha256(raw).hexdigest(),
      'action_count':len(intervals),'observations':intervals,
      'caveat':'Single D1 TRAIN Pareto run; snapshots interval-censor true delays; not general K3s startup calibration.',
      'ppo_105d_training_authorized':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--events',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();r=audit(a.events)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2))
    for x in r['observations']:
        print(x['service'],x['direction'],x['old_desired'],'->',x['new_desired'],x['readiness'])
