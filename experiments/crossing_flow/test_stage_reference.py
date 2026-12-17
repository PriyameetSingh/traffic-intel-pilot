import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from .stage_reference import VIEWS, stage, template


class ReferenceTests(unittest.TestCase):
    def test_frozen_queues(self):
        for view in VIEWS:
            path, hashes = template(view)
            self.assertEqual(len(hashes), 7)
            with path.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 18)
            self.assertEqual(sum(r["review_state"] == "pending" for r in rows), 12)
            cursor = datetime.fromisoformat("2026-12-09T13:00:00+05:30")
            for row in rows:
                self.assertEqual(datetime.fromisoformat(row["start"]), cursor)
                cursor = datetime.fromisoformat(row["end"])
                self.assertGreater(cursor, datetime.fromisoformat(row["start"]))
            self.assertEqual(cursor, datetime.fromisoformat("2026-12-09T13:30:00+05:30"))

    def test_wrong_source_does_not_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / next(iter(template("BOX2")[1]))
            first.parent.mkdir(parents=True)
            first.write_bytes(b"wrong footage")
            with self.assertRaisesRegex(ValueError, "differs"):
                stage(root, "BOX2", root / "queue")
            self.assertFalse((root / "queue").exists())
