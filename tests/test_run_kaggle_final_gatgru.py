import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from research.run_kaggle_final_gatgru import _validate_development_folds


def _folds():
    run_ids = [f"run-{index}" for index in range(11)]
    test_groups = [run_ids[:3], run_ids[3:5], run_ids[5:7], run_ids[7:9], run_ids[9:]]
    folds = []
    for test in test_groups:
        outer_train = [run_id for run_id in run_ids if run_id not in test]
        validation = outer_train[0]
        folds.append({
            "outer_test_executions": test,
            "outer_train_executions": outer_train,
            "inner_validation_execution": validation,
            "fit_executions": [
                run_id for run_id in outer_train if run_id != validation
            ],
        })
    return run_ids, folds


class FinalGatgruFoldValidationTests(unittest.TestCase):
    def test_accepts_disjoint_execution_grouped_folds(self):
        run_ids, folds = _folds()
        _validate_development_folds(folds, set(run_ids))

    def test_rejects_repeated_outer_test_execution(self):
        run_ids, folds = _folds()
        folds[-1]["outer_test_executions"][0] = run_ids[0]
        folds[-1]["outer_train_executions"] = [
            run_id for run_id in run_ids
            if run_id not in folds[-1]["outer_test_executions"]
        ]
        validation = folds[-1]["outer_train_executions"][0]
        folds[-1]["inner_validation_execution"] = validation
        folds[-1]["fit_executions"] = [
            run_id for run_id in folds[-1]["outer_train_executions"]
            if run_id != validation
        ]
        with self.assertRaisesRegex(ValueError, "exactly once"):
            _validate_development_folds(folds, set(run_ids))

    def test_rejects_fit_validation_overlap(self):
        run_ids, folds = _folds()
        folds[0]["fit_executions"].append(
            folds[0]["inner_validation_execution"]
        )
        with self.assertRaisesRegex(ValueError, "overlapping or incomplete"):
            _validate_development_folds(folds, set(run_ids))


if __name__ == "__main__":
    unittest.main()
