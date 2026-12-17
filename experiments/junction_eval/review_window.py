"""Select daylight footage for manual review using the Allenganj capture bundle."""

import hashlib
import json
import math
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from experiments.video_benchmark.timing import FrameScheduler, TimingPlan


VIEWS = ("BOX1", "BOX2", "Box4")
IST = timezone(timedelta(hours=5, minutes=30))
QUARTER = 900_000
MIN_COVERAGE = 0.99


def millis(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("A clock anchor must include its UTC offset")
    return round(stamp.timestamp() * 1000)


def local_time(ms):
    return datetime.fromtimestamp(ms / 1000, IST).isoformat(timespec="milliseconds")


def read_document(path, hashes):
    raw = path.read_bytes()
    hashes[path.name] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


@dataclass
class Segment:
    file: str
    start: int
    end: int
    expected: int
    scheduler: FrameScheduler
    issues: set = field(default_factory=set)
    frames: int = 0
    last_pts: float = -1
    scheduled: list = field(default_factory=list)
    failed: list = field(default_factory=list)

    def observe(self, row):
        pts = row["source_seconds"]
        if not math.isfinite(pts) or pts < 0:
            raise ValueError(f"Invalid source time in {self.file}")
        stamp = millis(row["ts"])
        if row["frame_index"] != self.frames:
            self.issues.add("frame_sequence")
        if pts <= self.last_pts or pts - max(self.last_pts, 0) > 0.5:
            self.issues.add("source_clock_discontinuity")
        if row["timestamp_source"] != "source_pts" or abs(stamp - self.start - pts * 1000) > 1.1:
            self.issues.add("clock_mismatch")
        if not self.start <= stamp < self.end:
            self.issues.add("outside_segment")
        self.last_pts = pts
        self.frames += 1
        due = self.scheduler.due(pts)
        if row["scheduled"] is not due:
            self.issues.add("schedule_mismatch")
        if due:
            self.scheduled.append(stamp)
            if row.get("error") or type(row.get("track_rows")) is not int or row["track_rows"] < 0:
                self.failed.append(stamp)


def load_segments(feed, capture, configs, metrics, fps, hashes):
    key = feed["feed_key"]
    camera = feed["camera_key"]
    if key != f"{camera}__ch101" or feed["camera_name"] != f"ALLENGANJ_{camera}":
        raise ValueError(f"Unexpected fixed view {key}")
    timing_path = configs / f"ALLENGANJ__{key}.timing.json"
    plan = TimingPlan.load(timing_path)
    hashes[timing_path.name] = plan.source_sha256
    if plan.mode != "source_pts":
        raise ValueError(f"{key} requires per-file source timestamps")
    prefix = f"segments/day/{camera}/ch101/"
    by_file = {item["file"]: item for item in feed["segments"]}
    if len(by_file) != len(feed["segments"]):
        raise ValueError(f"Duplicate source segment in {key}")
    segments = {}
    for source, timing in plan.segments.items():
        name = prefix + PurePosixPath(source).name
        if not source.endswith("/" + name) or name not in by_file:
            raise ValueError(f"Unmatched timing source for {key}: {source}")
        item = by_file.pop(name)
        start = round(timing["start_ts"].timestamp() * 1000)
        # Frame durations need not sum to the elapsed PTS span on variable-rate
        # media. Only the latter places the final frame on the source clock.
        duration = round(item["decoded_span_seconds"] * 1000)
        if duration <= 0:
            raise ValueError(f"Missing decoded duration for {name}")
        segment = Segment(name, start, start + duration, timing["expected_frames"], FrameScheduler(fps))
        video = capture / name
        if not video.is_file() or video.stat().st_size != item["size_bytes"]:
            segment.issues.add("missing_or_changed_media")
        if item["decoded_frames"] != segment.expected:
            segment.issues.add("frame_count_mismatch")
        if (item["decode_status"] != "decodable" or item["diagnostic_counts"]
                or item["timed_out"] or not item["full_decode_attempted"] or item["returncode"] != 0
                or item["timestamp_gap_count"] or item["timestamp_regression_count"]):
            segment.issues.add("source_diagnostics")
        segments[source] = segment
    if by_file:
        raise ValueError(f"Missing timing for {sorted(by_file)}")
    digest = hashlib.sha256()
    path = metrics / key / "uvh26" / "cold" / "frame_metrics.jsonl"
    previous = None
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            segment = segments.get(row["video"])
            if segment is None:
                raise ValueError(f"Frame from another source in {key}: {row['video']}")
            if previous is not None and previous is not segment and segment.start <= previous.start:
                raise ValueError(f"Segment order regressed in {key} at {segment.file}")
            segment.observe(row)
            previous = segment
    hashes[f"{key}/uvh26/cold/frame_metrics.jsonl"] = digest.hexdigest()
    for segment in segments.values():
        if segment.frames != segment.expected or not segment.scheduled:
            segment.issues.add("missing_frame_metrics")
        if segment.end - segment.start - segment.last_pts * 1000 > 500:
            segment.issues.add("unverified_tail")
    return list(segments.values())


def capture_gaps(feed, end):
    gaps = []
    opened = None
    for event in feed["gap_events"]:
        stamp = millis(event["wall_utc"])
        if event["kind"] == "capture_gap_start" and opened is None:
            opened = stamp
        elif event["kind"] == "capture_gap_end" and opened is not None and stamp >= opened:
            gaps.append((opened, stamp))
            opened = None
        else:
            raise ValueError(f"Unpaired capture gap in {feed['feed_key']}")
    if opened is not None:
        gaps.append((opened, end))
    return gaps


def count_between(times, start, end):
    return bisect_left(times, end) - bisect_left(times, start)


def audit_bin(views, start, end):
    """Partition at every boundary so overlaps and simultaneous gaps count only once."""
    boundaries = {start, end}
    for segments, gaps in views.values():
        for segment in segments:
            boundaries.update(t for t in (segment.start, segment.end) if start < t < end)
        for gap in gaps:
            boundaries.update(t for t in gap if start < t < end)
    boundaries = sorted(boundaries)
    stats = {key: {"usable_ms": 0, "scheduled": 0, "failed": 0, "exceptions": [], "segments": []}
             for key in views}
    shared = 0
    for left, right in zip(boundaries, boundaries[1:]):
        all_usable = True
        for key, (segments, gaps) in views.items():
            row = stats[key]
            active = [s for s in segments if s.start <= left < s.end]
            for segment in active:
                if segment.file not in row["segments"]:
                    row["segments"].append(segment.file)
            if any(a <= left < b for a, b in gaps):
                reason = "capture_gap"
            elif len(active) > 1:
                reason = "ambiguous_overlap"
            elif not active:
                reason = "missing_time"
            elif active[0].issues:
                reason = ",".join(sorted(active[0].issues))
            else:
                segment = active[0]
                row["usable_ms"] += right - left
                row["scheduled"] += count_between(segment.scheduled, left, right)
                row["failed"] += count_between(segment.failed, left, right)
                continue
            all_usable = False
            exceptions = row["exceptions"]
            if exceptions and exceptions[-1]["reason"] == reason and exceptions[-1]["end"] == local_time(left):
                exceptions[-1]["end"] = local_time(right)
                exceptions[-1]["duration_ms"] += right - left
            else:
                exceptions.append({"start": local_time(left), "end": local_time(right),
                                   "reason": reason, "duration_ms": right - left})
        if all_usable:
            shared += right - left
    for row in stats.values():
        row["processed"] = row["scheduled"] - row["failed"]
        row["completion"] = row["processed"] / row["scheduled"] if row["scheduled"] else 0
        row["coverage"] = row["usable_ms"] / (end - start)
    return {"start": local_time(start), "end": local_time(end), "views": stats,
            "shared_ms": shared, "shared_coverage": shared / (end - start)}


def review_windows(views, start, end):
    first = -(-start // QUARTER) * QUARTER
    bins = [audit_bin(views, left, left + QUARTER)
            for left in range(first, end - QUARTER + 1, QUARTER)]
    candidates = []
    for before, after in zip(bins, bins[1:]):
        rows = [row for quarter in (before, after) for row in quarter["views"].values()]
        minimum = min(row["coverage"] for row in rows)
        completion = min(row["completion"] for row in rows)
        common = min(before["shared_coverage"], after["shared_coverage"])
        overlaps = sum(exc["reason"] == "ambiguous_overlap" for row in rows for exc in row["exceptions"])
        candidates.append({
            "start": before["start"], "end": after["end"], "min_view_coverage": minimum,
            "min_shared_coverage": common, "min_completion": completion, "overlaps": overlaps,
            "eligible_for_review": min(minimum, completion, common) >= MIN_COVERAGE,
        })
    best = min((c for c in candidates if c["eligible_for_review"]),
               key=lambda c: (-c["min_view_coverage"], c["overlaps"], c["start"]), default=None)
    return {"status": "manual_review_required" if best else "insufficient_coverage",
            "recommended_window": best, "candidates": candidates, "bins": bins,
            "next_step": ("Check clock alignment, joins and counting lines against source video."
                          if best else "Inspect excluded intervals and reacquire a common window if needed.")}


def audit_allenganj(capture, configs, metrics):
    hashes = {}
    manifest = read_document(capture / "MANIFEST.json", hashes)
    if manifest["junction"] != "ALLENGANJ" or manifest["window"] != "day":
        raise ValueError("Expected the Allenganj daylight capture")
    fps = read_document(configs / "provenance.json", hashes)["protocol"]["fps"]
    start = millis(manifest["actual_start_wall_utc"])
    end = millis(manifest["actual_end_wall_utc"])
    if end <= start:
        raise ValueError("Invalid capture interval")
    views = {}
    diagnostics = {}
    for camera in VIEWS:
        feeds = [feed for feed in manifest["feeds"] if feed["camera_key"] == camera]
        if len(feeds) != 1:
            raise ValueError(f"Expected exactly one {camera} view")
        feed = feeds[0]
        segments = load_segments(feed, capture, configs, metrics, fps, hashes)
        gaps = capture_gaps(feed, end)
        views[camera] = segments, gaps
        diagnostics[camera] = {
            "recorded_reconnects": [event["wall_ist"] for event in feed["reconnect_events"]],
            "capture_gaps": [[local_time(a), local_time(b)] for a, b in gaps],
            "segments": [{"file": s.file, "start": local_time(s.start), "end": local_time(s.end),
                          "expected_frames": s.expected, "decoded_rows": s.frames,
                          "scheduled": len(s.scheduled), "failed": len(s.failed),
                          "issues": sorted(s.issues)} for s in segments],
        }
    report = review_windows(views, start, end)
    best = report["recommended_window"]
    if best:
        sources = {name for quarter in report["bins"] if best["start"] <= quarter["start"] < best["end"]
                   for view in quarter["views"].values() for name in view["segments"]}
        for name in sorted(sources):
            media = capture / name
            if media.is_file():
                digest = hashlib.sha256()
                with media.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                hashes[name] = digest.hexdigest()
    return {"schema_version": 1, "junction": "ALLENGANJ", "model": "uvh26/cold",
            "clock": "Coarse host anchors plus per-file source PTS. Synchronization unverified.",
            "target_fps": fps, "minimum_ratio": MIN_COVERAGE, "input_sha256": hashes,
            "source_audit": diagnostics, **report}
