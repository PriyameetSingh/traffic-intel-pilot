import json
import tempfile
import unittest
from pathlib import Path


class ResourceTelemetryTests(unittest.TestCase):
    def test_cpu_gpu_samples_are_raw_and_optional_gpu_fields_are_explicit(self):
        try:
            from experiments.video_benchmark.telemetry import ResourceTelemetry
        except (ModuleNotFoundError, ImportError) as error:
            self.fail(f"PR2 resource telemetry is missing: {error}")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "resource_telemetry.jsonl"
            monitor = ResourceTelemetry(
                output,
                cpu_reader=lambda: {"process_rss_bytes": 123, "process_cpu_percent": 25.0},
                gpu_reader=lambda: [{"index": 0, "utilization_gpu_percent": 80, "power_watts": 125.5}],
                monotonic=lambda: 10.0,
                wall_clock=lambda: "2026-10-30T00:00:00+00:00",
            )
            monitor.started_monotonic = 9.5
            monitor.record()
            monitor.close()
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(1, len(rows))
            self.assertEqual(0.5, rows[0]["elapsed_seconds"])
            self.assertEqual(123, rows[0]["cpu"]["process_rss_bytes"])
            self.assertEqual(80, rows[0]["gpu"][0]["utilization_gpu_percent"])
            self.assertEqual(125.5, rows[0]["gpu"][0]["power_watts"])


if __name__ == "__main__":
    unittest.main()
