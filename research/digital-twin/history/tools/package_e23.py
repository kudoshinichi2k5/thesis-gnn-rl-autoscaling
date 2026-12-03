from pathlib import Path
import hashlib,json,tempfile,zipfile
R=Path(__file__).resolve().parents[4];O=R/'research/digital-twin/history/E23_FINAL_MEASUREMENT_READINESS'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
files=[p for p in O.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc' and p.name!='MANIFEST.json']
m=json.loads((O/'MANIFEST.json').read_text(encoding='utf8'))
m['files']={p.relative_to(O).as_posix():sha(p) for p in files}
(O/'MANIFEST.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf8')
z=R/'artifacts/handoffs/digital-twin/E23_FINAL_MEASUREMENT_READINESS.zip'
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
    for p in files+[O/'MANIFEST.json']:a.write(p,p.relative_to(O))
with zipfile.ZipFile(z) as a,tempfile.TemporaryDirectory() as t:
    assert a.testzip() is None
    assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in a.namelist())
    a.extractall(t)
    for n,h in m['files'].items():assert sha(Path(t)/n)==h,n
print(json.dumps({'files':len(files),'zip_bytes':z.stat().st_size,'verified':True}))
