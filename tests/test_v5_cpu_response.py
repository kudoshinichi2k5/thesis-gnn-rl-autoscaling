import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v5_cpu_response", ROOT / "research" / "analyze_v5_cpu_response.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_real_v5_matched_windows_and_population():
    result = module.analyze(ROOT / "dataset" / "continuous-intervention-v1" /
                            "frontend-pilot-20261120-r3.zip")
    assert result["independent_trace_groups"] == 1
    for arm in result["arms"].values():
        assert arm["frontend_counter_containers"] == ["server"]
        assert len(arm["windows"]) == 7
        assert all(row["inventory_bracketed_and_stable"] for row in arm["windows"])
    comparison = result["comparisons"]["post_hold2_vs_up2"]
    assert comparison["matched_windows"] == 5
    for pair in comparison["pairs"]:
        assert pair["difference_cpu"] == pytest.approx(pair["right_cpu"] - pair["left_cpu"])
    hold1 = result["arms"]["HOLD_1"]["windows"][2:]
    hold2 = result["arms"]["HOLD_2"]["windows"][2:]
    assert sum(row["scheduled_sessions"] for row in hold1) == 207
    assert [row["scheduled_sessions"] for row in hold1] == [row["scheduled_sessions"] for row in hold2]
    assert sum(row["operation_starts"] for row in hold1) == 1173
    for window in result["arms"]["DOWN_2_TO_1"]["windows"][2:]:
        counters = window["raw_frontend_counter_coverage"].values()
        assert len(counters) == 2
        assert sorted(row["samples"] for row in counters) == [3, 3]
        assert sum(row["counter_delta_seconds"] == 0 for row in counters) == 1


def test_rejects_an_unapproved_archive(tmp_path):
    archive = tmp_path / "input.zip"
    archive.write_bytes(b"not the authorized archive")
    with pytest.raises(ValueError, match="unapproved"):
        module.analyze(archive)
