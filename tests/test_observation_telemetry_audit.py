import pytest

from research.audit_observation_telemetry import read_csv


def test_missing_values_are_not_counted_as_observations():
    rows = read_csv(b"timestamp,service,cpu_cores\n1,frontend,\n2,frontend,0\n",
                    ("timestamp", "service"), ("cpu_cores",))
    assert rows[("1", "frontend")] == {}
    assert rows[("2", "frontend")]["cpu_cores"] == 0


def test_duplicate_or_nonfinite_telemetry_fails():
    with pytest.raises(ValueError, match="duplicate"):
        read_csv(b"timestamp,service,cpu_cores\n1,frontend,1\n1,frontend,2\n",
                 ("timestamp", "service"), ("cpu_cores",))
    with pytest.raises(ValueError, match="invalid telemetry"):
        read_csv(b"timestamp,service,cpu_cores\n1,frontend,NaN\n",
                 ("timestamp", "service"), ("cpu_cores",))
