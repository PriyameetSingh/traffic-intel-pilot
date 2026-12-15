import unittest

import numpy as np

from .reid_review import match
from .test_associate import event


class ReIDTests(unittest.TestCase):
    def setUp(self):
        self.events = [event("a", 300, "A", "entry"), event("b", 308, "B", "exit"),
                       event("c", 310, "C", "exit")]
        self.features = {k: np.array(v) for k, v in
                         dict(a=[1., 0.], b=[1., 0.], c=[0., 1.]).items()}

    def test_reciprocal_only(self):
        self.events.append(event("d", 301, "A", "entry"))
        self.features["d"] = np.array([.8, .6])
        a, d = match(self.events, self.features)
        self.assertEqual((a["exit"], a["reason"], a["status"]), ("b", "review_lead", "unverified"))
        self.assertEqual(d["reason"], "not_reciprocal")

    def test_near_tie(self):
        self.features["c"] = self.features["b"]
        self.assertEqual(next(match(self.events, self.features))["reason"], "weak_similarity")

    def test_missing_alternative(self):
        del self.features["c"]
        self.assertEqual(next(match(self.events, self.features))["reason"], "missing_crop")

    def test_missing_reverse_alternative(self):
        self.events.append(event("d", 294, "A", "entry"))
        self.assertEqual(next(match(self.events, self.features))["reason"], "missing_crop")

    def test_clock_and_quality(self):
        self.assertEqual(list(match(self.events, self.features, 60)), [])
        self.events[1]["direction_check"] = "weak"
        self.assertEqual(next(match(self.events, self.features))["reason"], "weak_or_conflict")
        self.events[1] = event("b", 302, "B", "exit")
        self.assertEqual(next(match(self.events, self.features))["reason"], "edge")

    def test_no_automatic_fallback(self):
        self.events[1]["turn_status"] = "same_camera_turn"
        self.assertEqual(next(match(self.events, self.features))["reason"], "weak_or_conflict")
