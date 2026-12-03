"""SHA-guarded, dry-run-by-default D1 observed-rate adapter safety patch."""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / 'PATCH_MANIFEST.json').read_text(encoding='utf-8'))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args=parser.parse_args()
    repo=args.repo.resolve()
    if not repo.is_dir():
        raise SystemExit(f'Repo path does not exist: {repo}')
    decisions=[]
    for rel,item in MANIFEST['files'].items():
        path=repo/rel
        new=HERE.parents[2] / "artifacts/handoffs/gatgru-ppo105d/D1_GATGRU_RATE_BRIDGE_SAFE_PATCH_ONLY" / rel
        if not new.is_file() or sha(new)!=item['patched_sha256']:
            raise SystemExit(f'Patch file corrupted: {rel}')
        if path.is_file():
            current=sha(path)
            if current==item['patched_sha256']:
                status='ALREADY_PATCHED'
            elif current==item['original_sha256']:
                status='MATCH_ORIGINAL'
            else:
                status='SHA_MISMATCH'
        else:
            status='MISSING_ADDABLE' if item['original_sha256'] is None else 'MISSING_REQUIRED'
        decisions.append((rel,status))
    for name,status in decisions:
        print(f'{name}: {status}')
    if any(status in ('SHA_MISMATCH','MISSING_REQUIRED') for _,status in decisions):
        raise SystemExit('REFUSING to overwrite unrecognized/missing repository source. NO FILES CHANGED.')
    if not args.apply:
        print('DRY_RUN_ONLY. To apply: add --apply. Not a training-readiness certification.')
        return
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup=repo / f'D1_BRIDGE_BACKUP_{stamp}'
    to_change=[rel for rel,status in decisions if status in ('MATCH_ORIGINAL','MISSING_ADDABLE')]
    if to_change:
        backup.mkdir(parents=True,exist_ok=True)
    for rel in to_change:
        source=repo/rel
        dest=HERE.parents[2] / "artifacts/handoffs/gatgru-ppo105d/D1_GATGRU_RATE_BRIDGE_SAFE_PATCH_ONLY" / rel
        if source.exists():
            archived=backup/rel
            archived.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,archived)
        source.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(dest,source)
        assert sha(source)==MANIFEST['files'][rel]['patched_sha256']
        print(f'APPLIED {rel}')
    print('FINISHED: D1 rate adapter safety patch. NOT ready to train PPO.')
    if to_change:
        print('BACKUP',backup)

if __name__=='__main__':main()
