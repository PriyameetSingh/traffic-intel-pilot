import unittest

from experiments.crossing_flow.allenganj_review import START, local_time
from experiments.crossing_flow.refine_counts import direction_check, suppress


def event(key, frames, label="Sedan"):
    return {"event_id": key, "class": label, "class_vote": {
        "eligible_frames": frames, "winner_weight": frames * 0.9}}


def pair(a, b, strong=True):
    return dict(first_event=a, second_event=b, strong_overlap=strong)


class RefinementTests(unittest.TestCase):
    def test_triangle_keeps_one_and_chain_does_not_cascade(self):
        events = [event("a", 10), event("b", 8), event("c", 5)]
        pairs = [pair("a", "b"), pair("b", "c")]
        self.assertEqual(suppress(events, pairs), {"b": "a"})
        pairs.append(pair("a", "c"))
        self.assertEqual(suppress(events[::-1], pairs), {"b": "a", "c": "a"})

    def test_weak_overlap_and_unknown_class(self):
        events = [event("a", 10, "unknown"), event("b", 8)]
        self.assertEqual(suppress(events, [pair("a", "b", False)]), {})
        self.assertEqual(suppress(events, [pair("a", "b")]), {"a": "b"})

    def test_direction_requires_persistent_motion(self):
        gate = dict(start=[0, 100], end=[200, 100], inward_sign=1, hysteresis_px=10)
        def check(ys, movement="entry"):
            rows = [dict(ts=local_time(START + (i - 3) * 150), px=[10, y])
                    for i, y in enumerate(ys)]
            return direction_check(dict(ts=local_time(START), movement=movement), rows, gate)
        self.assertEqual(check([60, 70, 80, 120, 130, 140]), "sustained")
        self.assertEqual(check([140, 130, 120, 80, 70, 60], "exit"), "sustained")
        self.assertEqual(check([60, 70, 80, 120, 80, 80]), "weak_direction")
        self.assertEqual(check([60, 70, 80, 120]), "insufficient_samples")
