import csv, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as d:
 out=Path(d);subprocess.run([sys.executable,str(Path(__file__).with_name('audit_e44.py')),'--out',str(out)],check=True)
 rows=list(csv.DictReader((out/'operation_start_slo_resource_ledger.csv').open()))
 assert {r['arm'] for r in rows if r['source']=='continuous_v5'}=={'HOLD_1','UP_1_TO_2','HOLD_2','DOWN_2_TO_1'}
 assert any(r['phase']=='post_ready_120s' for r in rows)
 assert any(r['source']=='D3' and r['arm']=='MATCHED_HOLD' for r in rows)
 print('E44_TEST_PASS',len(rows))
