import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from experiments.junction_eval import extract


class ExtractionRunnerTests(unittest.TestCase):
    def test_success_requires_zero_exit_and_nonempty_artifact(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            output = Path(tmp) / "sheet.jpg"
            calls = []

            def runner(argv, **kwargs):
                calls.append((argv, kwargs))
                if argv[0] == "ffprobe":
                    return SimpleNamespace(
                        returncode=0, stderr="", stdout='{"streams":[{"codec_type":"video"}]}',
                    )
                output.write_bytes(b"jpeg-evidence")
                return SimpleNamespace(returncode=0, stderr="", stdout="")

            self.assertIsNotNone(getattr(extract, "run_extraction", None))
            result = extract.run_extraction(["ffmpeg", "input.ts"], output, runner=runner)
            self.assertEqual(result, {"output_path": str(output), "size_bytes": 13})
            self.assertEqual([call[0][0] for call in calls], ["ffmpeg", "ffprobe"])
            self.assertEqual(calls[0][0], ["ffmpeg", "input.ts"])
            self.assertEqual(calls[0][1], {
                "capture_output": True, "text": True, "check": False, "timeout": 120,
            })

    def test_nonzero_exit_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            output = Path(tmp) / "clip.mp4"
            output.write_bytes(b"partial-output")
            failed = SimpleNamespace(returncode=1, stderr="decode failed")
            with self.assertRaises(RuntimeError):
                extract.run_extraction(
                    ["ffmpeg", "input.ts"], output, runner=lambda *a, **k: failed,
                )

    def test_zero_exit_container_without_video_stream_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            output = Path(tmp) / "clip.mp4"

            def runner(argv, **kwargs):
                if argv[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stderr="", stdout='{"streams":[]}')
                output.write_bytes(b"empty-mp4-boxes")
                return SimpleNamespace(returncode=0, stderr="", stdout="")

            with self.assertRaises(RuntimeError):
                extract.run_extraction(["ffmpeg", "input.ts"], output, runner=runner)

    def test_empty_success_artifact_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            output = Path(tmp) / "clip.mp4"
            output.write_bytes(b"")
            succeeded = SimpleNamespace(returncode=0, stderr="")
            with self.assertRaises(RuntimeError):
                extract.run_extraction(
                    ["ffmpeg", "input.ts"], output, runner=lambda *a, **k: succeeded,
                )

    def test_missing_success_artifact_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            output = Path(tmp) / "clip.mp4"
            succeeded = SimpleNamespace(returncode=0, stderr="")
            try:
                extract.run_extraction(
                    ["ffmpeg", "input.ts"], output, runner=lambda *a, **k: succeeded,
                )
            except FileNotFoundError:
                result = "file-not-found"
            except RuntimeError:
                result = "rejected"
            else:
                result = "accepted"
            self.assertEqual(result, "rejected")


class EvidenceCommandTests(unittest.TestCase):
    def test_clip_command_bounds_review_window_and_never_overwrites(self):
        self.assertIsNotNone(getattr(extract, "build_clip_command", None))
        argv = extract.build_clip_command("input.ts", 10.0, "clip.mp4", before=5.0, after=5.0)
        self.assertEqual(argv, [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-ss", "5.0", "-i", "input.ts", "-t", "10.0", "-an",
            "-vf", "setpts=PTS-STARTPTS", "-c:v", "libx264", "-movflags", "+faststart", "-n", "clip.mp4",
        ])

    def test_contact_sheet_command_uses_computed_tile_shape(self):
        self.assertIsNotNone(getattr(extract, "build_contact_sheet_command", None))
        argv = extract.build_contact_sheet_command(
            "input.ts", 10.0, "sheet.jpg", before=5.0, after=5.0, columns=3,
        )
        self.assertEqual(argv, [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-ss", "5.0", "-i", "input.ts", "-t", "10.0", "-an",
            "-vf", "setpts=PTS-STARTPTS,fps=1,scale=320:-2,tile=3x4", "-frames:v", "1", "-n", "sheet.jpg",
        ])


if __name__ == "__main__":
    unittest.main()
