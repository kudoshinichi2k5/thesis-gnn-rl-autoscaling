import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research.kaggle_thesis_input import RAW_FILES, prepare_inputs


def _write_fixture_addon(addon_root: Path) -> None:
    campaign_root = (
        addon_root
        / "dataset"
        / "digital-twin-calibration-v2-official-v6-2-rsync"
    )
    executions = []
    hashes = {}
    for index in range(11):
        run_id = f"train-run-{index:02d}"
        scenario = f"scenario-{index:02d}"
        executions.append({
            "cell_id": run_id,
            "scenario": scenario,
            "split": "train",
            "role": "study",
        })
        run_root = campaign_root / run_id
        run_root.mkdir(parents=True, exist_ok=True)
        for name in RAW_FILES:
            path = run_root / name
            if name == "meta.json":
                content = json.dumps({
                    "run_id": run_id,
                    "profiling": {"split": "train", "role": "study"},
                    "scenario": scenario,
                })
            else:
                content = f"fixture:{run_id}:{name}"
            path.write_text(content, encoding="utf-8")
            relative = path.relative_to(addon_root).as_posix()
            hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()

    campaign_root.mkdir(parents=True, exist_ok=True)
    campaign_path = campaign_root / "campaign_order.json"
    campaign_path.write_text(json.dumps({"executions": executions}), encoding="utf-8")
    hashes[campaign_path.relative_to(addon_root).as_posix()] = hashlib.sha256(
        campaign_path.read_bytes()
    ).hexdigest()

    manifest = {
        "schema": "kaggle-thesis-kienle-additions-v2",
        "dataset_policy": {
            "permitted_split": "D1 TRAIN",
            "permitted_role": "study",
            "execution_count": 11,
            "execution_ids": [row["cell_id"] for row in executions],
            "validation_or_test_raw_payloads_included": False,
        },
        "included_raw_files_per_execution": list(RAW_FILES),
        "included_raw_payload_count": 66,
        "frozen_model_checkpoint_included": False,
        "unchanged_base_model_modules_included": False,
        "files_sha256": hashes,
    }
    (addon_root / "package_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )


class KaggleThesisInputTests(unittest.TestCase):
    def test_accepts_extracted_train_additions(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary_root = Path(temporary)
            dataset = temporary_root / "dataset"
            working = temporary_root / "working"
            addon = dataset / "additions"
            addon.mkdir(parents=True)
            working.mkdir()
            _write_fixture_addon(addon)

            paths = prepare_inputs(
                dataset, temporary_root / "unused-model.pt", working,
                require_forecast_inputs=False,
            )

            self.assertEqual(paths["addon_root"], addon.resolve())
            self.assertEqual(paths["campaign_root"].name,
                             "digital-twin-calibration-v2-official-v6-2-rsync")
            self.assertIsNone(paths["checkpoint"])

    def test_extracts_and_verifies_train_additions_zip(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary_root = Path(temporary)
            dataset = temporary_root / "dataset"
            working = temporary_root / "working"
            dataset.mkdir()
            working.mkdir()
            source = temporary_root / "source"
            source.mkdir()
            _write_fixture_addon(source)
            archive_path = dataset / "thesis_kienle_d1_train_additions_v2.zip"
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in source.rglob("*"):
                    if path.is_file():
                        archive.write(path, path.relative_to(source).as_posix())

            paths = prepare_inputs(
                dataset, temporary_root / "unused-model.pt", working,
                require_forecast_inputs=False,
            )

            self.assertTrue((paths["addon_root"] / "package_manifest.json").is_file())
            self.assertEqual(len(list(paths["campaign_root"].glob("*/meta.json"))), 11)

    def test_rejects_missing_hash_binding_for_required_raw_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary_root = Path(temporary)
            dataset = temporary_root / "dataset"
            working = temporary_root / "working"
            addon = dataset / "additions"
            addon.mkdir(parents=True)
            working.mkdir()
            _write_fixture_addon(addon)
            manifest_path = addon / "package_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files_sha256"].pop(
                "dataset/digital-twin-calibration-v2-official-v6-2-rsync/"
                "train-run-00/node_metrics.csv"
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "not hash-bound"):
                prepare_inputs(
                    dataset, temporary_root / "unused-model.pt", working,
                    require_forecast_inputs=False,
                )


if __name__ == "__main__":
    unittest.main()
