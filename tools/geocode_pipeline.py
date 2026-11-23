#!/usr/bin/env python3
"""Overlay-label -> geocode -> bearing pipeline.

Usage:
  python tools/geocode_pipeline.py extract                 # census/profiles/ -> geo/from_labels.csv
  python tools/geocode_pipeline.py geocode [--provider google|nominatim|both] [--limit N]
  python tools/geocode_pipeline.py bearings                # recompute bearings/dist from cache, no network

API key: env GOOGLE_MAPS_API_KEY or --key. Never written to disk by this tool.
All geocodes cached in geo/geocode_cache.json; re-runs cost nothing.
"""
import csv, json, math, os, re, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
PROFILES = os.path.join(ROOT, "census", "profiles")
CACHE = os.path.join(GEO, "geocode_cache.json")
CSV_OUT = os.path.join(GEO, "from_labels.csv")
JSONL_OUT = os.path.join(GEO, "geocode_results.jsonl")

KANPUR_CENTER = (26.4499, 80.3319)   # city-level locationBias
BIAS_RADIUS_M = 35000
NOMINATIM_UA = "kanpur-census-calibration/1.0 (municipal traffic project)"

CAM_SUFFIX = re.compile(r"[_ ](?:BOX\s?\d|Box\s?\d|box\s?\d|PTZ)$", re.I)
FROM_RE = re.compile(r"(?:From|To)\s+([^|;]+)", re.I)  # From/To: camera covers arm toward X
DATE_RE = re.compile(r"\d{2}-\d{2}-\d{4}")

# ---------------------------------------------------------------- extract ----

def site_of(camera):
    return CAM_SUFFIX.sub("", camera).strip()

def clean_variants(label):
    """Query variants, most-literal first. Handles OCR truncations the VLM saw."""
    base = " ".join(label.split())
    v = [base]
    no_paren = re.sub(r"\(.*$", "", base).strip()
    if no_paren and no_paren != base:
        v.append(no_paren)
    fixed = re.sub(r"\bMRKT\b", "Market", no_paren or base, flags=re.I)
    fixed = re.sub(r"\s+Back$", "", fixed, flags=re.I).strip()
    if fixed and fixed not in v:
        v.append(fixed)
    return v

def extract():
    os.makedirs(GEO, exist_ok=True)
    rows = []
    for fn in sorted(os.listdir(PROFILES)):
        if not fn.endswith(".json"):
            continue
        d = json.load(open(os.path.join(PROFILES, fn), encoding="utf-8"))
        raw = (d.get("scene_context") or {}).get("overlay_text_visible") or ""
        m = FROM_RE.search(raw)
        if not m:
            continue
        label = " ".join(m.group(1).split())
        rows.append({
            "site": site_of(d["_camera_name"]),
            "camera": d["_camera_name"],
            "from_label": label,
            "variants": " | ".join(clean_variants(label)),
            "pole_lat": d.get("_lat", ""),
            "pole_lng": d.get("_lng", ""),
            "usability": d.get("camera_view", {}).get("usability_for_analytics", ""),
            "calib_priority": d.get("calibration_priority", ""),
            "overlay_raw": raw,
            "profile": fn,
        })
    rows.sort(key=lambda r: (r["site"], r["camera"]))
    with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    n_sites = len({r["site"] for r in rows})
    n_labels = len({r["from_label"].lower() for r in rows})
    print(f"[extract] {len(rows)} cameras, {n_sites} sites, {n_labels} distinct labels -> {CSV_OUT}")

# --------------------------------------------------------------- geocode ----

def load_cache():
    if os.path.exists(CACHE):
        return json.load(open(CACHE, encoding="utf-8"))
    return {}

def save_cache(c):
    tmp = CACHE + ".tmp"
    json.dump(c, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.replace(tmp, CACHE)

def google_places(query, key):
    url = "https://places.googleapis.com/v1/places:searchText"
    body = json.dumps({
        "textQuery": query,
        "locationBias": {"circle": {"center": {
            "latitude": KANPUR_CENTER[0], "longitude": KANPUR_CENTER[1]},
            "radius": BIAS_RADIUS_M}},
        "maxResultCount": 1,
    }).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "X-Goog-Api-Key": key,
        "X-Goog-FieldMask": "places.displayName,places.formattedAddress,places.location,places.types",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e
    places = data.get("places") or []
    if not places:
        return None
    p = places[0]
    return {"provider": "google", "name": p.get("displayName", {}).get("text", ""),
            "address": p.get("formattedAddress", ""),
            "lat": p["location"]["latitude"], "lng": p["location"]["longitude"],
            "types": ",".join(p.get("types", []))}

def google_geocode(query, key):
    """Geocoding API fallback — better for locality/area names than POI search."""
    url = ("https://maps.googleapis.com/maps/api/geocode/json?region=in&"
           + urllib.parse.urlencode({
               "components": "country:IN|administrative_area:Uttar Pradesh",
               "address": query, "key": key}))
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    res = data.get("results") or []
    if data.get("status") not in ("OK", "ZERO_RESULTS"):
        raise RuntimeError(f"gcapi status {data.get('status')}: {data.get('error_message','')[:200]}")
    if not res:
        return None
    x = res[0]
    loc = x["geometry"]["location"]
    return {"provider": "google_geocode", "name": x.get("formatted_address", "")[:80],
            "address": x.get("formatted_address", ""), "lat": loc["lat"],
            "lng": loc["lng"], "types": ",".join(x.get("types", []))}

def nominatim(query):
    url = ("https://nominatim.openstreetmap.org/search?format=json&limit=1"
           "&countrycodes=in&q=" + urllib.parse.quote(query))
    req = urllib.request.Request(url, headers={"User-Agent": NOMINATIM_UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if not res:
        return None
    x = res[0]
    return {"provider": "nominatim", "name": x.get("display_name", "")[:80],
            "address": x.get("display_name", ""), "lat": float(x["lat"]),
            "lng": float(x["lon"]), "types": x.get("type", "")}

def geocode(provider, key, limit):
    if provider in ("google", "both") and not key:
        sys.exit("GOOGLE_MAPS_API_KEY not set (env var or --key)")
    rows = list(csv.DictReader(open(CSV_OUT, encoding="utf-8")))
    if not rows:
        sys.exit("run extract first")
    # distinct labels -> geocode once, share across cameras at same site
    labels = {}
    for r in rows:
        labels.setdefault(r["from_label"], [v.strip() for v in r["variants"].split("|")])
    cache = load_cache()
    done = 0
    for label, variants in sorted(labels.items()):
        if limit and done >= limit:
            break
        if label in cache and cache[label].get("status") == "hit":
            continue
        hit = None
        tried = []
        for v in variants:
            for suffix in (", Kanpur", ", Kanpur Nagar, Uttar Pradesh"):
                q = v + suffix
                tried.append(q)
                if provider in ("google", "both"):
                    for fn, tag in ((google_places, "places"),
                                    (google_geocode, "gcapi")):
                        try:
                            hit = fn(q, key)
                        except Exception as e:
                            print(f"  {tag} err {q!r}: {e}")
                            hit = None
                        time.sleep(0.2)
                        if hit:
                            break
                    if hit:
                        break
                if provider in ("nominatim", "both"):
                    try:
                        hit = nominatim(q)
                    except Exception as e:
                        print(f"  nominatim err {q!r}: {e}")
                        hit = None
                    time.sleep(1.1)
                    if hit:
                        break
            if hit:
                break
        hit = hit or {}
        cache[label] = {"status": "hit" if hit else "miss", "tried": tried, **hit}
        done += 1
        print(f"  [{'HIT' if hit else 'miss'}] {label} ({done}/{len(labels)})")
        if done % 10 == 0:
            save_cache(cache)
    save_cache(cache)
    print(f"[geocode] cache: {sum(1 for c in cache.values() if c['status']=='hit')}"
          f"/{len(cache)} labels hit -> {CACHE}")
    emit_results(rows, cache)

# ---------------------------------------------------------------- shared ----

def haversine_km(a_lat, a_lng, b_lat, b_lng):
    R = 6371.0088
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = math.radians(b_lat - a_lat), math.radians(b_lng - a_lng)
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

def bearing_deg(a_lat, a_lng, b_lat, b_lng):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lng - a_lng)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1)*math.sin(p2) - math.sin(p1)*math.cos(p2)*math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def emit_results(rows, cache):
    out = []
    for r in rows:
        c = cache.get(r["from_label"], {})
        rec = {k: r[k] for k in ("site", "camera", "from_label", "pole_lat",
                                 "pole_lng", "usability", "calib_priority")}
        rec["geo_status"] = c.get("status", "pending")
        if c.get("status") == "hit":
            rec.update(geo_name=c.get("name"), geo_provider=c.get("provider"),
                       geo_lat=c.get("lat"), geo_lng=c.get("lng"),
                       geo_types=c.get("types"))
            try:
                plat, plng = float(r["pole_lat"]), float(r["pole_lng"])
                d = haversine_km(plat, plng, c["lat"], c["lng"])
                rec["dist_km"] = round(d, 2)
                rec["bearing_deg"] = round(bearing_deg(plat, plng, c["lat"], c["lng"]), 1)
                rec["flag"] = ("far_bearing_only" if d > 3 else
                               "ok" if r["pole_lat"] else "no_pole_gps")
            except (TypeError, ValueError):
                rec["flag"] = "no_pole_gps"
        with open(JSONL_OUT, "a", encoding="utf-8") as f:
            pass
        out.append(rec)
    with open(JSONL_OUT, "w", encoding="utf-8") as f:
        for rec in out:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    hits = sum(1 for r in out if r["geo_status"] == "hit")
    print(f"[results] {hits}/{len(out)} cameras geocoded -> {JSONL_OUT}")

def bearings():
    rows = list(csv.DictReader(open(CSV_OUT, encoding="utf-8")))
    emit_results(rows, load_cache())

# ------------------------------------------------------------------ main ----

def load_dotenv():
    p = os.path.join(ROOT, ".env")
    if not os.path.exists(p):
        return
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

if __name__ == "__main__":
    load_dotenv()
    args = sys.argv[1:]
    if not args or args[0] not in ("extract", "geocode", "bearings"):
        sys.exit(__doc__)
    cmd = args[0]
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    provider = "both" if key else "nominatim"
    limit = 0
    i = 1
    while i < len(args):
        if args[i] == "--provider": provider = args[i+1]; i += 2
        elif args[i] == "--key": key = args[i+1]; i += 2
        elif args[i] == "--limit": limit = int(args[i+1]); i += 2
        else: sys.exit(f"unknown arg {args[i]}")
    if cmd == "extract":
        extract()
    elif cmd == "geocode":
        geocode(provider, key, limit)
    else:
        bearings()
