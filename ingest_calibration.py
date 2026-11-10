#!/usr/bin/env python3
"""Ingest the phase2 calibration export into the pilot-owned analytics DB.

Source: calibration/ (mirrored from OneDrive Camera census/phase2_calibration_export).
Output: analytics.sqlite (SQLite) in the repo root. Idempotent: drops and
rebuilds the calibration tables on each run. This DB is the PILOT stack's
property — the VMS DB stays untouched until graduation (owner call 2026-10-30).

Also resolves export camera names against live VMS camera IDs (read-only DB
query) and stores vms_id on the cameras row when matched.

Usage: python3 ingest_calibration.py
"""
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.join(BASE, "calibration")
DB = os.path.join(BASE, "analytics.sqlite")


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip()).upper()


def load_csv(name):
    with open(os.path.join(CAL, name), newline="") as f:
        return list(csv.DictReader(f))


def vms_camera_map():
    sql = 'SELECT id, name FROM "Camera"'
    out = subprocess.run(
        ["docker", "exec", "vms-postgres-1", "psql", "-U", "vms_app", "-d", "vms",
         "-t", "-A", "-F", "\t", "-c", sql],
        timeout=60, capture_output=True, text=True, check=True,
    ).stdout
    m = {}
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) >= 2:
            m[norm(p[1])] = (p[0], p[1])
    return m


SCHEMA = """
CREATE TABLE sites (
  site TEXT PRIMARY KEY,
  junction_node INTEGER,
  junction_lat REAL, junction_lng REAL,
  junction_dist_m REAL,
  pole_lat REAL, pole_lng REAL,
  n_ways INTEGER
);
CREATE TABLE site_arms (
  site TEXT, bearing REAL, way_name TEXT, highway TEXT,
  walked_m REAL, direction TEXT, way_id INTEGER
);
CREATE TABLE cameras (
  camera TEXT PRIMARY KEY,
  vms_id TEXT, vms_name TEXT,
  site TEXT, grade TEXT, vlm_verdict TEXT,
  med_fit_px REAL, yaw_deg REAL, pitch_deg REAL, fov_deg REAL,
  pole_lat REAL, pole_lng REAL,
  covers_arm_toward TEXT, arm_bearing_deg REAL,
  h_ground_to_px TEXT, h_units TEXT,
  preview TEXT, vlm_note TEXT
);
CREATE TABLE pole_corrections (
  site TEXT PRIMARY KEY,
  pole_lat REAL, pole_lng REAL,
  osm_junction_lat REAL, osm_junction_lng REAL,
  offset_m REAL, n_arms_osm INTEGER, note TEXT
);
CREATE TABLE arm_assignment (
  site TEXT, camera TEXT, from_label TEXT,
  label_bearing REAL, arm_bearing REAL, delta_deg REAL,
  match TEXT, arm_way TEXT, arm_way_id INTEGER, dist_km REAL
);
CREATE INDEX idx_cameras_site ON cameras(site);
CREATE INDEX idx_arms_site ON site_arms(site);
CREATE INDEX idx_assign_cam ON arm_assignment(camera);
"""


def main():
    cams = json.load(open(os.path.join(CAL, "calibrated_cameras.json")))["cameras"]
    sites = json.load(open(os.path.join(CAL, "site_arms.json")))
    poles = load_csv("pole_corrections.csv")
    arms = load_csv("arm_assignment.csv")

    try:
        vms = vms_camera_map()
    except Exception as e:
        print(f"WARN: VMS DB lookup failed ({e}); vms_id left NULL", file=sys.stderr)
        vms = {}

    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)

    for site, s in sites.items():
        con.execute(
            "INSERT INTO sites VALUES (?,?,?,?,?,?,?,?)",
            (site, s.get("junction_node"), s.get("junction_lat"),
             s.get("junction_lng"), s.get("junction_dist_m"),
             s.get("pole_lat"), s.get("pole_lng"), s.get("n_ways")))
        for a in s.get("arms", []):
            con.execute(
                "INSERT INTO site_arms VALUES (?,?,?,?,?,?,?)",
                (site, a.get("bearing"), a.get("way"), a.get("highway"),
                 a.get("walked_m"), a.get("direction"), a.get("way_id")))

    matched = unmatched = 0
    for c in cams:
        v = vms.get(norm(c["camera"]))
        if v:
            vms_id, vms_name = v
            matched += 1
        else:
            vms_id = vms_name = None
            unmatched += 1
        con.execute(
            "INSERT INTO cameras VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c["camera"], vms_id, vms_name, c["site"], c["grade"],
             c["vlm_verdict"], c["med_fit_px"], c["yaw_deg"], c["pitch_deg"],
             c["fov_deg"], float(c["pole_lat"]), float(c["pole_lng"]),
             c["covers_arm_toward"], c["arm_bearing_deg"],
             json.dumps(c.get("H_ground_to_px")), c.get("h_units"),
             c.get("preview"), c.get("vlm_note")))

    for p in poles:
        con.execute(
            "INSERT INTO pole_corrections VALUES (?,?,?,?,?,?,?,?)",
            (p["site"], float(p["pole_lat"]), float(p["pole_lng"]),
             float(p["osm_junction_lat"]), float(p["osm_junction_lng"]),
             float(p["offset_m"]), int(p["n_arms_osm"] or 0), p["note"]))

    for a in arms:
        con.execute(
            "INSERT INTO arm_assignment VALUES (?,?,?,?,?,?,?,?,?,?)",
            (a["site"], a["camera"], a["from_label"],
             float(a["label_bearing"] or 0), float(a["arm_bearing"] or 0),
             float(a["delta_deg"] or 0), a["match"], a["arm_way"],
             a["arm_way_id"], float(a["dist_km"] or 0)))

    con.execute(
        "CREATE TABLE IF NOT EXISTS ingest_meta (key TEXT, value TEXT)")
    con.execute("INSERT INTO ingest_meta VALUES ('source', ?)", (CAL,))
    import datetime as dt
    con.execute("INSERT INTO ingest_meta VALUES ('ingested_at', ?)",
                (dt.datetime.now().astimezone().isoformat(timespec="seconds"),))
    con.commit()

    print(json.dumps({
        "db": os.path.relpath(DB, BASE),
        "sites": len(sites), "cameras": len(cams),
        "site_arms": sum(len(s.get("arms", [])) for s in sites.values()),
        "pole_corrections": len(poles), "arm_assignments": len(arms),
        "vms_name_match": {"matched": matched, "unmatched": unmatched},
        "unmatched": [c["camera"] for c in cams if norm(c["camera"]) not in vms],
    }, indent=2))
    con.close()


if __name__ == "__main__":
    main()
