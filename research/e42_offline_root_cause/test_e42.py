import csv
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'dataset/digital-twin-calibration-v2-official-v6-2-rsync'
SCRIPT=Path(__file__).with_name('analyze_e42.py')

with tempfile.TemporaryDirectory() as tmp:
    out=Path(tmp)/'out'
    subprocess.run([sys.executable,str(SCRIPT),'--data-root',str(DATA),'--out',str(out)],check=True)
    pairs=list(csv.DictReader((out/'e41_matched_bins_recomputed.csv').open()))
    row=next(x for x in pairs if x['bin']=='75' and {x['run_a'],x['run_b']}=={'294e916740b8975d3498','37bac30acf5e38fa82af'})
    assert row['starts_a']==row['starts_b']=='478'
    assert {row['late_a'],row['late_b']}=={'97','403'}
    decomp=list(csv.DictReader((out/'bin75_gap_decomposition.csv').open()))
    assert abs(sum(float(x['composition_contribution_pp'])+float(x['within_endpoint_contribution_pp']) for x in decomp)-((403-97)/478*100))<1e-9
