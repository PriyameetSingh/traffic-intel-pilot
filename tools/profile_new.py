#!/usr/bin/env python3
"""Profile frames from a newly-online batch, matching the Phase-1 profile schema.

  python tools/profile_new.py [--dir newly-available-20261023/newly-available-20261023]

Reads JP                                   Gs from the batch dir, calls the VLM
(VLM_BASE_URL/VLM_API_KEY/VLM_MODEL) for a structured scene profile, and writes
census/profiles/<STEM>.json compatible with the rest of the chain.

Then:
  python tools/profile_new.py polefix
fills missing _lat/_lng by geocoding the derived site name (Google, cached in
geo/site_geocode_cache.json) and flags the profile with "_pole_est": true.

Then: geocode_pipeline extract|geocode → osm_arms.py → overlay_fit.py →
vlm_verify.py --retry-errors → export_handoff.py
"""
import base64, concurrent.futures as cf, json, os, re, sys, time
import urllib.parse, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH = os.path.join(ROOT, "newly-available-20261023", "newly-available-20261023")
FRAMES = os.path.join(ROOT, "frames")
PROFILES = os.path.join(ROOT, "census", "profiles")
GEO = os.path.join(ROOT, "geo")
SITE_CACHE = os.path.join(GEO, "site_geocode_cache.json")

def load_dotenv():
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def jpeg_size(path):
    with open(path, "rb") as f:
        d = f.read()
    i = 2
    while i < len(d) - 9:
        if d[i] != 0xFF:
            i += 1; continue
        m = d[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = int.from_bytes(d[i+5:i+7], "big"), int.from_bytes(d[i+7:i+9], "big")
            return w, h
        if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
            i += 2; continue
        i += 2 + int.from_bytes(d[i+2:i+4], "big")
    return 1920, 1080

PROMPT_TMPL = """You are profiling one frame from a permanent traffic CCTV camera in Kanpur, India, for a camera-calibration census. Frame is {w}x{h} pixels (pixel coords 0..{w}, top-left origin).

Respond with ONE minified JSON object, no prose, no markdown fences, exactly this schema:
{{"scene_summary": "one sentence",
 "captured_conditions": {{"time_of_day": "day|dusk|night", "visibility": "clear|haze|poor|glare"}},
 "road_geometry": {{"kind": "four_arm_chauraha|t_junction|mid_block|flyover|other", "junction_arms_visible": 0, "lanes_main_carriageway": 0, "divided": false, "median_type": "none|painted|concrete|metal", "service_lane_visible": false, "footpath_visible": false, "footpath_condition": "good|encroached|damaged|none", "crosswalk_visible": false, "crosswalk_condition": "clear|faded|none", "traffic_signal_visible": false, "road_markup_quality": "clear|faded|worn|none"}},
 "camera_view": {{"mount_height_hint": "low_pole|medium_pole|high_mast|building", "tilt": "steep|moderate", "ground_plane_share": 0.0, "usability_for_analytics": "good|marginal|poor", "issues": ["cable_occlusion","overgrown","glare","tilted","blur","other"] or []}},
 "gcp_candidates": [  // 6-10 FIXED ground-plane landmarks: crosswalk/lane-marking corners, kerb joints, median noses, pole bases, building corners, manholes. Pixel coords within frame.
   {{"x": 0, "y": 0, "kind": "crosswalk_corner|lane_marking_corner|kerb|road_edge|pole_base|building_corner|manhole|other", "desc": "8 words max", "confidence": "high|medium|low"}}],
 "scene_context": {{"land_use": "commercial|residential|mixed|other", "notable_fixed_objects": [] or ["billboard","stalls_encroaching","trees","flags"], "overlay_text_visible": "TRANSCRIBE all burned-in OSD text verbatim incl. timestamp and any From/Camera labels, or "" }},
 "traffic_snapshot": {{"vehicles_visible": {{"car":0,"bus_or_truck":0,"auto_rickshaw":0,"two_wheeler":0,"cycle":0,"pedestrians":0}}, "current_density": "empty|light|moderate|heavy|jam", "parked_vehicles_on_carriageway": false}},
 "calibration_priority": "high|medium|low",
 "calibration_priority_reason": "one clause: landmark spread & quality"}}
Rules: ground_plane_share = fraction of frame showing road surface (0-1). gcp_candidates must be static features (never vehicles/people), spread foreground-to-background, at least 4 with high/medium confidence for a good camera. ESCAPE quotes inside strings."""

def registry_names():
    pr = json.load(open(os.path.join(ROOT, "probe_report.json"), encoding="utf-8"))
    return { re.sub(r"[\s_]+", "", c["name"]).upper(): c["name"] for c in pr["cameras"] }

def call_vlm(base, key, model, img_path, w, h, retries=2):
    b64 = base64.b64encode(open(img_path, "rb").read()).decode()
    body = json.dumps({"model": model, "temperature": 0, "max_tokens": 20000,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT_TMPL.format(w=w, h=h)},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]}).encode()
    for a in range(retries + 1):
        try:
            req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=900) as r:
                data = json.load(r)
            txt = data["choices"][0]["message"]["content"]
            # profile JSON nests 3 deep (traffic_snapshot.vehicles_visible.<k>) —
            # regex alternation caps at 2; scan by brace-balance instead.
            dec = json.JSONDecoder()
            for m in re.finditer(r"\{", txt):
                try:
                    d, _ = dec.raw_decode(txt[m.start():])
                except json.JSONDecodeError:
                    continue
                if isinstance(d, dict) and all(k in d for k in (
                        "scene_summary", "road_geometry", "camera_view", "gcp_candidates",
                        "scene_context", "traffic_snapshot", "calibration_priority")):
                    return d
            raise ValueError("no schema-valid JSON in VLM response, tail: " + txt[-200:])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError(f"auth failed: {e.code}")
            if a == retries:
                raise
        except (ValueError, KeyError):
            if a == retries:
                raise
        time.sleep(2 * (a + 1))

def main():
    load_dotenv()
    base = os.environ.get("VLM_BASE_URL", "")
    key = os.environ.get("VLM_API_KEY", "")
    model = os.environ.get("VLM_MODEL", "kimi-k2.6")
    if not (base and key):
        sys.exit("VLM_BASE_URL/VLM_API_KEY missing")
    reg = registry_names()
    norm = lambda s: re.sub(r"[\s_]+", "", s).upper()
    jpgs = sorted(f for f in os.listdir(BATCH) if f.lower().endswith(".jpg"))
    def canonical(stem):
        n = norm(stem)
        return reg.get(n, stem.replace("_", " ").strip())  # registry name or spaced stem

    def one(fn):
        stem = fn[:-4]
        cam = canonical(stem)
        out_fn = os.path.join(PROFILES, stem + ".json")
        if os.path.exists(out_fn):
            return cam, "cached"
        # copy frame into frames/ for downstream render stages
        dst = os.path.join(FRAMES, fn)
        if not os.path.exists(dst):
            with open(os.path.join(BATCH, fn), "rb") as fi, open(dst, "wb") as fo:
                fo.write(fi.read())
        w, h = jpeg_size(dst)
        d = call_vlm(base, key, model, dst, w, h)
        d.update({"_camera_name": cam, "_frame": fn,
                  "_captured_at": "2026-10-23", "_model": model,
                  "_lat": "", "_lng": "", "_ward": "", "_zone": ""})
        json.dump(d, open(out_fn, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return cam, f"ok ({len(d.get('gcp_candidates', []))} GCPs)"

    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(one, fn): fn for fn in jpgs}
        ok = 0
        for i, fut in enumerate(cf.as_completed(futs), 1):
            fn = futs[fut]
            try:
                cam, st = fut.result()
                ok += st.startswith(("ok", "cached"))
                print(f"  [{i}/{len(jpgs)}] {cam:44s} {st}", flush=True)
            except Exception as e:
                print(f"  [{i}/{len(jpgs)}] {futs[fut]:44s} FAIL {e}", flush=True)
    print(f"[profile] {ok}/{len(jpgs)} profiled -> census/profiles/")

CAM_SUFFIX = re.compile(r"[_ ](?:BOX\s?\d|Box\s?\d|box\s?\d|PTZ)$", re.I)

def site_name_of(cam):
    s = CAM_SUFFIX.sub("", cam).strip()
    s = re.sub(r"_?ITMS_Pole(_accidental)?_?", " ", s)           # ITMS pole tags
    s = re.sub(r"[_ ]+", " ", s).strip(" -_.")
    return s

def polefix():
    """Geocode site names for profiles lacking _lat/_lng; write back + flag."""
    load_dotenv()
    import geocode_pipeline as gp  # tools/ is on sys.path below
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    cache = json.load(open(SITE_CACHE, encoding="utf-8")) if os.path.exists(SITE_CACHE) else {}
    fixed = failed = 0
    from math import radians, cos, sin, asin, sqrt
    KANPUR = (26.4499, 80.3319)
    for fn in sorted(os.listdir(PROFILES)):
        if not fn.endswith(".json"):
            continue
        p = os.path.join(PROFILES, fn)
        d = json.load(open(p, encoding="utf-8"))
        if d.get("_lat"):
            continue
        site = site_name_of(d["_camera_name"])
        if site not in cache:
            q_variants = [site + ", Kanpur", site + ", Kanpur Nagar, Uttar Pradesh"]
            hit = None
            for q in q_variants:
                for tag, fn_ in (("places", gp.google_places), ("gcapi", gp.google_geocode)):
                    try:
                        hit = fn_(q, key)
                    except Exception as e:
                        print(f"  {tag} err {q!r}: {e}")
                        hit = None
                    time.sleep(0.2)
                    if hit:
                        break
                if hit:
                    break
            if not hit:
                try:
                    hit = gp.nominatim(q_variants[0])
                except Exception:
                    hit = None
                time.sleep(1.1)
            cache[site] = hit or {"miss": True}
            def km(a, b, c, dd):
                p1, p2 = radians(a), radians(c)
                dph, dlm = radians(c - a), radians(dd - b)
                h = sin(dph/2)**2 + cos(p1)*cos(p2)*sin(dlm/2)**2
                return 2 * 6371.0088 * asin(sqrt(h))
        hit = cache[site]
        if hit.get("miss") or "lat" not in hit:
            print(f"  MISS {site!r} ({d['_camera_name']})")
            failed += 1
            continue
        dist = km(hit["lat"], hit["lng"], *KANPUR)
        d["_lat"], d["_lng"] = str(hit["lat"]), str(hit["lng"])
        d["_pole_est"] = True
        d["_pole_est_via"] = f"site-name geocode: {hit.get('name','')[:60]} ({dist:.1f}km from centre)"
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        mark = "" if dist <= 20 else "  <-- FAR FROM KANPUR, REVIEW"
        print(f"  OK   {site:40s} -> {hit.get('name','')[:55]} ({dist:.1f}km){mark}")
        fixed += 1
    os.makedirs(GEO, exist_ok=True)
    json.dump(cache, open(SITE_CACHE, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"[polefix] {fixed} profiles geocoded, {failed} misses -> {SITE_CACHE}")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "polefix":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        polefix()
    else:
        main()

