import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.digital_twin import prepare_replay_media as media


def probe_metadata(**changes):
    value = {"start": 0.0, "duration": 300.0, "frames": 1800, "width": 1920, "height": 1080}
    value.update(changes)
    return value


class MediaValidationTests(unittest.TestCase):
    def test_duration_tolerance_preserves_other_checks(self):
        source = probe_metadata()
        candidate = probe_metadata(duration=300.126667)
        self.assertFalse(media.valid_copy(source, candidate, tolerance_s=0.12))
        self.assertTrue(media.valid_copy(source, candidate, tolerance_s=0.2))
        self.assertFalse(media.valid_copy(source, {**candidate, "frames": 1799}, tolerance_s=0.2))
        self.assertFalse(media.valid_copy(source, {**candidate, "width": 704}, tolerance_s=0.2))
        self.assertFalse(media.valid_copy(source, {**candidate, "start": 0.1}, tolerance_s=0.2))

    def test_existing_valid_media_does_not_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "source.ts")
            output = Path(directory, "playback.mp4")
            source.write_bytes(b"source")
            output.write_bytes(b"playback")
            with patch.object(media, "probe", return_value=probe_metadata()), \
                    patch.object(media.subprocess, "run") as run:
                result = media.prepare_file(source, output)
            self.assertEqual(result["status"], "unchanged")
            run.assert_not_called()
            self.assertEqual(output.read_bytes(), b"playback")

    def test_frame_copy_is_validated_and_atomically_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "source.ts")
            output = Path(directory, "playback.mp4")
            source.write_bytes(b"untouched source")

            def remux(_args, **_kwargs):
                output.with_suffix(".rebuild.mp4").write_bytes(b"copy")

            with patch.object(media, "probe", return_value=probe_metadata()), \
                    patch.object(media.subprocess, "run", side_effect=remux) as run:
                result = media.prepare_file(source, output)
            self.assertEqual(result["status"], "rebuilt")
            self.assertEqual(output.read_bytes(), b"copy")
            self.assertEqual(source.read_bytes(), b"untouched source")
            arguments = run.call_args.args[0]
            self.assertIn("-copyts", arguments)
            self.assertIn("-start_at_zero", arguments)
            self.assertIn("copy", arguments)
            self.assertFalse(output.with_suffix(".rebuild.mp4").exists())

    def test_invalid_output_is_rejected_and_temporary_file_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "source.ts")
            output = Path(directory, "playback.mp4")
            source.write_bytes(b"source")
            bad_candidate = probe_metadata(width=704)

            with patch.object(media, "probe", side_effect=[probe_metadata(), bad_candidate]), \
                    patch.object(media.subprocess, "run"):
                with self.assertRaisesRegex(RuntimeError, "failed frame/timing validation"):
                    media.prepare_file(source, output)
            self.assertFalse(output.exists())
            self.assertFalse(output.with_suffix(".rebuild.mp4").exists())


if __name__ == "__main__":
    unittest.main()
