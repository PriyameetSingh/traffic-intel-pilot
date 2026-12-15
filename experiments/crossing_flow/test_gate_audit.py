import unittest

from experiments.crossing_flow.gate_audit import inspect_pairs, iou


class GateAuditTests(unittest.TestCase):
    def test_intersection_over_union(self):
        self.assertEqual(iou([0, 0, 3, 3], [3, 3, 4, 4]), 0)
        self.assertEqual(iou([0, 0, 2, 2], [0, 0, 1, 2]), 0.5)
        self.assertEqual(iou([0, 0, 0, 0], [0, 0, 0, 0]), 0)

    def test_requires_sustained_shared_observations(self):
        events = [dict(event_id=i, tid=i, track_key=i, movement="exit", crossing_px=[i, 5],
                       ts="2026-12-09T13:00:01+05:30", camera_view="BOX2", segment_path="a",
                       media_time_seconds=1) for i in (1, 2)]
        for n, distance, expected in [(2, 0, False), (3, 0, True), (4, 8, False)]:
            rows = [dict(tid=i, ts=t, bbox=[i * distance, 0, i * distance + 10, 10])
                    for i in (1, 2) for t in range(n)]
            pair, = inspect_pairs(events, rows)
            self.assertEqual(pair["shared_frames"], n)
            self.assertEqual(pair["strong_overlap"], expected)
