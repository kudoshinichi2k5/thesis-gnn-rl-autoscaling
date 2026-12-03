#!/usr/bin/env python3
"""Small guarded D3 preflight hotfix. No K3s access; no workload mutations.

Only changes inventory(all_namespaces=True) to request pods with --all-namespaces.
Usage: python3 D3_CLUSTER_SCOPE_HOTFIX.py --source PATH [--apply]
"""
from __future__ import annotations

import argparse
import ast
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

OLD = 'pods = client.cluster_json("get", "pods") if all_namespaces else client.json("get", "pods")'
NEW = 'pods = client.cluster_json("get", "pods", "--all-namespaces") if all_namespaces else client.json("get", "pods")'


def check(content: str) -> str:
    ast.parse(content)
    if content.count(OLD) == 1 and content.count(NEW) == 0:
        return "PATCH_REQUIRED"
    if content.count(NEW) == 1 and content.count(OLD) == 0:
        return "PATCH_PRESENT"
    raise ValueError("STOP: unexpected source; refuse ambiguous/unknown patch location")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path, required=True)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args(argv)
    path = args.source.resolve(strict=True)
    if not path.is_file():
        raise SystemExit('STOP: source is not a regular file')
    content = path.read_text(encoding='utf-8')
    status = check(content)
    print('STATUS:', status, '| FILE:', path)
    if not args.apply:
        print('No changes. Pass --apply to install the guarded fix.')
        return 0
    if status == 'PATCH_PRESENT':
        print('NO_CHANGE: already patched')
        return 0
    updated = content.replace(OLD, NEW)
    if check(updated) != 'PATCH_PRESENT':
        raise ValueError('STOP: post-patch verification failed')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = path.with_name(f'{path.name}.before_scope_hotfix_{stamp}.bak')
    if backup.exists():
        raise FileExistsError('STOP: backup path collision')
    shutil.copy2(path, backup)
    path.write_text(updated, encoding='utf-8')
    if check(path.read_text(encoding='utf-8')) != 'PATCH_PRESENT':
        shutil.copy2(backup, path)
        raise RuntimeError('STOP: verification failed; backup restored')
    print('APPLIED: 1 scoped replacement | BACKUP:', backup)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, SyntaxError) as exc:
        sys.exit(str(exc))
