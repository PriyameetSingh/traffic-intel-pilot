import unittest

from experiments.crossing_flow.allenganj_review import START
from experiments.crossing_flow.source_review import eligible_millis, minute_index, source_schedule
from experiments.junction_eval.review_window import local_time


def interval(left, right, path="source.ts", anchor=START - 20_000):
    return {"start": local_time(START + left), "end": local_time(START + right),
            "segment_path": path, "media_start_s": (START + left - anchor) / 1000,
            "media_end_s": (START + right - anchor) / 1000}


class SourceReviewTests(unittest.TestCase):
    def test_source_boundary_and_quarter_split(self):
        queue = [interval(0, 59_900), interval(59_900, 60_100, path=""),
                 interval(60_100, 900_000), interval(900_000, 960_000)]
        spans = source_schedule(queue)["source.ts"]
        self.assertEqual(minute_index(20_000, spans), (0, START))
        self.assertIsNone(minute_index(79_900, spans))
        self.assertIsNone(minute_index(80_000, spans))
        self.assertEqual(minute_index(80_100, spans), (1, START + 60_100))
        self.assertEqual(minute_index(920_000, spans), (15, START + 900_000))
        self.assertIsNone(minute_index(980_000, spans))
        self.assertEqual(eligible_millis(queue, START, START + 60_000), 59_900)
        self.assertEqual(eligible_millis(queue, START + 60_000, START + 120_000), 59_900)

    def test_inconsistent_source_time_fails(self):
        with self.assertRaisesRegex(ValueError, "Multiple clock anchors"):
            source_schedule([interval(0, 1_000), interval(1_000, 2_000, anchor=START)])
        row = interval(0, 1_000)
        row["media_end_s"] += 0.1
        with self.assertRaisesRegex(ValueError, "Inconsistent media interval"):
            source_schedule([row])
