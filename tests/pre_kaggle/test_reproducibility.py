import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modeling-common"))
import forecast_data as fd


def test_frozen_split_creation_is_reproducible_and_run_disjoint():
    runs = [
        {"key": "%s-%d" % (scenario, index), "scenario": scenario, "meta": {}}
        for scenario in ("nhpp", "mmpp", "onoff", "pareto")
        for index in range(6)
    ]

    first = fd.create_splits(runs, seed=42)
    second = fd.create_splits(runs, seed=42)

    assert first["runs"] == second["runs"]
    assert set(first["runs"]) == {run["key"] for run in runs}
    assert set(first["runs"].values()) == {"train", "val", "test"}
    validated = fd.validate_splits(first, runs)
    assert validated["split_fingerprint"] == fd.split_fingerprint(first)
    assert len(validated["manifest"]) == len(runs)


def test_time_labels_have_nonoverlapping_ordered_boundaries():
    labels = fd.time_labels(
        20, {"train": 0.5, "val": 0.25, "test": 0.25}
    )

    assert labels[:10].tolist() == ["train"] * 10
    assert labels[10:15].tolist() == ["val"] * 5
    assert labels[15:].tolist() == ["test"] * 5
