import json
from decimal import Decimal
from pathlib import Path
import unittest

from experiments.crossing_flow.pcu import convert, hours, load, unique, validate


class PcuTests(unittest.TestCase):
    def setUp(self):
        self.policy = load(Path(__file__).with_name("pcu.demo.json"))
        self.mapping = load(Path(__file__).with_name("pcu.uvh26.json"))
        validate(self.policy, self.mapping)

    def row(self, i=0, counts=None, **changes):
        if counts is None:
            counts = {"Sedan": 1, "Two-wheeler": 3}
        def time(j):
            return f"2026-12-09T{13+j//4:02}:{j%4*15:02}:00+05:30"
        row = dict(camera_view="A", arm="B", gate_id="in", movement="entry",
                   config_version="v1", bin_start=time(i), bin_end=time(i+1), minutes=15,
                   usable_ms=900000, excluded_ms=0, coverage="complete",
                   proposal_count=sum(counts.values()), raw_classes=json.dumps(counts))
        return convert(dict(row, **changes), self.policy, self.mapping)

    def test_rates_and_peak(self):
        rows = [self.row(i) for i in range(4)] + [self.row(4, {"Truck": 2})]
        self.assertEqual(rows[0]["equivalent_hourly_rate"], 10)
        windows, peaks = hours(rows)
        self.assertEqual([r["pcu"] for r in windows], [10, Decimal("13.5")])
        self.assertEqual(peaks, windows[1:])
        self.assertEqual(hours(rows[:2] + rows[3:]), ([], []))
        self.assertEqual(hours(rows[:3] + [self.row(3, movement="exit")]), ([], []))

    def test_partial_and_unavailable(self):
        partial = self.row(3, usable_ms=899999, excluded_ms=1, coverage="partial")
        self.assertIsNone(partial["interval_pcu"])
        self.assertEqual(hours([self.row(i) for i in range(3)] + [partial]), ([], []))
        absent = self.row(coverage="unavailable", proposal_count="", raw_classes="")
        self.assertIsNone(absent["subtotal"])
        self.assertEqual(self.row(counts={})["interval_pcu"], 0)

    def test_exclusions(self):
        del self.policy["factors"]["car"]
        row = self.row(counts={"unknown": 3, "Sedan": 2, "new": 1, "Truck": 1})
        self.assertEqual((row["excluded"], row["subtotal"]), (6, 3))
        self.assertIsNone(row["interval_pcu"])
        self.assertIsNone(row["equivalent_hourly_rate"])

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            json.loads('{"car":"1","car":"2"}', object_pairs_hook=unique)
        for kwargs in (dict(proposal_count=99), dict(bin_start="2026-12-09T13:01:00+05:30"),
                       dict(counts={"Sedan": -1}), dict(movement="turn")):
            with self.assertRaises(ValueError):
                self.row(**kwargs)
        self.policy["effective_until"] = "2026-12-09"
        with self.assertRaises(ValueError):
            self.row()

    def test_version_change(self):
        old = self.row()
        self.policy["version"] = "2"
        self.policy["factors"]["two_wheeler"] = "0.375"
        self.assertEqual(old["subtotal"], Decimal("2.5"))
        self.assertEqual(self.row()["subtotal"], Decimal("2.125"))
        self.policy["status"] = "approved"
        with self.assertRaises(ValueError):
            validate(self.policy, self.mapping)
