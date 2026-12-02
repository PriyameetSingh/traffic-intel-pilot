import json
import tempfile
import unittest
from pathlib import Path

from experiments.video_benchmark.fakes import FakeCV2, FakeModel
from experiments.video_benchmark.test_mapping import MAPPING_PATH
from experiments.video_benchmark.timing import TimingPlan


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.video = self.directory / "seg_0000.ts"
        self.video.write_bytes(b"synthetic-not-decoded-by-real-opencv")
        self.timing_path = self.directory / "timing.json"
        self.timing_path.write_text(json.dumps({
            "schema_version": "1.0", "mode": "frame_index",
            "assumption": "Synthetic explicit wall-clock test mapping.",
            "segments": {"seg_0000.ts": {"start_ts": "2026-10-30T12:00:00+05:30", "fps": 20.0}},
        }), encoding="utf-8")
        mapping = json.loads(MAPPING_PATH.read_text(encoding="utf-8"))
        self.model_names = {
            int(class_id): entry["model_label"]
            for class_id, entry in mapping["models"]["uvh26"]["classes"].items()
        }
        self.model_names[42] = "Unmapped Exact Label"

    def fake_model(self):
        return FakeModel(names=self.model_names)

    def config(self, output_name="out"):
        try:
            from experiments.video_benchmark.runner import ReplayConfig
        except ModuleNotFoundError as error:
            self.fail(f"PR2 replay runner is missing: {error}")
        return ReplayConfig(
            videos=[self.video], camera="CAM", model_key="uvh26",
            mapping_path=MAPPING_PATH, timing=TimingPlan.load(self.timing_path),
            output_dir=self.directory / output_name, target_fps=20.0,
            conf=0.25, imgsz=640, fp16=False, backend="pytorch",
        )

    def test_replay_writes_e1_rows_and_calls_bytetrack_without_class_filter(self):
        try:
            from experiments.video_benchmark.runner import replay
        except ModuleNotFoundError as error:
            self.fail(f"PR2 replay entry point is missing: {error}")
        frames = [
            {"detections": [{"bbox": [10, 20, 30, 60], "tid": 7, "cls": 6, "conf": 0.87654321}]},
            {"detections": [{"bbox": [11, 21, 31, 61], "tid": 7, "cls": 42, "conf": 0.5}]},
        ]
        cv2 = FakeCV2({str(self.video): {"fps": 20.0, "frames": frames}})
        model = self.fake_model()
        metrics = replay(self.config(), model=model, cv2_module=cv2)
        rows = read_jsonl(self.directory / "out" / "tracks.jsonl")
        self.assertEqual(2, len(rows))
        self.assertEqual({
            "ts": "2026-10-30T12:00:00.000+05:30", "cam": "CAM", "tid": 7,
            "cls": "Three-wheeler", "conf": 0.87654321, "bbox": [10, 20, 30, 60],
            "px": [20.0, 60], "g": None, "arm": None,
        }, {key: rows[0][key] for key in ("ts", "cam", "tid", "cls", "conf", "bbox", "px", "g", "arm")})
        self.assertEqual("Unmapped Exact Label", rows[1]["cls"])
        self.assertEqual(2, len(model.calls))
        for _frame, kwargs in model.calls:
            self.assertIs(True, kwargs["persist"])
            self.assertEqual("bytetrack.yaml", kwargs["tracker"])
            self.assertNotIn("classes", kwargs)
            self.assertEqual(640, kwargs["imgsz"])
            self.assertNotIn("half", kwargs)
        self.assertEqual({
            "source": 2, "scheduled": 2, "processed": 2, "dropped": 0,
            "scheduling_drops": 0, "processing_drops": 0,
        }, metrics["frames"])

    def test_fp16_replay_passes_half_true_to_bytetrack(self):
        from experiments.video_benchmark.runner import replay

        cv2 = FakeCV2({
            str(self.video): {"fps": 20.0, "frames": [{"detections": []}]},
        })
        model = self.fake_model()
        config = self.config("fp16")
        config.fp16 = True
        replay(config, model=model, cv2_module=cv2)
        self.assertEqual(1, len(model.calls))
        _frame, kwargs = model.calls[0]
        self.assertIs(True, kwargs["half"])

    def test_dropped_frames_decode_failures_and_observation_gaps_are_counted(self):
        from experiments.video_benchmark.runner import replay

        missing = self.directory / "missing.ts"
        missing.write_bytes(b"synthetic")
        timing = json.loads(self.timing_path.read_text(encoding="utf-8"))
        timing["segments"]["missing.ts"] = {"start_ts": "2026-10-30T12:01:00+05:30", "fps": 20.0}
        self.timing_path.write_text(json.dumps(timing), encoding="utf-8")
        config = self.config()
        config.target_fps = 10.0
        config.videos = [self.video, missing]
        config.timing = TimingPlan.load(self.timing_path)
        frames = [
            {"detections": []}, {"detections": []},
            {"detections": [], "error": True},
            {"detections": []}, {"detections": []},
        ]
        cv2 = FakeCV2({
            str(self.video): {"fps": 20.0, "frames": frames},
            str(missing): {"opened": False, "frames": []},
        })
        metrics = replay(config, model=self.fake_model(), cv2_module=cv2)
        self.assertEqual({
            "source": 5, "scheduled": 3, "processed": 2, "dropped": 3,
            "scheduling_drops": 2, "processing_drops": 1,
        }, {key: metrics["frames"][key] for key in ("source", "scheduled", "processed", "dropped", "scheduling_drops", "processing_drops")})
        self.assertEqual(1, metrics["errors"]["inference"])
        self.assertEqual(1, metrics["errors"]["decode_open"])
        self.assertEqual(1, len(metrics["timestamp_gaps"]))
        self.assertEqual(0.2, metrics["timestamp_gaps"][0]["seconds"])

    def test_cross_segment_timestamp_regressions_are_reported_without_repairing_tracks(self):
        from experiments.video_benchmark.runner import replay

        second = self.directory / "seg_0001.ts"
        second.write_bytes(b"synthetic")
        timing = json.loads(self.timing_path.read_text(encoding="utf-8"))
        timing["segments"]["seg_0001.ts"] = {
            "start_ts": "2026-10-30T11:59:58.600+05:30", "fps": 20.0,
        }
        self.timing_path.write_text(json.dumps(timing), encoding="utf-8")
        config = self.config("regressions")
        config.videos = [self.video, second]
        config.timing = TimingPlan.load(self.timing_path)
        cv2 = FakeCV2({
            str(self.video): {"fps": 20.0, "frames": [{"detections": []}, {"detections": []}]},
            str(second): {"fps": 20.0, "frames": [{"detections": []}, {"detections": []}]},
        })

        metrics = replay(config, model=self.fake_model(), cv2_module=cv2)

        self.assertEqual([{
            "from_ts": "2026-10-30T12:00:00.050+05:30",
            "to_ts": "2026-10-30T11:59:58.600+05:30",
            "seconds": -1.45,
            "video": str(second),
        }], metrics["timestamp_regressions"])
        self.assertEqual(4, metrics["frames"]["source"])
        self.assertEqual([], metrics["timestamp_gaps"])

    def test_raw_frame_stage_metrics_and_latency_percentiles_are_recorded(self):
        from experiments.video_benchmark.runner import replay

        frames = [{"detections": []}, {"detections": []}]
        cv2 = FakeCV2({str(self.video): {"fps": 20.0, "frames": frames}})
        metrics = replay(self.config(), model=self.fake_model(), cv2_module=cv2)
        raw = read_jsonl(self.directory / "out" / "frame_metrics.jsonl")
        self.assertEqual(2, len(raw))
        for index, row in enumerate(raw):
            self.assertEqual(index, row["frame_index"])
            self.assertIs(True, row["scheduled"])
            for stage in ("decode_ms", "detect_track_ms", "track_storage_ms", "observation_ms"):
                self.assertGreaterEqual(row[stage], 0.0)
        for metric in ("inference", "observation"):
            self.assertEqual({"p50", "p95", "p99"}, set(metrics["latency_ms"][metric]))
            self.assertGreaterEqual(metrics["latency_ms"][metric]["p50"], 0.0)

    def test_cold_load_is_separate_from_warm_replays_and_provenance_is_hashed(self):
        from experiments.video_benchmark.runner import run_benchmark
        from experiments.video_benchmark.telemetry import ResourceTelemetry

        weights = self.directory / "weights.pt"
        weights.write_bytes(b"synthetic-weights-for-hash-only")
        model = self.fake_model()
        factory_calls = []

        def model_factory(path, backend):
            factory_calls.append((path, backend))
            return model

        frames = [{"detections": []}, {"detections": []}]
        cv2 = FakeCV2({str(self.video): {"fps": 20.0, "frames": frames}})
        resource_factory = lambda path: ResourceTelemetry(
            path, cpu_reader=lambda: {"process_rss_bytes": 1}, gpu_reader=lambda: [],
        )
        config = self.config("benchmark")
        summary = run_benchmark(
            config, model_path=weights, model_factory=model_factory, cv2_module=cv2,
            warm_repetitions=2, resource_factory=resource_factory,
        )
        self.assertEqual([(weights, "pytorch")], factory_calls)
        self.assertEqual(6, len(model.calls))
        for relative in (
            "cold/tracks.jsonl", "cold/benchmark_metrics.json",
            "warm/01/tracks.jsonl", "warm/02/tracks.jsonl",
            "resource_telemetry.jsonl", "run_metrics.json", "run_manifest.json",
        ):
            self.assertTrue((self.directory / "benchmark" / relative).is_file(), relative)
        self.assertEqual(1, summary["protocol"]["cold_runs"])
        self.assertEqual(2, summary["protocol"]["warm_runs"])
        self.assertGreaterEqual(summary["phases"]["cold"]["cold"]["model_load_seconds"], 0.0)
        self.assertGreaterEqual(summary["phases"]["cold"]["cold"]["first_inference_seconds"], 0.0)
        self.assertGreaterEqual(summary["phases"]["cold"]["cold"]["cold_to_first_observation_seconds"], 0.0)
        self.assertNotIn("model_load_seconds", summary["phases"]["warm"][0])
        manifest = json.loads((self.directory / "benchmark" / "run_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(64, len(manifest["sha256"]["model"]))
        self.assertEqual(64, len(manifest["sha256"]["videos"][str(self.video)]))
        self.assertIn("ultralytics", manifest["environment"]["packages"])
        self.assertEqual("bytetrack.yaml", manifest["run"]["tracker"])

    def test_replay_invokes_real_crossing_analyzer_and_writes_flow_artifacts(self):
        from experiments.video_benchmark.runner import run_benchmark

        crossing = json.loads((Path(__file__).parent.parent / "crossing_flow" / "config.example.json").read_text(encoding="utf-8"))
        crossing["input_cameras"] = ["CAM"]
        crossing["class_rollups"]["Three-wheeler"] = "passenger"
        crossing_path = self.directory / "crossing.json"
        crossing_path.write_text(json.dumps(crossing), encoding="utf-8")
        frames = []
        for y in (90, 110, 190, 210):
            frames.append({"detections": [{"bbox": [90, y - 10, 110, y], "tid": 1, "cls": 6, "conf": 0.9}]})
        cv2 = FakeCV2({str(self.video): {"fps": 20.0, "frames": frames}})
        weights = self.directory / "weights.pt"
        weights.write_bytes(b"synthetic")
        config = self.config("integrated")
        config.crossing_config_path = crossing_path
        run_benchmark(
            config, model_path=weights, model_factory=lambda path, backend: self.fake_model(),
            cv2_module=cv2, warm_repetitions=0,
            resource_factory=lambda path: __import__("experiments.video_benchmark.telemetry", fromlist=["ResourceTelemetry"]).ResourceTelemetry(
                path, cpu_reader=lambda: {}, gpu_reader=lambda: [],
            ),
        )
        output = self.directory / "integrated" / "cold"
        for name in ("tracks.jsonl", "crossing_events.jsonl", "arm_flow_5min.csv", "turn_flow_15min.csv", "incomplete_tracks.jsonl", "analysis_metrics.json"):
            self.assertTrue((output / name).is_file(), name)
        events = read_jsonl(output / "crossing_events.jsonl")
        self.assertEqual(2, len(events))
        self.assertEqual({"entered", "completed"}, {row["turn_status"] for row in events})
        self.assertEqual({"Three-wheeler"}, {row["class"] for row in events})
        metrics = json.loads((output / "analysis_metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(2, metrics["crossing_event_count"])
        self.assertEqual(1, metrics["completed_turn_count"])

    def test_early_eof_against_declared_frame_count_is_a_decode_failure(self):
        from experiments.video_benchmark.runner import replay

        timing = json.loads(self.timing_path.read_text(encoding="utf-8"))
        timing["segments"]["seg_0000.ts"]["expected_frames"] = 4
        self.timing_path.write_text(json.dumps(timing), encoding="utf-8")
        config = self.config()
        config.timing = TimingPlan.load(self.timing_path)
        cv2 = FakeCV2({str(self.video): {"fps": 20.0, "frames": [{"detections": []}, {"detections": []}]}})
        metrics = replay(config, model=self.fake_model(), cv2_module=cv2)
        self.assertEqual(1, metrics["errors"]["decode_early_eof"])
        self.assertEqual(2, metrics["errors"]["decode_missing_frames"])
        self.assertEqual(1, metrics["errors"]["decode_failures"])


if __name__ == "__main__":
    unittest.main()
