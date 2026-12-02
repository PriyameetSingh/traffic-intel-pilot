"""Independent video-review ground-truth contract (implemented test-first)."""

import datetime as dt


def validate_event(event):
    """Return human-readable schema violations without mutating the event."""
    errors = []
    if event.get("schema_version") != "junction-ground-truth-event-v1":
        errors.append("schema_version: must be junction-ground-truth-event-v1")
    if event.get("direction") not in {"entry", "exit"}:
        errors.append("direction: must be entry or exit")
    for field in (
        "schema_version", "event_id", "camera_view", "gate_id", "arm_id", "direction", "class",
    ):
        if not isinstance(event.get(field), str) or not event.get(field):
            errors.append(f"{field}: required non-empty string")
    observed = event.get("observed_crossing")
    if not isinstance(observed, dict):
        errors.append("observed_crossing: required object")
    else:
        point_form = "timestamp" in observed
        interval_form = "start" in observed or "end" in observed
        if point_form == interval_form:
            errors.append("observed_crossing: exactly one timestamp or start/end interval required")
        elif point_form:
            try:
                timestamp = dt.datetime.fromisoformat(observed["timestamp"])
                if timestamp.tzinfo is None:
                    errors.append("observed_crossing.timestamp: timezone required")
            except (TypeError, ValueError):
                errors.append("observed_crossing.timestamp: invalid ISO timestamp")
        else:
            try:
                start = dt.datetime.fromisoformat(observed["start"])
                end = dt.datetime.fromisoformat(observed["end"])
                if start.tzinfo is None or end.tzinfo is None:
                    errors.append("observed_crossing interval: timezone required")
                elif start > end:
                    errors.append("observed_crossing interval: start before end required")
            except (KeyError, TypeError, ValueError):
                errors.append("observed_crossing interval: valid start and end required")
    if not isinstance(event.get("provenance"), dict) or event["provenance"].get("method") != "independent_video_review":
        errors.append("provenance.method: must be independent_video_review")
    review = event.get("review")
    if not isinstance(review, dict) or review.get("state") not in {
        "pending", "reviewed", "insufficient_evidence", "rejected",
    }:
        errors.append("review.state: invalid review state")
    elif review["state"] == "reviewed":
        if not review.get("reviewer"):
            errors.append("review.reviewer: required for reviewed event")
        if not event.get("provenance", {}).get("evidence"):
            errors.append("provenance.evidence: reviewed event requires video evidence")
    return errors
