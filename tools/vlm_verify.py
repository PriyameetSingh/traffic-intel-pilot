#!/usr/bin/env python3
"""VLM verification pass over overlay previews (OpenAI-compatible endpoint).

  python tools/vlm_verify.py --prepare   # dry: counts previews, prints payload shape
  python tools/vlm_verify.py             # real run

Credentials in .env (or shell):
  VLM_BASE_URL   e.g. https://api.moonshot.ai/v1  (or your gateway URL)
  VLM_API_KEY    ...
  VLM_MODEL      default kimi-k2.6

Reads geo/overlay_fit.json (grades auto_fit_ok / auto_fit_low_conf), sends each
geo/previews_fit/<cam>.png to the VLM with a strict rubric, writes
geo/vlm_verify.json and regrades the fits accordingly.
"""
import base64, json, os, re, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
OUT = os.path.join(GEO, "vlm_verify.json")

def load_dotenv():
    p = os.path.join(ROOT, ".env")
    if not os.path.exists(p):
        return
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

PROMPT = """You are auditing an automatic camera-calibration overlay on a live traffic-camera frame.

Legend drawn on the image:
- GREEN thick line: the road arm this camera was matched to (OpenStreetMap centerline, projected).
- CYAN thin lines: other OSM road centerlines projected with the same camera model.
- Red squares JCT: the OSM junction node projected into the frame.
- Red circles 10m/20m/40m/60m: distances from the camera pole along its heading.
- Colored circles with 2-letter tags (LM lane-marking, KB kerb, RE road edge, XW crosswalk, MH manhole, PB pole base, BC building corner): ground points previously marked by a vision model.

Answer ONLY with minified JSON, no prose:
{"green_on_road": true|false,          // green line lies on a carriageway the camera actually sees
 "cyan_on_roads": true|false,           // cyan lines coincide with other visible roads
 "junction_plausible": true|false,      // JCT marker falls inside/near the visible junction area (or just off-frame near where junction should be)
 "pins_plausible": true|false,          // the lettered pins sit on real road features (lane lines, kerbs, crossings), not sky/buildings/vehicles
 "scale_plausible": true|false,         // 10-60m rings land at believable distances (not compressed into a tiny patch, not beyond sensible range)
 "verdict": "good"|"marginal"|"bad",    // good = overlay usable as-is; marginal = roughly right but needs manual nudge; bad = wrong
 "one_line_reason": "..."}"""

def b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()

def vlm_call(base, key, model, img_path, retries=2):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url",
             "image_url": {"url": "data:image/png;base64," + b64(img_path)}}]}],
        "temperature": 0,
        "max_tokens": 20000,
    }).encode()
    url = base.rstrip("/") + "/chat/completions"
    for a in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Authorization": "Bearer " + key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=900) as r:
                data = json.load(r)
            txt = data["choices"][0]["message"]["content"]
            # kimi-k2.6 is a reasoning model: content may lead with chain-of-thought.
            # Take the LAST well-formed {...} block that parses.
            for blk in reversed(re.findall(r"\{[^{}]*\}", txt)):
                try:
                    ans = json.loads(blk)
                    if "verdict" in ans:
                        return ans
                except json.JSONDecodeError:
                    continue
            raise ValueError("no JSON verdict in response: " + txt[-160:])
        except urllib.error.HTTPError as ex:
            detail = ex.read().decode(errors="replace")[:200]
            if ex.code in (401, 403):
                raise RuntimeError(f"auth failed ({ex.code}): {detail}")
            if a == retries:
                raise RuntimeError(f"HTTP {ex.code}: {detail}")
        except (json.JSONDecodeError, ValueError, KeyError):
            if a == retries:
                raise RuntimeError("unparsable VLM response")
        time.sleep(2 * (a + 1))

def main():
    prepare = "--prepare" in sys.argv
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    load_dotenv()
    base = os.environ.get("VLM_BASE_URL", "")
    key = os.environ.get("VLM_API_KEY", "")
    model = os.environ.get("VLM_MODEL", "kimi-k2.6")
    fit = json.load(open(os.path.join(GEO, "overlay_fit.json"), encoding="utf-8"))
    todo = [(cam, v) for cam, v in fit.items()
            if v.get("grade") in ("auto_fit_ok", "auto_fit_low_conf")]
    previews = os.path.join(GEO, "previews_fit")
    rows = []
    for cam, v in todo:
        png = os.path.join(previews, "".join(c if c.isalnum() else "_" for c in cam)[:80] + ".png")
        rows.append((cam, v, png, os.path.exists(png)))
    have = sum(1 for *_ , ok in rows if ok)
    print(f"[verify] {len(rows)} fitted cameras, {have} previews on disk, model={model}")
    if prepare:
        print("[verify] dry run OK; set VLM_BASE_URL/VLM_API_KEY to execute")
        return
    if not (base and key):
        sys.exit("VLM_BASE_URL / VLM_API_KEY not set")
    from concurrent.futures import ThreadPoolExecutor, as_completed
    retry_errors = "--retry-errors" in sys.argv
    fresh = "--fresh" in sys.argv
    existing = {}
    if os.path.exists(OUT) and not fresh:
        existing = json.load(open(OUT, encoding="utf-8"))
    work = [(cam, v, png) for cam, v, png, ok in rows if ok]
    if "--only" in sys.argv:
        sub = sys.argv[sys.argv.index("--only") + 1].upper()
        work = [(c, v, p) for c, v, p in work if sub in c.upper()]
    if retry_errors:
        work = [(c, v, p) for c, v, p in work
                if existing.get(c, {}).get("verdict", "error") == "error"]
        print(f"[verify] retrying {len(work)} errored cams of {len(work)}+ set")
    if limit:
        work = work[:limit]
    def one(job):
        cam, v, png = job
        try:
            return cam, vlm_call(base, key, model, png)
        except Exception as e:
            return cam, {"verdict": "error", "one_line_reason": str(e)[:150]}
    results = dict(existing)
    done = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in as_completed([ex.submit(one, j) for j in work]):
            cam, ans = fut.result()
            results[cam] = ans
            done += 1
            print(f"  [{done}/{len(work)}] {cam:34s} -> {ans.get('verdict')}  "
                  f"{str(ans.get('one_line_reason'))[:70]}", flush=True)
            if done % 5 == 0:
                json.dump(results, open(OUT, "w", encoding="utf-8"), indent=1)
    json.dump(results, open(OUT, "w", encoding="utf-8"), indent=1)
    # regrade overlay_fit with VLM verdicts
    vc = {}
    for cam, ans in list(results.items()):
        if cam not in fit:
            continue
        vd = ans.get("verdict")
        vd = ans.get("verdict")
        if vd in ("good", "marginal", "bad"):
            fit[cam]["vlm_verdict"] = vd
            if vd == "bad":
                fit[cam]["grade"] = "needs_operator"
            elif vd == "marginal":
                fit[cam]["grade"] = "auto_fit_low_conf"
        vc[vd] = vc.get(vd, 0) + 1
    json.dump(fit, open(os.path.join(GEO, "overlay_fit.json"), "w", encoding="utf-8"), indent=1)
    print(f"[verify] verdicts: {vc} -> {OUT}; regraded overlay_fit.json")

if __name__ == "__main__":
    main()
