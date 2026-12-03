"""Package only D1 TRAIN/VALID source and raw inputs for Kaggle.

TEST and CONTROL executions are excluded by construction.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil
from pathlib import Path


def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    root=a.repo/'dataset/digital-twin-calibration-v2-official-v6-2-rsync'
    order=root/'campaign_order.json'; entries=json.loads(order.read_text())['executions']
    selected=[x for x in entries if x.get('role')=='study' and x.get('split') in ('train','validation')]
    if len([x for x in selected if x['split']=='train'])!=11 or len([x for x in selected if x['split']=='validation'])!=8:
        raise SystemExit('expected exactly 11 TRAIN and 8 VALID study runs')
    if a.out.exists(): shutil.rmtree(a.out)
    (a.out/'dataset').mkdir(parents=True); (a.out/'modeling-common').mkdir(parents=True)
    shutil.copy2(order,a.out/'dataset/campaign_order.json')
    for item in selected:
        src=root/item['cell_id']; dst=a.out/'dataset'/item['cell_id']; dst.mkdir()
        for name in ('meta.json','arrival_trace.csv','node_metrics.csv'):
            shutil.copy2(src/name,dst/name)
    for name in ('d1_causal_pipeline.py','forecast_data.py','forecast_torch.py','shared_feature_contract.py','shared_two_head_pipeline.py','verified_two_head_bridge.py','twin_observation_extended.py','simulated_gatgru_history.py'):
        shutil.copy2(a.repo/'modeling-common'/name,a.out/'modeling-common'/name)
    manifest={'schema':'d1_train_valid_kaggle_package_v1','sealed_test_included':False,
              'counts':{'train':11,'validation':8},'files':{}}
    for f in sorted(a.out.rglob('*')):
        if f.is_file(): manifest['files'][str(f.relative_to(a.out)).replace('\\','/')]=sha256(f)
    (a.out/'PACKAGE_MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('PACKAGED',a.out,'TRAIN=11 VALID=8 TEST=0')


if __name__=='__main__': main()


