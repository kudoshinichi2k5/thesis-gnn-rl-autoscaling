#!/usr/bin/env python3
"""Collect the minimal non-test evidence for V11 twin diagnostics.

Usage (PowerShell):
  python research/collect_v11_focus_data.py --campaign "D:\\School\\HK7\\thesis-gnn-rl-autoscaling\\dataset\\digital-twin-calibration-v2-official-v6-2-rsync" --repo "D:\\School\\HK7\\thesis-gnn-rl-autoscaling"

No data from test executions is read or archived.
"""
import argparse
import json
from pathlib import Path
import zipfile
from datetime import datetime, timezone

FOCUS_VALIDATION = {
    '30e6810df142dd5efc2a': 'onoff',
    '44a64f877559add0fc7b': 'nhpp',
}
RUN_FILES = ('capture_by_endpoint.csv', 'client_windows_30s.csv')
OPTIONAL_VAL_GLOBS = ('*failur*.csv', '*exception*.csv', '*failur*.json*', '*exception*.json*')
SRC_BASENAMES = {'collect_metrics.py', 'run-profiling.py', 'locustfile.py'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign', required=True, type=Path, help='Full official-v6-2-rsync campaign directory')
    parser.add_argument('--repo', type=Path, default=None, help='Optional thesis repository root for sampling/collection scripts')
    parser.add_argument('--output', type=Path, default=Path('artifacts/handoffs/measurement-pilot/v11_focus_evidence.zip'))
    args = parser.parse_args()
    root = args.campaign.expanduser().resolve()
    if not root.is_dir():
        parser.error(f'Campaign directory not found: {root}')
    order_path = root / 'campaign_order.json'
    if not order_path.is_file():
        parser.error(f'campaign_order.json missing: {order_path}')
    order = json.loads(order_path.read_text(encoding='utf-8-sig'))
    executions = order.get('executions', [])
    train_ids = [str(e['cell_id']) for e in executions if e.get('split') == 'train' and e.get('role') == 'study']
    valid_ids = {str(e['cell_id']) for e in executions if e.get('split') == 'validation' and e.get('role') == 'study'}
    assert len(train_ids) == 11, f'Expected 11 training runs, found {len(train_ids)}'
    assert set(FOCUS_VALIDATION).issubset(valid_ids), 'Problematic validation IDs are missing in manifest'
    assert len(train_ids) == len(set(train_ids))
    selected = [(r, 'train') for r in train_ids] + [(r, 'validation_diagnostic') for r in FOCUS_VALIDATION]
    output = args.output.expanduser().resolve()
    included = []; missing = []; skipped = []

    def attach(zf, path, name, required=True):
        if not path.is_file():
            (missing if required else skipped).append(name)
            return
        zf.write(path, name)
        included.append({'archive_path': name, 'bytes': path.stat().st_size})

    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        attach(zf, root / 'study.json', 'study.json')
        attach(zf, order_path, 'campaign_order.json')
        for run_id, split in selected:
            folder = root / run_id
            if not folder.is_dir():
                missing.append(f'{split}/{run_id}/<entire directory missing>')
                continue
            for name in RUN_FILES:
                attach(zf, folder / name, f'{split}/{run_id}/{name}')
            if split == 'validation_diagnostic':
                hits = set()
                for pattern in OPTIONAL_VAL_GLOBS:
                    for candidate in folder.glob(pattern):
                        if candidate.is_file() and candidate not in hits:
                            hits.add(candidate)
                            if candidate.stat().st_size > 8 * 1024 * 1024:
                                skipped.append(f'{split}/{run_id}/{candidate.name} [exceeds 8 MiB]')
                            else:
                                attach(zf, candidate, f'{split}/{run_id}/{candidate.name}', required=False)
        if args.repo:
            repo = args.repo.expanduser().resolve()
            for source_name in sorted(SRC_BASENAMES):
                hits = [p for p in repo.rglob(source_name) if p.is_file() and '.git' not in p.parts]
                if hits:
                    preferred = sorted(hits, key=lambda p: (len(p.relative_to(repo).parts), len(str(p))))[0]
                    attach(zf, preferred, 'code/' + preferred.relative_to(repo).as_posix(), required=False)
                else:
                    skipped.append(f'code/{source_name} [not found]')
        summary = {
            'generated_at_utc': datetime.now(timezone.utc).isoformat(),
            'campaign_directory_name': root.name,
            'train_executions': train_ids,
            'validation_diagnostic_executions': list(FOCUS_VALIDATION),
            'test_executions_accessed': False,
            'included': included,
            'missing_required': missing,
            'optional_not_included': skipped,
            'notes': [
                'The audit requires full study.json; no test execution files are included.',
                'capture_by_endpoint.p_dynamic may be the realized frontend_spans/client_hops ratio, not a design sampling probability.',
                'The two validation runs are for diagnostics, never parameter fitting or PPO checkpoint selection.',
            ],
        }
        zf.writestr('COLLECTION_REPORT.json', json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'Created: {output}')
    print(f'Files included: {len(included)} | Missing requested files: {len(missing)}')
    for name in missing:
        print('MISSING:', name)
    print('No sealed test execution files read.')


if __name__ == '__main__':
    main()
