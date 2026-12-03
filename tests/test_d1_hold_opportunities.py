import pandas as pd

from research.analyze_d1_hold_opportunities import find_opportunities


def test_scheduled_hold_is_found_only_for_same_trace_and_full_before_vector():
    rows = pd.DataFrame([
        {"execution_id": "treatment", "role": "study", "split": "train", "workload_trace_group": "x"},
        {"execution_id": "hold", "role": "study", "split": "train", "workload_trace_group": "x"},
        {"execution_id": "other_trace", "role": "study", "split": "train", "workload_trace_group": "y"},
        {"execution_id": "other_background", "role": "study", "split": "train", "workload_trace_group": "x"},
    ])
    def meta(background, schedule):
        return {"profiling": {"replicas": {"frontend": 1, "other": background}},
                "replica_schedule": schedule}
    metadata = {
        "treatment": meta(1, [{"at_sec": 300, "replicas": {"frontend": 2, "other": 1}}]),
        "hold": meta(1, []),
        "other_trace": meta(1, []),
        "other_background": meta(2, []),
    }
    found = find_opportunities(rows, metadata)
    assert len(found) == 1
    assert found[0]["treatment_execution"] == "treatment"
    assert found[0]["hold_execution"] == "hold"
    assert found[0]["status"] == "PLANNED_CANDIDATE_ONLY"
