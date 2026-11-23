#!/usr/bin/env python3
"""Export the Phase-2 calibration handoff package into export/.

  python tools/export_handoff.py

Outputs:
  export/calibrated_cameras.csv    - cameras with solved H: params, grade, verdict, preview
  export/calibrated_cameras.json   - same + full H matrix (machine form for GovVMS ingest)
  export/operator_queue.csv        - everything needing a human, with reason + suggested action
  export/worklist_offline.csv      - 375 unreachable cameras (maintenance)
  export/worklist_maintenance.csv  - online-but-defective: dead clocks, occlusion, poor views
"""
import csv, glob, json, os, re
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
EXP = os.path.join(ROOT, "export")

def re_site(s):
    return "".join(c if c.isalnum() else "_" for c in s)[:80]

def main():
    os.makedirs(EXP, exist_ok=True)
    fit = json.load(open(os.path.join(GEO, "overlay_fit.json"), encoding="utf-8"))
    ver = {}
    p = os.path.join(GEO, "vlm_verify.json")
    if os.path.exists(p):
        ver = json.load(open(p, encoding="utf-8"))
    armas = {}
    ap = os.path.join(GEO, "arm_assignment.csv")
    if os.path.exists(ap):
        for r in csv.DictReader(open(ap, encoding="utf-8")):
            armas[r["camera"]] = r
    geo_rows = {}
    for l in open(os.path.join(GEO, "geocode_results.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        geo_rows[r["camera"]] = r
    profs = {}
    for fn in glob.glob(os.path.join(ROOT, "census", "profiles", "*.json")):
        d = json.load(open(fn, encoding="utf-8"))
        profs[d["_camera_name"]] = d

    # ---- calibrated cameras
    calib_rows, calib_json = [], {"cameras": []}
    for cam, v in sorted(fit.items()):
        if "H_ground_to_px" not in v:
            continue
        ans = ver.get(cam, {})
        g = geo_rows.get(cam, {})
        row = {"camera": cam, "site": v.get("site"),
               "grade": v.get("grade"), "vlm_verdict": ans.get("verdict", ""),
               "med_fit_px": v.get("med_px"),
               "yaw_deg": v.get("params", {}).get("yaw"),
               "pitch_deg": v.get("params", {}).get("pitch"),
               "fov_deg": v.get("params", {}).get("fov"),
               "pole_lat": g.get("pole_lat"), "pole_lng": g.get("pole_lng"),
               "covers_arm_toward": armas.get(cam, {}).get("from_label", ""),
               "arm_bearing_deg": v.get("arm_bearing"),
               "preview": f"geo/previews_fit/{re_site(cam)}.png",
               "vlm_note": str(ans.get("one_line_reason", ""))[:160]}
        calib_rows.append(row)
        calib_json["cameras"].append({**row,
                                      "H_ground_to_px": v["H_ground_to_px"],
                                      "H_units": "meters relative to junction node; image px"})
    with open(os.path.join(EXP, "calibrated_cameras.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(calib_rows[0].keys()))
        w.writeheader(); w.writerows(calib_rows)
    json.dump(calib_json, open(os.path.join(EXP, "calibrated_cameras.json"), "w",
                               encoding="utf-8"), indent=1)

    # ---- operator queue: every profiled camera not fully auto-verified
    q = []
    for cam, d in sorted(profs.items()):
        grade = fit.get(cam, {}).get("grade")
        if grade == "auto_fit_ok":
            continue
        ans = ver.get(cam, {})
        reason, action = "not processed", "queue: operator UI, manual 4+ point calibration"
        if d["camera_view"].get("usability_for_analytics") == "poor":
            reason = "poor view (occlusion/tilt/rubble): " + ", ".join(d["camera_view"].get("issues") or [])
            action = "camera-fix ticket first; recalibrate after physical fix"
        elif grade == "auto_fit_low_conf":
            reason = f"auto-fit unverified (med {fit[cam]['med_px']}px; VLM: {ans.get('verdict','-')})"
            action = "verify preview, nudge yaw/pitch/FOV warm start, accept"
        elif grade == "needs_operator":
            note = str(ans.get("one_line_reason", ""))
            reason = ("vlm_bad: " + note[:140]) if note else "auto-fit failed to converge"
            action = ("manual calibration; suspect 180° arm-direction flip or pole-GPS offset"
                      if "ring" in note.lower() or "flip" in note.lower()
                      else "manual calibration with arm-bearing warm start")
        elif cam in armas:
            a = armas[cam]
            if a["match"] == "none":
                reason = f"label '{a['from_label']}' Δ{a['delta_deg']}° off every OSM arm"
                action = "confirm geocode/label, then manual calibration"
            else:
                reason = "insufficient VLM ground points for auto fit"
                action = "manual calibration with arm-bearing warm start"
        elif cam in geo_rows:
            reason = "no usable overlay label" ; action = "manual 4+ point calibration"
        q.append({"camera": cam, "site": re.sub(r"[_ ](BOX\s?\d|Box\s?\d|box\s?\d|PTZ)$", "", cam).strip(),
                  "grade_or_status": grade or d["camera_view"].get("usability_for_analytics", ""),
                  "reason": reason, "suggested_action": action})
    with open(os.path.join(EXP, "operator_queue.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(q[0].keys()))
        w.writeheader(); w.writerows(q)

    # ---- offline worklist
    pr = json.load(open(os.path.join(ROOT, "probe_report.json"), encoding="utf-8"))
    off = [{"camera": c["name"], "host": c["host"], "health": c["health"],
            "last_seen": c.get("last", ""), "error": c.get("error", "")}
           for c in pr["cameras"] if not c["reachable"]]
    with open(os.path.join(EXP, "worklist_offline.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(off[0].keys()))
        w.writeheader(); w.writerows(off)

    # ---- maintenance: dead clocks + occlusion + STALLED-but-up
    m = []
    for cam, d in sorted(profs.items()):
        t = (d.get("scene_context") or {}).get("overlay_text_visible") or ""
        dm = re.search(r"(\d{2})-(\d{2})-(\d{4})", t)
        issues = d["camera_view"].get("issues") or []
        if dm:
            try:
                dt = datetime(int(dm.group(3)), int(dm.group(1)), int(dm.group(2)))
                if abs((dt - datetime(2026, 10, 16)).days) > 30:
                    m.append({"camera": cam, "defect": f"clock wrong: OSD shows {dm.group(0)}",
                              "severity": "medium", "evidence": d["_frame"]})
            except ValueError:
                pass
        if "cable_occlusion" in issues or "overgrown" in issues:
            m.append({"camera": cam, "defect": "+".join(issues), "severity": "high",
                      "evidence": d["_frame"]})
    for c in pr["cameras"]:
        if c["health"] == "STALLED" and c["reachable"]:
            m.append({"camera": c["name"], "defect": "recorder STALLED but RTSP up (check recorder config)",
                      "severity": "medium", "evidence": ""})
    with open(os.path.join(EXP, "worklist_maintenance.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(m[0].keys()))
        w.writeheader(); w.writerows(m)

    print(f"[export] calibrated={len(calib_rows)} queue={len(q)} "
          f"offline={len(off)} maintenance={len(m)} -> {EXP}")

if __name__ == "__main__":
    main()
