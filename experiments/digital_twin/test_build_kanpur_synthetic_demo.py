import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from experiments.digital_twin import build_kanpur_synthetic_demo as demo


class SyntheticDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = demo.build()

    def test_registry_order_mapping_and_replay_links(self):
        sites = self.payload["sites"]
        self.assertEqual(len(sites), 131)
        self.assertEqual([row["index"] for row in sites], list(range(1, 132)))
        self.assertEqual([row["id"] for row in sites], [f"kanpur-{i:03d}" for i in range(1, 132)])
        self.assertEqual(self.payload["mapped_sites"], 129)
        self.assertEqual(self.payload["unmapped_sites"], 2)
        self.assertEqual([(row["name"], row["lat"], row["lon"]) for row in sites[-2:]], [
            ("BARADEVI", None, None), ("GAUSHALA PRATHAM", None, None)])
        self.assertTrue(all(row["lat"] is not None and row["lon"] is not None for row in sites[:-2]))
        self.assertEqual(sites[1]["observed_replay"], "allenganj")
        self.assertEqual(sites[50]["observed_replay"], "iitk-gate")
        self.assertEqual(sum(row["observed_replay"] is not None for row in sites), 2)
        self.assertNotIn("\u200e", json.dumps(sites))

    def test_deterministic_site_parameters_and_ranges(self):
        self.assertEqual(demo.build(), self.payload)
        for row in self.payload["sites"]:
            site_id = row["id"]
            self.assertEqual(row["synthetic_volume_per_hour"], 700 + demo.fnv1a(site_id) % 1601)
            self.assertGreaterEqual(row["synthetic_volume_per_hour"], 700)
            self.assertLessEqual(row["synthetic_volume_per_hour"], 2300)
            self.assertGreaterEqual(row["peak_offset_minutes"], -45)
            self.assertLessEqual(row["peak_offset_minutes"], 45)
            self.assertGreaterEqual(row["phase"], 0)
            self.assertLess(row["phase"], 1)
            self.assertEqual(row["assumed_capacity_per_hour"], 2400)

    def test_exact_source_set_hashes_and_final_sample_mix(self):
        self.assertEqual(tuple(row["path"] for row in self.payload["sources"]), tuple(path.as_posix() for path in demo.RUN_PATHS))
        expected = Counter()
        total_duration = 0
        for source in self.payload["sources"]:
            path = demo.ROOT / source["path"]
            self.assertEqual(source["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            run = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(source["tracks"], len(run["tracks"]))
            self.assertEqual(source["duration_ms"], run["duration_ms"])
            total_duration += run["duration_ms"]
            for track in run["tracks"]:
                expected[demo.RAW_TO_GROUP[run["classes"][track["samples"][-1][6]]]] += 1
        total = sum(expected.values())
        self.assertEqual(total, 2890)
        self.assertEqual(total_duration, 1201767)
        actual = {row["id"]: row["share"] for row in self.payload["class_mix"]}
        self.assertEqual(set(actual), set(demo.RAW_TO_GROUP.values()))
        self.assertEqual(sum(actual.values()), 1.0)
        for group, share in actual.items():
            self.assertAlmostEqual(share, expected[group] / total, places=12)

    def test_coordinate_pair_and_ordinal_validation(self):
        cases = [
            "index,name,lat,lon\n2,BARADEVI,,\n",
            "index,name,lat,lon\n1,BARADEVI,26.4,\n",
        ]
        for content in cases:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as directory:
                path = Path(directory, "sites.csv")
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    demo.load_sites(path)


if __name__ == "__main__":
    unittest.main()
