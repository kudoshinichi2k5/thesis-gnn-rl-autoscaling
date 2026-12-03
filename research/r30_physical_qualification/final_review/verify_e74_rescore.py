"""Check supplied fixed-trajectory rescore algebra and nonsealed E74 custody."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
sys.path.insert(0, str(R30))
from full_pod_accounting import fixed_trajectory_full_pod_cost

REVIEW = Path(r"C:\Users\pc\Downloads\R30_Q_FINAL_REVIEW.zip")
E74 = Path(r"D:\School\HK7\E74_ANALYSIS_20261130\E74_FULL_RESEARCH_ANALYSIS_EVIDENCE.zip")
PANEL = {"Known": "comparison_episodes.csv", "Robust": "robustness_episodes.csv",
         "Synthetic": "synthetic_development_episodes.csv", "E71": "e71_fresh_episodes.csv"}
ARM = {"PREDICTIVE": "E74_PREDICTIVE", "PERSISTENCE": "E74_PERSISTENCE",
       "REACTIVE": "E74_REACTIVE"}


def rows(z, name): return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))
def key(r): return tuple(r[k] for k in ("seed", "family", "trace_id", "initial_mode", "scenario", "split"))


with zipfile.ZipFile(REVIEW) as z:
    supplied = rows(z, "e74_fullpod_rescore.csv")
source_index = {}
with zipfile.ZipFile(E74) as z:
    for seed in (2026, 2027, 2028):
        for arm, dirname in ARM.items():
            for panel, file in PANEL.items():
                name = ("E74_FULL_RESEARCH_ANALYSIS_EVIDENCE/02_original_e74_evidence/"
                        f"{seed}_{dirname}/{file}")
                for r in rows(z, name):
                    k = (panel, arm, *key(r))
                    if k in source_index: raise RuntimeError("duplicate E74 source key")
                    source_index[k] = r
maximum = {"cost": 0.0, "resource_reward": 0.0, "return": 0.0,
           "source_episode_return": 0.0, "source_cost": 0.0, "source_physical_seconds": 0.0}
source_checked = 0
for row in supplied:
    app_cost = float(row["cpu_request_core_seconds"])
    replica_seconds = float(row["physical_replica_seconds"])
    full = fixed_trajectory_full_pod_cost(app_cost, replica_seconds, .1)
    rnew = -.2 * (full / 30 - 60 * 2.62) / 2.62
    ret = float(row["episode_return"]) - float(row["r_resource"]) + rnew
    maximum["cost"] = max(maximum["cost"], abs(full - float(row["full_pod_cost_assuming_100m"])))
    maximum["resource_reward"] = max(maximum["resource_reward"], abs(rnew - float(row["full_pod_resource_reward"])))
    maximum["return"] = max(maximum["return"], abs(ret - float(row["full_pod_counterfactual_return"])))
    if row["panel"] in PANEL:
        source = source_index.get((row["panel"], row["arm"], *key(row)))
        if source is None: raise RuntimeError("review row has no original E74 source")
        source_checked += 1
        for metric, field in (("source_episode_return", "episode_return"),
                              ("source_cost", "cpu_request_core_seconds"),
                              ("source_physical_seconds", "physical_replica_seconds")):
            maximum[metric] = max(maximum[metric], abs(float(row[field]) - float(source[field])))
if any(value > 1e-8 for value in maximum.values()): raise RuntimeError("rescore or source mismatch")
summary = {"review_zip_sha256": hashlib.sha256(REVIEW.read_bytes()).hexdigest(),
           "e74_archive_sha256": hashlib.sha256(E74.read_bytes()).hexdigest(),
           "rows": len(supplied), "nonsealed_source_rows_checked": source_checked,
           "E72_rows_source_opened": 0, "max_absolute_residual": maximum,
           "claim": "fixed trajectory accounting counterfactual only; no dynamics or policy evaluation"}
(HERE / "e74_rescore_verification.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary))
