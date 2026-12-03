import difflib
import hashlib
import json
import pathlib
import zipfile

here = pathlib.Path(__file__).resolve().parent
original = pathlib.Path.home() / "Downloads" / "R35_LIFECYCLE_OFFLINE_READINESS.zip"
audit = pathlib.Path.home() / "Downloads" / "R35_3_MEASUREMENT_TRIAGE.zip"
output = pathlib.Path.home() / "Downloads" / "R35_LIFECYCLE_REDUCER_FIX.zip"
names = ["passive_lifecycle.py", "test_passive_lifecycle.py", "REDUCER_FIX_TEST_LOG.txt", "RESIDUAL_BLOCKERS.md"]
sha = lambda data: hashlib.sha256(data).hexdigest()
with zipfile.ZipFile(original) as z:
    before = {n: z.read(n).decode("utf-8") for n in names[:2]}
diff = "".join(difflib.unified_diff(before["passive_lifecycle.py"].splitlines(True),
                                    (here / names[0]).read_text(encoding="utf-8").splitlines(True),
                                    fromfile="R35-B3/passive_lifecycle.py", tofile="R35-3/passive_lifecycle.py"))
diff += "".join(difflib.unified_diff(before["test_passive_lifecycle.py"].splitlines(True),
                                     (here / names[1]).read_text(encoding="utf-8").splitlines(True),
                                     fromfile="R35-B3/test_passive_lifecycle.py", tofile="R35-3/test_passive_lifecycle.py"))
provenance = {"status": "NO-GO", "base_zip_sha256": sha(original.read_bytes()),
              "audit_zip_sha256": sha(audit.read_bytes()),
              "files": {n: {"sha256": sha((here / n).read_bytes()), "bytes": (here / n).stat().st_size} for n in names},
              "command": "PYTHONPATH=<repo>;<repo>/research/r30_physical_qualification;<repo>/load-testing python -m unittest research.r35_lifecycle_offline_readiness.test_passive_lifecycle research.r30_physical_qualification.test_workload_measurement_contract research.r30_physical_qualification.test_integrated_pipeline -q",
              "live_queries": 0, "workloads": 0}
with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
    for n in names:
        z.write(here / n, n)
    z.writestr("SOURCE_DIFF.patch", diff)
    z.writestr("PROVENANCE.json", json.dumps(provenance, indent=2) + "\n")
with zipfile.ZipFile(output) as z:
    assert z.testzip() is None
print(output, output.stat().st_size, sha(output.read_bytes()))
