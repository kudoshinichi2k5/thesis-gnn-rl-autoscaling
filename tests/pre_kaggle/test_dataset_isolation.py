import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modeling-common"))
import forecast_data as fd


def _run(key, value):
    features = np.zeros((8, len(fd.SERVICES), len(fd.NF)), dtype=np.float32)
    features[:, :, fd.NF.index("rps_in")] = value
    features[:, :, fd.NF.index("cpu_cores")] = value + 1
    return {
        "key": key,
        "scenario": "nhpp",
        "meta": {},
        "X": features,
        "E": np.zeros((8, len(fd.STATIC_EDGES), len(fd.EF)), dtype=np.float32),
        "G": np.zeros((8, len(fd.GF)), dtype=np.float32),
    }


def test_scaler_fit_excludes_validation_outlier():
    runs = [_run("train", 2.0), _run("validation", 10000.0)]
    splits = {"runs": {"train": "train", "validation": "val"}, "frac": None}

    scalers = fd.fit_scalers(runs, splits, ["rps_in", "cpu_cores"])

    assert scalers["node"]["clip"] == [2.0, 3.0]
    assert scalers["target"]["clip"] == [2.0, 3.0]


def test_time_split_windows_never_cross_split_boundary():
    run = _run("run", 1.0)
    run["X"][:, :, fd.NF.index("rps_in")] = np.arange(8)[:, None]
    splits = {
        "runs": {"run": "time"},
        "frac": {"train": 0.5, "val": 0.25, "test": 0.25},
    }

    train = fd.make_windows(
        [run], splits, "train", 1, 1, ["rps_in", "cpu_cores"]
    )
    validation = fd.make_windows(
        [run], splits, "val", 1, 1, ["rps_in", "cpu_cores"]
    )

    assert train["info"][:, 2].tolist() == [1, 2, 3]
    assert validation["info"][:, 2].tolist() == [5]
