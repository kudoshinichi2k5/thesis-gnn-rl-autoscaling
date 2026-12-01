#!/usr/bin/env python3
"""Read-only source audit for the main 105D Kaggle notebook. Does not train RL.

Accepts either a real .ipynb or a saved chat paste containing a fenced .ipynb.
This is a static diagnosis, NOT scientific sensor parity certification.
"""
import argparse
import ast
import json
import re
from pathlib import Path


def load_notebook(path):
    text = Path(path).read_text(encoding='utf-8-sig')
    if path.lower().endswith('.ipynb'):
        return json.loads(text)
    fence = re.search(r'```ipynb\s*(\{.*?\})\s*```', text, re.S)
    if not fence:
        raise ValueError('Input must be a .ipynb or pasted text with a ```ipynb fenced JSON')
    return json.loads(fence.group(1))


def audit(path):
    nb = load_notebook(str(path))
    cells = [''.join(c.get('source', [])) for c in nb.get('cells', [])]
    code = '\n'.join(''.join(c.get('source', [])) for c in nb.get('cells', []) if c.get('cell_type') == 'code')
    env = next((x for x in cells if 'class BoutiquePPOEnv(gym.Env):' in x), '')
    nominal = {}
    for line in code.splitlines():
        if line.startswith('NOMINAL_JSON = '):
            nominal = json.loads(ast.literal_eval(line.split('=', 1)[1].strip()))
            break
    startup = nominal.get('startup_seconds', {}).get('recommendationservice')
    # Search for the concrete value being overwritten after nominal is loaded.
    startup_overrides = [line.strip() for line in code.splitlines()
        if re.search(r'\bSTARTUP\s*\[', line) and ('=' in line) and ('recommendationservice' in line)]
    reward_cancelled_only = ("failed=self._last_window_stats['cancelled']" in env
                              and "self._last_window_stats['rejected']" not in env)
    report = {
        'notebook': str(path),
        'code_cells': sum(c.get('cell_type') == 'code' for c in nb.get('cells', [])),
        'research_track': 'GAT-GRU 10+3 -> MaskablePPO 105D',
        'startup_recommendationservice_nominal_sec': startup,
        'explicit_recommendation_startup_override_lines': startup_overrides,
        'readiness_60s_present_in_executable_code': bool(re.search(r'\b(readiness|probe|STARTUP)\b[^\n]*\b60(?:\.0)?\b', code, re.I)),
        'reward_appears_cancelled_only': reward_cancelled_only,
        'reward_explicitly_counts_rejected': bool(re.search(r"(?:_last_window_stats|slo_loss).*rejected", env, re.I)),
        'global_pod_budget_visible_in_notebook': 'pod_budget' in code or 'physical_pod_budget' in code,
        'requires_certified_history_module': "INPUT.rglob('certified_gatgru_history.py')" in code,
        'requires_parity_npz': "INPUT.rglob('sensor_parity_evidence.npz')" in code,
        'requires_parity_manifest': "INPUT.rglob('sensor_parity_manifest.json')" in code,
        'starts_in_preflight': "RUN_MODE = 'PREFLIGHT'" in code,
        'note': 'This audits source text only. External imported modules and data parity must be tested separately.',
    }
    report['source_consistency'] = 'REVIEW_REQUIRED' if (startup == 25.0 and not startup_overrides) or reward_cancelled_only else 'NO_STATIC_CONFLICT_IDENTIFIED'
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('notebook_or_paste')
    p.add_argument('--output', help='Optional JSON report file path')
    args = p.parse_args()
    result = audit(Path(args.notebook_or_paste))
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    print(payload)
    if args.output:
        Path(args.output).write_text(payload + '\n', encoding='utf-8')
