#!/usr/bin/env python3
"""VLM calibration-assist smoke test (Phase 1).

Sends one CCTV frame to the airawat-hosted Qwen VL model and asks for a
structured scene analysis to seed operator camera calibration:
scene geometry, candidate ground control points (GCPs) with pixel coords,
occlusions, image quality.

Usage: AIRAWAT_API_KEY must be set in env.
  python3 vlm_calib_assist.py <image.jpg> [more.jpg ...]
"""
import base64
import json
import os
import sys
import urllib.request

API_URL = "https://llm.airawat.org/v1/chat/completions"
MODEL = os.environ.get("VLM_MODEL", "kimi-k2.6")  # switch to qwen-vl when key access is granted

PROMPT = """You are assisting CCTV camera calibration for a traffic analytics system.
Analyze this fixed traffic-camera frame and respond with STRICT JSON only, no prose:

{
  "scene_summary": "one sentence: what the camera sees",
  "time_of_day": "day|night|dusk",
  "weather_visibility": "clear|haze|rain|glare|poor",
  "junction_arms_visible": <int, how many road directions are visible>,
  "road_layout": "short description e.g. 4-arm signalised chauraha, camera covers 2 arms",
  "ground_plane_share_of_frame": <float 0-1, share of frame that is drivable ground>,
  "gcp_candidates": [
    {"x": <int pixel x>, "y": <int pixel y>, "kind": "lane_marking_corner|crosswalk_corner|road_edge|kerb|pole_base|building_corner|other",
     "desc": "short desc of the fixed landmark", "confidence": "high|medium|low"}
  ],
  "occlusions": ["list of things blocking road view"],
  "camera_height_hint": "low_pole|medium_pole|high_mast|building",
  "issues": ["anything that hurts calibration: blur, tilt, night IR, fisheye, etc."]
}

Rules: give 6-10 gcp_candidates at WELL-SPREAD pixel locations, only FIXED permanent
features on/near the ground plane (never vehicles/people). Prefer points close to the
bottom half of the frame. Guess pixel coordinates as accurately as you can based on the
image dimensions. JSON only."""

def analyze(path: str) -> dict:
    key = os.environ["AIRAWAT_API_KEY"]
    b64 = base64.b64encode(open(path, "rb").read()).decode()
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}
        ],
        "temperature": 0.1,
        "max_tokens": 6000,
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        resp = json.load(r)
    text = resp["choices"][0]["message"]["content"]
    usage = resp.get("usage", {})
    return {"text": text, "usage": usage}

def extract_json(text: str):
    """Pull the first balanced {...} JSON object out of mixed reasoning text."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:
                    return None
    return None

def main():
    for path in sys.argv[1:]:
        print(f"\n===== {path} =====")
        try:
            out = analyze(path)
        except Exception as e:
            print(f"ERROR: {type(e).__name__}: {e}")
            continue
        print(f"usage: {out['usage']}")
        parsed = extract_json(out["text"])
        if parsed is not None:
            print(json.dumps(parsed, indent=2))
        else:
            print("UNPARSED RESPONSE:")
            print(out["text"][-3000:])

if __name__ == "__main__":
    main()
