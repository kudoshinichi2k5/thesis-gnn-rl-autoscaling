import datetime,hashlib,json,zipfile
from pathlib import Path
ROOT=Path.cwd()
CAMPAIGN=ROOT/'research/r31_env_metrics_campaign'
DEST=Path('C:/Users/pc/Downloads/R31_ENV_METRICS_CAMPAIGN.zip')
source_paths=[
 'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py',
 'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py',
 'load-testing/collect_metrics.py','load-testing/calibration.py',
 'load-testing/locustfile.py','load-testing/workload_measurement_contract.py',
 'load-testing/d3_locust_adapter.py','load-testing/d3_e2e_contract.py',
 'load-testing/arrival_models.py','load-testing/scenarios/nhpp.py',
 'load-testing/scenarios/mmpp.py','load-testing/scenarios/pareto.py',
 'load-testing/scenarios/onoff.py',
 'research/r30_physical_qualification/integrated_pipeline.py',
 'research/r30_physical_qualification/r30_remote_backend.py',
 'research/r30_physical_qualification/r30_remote_runner.py',
 'research/r30_physical_qualification/aligned_export.py',
 'research/r30_physical_qualification/full_pod_accounting.py',
 'research/r30_physical_qualification/telemetry_native.py',
 'research/d3/d3_prospective_collection.py']
items=[]
for p in CAMPAIGN.rglob('*'):
 if not p.is_file():continue
 rel=p.relative_to(CAMPAIGN)
 if rel.parts[0] in ('posthoc_export_input','up_posthoc_export_input') or p.name in ('R31_FIRST_HOLD_AUTH.json','R31_FRONTEND_UP_AUTH.json') or '__pycache__' in rel.parts:
  continue
 if p.suffix in ('.pyc',):continue
 items.append(('CAMPAIGN/'+rel.as_posix(),p))
for rel in source_paths:items.append(('SOURCE/'+rel, ROOT / (rel.replace('E24_PHYSICAL_PREFLIGHT_RESULTS/','research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/',1) if rel.startswith('E24_PHYSICAL_PREFLIGHT_RESULTS/') else rel)))
manifest={'schema':'r31-zip-provenance-v1','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'campaign_status':'SAFETY_CENSORED_NO_GO','raw_q_archives_included':False,
 'excluded_runtime_authorization':'Both nonce-bearing runtime authorization files are excluded',
 'files':[]}
for arc,p in sorted(items):
 if not p.is_file():raise FileNotFoundError(p)
 manifest['files'].append({'zip_path':arc,'original_path':str(p.resolve()),'bytes':p.stat().st_size,
  'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
DEST.parent.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(DEST,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for arc,p in sorted(items):z.write(p,arc)
 z.writestr('PROVENANCE.json',json.dumps(manifest,indent=2))
with zipfile.ZipFile(DEST) as z:
 bad=z.testzip()
 assert bad is None,bad
 for row in manifest['files']:
  assert hashlib.sha256(z.read(row['zip_path'])).hexdigest()==row['sha256']
print(json.dumps({'path':str(DEST),'bytes':DEST.stat().st_size,
 'sha256':hashlib.sha256(DEST.read_bytes()).hexdigest(),'files':len(items),'zip_integrity':'PASS'}))
