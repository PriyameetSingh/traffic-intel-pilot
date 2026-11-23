#!/usr/bin/env python3
"""Fetch OSM crossing + traffic-signal nodes near each site pole.

  python tools/osm_features.py

Writes geo/site_features.json: {site: {crossings: [...], signals: [...]}}
Batched (chunks of 8 poles per request), cached in geo/overpass_feat_cache/.
"""
import json, os, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from osm_arms import OVERPASS, UA, haversine_m, re_site, GEO  # noqa: E402

RADIUS_M = 150
FCACHE = os.path.join(GEO, "overpass_feat_cache")
OUT = os.path.join(GEO, "site_features.json")

def batch_fetch(chunk):
    clauses = "".join(
        f"node(around:{RADIUS_M},{s['pole_lat']},{s['pole_lng']})[highway=crossing];"
        f"node(around:{RADIUS_M},{s['pole_lat']},{s['pole_lng']})[highway=traffic_signals];"
        f"way(around:{RADIUS_M},{s['pole_lat']},{s['pole_lng']})[footway=crossing];"
        for s in chunk)
    q = f"[out:json][timeout:90];({clauses});out center;"
    body = urllib.parse.urlencode({"data": q}).encode()
    last = None
    for attempt in range(6):
        ep = OVERPASS[attempt % len(OVERPASS)]
        try:
            req = urllib.request.Request(ep, data=body, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            last = e
            time.sleep(min(2 ** attempt + 2, 20))
    raise RuntimeError(f"all mirrors failed: {last}")

def main():
    arms = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    sites = [{"site": s, "pole_lat": v["pole_lat"], "pole_lng": v["pole_lng"],
              "junction_lat": v.get("junction_lat"), "junction_lng": v.get("junction_lng")}
             for s, v in arms.items() if v.get("junction_lat")]
    missing = [s for s in sites
               if not os.path.exists(os.path.join(FCACHE, re_site(s["site"]) + ".json"))]
    print(f"[features] {len(sites)-len(missing)}/{len(sites)} cached, fetching {len(missing)}")
    os.makedirs(FCACHE, exist_ok=True)
    for i in range(0, len(missing), 8):
        chunk = missing[i:i+8]
        data = batch_fetch(chunk)
        els = data.get("elements", [])
        for s in chunk:
            near = []
            for e in els:
                lat = e.get("lat") or (e.get("center") or {}).get("lat")
                lon = e.get("lon") or (e.get("center") or {}).get("lon")
                if lat and haversine_m(s["pole_lat"], s["pole_lng"], lat, lon) <= RADIUS_M + 20:
                    near.append(e)
            json.dump({"elements": near},
                      open(os.path.join(FCACHE, re_site(s["site"]) + ".json"), "w",
                           encoding="utf-8"))
        print(f"  [batch] {len(chunk)} sites ({len(els)} elements)")
        time.sleep(5)
    out = {}
    for s in sites:
        d = json.load(open(os.path.join(FCACHE, re_site(s["site"]) + ".json"),
                           encoding="utf-8"))
        jlat, jlng = s["junction_lat"], s["junction_lng"]
        feats = {"crossings": [], "signals": []}
        for e in d.get("elements", []):
            tags = e.get("tags") or {}
            lat = e.get("lat") or (e.get("center") or {}).get("lat")
            lon = e.get("lon") or (e.get("center") or {}).get("lon")
            if not lat:
                continue
            rec = {"lat": lat, "lng": lon,
                   "from_junction_m": round(haversine_m(jlat, jlng, lat, lon), 1)}
            if tags.get("highway") == "traffic_signals":
                feats["signals"].append(rec)
            elif "crossing" in str(tags) or tags.get("footway") == "crossing":
                feats["crossings"].append(rec)
        feats["junction_lat"], feats["junction_lng"] = jlat, jlng
        out[s["site"]] = feats
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1)
    nc = sum(len(v["crossings"]) for v in out.values())
    ns = sum(len(v["signals"]) for v in out.values())
    both = sum(1 for v in out.values() if v["crossings"] and v["signals"])
    print(f"[features] {len(out)} sites: {nc} crossings, {ns} signals; "
          f"{both} sites have both -> {OUT}")

if __name__ == "__main__":
    main()
