"""Portable release checks for the collector and the unpacked extension."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import collect


ROOT = Path(__file__).resolve().parents[1]


class PreviewTests(unittest.TestCase):
    def test_valid_backup_timestamp_is_reported_and_invalid_values_are_omitted(self):
        with TemporaryDirectory() as directory:
            timestamp = Path(directory) / "last-backup"
            config = {"datastore": directory, "shards": {}, "backupTimestampFile": str(timestamp)}
            with (patch.object(collect.time, "time", return_value=1_700_000_000),
                  patch.object(collect, "capacity", return_value={"usedBytes": 1, "totalBytes": 2})):
                timestamp.write_text("1699999999\n")
                self.assertEqual(collect.measure(config)[0]["lastBackupAt"], 1_699_999_999)
                for invalid in ("0", "invalid", "1700000001", "1699999999000"):
                    with self.subTest(timestamp=invalid):
                        timestamp.write_text(invalid)
                        self.assertNotIn("lastBackupAt", collect.measure(config)[0])

    def test_configuration_is_local_and_rejects_non_origin_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(ROOT / "configure.py", root / "configure.py")
            shutil.copytree(ROOT / "extension", root / "extension")
            command = [sys.executable, "-B", str(root / "configure.py")]
            manifest = root / "extension/manifest.json"
            settings = root / "extension/settings.js"
            subprocess.run(command + ["https://AMP.example.org:8443"], check=True, capture_output=True, timeout=5)
            self.assertEqual(json.loads(manifest.read_text())["host_permissions"], ["https://amp.example.org/*"])
            self.assertIn('"https://amp.example.org:8443"', settings.read_text())
            before = manifest.read_bytes(), settings.read_bytes()
            for bad in ("http://amp.example.org", "https://amp.example.org/path", "https://amp.example.org:bad"):
                with self.subTest(origin=bad):
                    result = subprocess.run(command + [bad], capture_output=True, timeout=5)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual((manifest.read_bytes(), settings.read_bytes()), before)


if __name__ == "__main__":
    unittest.main()
