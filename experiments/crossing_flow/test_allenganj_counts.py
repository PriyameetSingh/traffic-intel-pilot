"""Synthetic regressions for the offline Allenganj P1 adapter."""

from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from experiments.crossing_flow.allenganj_counts import (
    analyze_view, calendar, continuity_spans, review_flags, scope_tracks, selected_frames,
)
from experiments.crossing_flow.allenganj_review import (
    END, START, STEP, digest, read_gates, review_intervals,
)
from experiments.crossing_flow.engine import analyze_tracks
from experiments.junction_eval.review_window import QUARTER, VIEWS, local_time, millis

NAME = "segments/day/BOX1/ch101/seg_000002.ts"


def report():
    def segment(name, a, b):
        return dict(file=name, start=local_time(a), end=local_time(b), issues=[])

    def quarter(a):
        data = dict(processed=1, scheduled=1, failed=0, exceptions=[], segments=[NAME],
                    usable_ms=QUARTER)
        return dict(start=local_time(a), end=local_time(a + QUARTER), views={"BOX1": data})

    return dict(junction="ALLENGANJ", model="uvh26/cold",
                recommended_window=dict(start=local_time(START), end=local_time(END),
                                        eligible_for_review=True),
                bins=[quarter(START), quarter(START + QUARTER)],
                source_audit={"BOX1": {"segments": [segment(NAME, START, END)]}})


def observation(t, x=800, y=900):
    return dict(ts=local_time(t), tid=22, cam="ALLENGANJ_BOX1", cls="Sedan", conf=0.9, px=[x, y])


class AllenganjCounts(unittest.TestCase):
    def test_nearby_pairs_are_flagged_without_suppressing_events(self):
        def event(key, ms, x, movement="entry"):
            return dict(track_key=key, event_id=key + movement, ts=local_time(START + ms),
                        media_time_seconds=ms / 1000, crossing_px=[x, 100], camera_view="BOX1",
                        movement=movement, segment_path=NAME)

        events = [event("a", 0, 200), event("b", 150, 240), event("c", 151, 199),
                  event("a", 600, 190, "exit")]
        flags = list(review_flags(events))
        self.assertEqual([r["reason"] for r in flags],
                         ["nearby_same_direction", "opposite_directions_one_track"])
        self.assertEqual(len(events), 4)

    def test_real_adapter_preserves_evidence_and_splits_around_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            relative = "BOX1__ch101/uvh26/cold"
            logs = root / relative
            logs.mkdir(parents=True)
            data = report()
            first = data["bins"][0]["views"]["BOX1"]
            first.update(processed=4, scheduled=4, usable_ms=QUARTER - 100,
                         exceptions=[dict(start=local_time(START + 200), end=local_time(START + 300),
                                          reason="ambiguous_overlap")])
            samples = [(0, 900), (100, 1100), (200, 920), (300, 930), (400, 1090), (QUARTER, 950)]
            metrics = logs / "frame_metrics.jsonl"
            frames = [dict(ts=local_time(START + t), scheduled=True, source_seconds=t / 1000,
                           video="/offline/" + NAME, track_rows=1) for t, _ in samples]
            metrics.write_text("".join(json.dumps(f) + "\n" for f in frames), encoding="utf-8")
            (logs / "tracks.jsonl").write_text("".join(
                json.dumps(observation(START + t, y=y)) + "\n" for t, y in samples), encoding="utf-8")
            data["input_sha256"] = {relative + "/frame_metrics.jsonl": digest(metrics)}
            events, counts, stats = analyze_view(root, data, "BOX1", review_intervals(data, "BOX1"), root)
            self.assertEqual(stats["processed_frames"], 5)
            self.assertEqual(counts[0], 4)
            self.assertEqual([e["movement"] for e in events], ["entry", "entry"])
            self.assertEqual([e["media_time_seconds"] for e in events], [0.1, 0.4])
            self.assertTrue(all(e["raw_tid"] == "22" for e in events))
            self.assertNotEqual(events[0]["track_key"], events[1]["track_key"])

    def test_gate_signs_and_finite_crossings(self):
        for view in VIEWS:
            config = read_gates(view)
            gate = config["gates"][0]
            x, y = [(a + b) / 2 for a, b in zip(gate["start"], gate["end"])]
            for sign, direction in ((1, "entry"), (-1, "exit")):
                rows = [observation(START, x, y - 40 * sign),
                        observation(START + 200, x, y + 40 * sign)]
                for row in rows:
                    row["cam"] = config["camera_view"]
                self.assertEqual([e["movement"] for e in analyze_tracks(rows, config)["events"]],
                                 [direction])
                for row in rows:
                    row["px"][0] = 0
                self.assertEqual(analyze_tracks(rows, config)["events"], [])

    def test_review_timeline_and_partial_rollup(self):
        data = report()
        first = data["bins"][0]["views"]["BOX1"]
        first["exceptions"].append(dict(start=local_time(START + STEP - 100),
                                        end=local_time(START + STEP + 100),
                                        reason="ambiguous_overlap"))
        first["usable_ms"] -= 200
        queue = review_intervals(data, "BOX1")
        self.assertEqual(sum(millis(r["end"]) - millis(r["start"]) for r in queue), END - START)
        self.assertTrue(all(r["entry_count"] == r["exit_count"] == "" for r in queue))
        self.assertEqual(continuity_spans(queue), [(START, START + STEP - 100, NAME),
                                                   (START + STEP + 100, END, NAME)])
        events = [dict(ts=local_time(START + STEP + 100), movement="entry", **{"class": "Others"})]
        frames = Counter(range(5))
        rows = list(calendar(queue, read_gates("BOX1"), events, frames))
        self.assertEqual(len(rows), 16)
        self.assertEqual([r["proposal_count"] for r in rows[:8]], [0, 1, 0, 0, 0, None, 1, None])
        self.assertEqual(rows[6]["excluded_ms"], 200)
        self.assertEqual(rows[6]["coverage"], "partial")
        self.assertEqual(rows[7]["coverage"], "unavailable")
        self.assertEqual(json.loads(rows[6]["raw_classes"]), {"Others": 1})
        self.assertTrue(all(r["measured_count"] is None for r in rows))

    def test_frozen_window_and_coverage_fail_closed(self):
        for key, value in (("recommended_window", None), ("model", "other")):
            with self.assertRaises(ValueError):
                review_intervals(dict(report(), **{key: value}), "BOX1")
        data = report()
        data["bins"][0]["views"]["BOX1"]["usable_ms"] -= 1
        with self.assertRaises(ValueError):
            review_intervals(data, "BOX1")

    def test_track_gap_resets_identity_but_bin_edge_does_not(self):
        spans = continuity_spans(review_intervals(report(), "BOX1"))
        self.assertEqual(spans, [(START, END, NAME)])
        frames = [(0, START + t, t / 1000, [observation(START + t, y=y)])
                  for t, y in [(STEP - 100, 960), (STEP, 1050), (STEP + 501, 960)]]
        rows, _ = scope_tracks(frames, "segA", 500, Counter())
        self.assertEqual(rows[0]["tid"], rows[1]["tid"])
        self.assertNotEqual(rows[1]["tid"], rows[2]["tid"])
        events = analyze_tracks(rows, read_gates("BOX1"))["events"]
        self.assertEqual([e["movement"] for e in events], ["entry"])
        self.assertEqual(millis(events[0]["ts"]), START + STEP)

    def test_lockstep_log_validation_and_end_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metrics = root / "frame_metrics.jsonl"
            tracks = root / "tracks.jsonl"
            stamps = [START - 1, START, END]
            frames = [dict(ts=local_time(t), scheduled=True, source_seconds=0.1,
                           video="/offline/" + NAME, track_rows=1) for t in stamps]
            metrics.write_text("".join(json.dumps(f) + "\n" for f in frames), encoding="utf-8")
            valid = [observation(t) for t in stamps]

            def run(rows, checksum=None):
                tracks.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
                return list(selected_frames(root, "BOX1", [(START, END, NAME)], {},
                                            checksum or digest(metrics)))

            self.assertEqual([item[1] for item in run(valid)], [START])
            for changed in (valid[:-1], valid + valid, list(reversed(valid[:2])) + valid[2:],
                            [valid[0], dict(valid[1], cam="wrong"), valid[2]]):
                with self.assertRaises(ValueError):
                    run(changed)
            with self.assertRaises(ValueError):
                run(valid, "wrong-hash")


if __name__ == "__main__":
    unittest.main()
