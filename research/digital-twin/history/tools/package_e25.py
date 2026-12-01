from pathlib import Path
import hashlib,json,zipfile
R=Path(__file__).resolve().parents[4]; O=R/'research/digital-twin/history/E25_RL_ENVIRONMENT_CORRECTION_RESULTS'
files=[p for p in O.rglob('*') if p.is_file() and p.name!='MANIFEST.json' and '__pycache__' not in p.parts]
manifest={'schema':'e25-rl-environment-correction-v1','decision':'NO-GO_PROMOTION_RETAIN_E20','files':{p.relative_to(O).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
(O/'MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
z=R/'artifacts/handoffs/digital-twin/E25_RL_ENVIRONMENT_CORRECTION_RESULTS.zip'
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
    for p in files+[O/'MANIFEST.json']: a.write(p,p.relative_to(O))
with zipfile.ZipFile(z) as a: assert a.testzip() is None
print(json.dumps({'files':len(files),'bytes':z.stat().st_size,'sha256':hashlib.sha256(z.read_bytes()).hexdigest(),'verified':True}))
