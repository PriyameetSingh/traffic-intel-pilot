import json
import tempfile
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def test_cli_forwards_complete_coco_tensorrt_and_multi_video_configuration(self):
        try:
            from experiments.video_benchmark import cli
        except ModuleNotFoundError as error:
            self.fail(f"PR2 CLI is missing: {error}")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.ts").write_bytes(b"synthetic")
            (root / "b.ts").write_bytes(b"synthetic")
            timing = root / "timing.json"
            timing.write_text(json.dumps({
                "schema_version": "1.0", "mode": "frame_index", "assumption": "CLI unit test.",
                "segments": {"a.ts": {"start_ts": "2026-10-30T00:00:00+00:00"}, "b.ts": {"start_ts": "2026-10-30T00:01:00+00:00"}},
            }), encoding="utf-8")
            crossing = root / "crossing.json"
            crossing.write_text("{}", encoding="utf-8")
            captured = {}

            def benchmark(config, **kwargs):
                captured["config"] = config
                captured.update(kwargs)
                return {"status": "ok", "protocol": {"cold_runs": 1, "warm_runs": 3}}

            status = cli.main([
                "--video", str(root / "a.ts"), "--video", str(root / "b.ts"), "--camera", "CAM",
                "--model-key", "coco", "--model", "detector.engine",
                "--timing-config", str(timing), "--crossing-config", str(crossing),
                "--output-dir", str(root / "out"), "--backend", "tensorrt",
                "--fp16", "--imgsz", "1280", "--conf", "0.3", "--fps", "6",
                "--warm-repetitions", "3", "--device", "0",
            ], benchmark_runner=benchmark, model_factory=object(), cv2_module=object())
            self.assertEqual(0, status)
            config = captured["config"]
            self.assertEqual([str(root / "a.ts"), str(root / "b.ts")], [str(path) for path in config.videos])
            self.assertEqual("coco", config.model_key)
            self.assertEqual("tensorrt", config.backend)
            self.assertEqual(1280, config.imgsz)
            self.assertEqual(0.3, config.conf)
            self.assertEqual(6.0, config.target_fps)
            self.assertIs(True, config.fp16)
            self.assertEqual(crossing, config.crossing_config_path)
            self.assertEqual(3, captured["warm_repetitions"])
            self.assertEqual(Path("detector.engine"), captured["model_path"])

    def test_tensorrt_requires_an_engine_path(self):
        from experiments.video_benchmark import cli

        with self.assertRaisesRegex(ValueError, r"TensorRT.*\.engine"):
            cli.validate_options(cli.build_parser().parse_args([
                "--video", "a.ts", "--camera", "CAM", "--model-key", "coco",
                "--model", "detector.pt", "--timing-config", "timing.json",
                "--output-dir", "out", "--backend", "tensorrt",
            ]))

    def test_replay_rejects_missing_or_non_ts_video_sources(self):
        from experiments.video_benchmark import cli

        for value in ("missing.ts", "https://example.invalid/live.ts", "frame.jpg"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, r"local.*\.ts"):
                cli.validate_options(cli.build_parser().parse_args([
                    "--video", value, "--camera", "CAM", "--model-key", "coco",
                    "--timing-config", "timing.json", "--output-dir", "out",
                ]))


if __name__ == "__main__":
    unittest.main()
