#!/usr/bin/env python3
"""Suggest pole-coordinate corrections for sites where the recorded pole GPS
disagrees badly with the OSM junction geometry (found via overlay verification:
range ladders run backwards because the pole record is displaced).

  python tools/pole_corrections.py  -> export/pole_corrections.csv

Rule: junction_dist_m > 40 means either the camera DB pole coordinate is wrong
or OSM's junction node is misplaced; the camera sees the junction, so we emit
both coordinates + distance + the matched-arm bearing for a human to adjudicate
in the admin console (or correct the field record on the next site visit)."""
import csv, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")

def main():
    arms = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    rows = []
    for site, v in sorted(arms.items()):
        dm = v.get("junction_dist_m")
        if v.get("junction_lat") and dm and dm > 40:
            rows.append({
                "site": site,
                "pole_lat": v["pole_lat"], "pole_lng": v["pole_lng"],
                "osm_junction_lat": v["junction_lat"], "osm_junction_lng": v["junction_lng"],
                "offset_m": dm, "n_arms_osm": len(v.get("arms", [])),
                "note": "pole record likely displaced; verify on map before any speed use",
            })
    out = os.path.join(ROOT, "export", "pole_corrections.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"[pole] {len(rows)} sites with junction offset > 40 m -> {out}")
    for r in rows:
        print(f"  {r['site']:34s} offset={r['offset_m']:6.1f}m pole=({r['pole_lat']},{r['pole_lng']})")

if __name__ == "__main__":
    main()
