import unittest

import numpy as np

from research.train_gatgru_d1_candidates import (
    residual_projection,
    select_inner_validation_run,
    stratified_group_folds,
)


class GatgruCandidateTests(unittest.TestCase):
    def test_group_folds_keep_executions_disjoint_and_complete(self):
        identities = [
            {"run_id": f"{scenario}-{index}", "scenario": scenario}
            for scenario, count in (("nhpp", 4), ("mmpp", 3), ("onoff", 2), ("pareto", 2))
            for index in range(count)
        ]
        folds = stratified_group_folds(identities, fold_count=5)
        flattened = [run_id for fold in folds for run_id in fold]
        self.assertEqual(len(flattened), len(set(flattened)))
        self.assertEqual(set(flattened), {row["run_id"] for row in identities})
        self.assertTrue(all(folds))

    def test_inner_validation_preserves_one_execution_per_workload(self):
        scenarios = {"a": "nhpp", "b": "nhpp", "c": "mmpp", "d": "pareto"}
        selected = select_inner_validation_run(list(scenarios), scenarios, 0)
        remaining = [run_id for run_id in scenarios if run_id != selected]
        self.assertGreaterEqual(
            sum(scenarios[run_id] == scenarios[selected] for run_id in remaining),
            1,
        )

    def test_residual_formula_preserves_raw_forecast_and_projects_nonnegative(self):
        last = np.asarray([[[1.0, 0.02], [0.0, 0.0]]], dtype=np.float32)
        residual = np.asarray(
            [[[[-2.0, -1.0], [1.0, 2.0]], [[0.5, 0.5], [-1.0, -1.0]]]],
            dtype=np.float32,
        )
        raw, projected = residual_projection(last, residual, np.asarray([1.0, 0.01]))
        np.testing.assert_allclose(raw[0, 0, 0], [-1.0, 0.01])
        np.testing.assert_allclose(projected[0, 0, 0], [0.0, 0.01])
        self.assertTrue(np.all(projected >= 0.0))


if __name__ == "__main__":
    unittest.main()
