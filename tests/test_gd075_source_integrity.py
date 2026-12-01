import tempfile
import unittest
import zipfile
from pathlib import Path

from research.ppo105d_v2.simulator_source_integrity import (
    SimulatorSourceError,
    require_one_authoritative_v6,
)


class SimulatorSourceIntegrityTests(unittest.TestCase):
    def test_v6_archive_is_the_only_authoritative_source(self):
        archive = Path(r"C:\Users\pc\Downloads\d1_train_only_v6_replay.zip")
        if not archive.is_file():
            self.skipTest("v6 archive is not mounted")
        with tempfile.TemporaryDirectory(prefix="gd075_v6_") as temp:
            root = Path(temp)
            with zipfile.ZipFile(archive) as source:
                for name in ("package_manifest.json", "modeling-common/request_queue_simulator.py"):
                    target = root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read(name))
            report = require_one_authoritative_v6([root])
            self.assertEqual(report["module_sha256"], "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c")
            self.assertFalse(report["sealed_test_included"])

    def test_conflicting_or_duplicate_roots_fail_closed(self):
        with self.assertRaises(SimulatorSourceError):
            require_one_authoritative_v6([])


if __name__ == "__main__":
    unittest.main()
