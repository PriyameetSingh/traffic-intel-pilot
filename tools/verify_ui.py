#!/usr/bin/env python3
"""Operator verification UI (zero-dependency local web app).

  python tools/verify_ui.py [--port 8077]

Browser at http://127.0.0.1:8077
- List of all cameras with arm-fit + VLM grade.
- Per camera: live canvas overlay (OSM ways, matched arm, JCT, range rings,
  VLM GCP pins) over the real frame; sliders yaw/pitch/FOV, joystick nudges,
  180-deg flip button for the known flip failure class.
- Save recomputes H from the adjusted pose and writes
  geo/overlay_fit_operator.json (grade=operator_verified); source JSONs are
  never overwritten.
- For a corrected camera/arm candidate:
  python tools/verify_ui.py --camera "IIT GATE TIRAHA _BOX2" --arm-way-id 1105715128 --arm-bearing 141 --yaw 141
  The arm/yaw seed is an operator_candidate in memory. It does not produce or save
  a new H until the operator reviews the overlay and clicks SAVE.
"""
import csv, json, math, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from homography import solve_dlt  # noqa: E402
from pose_prior import M_PER_DEG_LAT  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
FRAMES = os.path.join(ROOT, "frames")
OCACHE = os.path.join(GEO, "overpass_cache")
OP_JSON = os.path.join(GEO, "overlay_fit_operator.json")

def re_site(s):
    return "".join(c if c.isalnum() else "_" for c in s)[:80]

def to_local_eastnorth(lat, lng, p_lat, p_lng):
    return ((lng - p_lng) * M_PER_DEG_LAT * math.cos(math.radians(p_lat)),
            (lat - p_lat) * M_PER_DEG_LAT)

PAGE = """<!doctype html><meta charset=utf-8><title>Calibration verify</title>
<style>
body{font:13px system-ui;margin:0;background:#111;color:#eee;display:flex;gap:10px}
#side{width:280px;padding:10px;flex-shrink:0}canvas{max-width:calc(100vw - 310px);height:auto;display:block;background:#000}
input[type=range]{width:100%}button{margin:2px;padding:4px 10px}.row{margin:8px 0}
a{color:#7cf}#list a{display:block;padding:2px 0}.ok{color:#5f5}.low{color:#ff5}.bad{color:#f66}
#save{font-size:15px;padding:8px 18px;background:#284a;color:#fff;border:0}
</style>
<div id=side>
 <div class=row><a href=/>← all cameras</a> <b id=cname></b> <span id=grade></span></div>
 <label>yaw <span id=vyaw></span>°</label><input id=syaw type=range min=0 max=359.9 step=0.05>
 <label>pitch <span id=vpitch></span>°</label><input id=spitch type=range min=5 max=45 step=0.05>
 <label>fov <span id=vfov></span>°</label><input id=sfov type=range min=35 max=120 step=0.1>
 <div class=row>
  <button onclick="adj('yaw',-5)">yaw −5</button><button onclick="adj('yaw',-1)">−1</button>
  <button onclick="adj('yaw',1)">+1</button><button onclick="adj('yaw',5)">+5</button>
  <button onclick="flip()">flip 180°</button></div>
 <div class=row><button onclick="adj('pitch',-1)">pitch −1</button><button onclick="adj('pitch',1)">+1</button>
  <button onclick="adj('fov',-3)">fov −3</button><button onclick="adj('fov',3)">+3</button></div>
 <div class=row><button id=save onclick=savePose()>SAVE (recompute H)</button></div>
 <div id=msg></div><hr><div id=meta style=white-space:pre-wrap></div>
</div>
<canvas id=cv></canvas>
<script>
let D=null, img=new Image(), pose=null;
const cv=document.getElementById('cv'), ctx=cv.getContext('2d');
const P=new URLSearchParams(location.search), cam=P.get('cam');
const KIND={lane_marking_corner:['LM','#ff0'],kerb:['KB','#fa0'],road_edge:['RE','#f0f'],
 crosswalk_corner:['XW','#fff'],manhole:['MH','#94d'],pole_base:['PB','#f44'],
 building_corner:['BC','#aaa'],other:['??','#888']};
function project(e,n){const f=[Math.sin(pose.yaw),Math.cos(pose.yaw)],r=[Math.cos(pose.yaw),-Math.sin(pose.yaw)];
 const d_f=e*f[0]+n*f[1], u=e*r[0]+n*r[1], v=-pose.h;
 const d=d_f*Math.cos(pose.pitch)-v*Math.sin(pose.pitch), vv=v*Math.cos(pose.pitch)+d_f*Math.sin(pose.pitch);
 if(d<=0.5)return null; return [pose.cx+pose.fx*u/d, pose.cy-pose.fy*vv/d];}
function draw(){ctx.clearRect(0,0,cv.width,cv.height);ctx.drawImage(img,0,0);
 ctx.font='12px monospace';
 for(const wlines of [D.ways_other,D.ways_match]){const match=(wlines===D.ways_match);
  ctx.strokeStyle=match?'#0f0':'#0ff';ctx.globalAlpha=match?.95:.5;ctx.lineWidth=match?4:1.5;
  for(const poly of wlines){ctx.beginPath();let started=false;
   for(const pt of poly){const p=project(pt[0],pt[1]);if(!p){started=false;continue}
    if(!started){ctx.moveTo(p[0],p[1]);started=true}else ctx.lineTo(p[0],p[1])}ctx.stroke()}}
 ctx.globalAlpha=1;
 if(D.junction){const p=project(D.junction[0],D.junction[1]);
  if(p){ctx.strokeStyle='#f00';ctx.lineWidth=2.5;ctx.strokeRect(p[0]-9,p[1]-9,18,18);
   ctx.fillStyle='#f44';ctx.fillText('JCT',p[0]+12,p[1]-8);}}
 for(const R of [10,20,40,60]){const e=R*Math.sin(pose.yaw),n=R*Math.cos(pose.yaw),p=project(e,n);
  if(p){ctx.strokeStyle='red';ctx.beginPath();ctx.arc(p[0],p[1],5,0,7);ctx.stroke();
   ctx.fillStyle='yellow';ctx.fillText(R+'m',p[0]+8,p[1]-6);}}
 for(const g of D.gcps){const c=KIND[g.kind]||KIND.other;ctx.strokeStyle=c[1];
  ctx.lineWidth=g.confidence==='high'?3:1;ctx.beginPath();ctx.arc(g.x,g.y,7,0,7);ctx.stroke();
  ctx.fillStyle=c[1];ctx.fillText(c[0],g.x+9,g.y-6);}
 document.getElementById('vyaw').textContent=(pose.yaw*180/Math.PI).toFixed(1);
 document.getElementById('vpitch').textContent=(pose.pitch*180/Math.PI).toFixed(1);
 document.getElementById('vfov').textContent=pose.fov.toFixed(1);
}
function setPose(p){pose={yaw:p.yaw*Math.PI/180,pitch:p.pitch*Math.PI/180,fov:p.fov,h:p.h,
 fx:(D.w/2)/Math.tan(p.fov*Math.PI/360),fy:(D.w/2)/Math.tan(p.fov*Math.PI/360),cx:D.w/2,cy:D.h/2};
 cv.width=D.w;cv.height=D.h;
 document.getElementById('syaw').value=(pose.yaw*180/Math.PI+360)%360;
 document.getElementById('spitch').value=pose.pitch*180/Math.PI;
 document.getElementById('sfov').value=pose.fov;draw();}
function adj(k,d){const map={yaw:'syaw',pitch:'spitch',fov:'sfov'};const el=document.getElementById(map[k]);
 el.value=parseFloat(el.value)+d;fromSliders();}
function flip(){const el=document.getElementById('syaw');el.value=(parseFloat(el.value)+180)%360;fromSliders();}
function fromSliders(){setPose({yaw:parseFloat(document.getElementById('syaw').value),
 pitch:parseFloat(document.getElementById('spitch').value),
 fov:parseFloat(document.getElementById('sfov').value),h:pose.h});}
for(const id of['syaw','spitch','sfov'])document.getElementById(id).oninput=fromSliders;
function savePose(){fetch('/api/save',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({cam:cam,yaw:(pose.yaw*180/Math.PI+360)%360,pitch:pose.pitch*180/Math.PI,fov:pose.fov,h:pose.h})})
 .then(r=>r.json()).then(j=>document.getElementById('msg').textContent=j.msg||JSON.stringify(j));}
fetch('/api/cam?cam='+encodeURIComponent(cam)).then(r=>r.json()).then(j=>{D=j;
 img.onload=()=>setPose(j.pose);img.src=j.frame_url;
 document.getElementById('cname').textContent=cam;
 document.getElementById('grade').textContent='['+j.grade+']';
 document.getElementById('meta').textContent=j.meta;});
</script>"""

LIST_PAGE = """<!doctype html><meta charset=utf-8><title>Calibration queue</title>
<style>body{font:14px system-ui;background:#111;color:#eee;padding:20px}
.ok{color:#5f5}.low{color:#ff5}.bad{color:#f66}.gone{color:#888}
table{border-collapse:collapse}td,th{padding:3px 10px;border-bottom:1px solid #333;text-align:left}
a{color:#7cf}</style>
<h3>Camera calibration verification queue</h3><table>__ROWS__</table>
<p>green=verified good · yellow=auto-fit nudge · red=manual · grey=operator-saved</p>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _html(self, s):
        b = s.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        data = getattr(self.server, "data")
        if u.path == "/":
            rows = []
            for cam, v in sorted(data["fit"].items()):
                g = data["operator"].get(cam, {})
                grade = "operator_saved" if cam in data["operator"] else v.get("grade", "?")
                cls = {"auto_fit_ok": "ok", "auto_fit_low_conf": "low",
                       "needs_operator": "bad", "operator_saved": "gone"}.get(grade, "")
                pv = f"geo/previews_fit/{re_site(cam)}.png"
                rows.append(f"<tr class={cls}><td><a href='/cam?cam={cam}'>{cam}</a></td>"
                            f"<td>{v.get('site','')}</td><td>{grade}</td>"
                            f"<td>{v.get('med_px','')}</td>"
                            f"<td>{v.get('vlm_verdict','')}</td></tr>")
            self._html(LIST_PAGE.replace("__ROWS__",
                "<tr><th>camera</th><th>site</th><th>grade</th><th>fit px</th><th>vlm</th></tr>"
                + "".join(rows)))
        elif u.path == "/cam":
            self._html(PAGE)
        elif u.path == "/api/cam":
            cam = parse_qs(u.query)["cam"][0]
            self._json(self.cam_payload(cam))
        elif u.path == "/frame":
            cam = parse_qs(u.query)["cam"][0]
            v = self.server.data["fit"].get(cam, {})
            fp = os.path.join(FRAMES, v.get("frame", ""))
            if not os.path.exists(fp):
                return self.send_error(404)
            b = open(fp, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        else:
            self.send_error(404)

    def cam_payload(self, cam):
        data = self.server.data
        fit_record = data["fit"].get(cam)
        v = (fit_record if fit_record and fit_record.get("grade") == "operator_candidate"
             else (data["operator"].get(cam) or fit_record))
        if not v or "pose" not in v:
            return {"error": "no pose"}
        pose = v["pose"]
        pl, pg = pose["pole_lat"], pose["pole_lng"]
        site = v["site"]
        w, h = v["frame_wh"]
        sfn = os.path.join(OCACHE, re_site(site) + ".json")
        if os.path.exists(sfn):
            with open(sfn, encoding="utf-8") as handle:
                ways = json.load(handle).get("elements", [])
        else:
            ways = []
        arm_id = str(v.get("arm_way_id", data["arms_rows"].get(cam, {}).get("arm_way_id", "")))
        wm, wo = [], []
        for e in ways:
            if e.get("type") != "way" or "geometry" not in e:
                continue
            poly = [list(to_local_eastnorth(g["lat"], g["lon"], pl, pg)) for g in e["geometry"]]
            (wm if str(e["id"]) == arm_id else wo).append(poly)
        sa = data["site_arms"].get(site, {})
        jct = None
        if sa.get("junction_lat"):
            jct = list(to_local_eastnorth(sa["junction_lat"], sa["junction_lng"], pl, pg))
        pr = data["profs"].get(cam, {})
        gcps = [{"x": g["x"], "y": g["y"], "kind": g["kind"],
                 "confidence": g.get("confidence", "")}
                for g in pr.get("gcp_candidates", [])]
        p = v["params"] if "params" in v else None
        params = p or {"yaw": math.degrees(pose["yaw"]) % 360,
                       "pitch": math.degrees(pose["pitch"]), "fov": 62.0}
        meta = (f"match={v.get('match','')} grade={v.get('grade','')} med={v.get('med_px','')}px\n"
                f"vlm: {v.get('vlm_verdict','')}\npole=({pl},{pg}) h={pose['h']}m\n"
                f"arm_bearing={v.get('arm_bearing','')}°\narm_way={v.get('arm_way_id', arm_id)}")
        return {"cam": cam, "w": w, "h": h, "frame_url": "/frame?cam=" + cam,
                "pose": {"yaw": float(params["yaw"]), "pitch": float(params["pitch"]),
                         "fov": float(params["fov"]), "h": pose["h"]},
                "junction": jct, "ways_match": wm, "ways_other": wo,
                "gcps": gcps, "grade": v.get("grade", "?"), "meta": meta}

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/save":
            return self.send_error(404)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cam, yaw, pitch, fov, h = (body["cam"], float(body["yaw"]), float(body["pitch"]),
                                   float(body["fov"]), float(body["h"]))
        data = self.server.data
        v = data["fit"].get(cam) or {}
        w, fr_h = v.get("frame_wh", [1920, 1080])
        fx = (w / 2) / math.tan(math.radians(fov / 2))
        pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": h,
                "fx": fx, "fy": fx, "cx": w / 2, "cy": fr_h / 2,
                "pole_lat": float(json.loads(json.dumps(v.get("pose", {}))).get("pole_lat", data["gres"][cam]["pole_lat"])),
                "pole_lng": float(json.loads(json.dumps(v.get("pose", {}))).get("pole_lng", data["gres"][cam]["pole_lng"]))}
        from pose_prior import pose_H
        H = pose_H(pose)
        rec = dict(v)
        rec.update({"grade": "operator_verified", "source": "operator_ui",
                    "params": {"yaw": yaw, "pitch": pitch, "fov": fov},
                    "pose": {k: (round(float(x), 8) if isinstance(x, (int, float)) else x)
                             for k, x in pose.items()},
                    "H_ground_to_px": [round(float(x), 8) for x in H.flatten()]})
        data["operator"][cam] = rec
        json.dump(data["operator"], open(OP_JSON, "w", encoding="utf-8"), indent=1)
        self._json({"msg": f"saved operator_verified H for {cam}", "grade": "operator_verified"})

def apply_camera_override(fit, arms_rows, camera, *, arm_way_id=None,
                          arm_bearing=None, yaw=None, pitch=None, fov=None):
    """Seed one camera for operator review without modifying source calibration files."""
    if not camera or all(v is None for v in (arm_way_id, arm_bearing, yaw, pitch, fov)):
        return
    if camera not in fit:
        raise ValueError(f"Unknown camera: {camera}")
    record = fit[camera]
    record.update({"grade": "operator_candidate", "match": "operator_assigned",
                   "arm_assignment_source": "operator_cli",
                   "med_px": "pending", "vlm_verdict": "pending_operator"})
    if arm_way_id is not None:
        record["arm_way_id"] = str(arm_way_id)
        arms_rows.setdefault(camera, {})["arm_way_id"] = str(arm_way_id)
    if arm_bearing is not None:
        record["arm_bearing"] = float(arm_bearing)
    params = record.setdefault("params", {})
    for name, value in (("yaw", yaw), ("pitch", pitch), ("fov", fov)):
        if value is not None:
            params[name] = float(value)


def main():
    args = sys.argv[1:]
    def option(name, convert=str):
        return convert(args[args.index(name) + 1]) if name in args else None

    port = option("--port", int) or 8077
    camera = option("--camera")
    fit = json.load(open(os.path.join(GEO, "overlay_fit.json"), encoding="utf-8"))
    ver = {}
    vp = os.path.join(GEO, "vlm_verify.json")
    if os.path.exists(vp):
        ver = json.load(open(vp, encoding="utf-8"))
        for c, a in ver.items():
            if c in fit:
                fit[c]["vlm_verdict"] = a.get("verdict", "")
    gres = {r["camera"]: r for r in
            (json.loads(l) for l in open(os.path.join(GEO, "geocode_results.jsonl"), encoding="utf-8"))}
    arms_rows = {r["camera"]: r for r in
                 csv.DictReader(open(os.path.join(GEO, "arm_assignment.csv"), encoding="utf-8"))}
    apply_camera_override(
        fit, arms_rows, camera,
        arm_way_id=option("--arm-way-id"), arm_bearing=option("--arm-bearing", float),
        yaw=option("--yaw", float), pitch=option("--pitch", float), fov=option("--fov", float),
    )
    import glob
    profs = {}
    for p in glob.glob(os.path.join(ROOT, "census", "profiles", "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        profs[d["_camera_name"]] = d
    site_arms = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    operator = json.load(open(OP_JSON, encoding="utf-8")) if os.path.exists(OP_JSON) else {}
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.data = {"fit": fit, "gres": gres, "arms_rows": arms_rows, "profs": profs,
                "site_arms": site_arms, "operator": operator}
    print(f"[ui] serving {len(fit)} cameras on http://127.0.0.1:{port}")
    if camera:
        from urllib.parse import urlencode
        print(f"[ui] review candidate: http://127.0.0.1:{port}/cam?{urlencode({'cam': camera})}")
    srv.serve_forever()

if __name__ == "__main__":
    main()
