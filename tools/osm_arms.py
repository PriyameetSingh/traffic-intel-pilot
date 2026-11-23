#!/usr/bin/env python3
"""Match camera label-bearings to physical junction arms from OSM.

  python tools/osm_arms.py [--limit N] [--probe SITE]

Fetches way[highway] geometry within 300 m of each pole (Overpass, cached in
geo/overpass_cache/), finds the junction node, walks 75 m along each arm to get
its bearing, then assigns every camera's label-bearing (geo/geocode_results.jsonl)
to the nearest arm. Writes:
  geo/site_arms.json      per-site arm inventory
  geo/arm_assignment.csv  per-camera: label-bearing -> arm-bearing, delta, match
"""
import csv, json, math, os, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
RESULTS = os.path.join(GEO, "geocode_results.jsonl")
OCACHE = os.path.join(GEO, "overpass_cache")
ARMS_JSON = os.path.join(GEO, "site_arms.json")
ASSIGN_CSV = os.path.join(GEO, "arm_assignment.csv")
OVERPASS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.nchc.org.tw/api/interpreter"]
UA = "kanpur-census-arm-matching/1.0"

FETCH_RADIUS_M = 300
JUNCTION_MAX_M = 120      # junction node must be this close to pole
ARM_WALK_M = 75           # how far along a way we measure the arm bearing
DEDUPE_DEG = 14           # arms closer than this are the same carriageway pair
MATCH_HIGH_DEG = 20
MATCH_MED_DEG = 35

# ---------------------------------------------------------------- geo ----

def haversine_m(a_lat, a_lng, b_lat, b_lng):
    R = 6371008.8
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

def circ_delta(a, b):
    return abs((a - b + 180) % 360 - 180)

# ------------------------------------------------------------ overpass ----

def fetch_ways(site, lat, lng):
    cache_fn = os.path.join(OCACHE, re_site(site) + ".json")
    if os.path.exists(cache_fn):
        return json.load(open(cache_fn, encoding="utf-8"))
    return None  # filled by batch_fetch_missing

def batch_fetch_missing(missing):
    """One Overpass request per chunk of sites; attribute ways by distance."""
    if not missing:
        return
    os.makedirs(OCACHE, exist_ok=True)
    CHUNK = 8
    for ci in range(0, len(missing), CHUNK):
        chunk = missing[ci:ci + CHUNK]
        clauses = "".join(
            f"way(around:{FETCH_RADIUS_M},{s['pole_lat']},{s['pole_lng']})[highway];"
            for s in chunk)
        q = f"[out:json][timeout:90];({clauses});out geom;"
        body = urllib.parse.urlencode({"data": q}).encode()
        data = None
        last_err = None
        for attempt in range(6):
            ep = OVERPASS[attempt % len(OVERPASS)]
            try:
                req = urllib.request.Request(ep, data=body, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = json.load(r)
                break
            except Exception as e:
                last_err = e
                time.sleep(min(2 ** attempt + 2, 20))
        if data is None:
            raise RuntimeError(f"batch chunk failed on all mirrors: {last_err}")
        ways = [e for e in data.get("elements", []) if e.get("type") == "way"]
        for s in chunk:
            near = [w for w in ways if any(
                haversine_m(s["pole_lat"], s["pole_lng"], g["lat"], g["lon"])
                <= FETCH_RADIUS_M + 20 for g in w.get("geometry", []))]
            json.dump({"elements": near},
                      open(os.path.join(OCACHE, re_site(s["site"]) + ".json"), "w",
                           encoding="utf-8"))
        print(f"  [batch] fetched {len(chunk)} sites ({len(ways)} ways)")
        time.sleep(5)

def re_site(site):
    return "".join(c if c.isalnum() else "_" for c in site)[:80]

# ------------------------------------------------------------- geometry ----

HW_RANK = {"motorway": 6, "trunk": 6, "primary": 5, "secondary": 4,
           "tertiary": 3, "residential": 2, "service": 1, "unclassified": 1}

def arms_for_site(pole_lat, pole_lng, ways):
    """Return junction info + arm list for a site."""
    ref_count, node_pos = {}, {}
    for w in ways:
        for n, g in zip(w.get("nodes", []), w.get("geometry", [])):
            ref_count[n] = ref_count.get(n, 0) + 1
            node_pos[n] = (g["lat"], g["lon"])
    if not ref_count:
        return None
    cands = [n for n, c in ref_count.items() if c >= 2
             and haversine_m(pole_lat, pole_lng, *node_pos[n]) <= JUNCTION_MAX_M]
    if cands:
        jn = max(cands, key=lambda n: (ref_count[n],
                 -haversine_m(pole_lat, pole_lng, *node_pos[n])))
    else:  # no multi-way node nearby: pole may sit mid-block; use nearest node
        jn = min(ref_count, key=lambda n: haversine_m(pole_lat, pole_lng, *node_pos[n]))
    jpos = node_pos[jn]
    arms = []
    for w in ways:
        nodes, geom = w.get("nodes", []), w.get("geometry", [])
        if jn not in nodes:
            continue
        i = nodes.index(jn)
        for step, direction in ((1, "fwd"), (-1, "rev")):
            dist, j = 0.0, i
            end = None
            while 0 <= j + step < len(nodes):
                a, b = geom[j], geom[j + step]
                seg = haversine_m(a["lat"], a["lon"], b["lat"], b["lon"])
                dist += seg
                j += step
                end = (b["lat"], b["lon"])
                if dist >= ARM_WALK_M:
                    break
            if end and dist >= 15:   # ignore stub arms
                arms.append({
                    "bearing": round(bearing_deg(jpos[0], jpos[1], *end), 1),
                    "way": (w.get("tags") or {}).get("name") or (w.get("tags") or {}).get("ref") or "",
                    "highway": (w.get("tags") or {}).get("highway", ""),
                    "walked_m": round(dist), "direction": direction, "way_id": w["id"],
                })
    arms.sort(key=lambda a: a["bearing"])
    deduped = []
    for a in arms:
        if deduped and circ_delta(a["bearing"], deduped[-1]["bearing"]) < DEDUPE_DEG:
            prev = deduped[-1]
            better = max((prev, a), key=lambda x: (bool(x["way"]),
                     HW_RANK.get(x["highway"], 0)))
            deduped[-1] = better
        else:
            deduped.append(a)
    return {"junction_node": jn, "junction_lat": jpos[0], "junction_lng": jpos[1],
            "junction_dist_m": round(haversine_m(pole_lat, pole_lng, *jpos), 1),
            "arms": deduped}

# ---------------------------------------------------------------- main ----

def main():
    limit, probe = 0, ""
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "--limit": limit = int(sys.argv[i+1]); i += 2
        elif sys.argv[i] == "--probe": probe = sys.argv[i+1]; i += 2
        else: sys.exit(f"unknown arg {sys.argv[i]}")
    rows = [json.loads(l) for l in open(RESULTS, encoding="utf-8")]
    sites = {}
    for r in rows:
        try:
            plat, plng = float(r["pole_lat"]), float(r["pole_lng"])
        except (KeyError, TypeError, ValueError):
            continue
        sites.setdefault(r["site"], {"pole_lat": plat, "pole_lng": plng, "cams": []})
        b = r.get("bearing_deg")
        if b != "":
            sites[r["site"]]["cams"].append(r)
    names = sorted(sites)
    if probe:
        names = [n for n in names if probe.upper() in n.upper()]
    if limit:
        names = names[:limit]
    missing = [{"site": n, "pole_lat": sites[n]["pole_lat"], "pole_lng": sites[n]["pole_lng"]}
               for n in names
               if not os.path.exists(os.path.join(OCACHE, re_site(n) + ".json"))]
    print(f"[fetch] {len(names) - len(missing)}/{len(names)} cached, "
          f"batch-fetching {len(missing)}")
    batch_fetch_missing(missing)
    inventory, assignments = {}, []
    n_high = n_med = n_none = 0
    for si, site in enumerate(names, 1):
        s = sites[site]
        data = fetch_ways(site, s["pole_lat"], s["pole_lng"])
        if data is None:
            print(f"  [{si}/{len(names)}] {site}: no cache after batch, skipping")
            continue
        ways = [e for e in data.get("elements", []) if e.get("type") == "way"]
        info = arms_for_site(s["pole_lat"], s["pole_lng"], ways)
        if not info or not info["arms"]:
            print(f"  [{si}/{len(names)}] {site}: no arms found ({len(ways)} ways)")
            inventory[site] = {"pole_lat": s["pole_lat"], "pole_lng": s["pole_lng"],
                               "arms": [], "error": "no_arms"}
            continue
        info.update(pole_lat=s["pole_lat"], pole_lng=s["pole_lng"], n_ways=len(ways))
        inventory[site] = info
        for r in s["cams"]:
            lb = float(r["bearing_deg"])
            best = min(info["arms"], key=lambda a: circ_delta(a["bearing"], lb))
            d = round(circ_delta(best["bearing"], lb), 1)
            match = "high" if d <= MATCH_HIGH_DEG else "medium" if d <= MATCH_MED_DEG else "none"
            n_high += match == "high"; n_med += match == "medium"; n_none += match == "none"
            assignments.append({
                "site": site, "camera": r["camera"], "from_label": r["from_label"],
                "label_bearing": lb, "arm_bearing": best["bearing"], "delta_deg": d,
                "match": match, "arm_way": best["way"] or best["highway"],
                "arm_way_id": best["way_id"], "dist_km": r.get("dist_km", ""),
            })
        arm_s = " ".join(f"{a['bearing']:.0f}°" for a in info["arms"])
        print(f"  [{si}/{len(names)}] {site}: {len(info['arms'])} arms [{arm_s}] "
              f"junc {info['junction_dist_m']}m from pole, {len(s['cams'])} cams")
    json.dump(inventory, open(ARMS_JSON, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    with open(ASSIGN_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["site", "camera", "from_label", "label_bearing",
            "arm_bearing", "delta_deg", "match", "arm_way", "arm_way_id", "dist_km"])
        w.writeheader(); w.writerows(assignments)
    print(f"\n[arms] {len(inventory)} sites -> {ARMS_JSON}")
    print(f"[assign] {len(assignments)} cameras: high={n_high} medium={n_med} none={n_none} -> {ASSIGN_CSV}")

if __name__ == "__main__":
    main()
