import csv
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))

from shared_feature_contract import (  # noqa: E402
    D1_CPU_RATE_WINDOW_SEC,
    EDGE_FEATURES,
    NODE_FEATURES,
    TARGETS,
    SharedFeatureAdapter,
    SharedFeatureContractError,
    compare_demand_sources,
    rps_in_delta,
)


SERVICES = ("frontend", "cartservice")
EDGES = (("frontend", "cartservice"),)


def _snapshot(time, ready=1, desired=3, cpu=0.0):
    return {
        "time": time,
        "services": {
            service: {"ready": ready, "desired": desired, "cpu_core_seconds": cpu}
            for service in SERVICES
        },
    }


class SharedFeatureContractTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SharedFeatureAdapter(SERVICES, EDGES)

    def test_simulator_uses_exogenous_arrivals_cpu_and_available_replicas(self):
        previous = _snapshot(0.0, ready=2, desired=4, cpu=1.0)
        current = _snapshot(10.0, ready=1, desired=4, cpu=8.0)
        x, demand_target, cpu_target = self.adapter.from_simulator_snapshots(
            previous, current, previous_arrivals=10,
            current_arrivals=20,
            cpu_window_previous=_snapshot(-30.0, ready=2, desired=4, cpu=0.0),
        )
        self.assertEqual(x.shape, (2, 3))
        self.assertEqual(demand_target.shape, (1,))
        self.assertEqual(cpu_target.shape, (2, 1))
        np.testing.assert_allclose(x[:, 0], 1.0)  # exogenous arrivals/s, not service RPS
        np.testing.assert_allclose(x[:, 1], 0.2)  # 2 core-seconds / 10 sec
        np.testing.assert_allclose(x[:, 2], 1.0)  # available, not desired
        np.testing.assert_allclose(demand_target, [1.0])
        np.testing.assert_allclose(cpu_target[:, 0], x[:, 1])

    def test_d1_csv_alignment_uses_arrival_events_and_prometheus_40_second_cpu(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            client = directory / "arrival_trace.csv"
            node = directory / "node_metrics.csv"
            with client.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["t", "kind"])
                writer.writeheader()
                writer.writerows([{"t": "100.1", "kind": "session"},
                                  {"t": "109.9", "kind": "session"},
                                  {"t": "110.1", "kind": "session"}])
            with node.open("w", newline="", encoding="utf-8") as handle:
                fields = ["timestamp", "service", "cpu_cores", "replicas", "replicas_desired"]
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                for timestamp, cpu, replicas in ((100, 0.2, 2), (110, 0.4, 1)):
                    for service in SERVICES:
                        writer.writerow({"timestamp": timestamp, "service": service,
                                         "cpu_cores": cpu, "replicas": replicas,
                                         "replicas_desired": 9})
            timestamps, x, demand_target, cpu_target = self.adapter.from_d1_train_csv(
                client, node, observation_start=110, observation_end=120,
                cpu_rate_window_sec=D1_CPU_RATE_WINDOW_SEC,
            )
            np.testing.assert_array_equal(timestamps, [110.0])
            np.testing.assert_allclose(x[:, :, 0], [[0.2, 0.2]])
            np.testing.assert_allclose(x[:, :, 1], [[0.4, 0.4]])
            np.testing.assert_allclose(x[:, :, 2], [[1, 1]])
            self.assertEqual(demand_target.shape, (1, 1))
            self.assertEqual(cpu_target.shape, (1, 2, 1))
            np.testing.assert_allclose(demand_target[:, 0], x[:, 0, 0])
            np.testing.assert_allclose(cpu_target[:, :, 0], x[:, :, 1])

    def test_future_external_arrival_is_not_in_causal_bin(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            client = directory / "arrival_trace.csv"
            node = directory / "node_metrics.csv"
            client.write_text("t,kind\n100.1,session\n110.1,session\n", encoding="utf-8")
            rows = ["timestamp,service,cpu_cores,replicas\n"]
            rows.extend(f"{timestamp},{service},0.1,1\n"
                        for timestamp in (100, 110) for service in SERVICES)
            node.write_text("".join(rows), encoding="utf-8")
            _, x, _, _ = self.adapter.from_d1_train_csv(
                client, node, observation_start=110, observation_end=120,
            )
            self.assertAlmostEqual(float(x[0, 0, 0]), 0.1, places=6)

    def test_bad_order_startup_and_missing_measurements_fail(self):
        with self.assertRaisesRegex(SharedFeatureContractError, "node feature order"):
            self.adapter.validate_order(node_features=NODE_FEATURES[::-1])
        with self.assertRaisesRegex(SharedFeatureContractError, "available replicas"):
            self.adapter.from_simulator_snapshots(
                _snapshot(0.0, ready=-1), _snapshot(10.0, ready=-1),
                previous_arrivals=0, current_arrivals=1,
                cpu_window_previous=_snapshot(-30.0, ready=0),
            )
        with self.assertRaisesRegex(SharedFeatureContractError, "CPU counter decreased"):
            self.adapter.from_simulator_snapshots(
                _snapshot(0.0, cpu=2.0), _snapshot(10.0, cpu=1.0),
                previous_arrivals=0, current_arrivals=1,
                cpu_window_previous=_snapshot(-30.0, cpu=3.0),
            )

    def test_target_and_edge_contract_are_explicit(self):
        self.assertEqual(NODE_FEATURES, ("exogenous_arrival_rps", "cpu_cores", "replicas"))
        self.assertEqual(TARGETS, ("exogenous_arrival_rps", "cpu_cores"))
        self.assertEqual(EDGE_FEATURES, ())

    def test_rps_in_delta_is_signed_difference(self):
        self.assertEqual(rps_in_delta(3.5, 2.0), 1.5)
        self.assertEqual(rps_in_delta(1.0, 2.0), -1.0)

    def test_d1_provenance_separates_exogenous_arrivals_from_operations(self):
        run = (Path(__file__).parents[1] /
               "dataset/digital-twin-calibration-v2-official-v6-2-rsync/294e916740b8975d3498")
        if not (run / "arrival_trace.csv").is_file():
            self.skipTest("D1 TRAIN representative is not mounted")
        result = compare_demand_sources(run / "arrival_trace.csv", run / "client_requests.csv")
        self.assertFalse(result["same_causal_demand_process"])
        self.assertTrue(result["arrival_trace_is_exogenous"])
        self.assertTrue(result["client_operation_starts_response_dependent"])
        self.assertGreater(result["client_operation_starts"], result["arrival_trace_events"])
        _, features, global_targets, cpu_targets = self.adapter.from_d1_train_csv(
            run / "arrival_trace.csv", run / "node_metrics.csv",
        )
        self.assertEqual(features.shape, (210, 2, 3))
        self.assertEqual(global_targets.shape, (210, 1))
        self.assertEqual(cpu_targets.shape, (210, 2, 1))
        self.assertAlmostEqual(float(global_targets[0, 0]), 2.2, places=5)

    def test_cpu_window_must_be_40_seconds_not_10(self):
        with self.assertRaisesRegex(SharedFeatureContractError, "40-second CPU"):
            self.adapter.from_simulator_snapshots(
                _snapshot(0.0, cpu=1.0), _snapshot(10.0, cpu=2.0),
                previous_arrivals=0, current_arrivals=1,
            )
        with self.assertRaisesRegex(SharedFeatureContractError, "CPU baseline must be 40"):
            self.adapter.from_simulator_snapshots(
                _snapshot(0.0, cpu=1.0), _snapshot(10.0, cpu=2.0),
                previous_arrivals=0, current_arrivals=1,
                cpu_window_previous=_snapshot(-20.0, cpu=0.0),
            )

    def test_zero_ready_is_a_real_startup_state(self):
        x, _, _ = self.adapter.from_simulator_snapshots(
            _snapshot(0.0, ready=0, cpu=2.0),
            _snapshot(10.0, ready=0, cpu=3.0),
            previous_arrivals=0, current_arrivals=2,
            cpu_window_previous=_snapshot(-30.0, ready=0, cpu=1.0),
        )
        np.testing.assert_allclose(x[:, 2], 0.0)

    def test_same_tick_future_load_is_not_used(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            client = directory / "arrival_trace.csv"
            node = directory / "node_metrics.csv"
            client.write_text("t,kind\n100.1,session\n109.9,session\n110.1,session\n", encoding="utf-8")
            node.write_text(
                "timestamp,service,cpu_cores,replicas\n" + "".join(
                    f"{timestamp},{service},0.1,1\n"
                    for timestamp in (100, 110, 120) for service in SERVICES
                ), encoding="utf-8"
            )
            timestamps, x, _, _ = self.adapter.from_d1_train_csv(
                client, node, observation_start=110, observation_end=130,
            )
            np.testing.assert_array_equal(timestamps, [110.0, 120.0])
            np.testing.assert_allclose(x[:, 0, 0], [0.2, 0.1])

    def test_d1_elapsed_arrivals_use_authoritative_meta_start(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            trace, node = directory / "arrival_trace.csv", directory / "node_metrics.csv"
            start = 1794210117
            (directory / "meta.json").write_text(
                json.dumps({"start": start, "wall_start": start}), encoding="utf-8"
            )
            trace.write_text("t,kind\n0.5,session\n2.0,session\n8.0,session\n", encoding="utf-8")
            node.write_text(
                "timestamp,service,cpu_cores,replicas\n" + "".join(
                    f"{timestamp},{service},0.1,1\n"
                    for timestamp in (1794210110, 1794210120, 1794210130)
                    for service in SERVICES
                ), encoding="utf-8"
            )
            timestamps, features, demand, cpu = self.adapter.from_d1_train_csv(
                trace, node, observation_start=1794210120, observation_end=1794210140,
            )
            np.testing.assert_array_equal(timestamps, [1794210120, 1794210130])
            np.testing.assert_allclose(demand[:, 0], [0.2, 0.1])
            np.testing.assert_allclose(features[:, 0, 0], [0.2, 0.1])
            self.assertEqual(cpu.shape, (2, 2, 1))

    def test_elapsed_arrivals_without_provenance_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            trace, node = directory / "arrival_trace.csv", directory / "node_metrics.csv"
            trace.write_text("t,kind\n0.5,session\n", encoding="utf-8")
            node.write_text(
                "timestamp,service,cpu_cores,replicas\n" + "".join(
                    f"{timestamp},{service},0.1,1\n"
                    for timestamp in (1794210110, 1794210120)
                    for service in SERVICES
                ), encoding="utf-8"
            )
            with self.assertRaisesRegex(SharedFeatureContractError, "meta.json:start"):
                self.adapter.from_d1_train_csv(trace, node)

    def test_explicit_epoch_origin_is_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            trace, node = directory / "arrival_trace.csv", directory / "node_metrics.csv"
            trace.write_text("t,kind\n0.5,session\n", encoding="utf-8")
            node.write_text(
                "timestamp,service,cpu_cores,replicas\n" + "".join(
                    f"{timestamp},{service},0.1,1\n"
                    for timestamp in (1794210110, 1794210120)
                    for service in SERVICES
                ), encoding="utf-8"
            )
            _, _, demand, _ = self.adapter.from_d1_train_csv(
                trace, node, trace_epoch_origin=1794210117,
            )
            np.testing.assert_allclose(demand[:, 0], [0.1])

    def test_rejects_observation_without_full_preceding_bin(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            client = directory / "arrival_trace.csv"
            node = directory / "node_metrics.csv"
            client.write_text("t,kind\n100.1,session\n", encoding="utf-8")
            node.write_text(
                "timestamp,service,cpu_cores,replicas\n" + "".join(
                    f"{timestamp},{service},0.1,1\n"
                    for timestamp in (100, 110) for service in SERVICES
                ), encoding="utf-8"
            )
            with self.assertRaisesRegex(SharedFeatureContractError, "full preceding"):
                self.adapter.from_d1_train_csv(
                    client, node, observation_start=100, observation_end=110,
                )


if __name__ == "__main__":
    unittest.main()
