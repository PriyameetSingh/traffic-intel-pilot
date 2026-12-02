"""Explicit, auditable source-video timestamp mappings (never file mtime)."""

import json
import math
from datetime import datetime, timedelta
from pathlib import Path


def _aware_datetime(value, field):
    try:
        timestamp = datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from error
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError(f"{field} must include an explicit UTC offset")
    return timestamp


class FrameScheduler:
    def __init__(self, target_fps):
        if not isinstance(target_fps, (int, float)) or not math.isfinite(target_fps) or target_fps <= 0:
            raise ValueError("target fps must be positive")
        self.interval_seconds = 1.0 / float(target_fps)
        self.next_due_seconds = 0.0

    def due(self, source_seconds):
        if source_seconds + 1e-9 < self.next_due_seconds:
            return False
        self.next_due_seconds += self.interval_seconds
        return True


class SegmentClock:
    def __init__(self, mode, start_ts, configured_fps=None, pts_fallback=None, expected_frames=None):
        self.mode = mode
        self.start_ts = start_ts
        self.configured_fps = configured_fps
        self.pts_fallback = pts_fallback
        self.expected_frames = expected_frames
        self.pts_fallback_frames = 0

    def fps(self, reported_fps):
        if self.configured_fps is not None:
            return self.configured_fps
        if not isinstance(reported_fps, (int, float)) or not math.isfinite(reported_fps) or reported_fps <= 0:
            raise ValueError("video FPS is invalid; supply an explicit per-segment fps")
        return float(reported_fps)

    def relative_seconds(self, frame_index, reported_fps, pts_ms):
        source = self.mode
        if self.mode == "source_pts" and isinstance(pts_ms, (int, float)) and math.isfinite(pts_ms) and pts_ms >= 0:
            return float(pts_ms) / 1000.0, source
        if self.mode == "source_pts" and self.pts_fallback != "frame_index":
            raise ValueError(f"invalid source PTS at frame {frame_index}; no declared frame_index fallback")
        if self.mode == "source_pts":
            self.pts_fallback_frames += 1
            source = "frame_index_fallback"
        return frame_index / self.fps(reported_fps), source

    def timestamp(self, frame_index, reported_fps, pts_ms):
        seconds, _source = self.relative_seconds(frame_index, reported_fps, pts_ms)
        return self.start_ts + timedelta(seconds=seconds)


class TimingPlan:
    def __init__(self, document, source_sha256):
        if document.get("schema_version") != "1.0":
            raise ValueError("timing schema_version must be '1.0'")
        self.mode = document.get("mode")
        if self.mode not in ("frame_index", "source_pts"):
            raise ValueError("timing mode must be frame_index or source_pts")
        self.assumption = document.get("assumption")
        if not isinstance(self.assumption, str) or not self.assumption:
            raise ValueError("timing assumption must explicitly describe the clock mapping")
        self.pts_fallback = document.get("pts_fallback")
        if self.pts_fallback not in (None, "frame_index"):
            raise ValueError("pts_fallback may only be frame_index")
        if self.mode == "source_pts" and self.pts_fallback and not document.get("fallback_assumption"):
            raise ValueError("source_pts fallback requires fallback_assumption")
        self.fallback_assumption = document.get("fallback_assumption")
        self.segments = document.get("segments")
        if not isinstance(self.segments, dict) or not self.segments:
            raise ValueError("timing segments must be a non-empty object")
        for name, entry in self.segments.items():
            entry["start_ts"] = _aware_datetime(entry.get("start_ts"), f"segments.{name}.start_ts")
            if "fps" in entry and (not isinstance(entry["fps"], (int, float)) or not math.isfinite(entry["fps"]) or entry["fps"] <= 0):
                raise ValueError(f"segments.{name}.fps must be positive")
            if "expected_frames" in entry and (
                isinstance(entry["expected_frames"], bool) or not isinstance(entry["expected_frames"], int)
                or entry["expected_frames"] < 0
            ):
                raise ValueError(f"segments.{name}.expected_frames must be a non-negative integer")
        self.source_sha256 = source_sha256

    @classmethod
    def load(cls, path):
        import hashlib

        raw = Path(path).read_bytes()
        return cls(json.loads(raw), hashlib.sha256(raw).hexdigest())

    def for_segment(self, path):
        key = str(path)
        entry = self.segments.get(key) or self.segments.get(Path(path).name)
        if entry is None:
            raise ValueError(f"no explicit timing entry for segment {Path(path).name!r}; file mtime is forbidden")
        return SegmentClock(self.mode, entry["start_ts"], entry.get("fps"), self.pts_fallback, entry.get("expected_frames"))
