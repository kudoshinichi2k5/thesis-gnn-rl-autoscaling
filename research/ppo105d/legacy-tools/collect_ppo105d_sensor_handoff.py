#!/usr/bin/env python3
"""Read-only, TRAIN/VALID-safe one-shot handoff for primary 10+3 -> PPO 105D.

Runs without Kubernetes, Kaggle, training, or code edits.
Outputs one ZIP with existing observation source and short diagnostic JSON reports;
never includes raw D1 datasets, CHECKPOINT weights, TEST records, SSH material, or secrets.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

SOURCE_REL = (
    'modeling-common/shared_observation_ledger.py',
    'modeling-common/simulated_gatgru_history.py',
    'modeling-common/gatgru_measurement_adapter.py',
    'modeling-common/d1_causal_pipeline.py',
    'modeling-common/rpc_telemetry_collector.py',
    'modeling-common/request_queue_simulator.py',
    'modeling-common/boutique_request_paths.py',
    'modeling-common/control_oriented_simulator.py',
    'modeling-common/v10_ppo_runtime_bundle.py',
    'modeling-common/v10_ppo_environment_source.py',
    'modeling-common/ppo_training_entrypoint.py',
    'configs/gatgru/feature_contract_v01.json',
    'docs/k3s_10x3_observation_campaign_plan_vi.md',
    'docs/FINAL_SESSION_STATUS_REPORT.md',
)
TARGETS = (
    'certified_gatgru_history.py',
    'sensor_parity_manifest.json',
    'sensor_parity_evidence.npz',
    'final_gatgru_finetuned.pt',
)
SKIP_DIRS = {
    '.git', '.venv', 'venv', 'node_modules', '__pycache__', '.ipynb_checkpoints',
    'terraform-openstack', 'cluster-setup', 'dataset', 'results (10)', 'tests',
}
SUSPECT = ('private', 'secret', 'password', 'kubeconfig', 'credential', 'token', 'id_rsa', '.key')

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def safe_rel(path: Path, root: Path) -> str:
    return str(path.relative_to(root)).replace('\\','/')

def find_named(root: Path, target: str, max_count=20) -> list[Path]:
    found: list[Path] = []
    # Never search hidden, external, or raw experiment-data folders.
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith('.')]
        depth = len(Path(base).relative_to(root).parts)
        if depth > 6:
            dirs[:] = []
            continue
        if target in files:
            found.append(Path(base) / target)
            if len(found) >= max_count:
                break
    return found

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,default=Path.cwd())
    a=p.parse_args()
    root=a.repo.resolve()
    if not (root/'modeling-common').is_dir():
        raise SystemExit('NO_GO: run with --repo pointing to the thesis repo (modeling-common missing)')
    dest=root/'artifacts'/'ppo105d_sensor_handoff'
    dest.mkdir(parents=True,exist_ok=True)
    report={
        'schema':'ppo105d-sensor-handoff-v1',
        'main_branch':'frozen edge-aware GAT-GRU 10+3 to MaskablePPO 105D',
        'purpose':'Provide exact observation sources to implement/verify certified history sensor, NOT authorize training',
        'kubernetes_mutation':False,
        'local_training':False,
        'sealed_test_accessed':False,
        'source_files':{},
        'required_artifacts':{},
        'notes':[
            'README/docs may reflect older decisions; exact 105D notebook gate is authoritative',
            'Existence and SHA do NOT establish parity correctness',
            'D3 B7 is an action-response validation pilot, not a replacement for D1 VALID sensor parity',
            'No model weights, raw datasets, SSH credentials or evidence npz are included',
        ],
    }
    payloads={}
    for rel in SOURCE_REL:
        f=root/rel
        if f.is_file() and not f.is_symlink() and f.stat().st_size <= 2_000_000:
            b=f.read_bytes()
            report['source_files'][rel]={'present':True,'sha256':sha(b),'bytes':len(b)}
            payloads['source/'+rel]=b
        else:
            report['source_files'][rel]={'present':False}
    for name in TARGETS:
        candidates=find_named(root,name)
        items=[]
        for f in candidates:
            if f.is_symlink(): continue
            info={'path':safe_rel(f,root),'size_bytes':f.stat().st_size}
            # Do not read model weights or parity payloads; just inventory.
            if name.endswith('.json'):
                try:
                    info['metadata']=json.loads(f.read_text())
                    info['sha256']=sha(f.read_bytes())
                except (OSError,ValueError) as e: info['metadata_error']=str(e)
            items.append(info)
        report['required_artifacts'][name]=items
    nb_rel='notebooks/rl/GATGRU10X3_PPO105D_PROBE60_PREFLIGHT.ipynb'
    nb=root/nb_rel
    report['patched_notebook']={'path':nb_rel,'present':nb.is_file()}
    if nb.is_file():
        import json as _json
        try:
            data=_json.loads(nb.read_text())
            src=[''.join(c.get('source',[])) for c in data.get('cells',[])]
            report['patched_notebook'].update({
                'readiness_60s_constraint':any('RECOMMENDATION_READINESS_PROBE_CONSTRAINT_20261124_V1' in s for s in src),
                'mode_default_preflight':any("RUN_MODE = 'PREFLIGHT'" in s for s in src),
                'sensor_gate_present':any('sensor_parity_evidence.npz' in s and 'certified_gatgru_history.py' in s for s in src),
                'sha256':sha(nb.read_bytes()),
            })
        except (OSError,ValueError) as e: report['patched_notebook']['parse_error']=str(e)
    # Provide small read-only JSON diagnostics only: no raw D1 data or TEST. 
    diagnostic_candidates=[
        'artifacts/m7_2_runtime_audit/observation_domain_audit.json',
        'artifacts/m7_2_runtime_audit/historical_10x3_availability.json',
        'artifacts/m7_2_runtime_audit/k3s_observation_probe.json',
        'artifacts/handoffs/gatgru-ppo105d/D1_READINESS.json',
        'artifacts/handoffs/gatgru-ppo105d/D1_TO_PPO_SOURCE_MANIFEST.json',
        'research/gatgru/legacy-bridge-worktree/D1_TRAIN_FROZEN_SENSITIVITY.json',
        'artifacts/handoffs/gatgru-ppo105d/MANIFEST_M7_2.json',
    ]
    report['diagnostic_files']={}
    for rel in diagnostic_candidates:
        f=root/rel
        if f.is_file() and not f.is_symlink() and f.stat().st_size <= 1_000_000:
            b=f.read_bytes()
            try: json.loads(b)
            except ValueError: continue
            payloads['diagnostics/'+rel]=b
            report['diagnostic_files'][rel]={'sha256':sha(b),'bytes':len(b)}
    if not report['required_artifacts']['certified_gatgru_history.py'] or not report['required_artifacts']['sensor_parity_manifest.json'] or not report['required_artifacts']['sensor_parity_evidence.npz']:
        report['105d_full_training']='NO_GO_MISSING_SENSOR_PARITY_ARTIFACTS'
    else:
        report['105d_full_training']='NOT_AUTHORIZED_PENDING_INDEPENDENT_GATE_VERIFICATION'
    out=dest/'PPO105D_SENSOR_HANDOFF_REPORT.json'
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    archive=dest/'PPO105D_SENSOR_HANDOFF.zip'
    with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr('PPO105D_SENSOR_HANDOFF_REPORT.json',out.read_bytes())
        for rel,raw in payloads.items():
            if any(x in rel.lower() for x in SUSPECT):continue
            z.writestr(rel,raw)
    print('MAIN_MODEL: GAT-GRU 10+3 -> PPO 105D')
    print('D3_READINESS: fixed candidate 60s lower bound; does NOT close 105D parity')
    print('105D_TRAINING:',report['105d_full_training'])
    print('SOURCES_FOUND:',sum(v['present'] for v in report['source_files'].values()),'/',len(SOURCE_REL))
    for name in TARGETS:
        print(name+':',len(report['required_artifacts'][name]),'located')
    print('PATCHED_NOTEBOOK_PRESENT:',report['patched_notebook']['present'])
    print('UPLOAD_THIS_SINGLE_FILE:',archive)
    print('REPORT:',out)

if __name__=='__main__':main()
