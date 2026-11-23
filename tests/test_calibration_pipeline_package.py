import hashlib
import json
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))


def test_calibration_package_integrity_and_notebook_mode():
    package = ROOT / "research" / "kaggle_packages" / "thesis_calibration_v1.zip"
    assert package.is_file()
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    assert len(digest) == 64
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("package_manifest.json"))
        assert manifest["schema"] == "thesis-calibration-kaggle-v1"
        assert manifest["fit_population"] == "D1_TRAIN_ONLY"
        assert manifest["sealed_test_accessed"] is False
        assert manifest["model_fitting_performed"] is False
        assert manifest["local_fitting_performed"] is False
        assert set(archive.namelist()) == set(manifest["files_sha256"]) | {"package_manifest.json"}
        for name, expected in manifest["files_sha256"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == expected

    notebook = json.loads(
        (ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb").read_text(encoding="utf-8")
    )
    assert notebook["metadata"]["calibration_only"] is True
    assert notebook["metadata"]["ppo_training_allowed"] is False
    source = "\n".join(
        "".join(cell.get("source", []))
        for cell in notebook["cells"][:3]
    )
    assert "CALIBRATION_ONLY" in source
    assert "from stable_baselines3" not in source
