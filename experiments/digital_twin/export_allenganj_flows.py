"""Publish aggregate-only intervals for the Allenganj map."""
import json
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


if __name__ == "__main__":
    target.write_text(json.dumps(export(json.loads(source.read_bytes())), indent=2) + "\n", encoding="utf-8")
