import unittest

from experiments.crossing_flow.associate import screen
from experiments.crossing_flow.allenganj_review import START, local_time


def event(key, seconds, view, movement, **kwargs):
    row = dict(event_id=key, ts=local_time(START+seconds*1000), cam=view, arm_id=view,
               movement=movement, rollup="car", direction_check="sustained",
               turn_status=movement+"_without_"+("exit" if movement=="entry" else "entry"))
    return dict(row, **kwargs)


class AssociationTests(unittest.TestCase):
    def setUp(self):
        self.a = event("a", 298, "A", "entry")
        self.b = event("b", 304, "B", "exit")

    def test_across_bins_and_control(self):
        pair, = screen([self.b, self.a])
        self.assertEqual(pair["elapsed_ms"], 6000)
        self.assertEqual(pair["status"], "unresolved")
        self.assertEqual(next(screen([self.a,self.b], 60))["reason"], "no_candidate")

    def test_competing_entries_and_exits(self):
        c = event("c", 299, "C", "entry")
        self.assertEqual([r["reason"] for r in screen([self.a,self.b,c])], ["competing_entries"]*2)
        other = event("d", 314, "C", "exit", direction_check="weak_direction")
        self.assertEqual(next(screen([self.a,self.b,other]))["reason"], "ambiguous")

    def test_camera_class_and_direction(self):
        for changes, reason in [({"cam":"A"}, "no_candidate"), ({"rollup":"van"}, "no_candidate"),
                                ({"direction_check":"weak_direction"}, "weak_exit"),
                                ({"turn_status":"exit_before_entry"}, "same_view_conflict")]:
            self.assertEqual(next(screen([self.a,dict(self.b, **changes)]))["reason"], reason)

    def test_window_and_slack(self):
        for t, dt, reason in [(1,6,"window_edge"),(1790,6,"window_edge"),
                              (30,2,"clock_sensitive"),(30,15,"clock_sensitive"),(30,14,"review_lead")]:
            pair, = screen([event("a",t,"A","entry"),event("b",t+dt,"B","exit")])
            self.assertEqual(pair["reason"],reason)
