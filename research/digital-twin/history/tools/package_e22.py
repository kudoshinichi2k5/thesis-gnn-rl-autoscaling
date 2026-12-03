from pathlib import Path
import hashlib,json,tempfile,zipfile
R=Path(__file__).resolve().parents[4]; O=R/'research/digital-twin/history/E22_MEASUREMENT_EXECUTION_READY'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
files=[]
for p in O.rglob('*'):
    if not p.is_file():continue
    if '__pycache__' in p.parts or p.suffix=='.pyc':continue
    if p.name=='MANIFEST.json':continue
    files.append(p)
manifest={'schema':'e22-measurement-execution-ready-v1','source_commit':'6b193b9c5f30d84be3463cd2fa65621ee00ff659','worktree':'dirty pre-existing modifications preserved; no reset/staging','execution_status':'offline implementation and mock tests executed; live preflight/measurement not executed','test_command':'python -X utf8 -m unittest discover -s research/digital-twin/history/E22_MEASUREMENT_EXECUTION_READY/TESTS -v','tests_passed':36,'dataset_provenance':'E22 supplied Master R7, E19 exact registry, E20 accepted correction, E21 archive; no D1 TEST/credentials/model weights','limitations':['No verified live context/namespace/resource snapshot','No live workload or Kubernetes mutation','Physical capacity/action response remains unidentified','Supplied whole notebook hashes differ from copied notebook files; discrepancy recorded in TEST_RESULTS/input_hash_tests.json'],'files':{p.relative_to(O).as_posix():digest(p) for p in files}}
(O/'MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
z=R/'artifacts/handoffs/digital-twin/E22_MEASUREMENT_EXECUTION_READY.zip'
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
    for p in files+[O/'MANIFEST.json']:a.write(p,p.relative_to(O))
with zipfile.ZipFile(z) as a,tempfile.TemporaryDirectory() as t:
    assert a.testzip() is None
    assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in a.namelist())
    a.extractall(t)
    for name,h in manifest['files'].items():assert digest(Path(t)/name)==h,name
print(json.dumps({'files':len(files),'bytes':z.stat().st_size,'verified':True}))
