import hashlib
import json
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))


def test_calibration_package_integrity():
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
