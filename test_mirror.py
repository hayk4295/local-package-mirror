import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent


class MirrorTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        self.repo = self.home / "repo"
        self.source = self.home / "demo.pkg"
        self.source.write_bytes(b"synthetic package\n")
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def command(self, *args, expected=0):
        call = subprocess.run(
            [sys.executable, str(HERE / "mirror.py"), "--repo", str(self.repo), *map(str, args)],
            check=False, timeout=6, capture_output=True, text=True,
        )
        self.assertEqual(call.returncode, expected, (call.stdout, call.stderr))
        return call

    def add(self, name="chart-helper", version="1.0.0", **kw):
        return self.command("import", name, version, self.source, **kw)

    def test_import_list_verify_and_resolve(self):
        record = json.loads(self.add().stdout)
        self.assertEqual(record["sha256"], self.digest)
        self.assertEqual(json.loads(self.command("list").stdout), [record])
        self.assertIn("Verified 1", self.command("verify").stdout)
        self.assertEqual(Path(self.command("path", "chart-helper", "1.0.0").stdout.strip()).read_bytes(),
                         self.source.read_bytes())

    def test_retry_and_content_deduplication(self):
        self.add()
        self.add()
        self.add("log-helper")
        self.assertEqual(len(json.loads(self.command("list").stdout)), 2)
        self.assertEqual([p.name for p in (self.repo / "objects").iterdir()], [self.digest])

    def test_same_version_cannot_be_replaced(self):
        self.add()
        self.source.write_bytes(b"different")
        self.assertIn("different bytes", self.add(expected=1).stderr)
        self.assertEqual(len(list((self.repo / "objects").iterdir())), 1)
        self.command("verify")

    def test_expected_checksum_mismatch_publishes_nothing(self):
        result = self.command("import", "chart-helper", "1.0", self.source,
                              "--sha256", "0" * 64, expected=1)
        self.assertIn("does not match", result.stderr)
        self.assertEqual(json.loads(self.command("list").stdout), [])
        self.assertFalse(list((self.repo / "objects").iterdir()))

    def test_verify_reports_modified_or_missing_object(self):
        self.add()
        path = self.repo / "objects" / self.digest
        path.write_bytes(b"tampered")
        self.assertIn("integrity", self.command("verify", expected=1).stderr)
        self.assertFalse(self.command("path", "chart-helper", "1.0.0", expected=1).stdout)
        path.unlink()
        self.command("verify", expected=1)

    def test_reject_path_like_name_and_special_input(self):
        self.add("../outside", expected=1)
        self.assertFalse(self.repo.exists())
        fifo = self.home / "not-a-package"
        os.mkfifo(fifo)
        result = self.command("import", "chart-helper", "2", fifo, expected=1)
        self.assertIn("not a regular file", result.stderr)

    def test_invalid_manifest_is_not_used_for_path_resolution(self):
        self.add()
        record = self.repo / "index" / "chart-helper" / "1.0.0.json"
        record.write_text('{"sha256": "../not-an-object"}', encoding="utf-8")
        self.assertIn("invalid manifest", self.command("verify", expected=1).stderr)


if __name__ == "__main__":
    unittest.main()
