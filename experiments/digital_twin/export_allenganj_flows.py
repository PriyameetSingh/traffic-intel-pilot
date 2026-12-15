"""Publish aggregate-only intervals for the Allenganj map."""
import json
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path

source = Path("local-captures/allenganj-pcu-demo-v1.json")
target = Path("digital-twin/public/data/traffic/allenganj/flows.json")


def export(report):
    if report["status"] != "proposal_only" or report["policy"]["status"] != "illustrative":
        raise ValueError("Expected illustrative proposal report")
    rows = []
    for row in report["intervals"]:
        if row["minutes"] != 5:
            continue
        if row["coverage"] == "unavailable" or row["vehicles"] is None:
            raise ValueError("Missing interval")
        rows.append(dict(start=row["start"], arm=row["arm"], movement=row["movement"],
                         count=row["vehicles"], pcu=row["subtotal"], excluded=row["excluded"],
                         lostMs=row["excluded_ms"],
                         classes={c["label"]: c["count"] for c in row["components"]}))
    return dict(policy=report["policy"]["id"], version=report["policy"]["version"],
                calendar=report["input_sha256"]["calendar"], rows=rows)


def audit_turns(payload, folder):
    if sha256((folder / "calendar.csv").read_bytes()).hexdigest() != payload["calendar"]:
        raise ValueError("Calendar mismatch")
    groups = {}
    for path in folder.glob("*-kept.jsonl"):
        with path.open(encoding="utf-8") as handle:
            for event in map(json.loads, handle):
                status = event["turn_status"]
                if status not in {"entry_without_exit", "exit_without_entry", "exit_before_entry",
                                  "u_turn_not_permitted"}:
                    raise ValueError("Review changed turn evidence before publishing")
                t = datetime.fromisoformat(event["ts"])
                key = (int(t.timestamp()) // 300, event["arm_id"], event["movement"])
                groups.setdefault(key, Counter())[status] += 1
    for row in payload["rows"]:
        key = (int(datetime.fromisoformat(row["start"]).timestamp()) // 300,
               row["arm"], row["movement"])
        reasons = groups.pop(key, Counter())
        if sum(reasons.values()) != row["count"]:
            raise ValueError("Event and survey totals differ")
        row["unresolved"] = reasons
    if groups:
        raise ValueError("Unexpected events outside the survey")


if __name__ == "__main__":
    payload = export(json.loads(source.read_bytes()))
    audit_turns(payload, Path("local-captures/allenganj-refined-v1"))
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
