from pathlib import Path
import json
import os
import shutil
import tempfile
import unittest
from zipfile import ZipFile

from handoff import handoff


ROOT = Path(__file__).parent


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "source"
        shutil.copytree(ROOT / "examples", self.src)
        self.dest = self.base / "approved"
        self.dest.mkdir()
        self.batch = self.dest / "sample"

    def publish(self):
        return handoff(self.src, self.dest, "sample", publish=True)

    def edit(self, **fields):
        path = self.src / "batch.json"
        plan = json.loads(path.read_bytes())
        plan["documents"][0].update(fields)
        path.write_text(json.dumps(plan), encoding="utf-8")

    def test_publish_verify_repeat(self):
        (self.src / "extra.txt").write_bytes(b"excluded")
        result = self.publish()
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["counts"], {"documents": 3, "sections": 2, "attachment_files": 1,
                                          "attachment_references": 2, "confirmed": 1,
                                          "pending": 1, "ambiguous": 1})
        with ZipFile(self.batch / "backup.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), sorted([
                "batch.json", "index.html", "files/rain.txt", "files/shade.txt",
                "files/shelf.txt", "files/weekly.csv"]))
            self.assertEqual(archive.read("files/rain.txt"), (self.src / "rain.txt").read_bytes())
        self.assertEqual(self.publish()["status"], "verified")
        self.assertEqual(handoff(self.src, self.dest, "sample")["status"], "verified")

    def test_scope_and_traversal(self):
        for label in ("../escape", "con", "a/b", "", "A"):
            with self.assertRaises(ValueError):
                handoff(self.src, self.dest, label, publish=True)
        with self.assertRaises(ValueError):
            handoff(self.src, self.base, "sample", publish=True)
        self.edit(file="../escape.txt")
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(self.batch.exists())

    def test_bad_review_or_duplicate_document(self):
        self.edit(review="invented")
        with self.assertRaises(ValueError):
            self.publish()
        self.edit(review="pending", file="shade.txt")
        with self.assertRaises(ValueError):
            self.publish()

    def test_escaped_titles(self):
        self.edit(title="<script>example</script>")
        self.publish()
        html = (self.batch / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_source_change_never_overwrites(self):
        self.publish()
        original = (self.batch / "files/rain.txt").read_bytes()
        (self.src / "rain.txt").write_bytes(b"revised")
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual((self.batch / "files/rain.txt").read_bytes(), original)

    def test_tampered_archive_receipt_or_file(self):
        self.publish()
        for name in ("backup.zip", "receipt.json", "files/weekly.csv", "index.html"):
            path = self.batch / name
            before = path.read_bytes()
            path.write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
            with self.subTest(name=name), self.assertRaises(ValueError):
                handoff(self.src, self.dest, "sample")
            path.write_bytes(before)

    def test_unexpected_output_member(self):
        self.publish()
        (self.batch / "files/unplanned.txt").write_bytes(b"extra")
        with self.assertRaises(ValueError):
            self.publish()

    def test_linked_input_is_rejected(self):
        try:
            os.link(self.src / "rain.txt", self.base / "alias.txt")
        except OSError:
            self.skipTest("hard links unavailable on this filesystem")
        with self.assertRaises(ValueError):
            self.publish()


if __name__ == "__main__":
    unittest.main()
