#!/usr/bin/env python3
"""E1 AUDIT step 2 — VLM verdicts (airawat gateway, OpenAI-compatible).

max 5 concurrent calls (ThreadPoolExecutor, owner load constraint).
Resumable: skips items already present in the output jsonl.
Model order: kimi-k2.6, fallback kimi-k3 on error. NEVER qwen-vl (key rejected).
Kimi models CoT heavily: max_tokens=7000, parse first balanced {...} from TAIL.
Auth failure (401/403) => abort as BLOCKED (partial state already on disk).
"""
import base64, concurrent.futures as cf, json, os, random, sys, threading, time
import urllib.request, urllib.error

BASE = "/home/iitk-user/dev/traffic-intel-pilot"
AUDIT = os.path.join(BASE, "audit")
API = "https://llm.airawat.org/v1/chat/completions"
KEY = os.environ["AIRAWAT_API_KEY"]
MODELS = ["kimi-k2.6", "kimi-k3"]
MAX_TOK = 7000
MAX_TOK_FRAME = 16000  # kimi CoT is verbose and instruction-immune on counting tasks;
                       # 6000 truncated mid-reasoning. Parser handles either JSON position.
REQ_TIMEOUT = 300     # gateway read timeout; 180s starved long generations under load
WORKERS = 5
RETRIES = 3

CROP_TMPL = """You are auditing an automated traffic detection system (YOLO+ByteTrack) at a road junction in Kanpur, India.
The image is a crop centered on ONE detection box (with ~40% context padding): the detected object should be near the CENTER of the image.
The model labeled this detection "{cls}" (confidence {conf:.2f}, box {w:.0f}x{h:.0f}px in the source frame).

Judge ONLY the centered object. Reply with STRICT JSON ONLY — no markdown fences, no prose outside the JSON:
{{"verdict": "CORRECT" | "WRONG_CLASS" | "NOT_A_VEHICLE" | "DUPLICATE",
  "true_class": "car" | "motorcycle" | "bus" | "truck" | "bicycle" | "person" | "auto_rickshaw" | "other" | "none",
  "is_auto_rickshaw": "yes" | "no",
  "confidence": "high" | "med" | "low"}}

Rules: CORRECT = centered object exists and class matches. IMPORTANT: auto-rickshaws (3-wheeled taxis) are NOT in the model's class vocabulary; if the centered object is an auto-rickshaw that the model labeled car/truck/motorcycle/bus, use verdict=WRONG_CLASS, true_class=auto_rickshaw, is_auto_rickshaw=yes. WRONG_CLASS = real object, class wrong. NOT_A_VEHICLE = nothing real there (background/shadow/patch of road) — set true_class to what it actually is or "none". DUPLICATE = centered object is part of another, already-counted larger vehicle. A motorcycle WITH rider counts as motorcycle. A bus seen only partially still counts as bus. If unsure between two vehicle classes, verdict=WRONG_CLASS with your best true_class and confidence=low."""

FRAME_TMPL = """You are auditing an automated traffic detection system at a road junction in Kanpur, India.
Count EVERY clearly visible road user in this full camera frame, including small/distant and partially occluded but clearly identifiable ones.
Count motorcycles/scooters WITH riders as motorcycle (do not double-count the rider as person). Count auto-rickshaws (3-wheeled taxis) SEPARATELY as auto_rickshaw. "person" = pedestrians / standing or walking people, INCLUDING apparent riders only if no vehicle is visible under them.

Reply format is mandatory, in this exact order:
1. The VERY FIRST characters of your reply must be the JSON object below — nothing before the opening brace. (JSON is positioned first so it survives token limits; you may reason AFTER it.)
2. After the closing brace, at most 3 short lines of notes/ambiguities.
JSON schema (no markdown fences):
{{"counts": {{"car": int, "motorcycle": int, "bus": int, "truck": int, "bicycle": int, "auto_rickshaw": int, "person": int}},
  "notes": "short free text: ambiguities, crowds, out-of-scope areas"}}"""

def b64img(path):
    with open(path, "rb") as f:
        return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()

def tail_json(text):
    """Return the LAST top-level balanced {...} block that json.loads parses.

    Scans left-to-right; a successfully parsed block is skipped past, so nested
    inner objects ({"counts": {...}}) never shadow their parent. Prior version
    scanned candidate '{' positions from the tail and returned the FIRST
    balanced parseable block — which for nested schemas returned the INNER
    object, breaking frame verdicts (crops were flat and unaffected)."""
    candidates = []
    i, n = 0, len(text)
    while i < n:
        start = text.find("{", i)
        if start == -1:
            break
        depth, in_str, esc, end = 0, False, False, -1
        for j in range(start, n):
            ch = text[j]
            if in_str:
                if esc: esc = False
                elif ch == "\\": esc = True
                elif ch == '"': in_str = False
                continue
            if ch == '"': in_str = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end == -1:
            i = start + 1  # unbalanced — skip this '{' and keep looking
            continue
        try:
            candidates.append(json.loads(text[start:end + 1]))
        except Exception:
            pass
        i = end + 1  # jump past consumed span so nested blocks aren't candidates
    return candidates[-1] if candidates else None

class Blocked(Exception):
    pass

def call_vlm(prompt_col, img_path, retries=RETRIES, max_tok=MAX_TOK, *,
             response_format=None, strict_json=False, response_check=None,
             metadata=None):
    """Call the VLM, optionally retrying invalid responses.

    The legacy return shape and permissive parser are unchanged by default.
    response_check returns a list of validation errors. metadata, when supplied,
    is populated with non-secret per-attempt diagnostics, never request headers.
    """
    models = MODELS
    last_err = "?"
    last_rejected = None
    for attempt in range(retries * len(models)):
        model = models[attempt % len(models)]
        started = time.monotonic()
        attempt_log = {"attempt": attempt + 1, "model": model}
        payload = {
            "model": model, "max_tokens": max_tok, "temperature": 0.0,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt_col},
                {"type": "image_url", "image_url": {"url": b64img(img_path)}}]}]}
        if response_format is not None:
            payload["response_format"] = response_format
        req = urllib.request.Request(
            API, data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {KEY}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=REQ_TIMEOUT) as r:
                body = json.loads(r.read().decode())
            choice = body["choices"][0]
            content = choice["message"]["content"]
            if strict_json:
                try:
                    parsed = json.loads(content)
                except (TypeError, json.JSONDecodeError) as e:
                    parsed = None
                    last_err = f"strict JSON: {e}"
            else:
                parsed = tail_json(content)
            if response_check is None:
                attempt_log.update(
                    status="response", response_model=body.get("model"),
                    response_id=body.get("id"), finish_reason=choice.get("finish_reason"),
                    usage=body.get("usage"), raw_length=len(content) if isinstance(content, str) else None)
                if metadata is not None:
                    metadata.setdefault("attempts", []).append(attempt_log)
                return model, parsed, content
        except urllib.error.HTTPError as e:
            code = e.code
            detail = e.read()[:300].decode(errors="replace")
            last_err = f"HTTP {code} {detail}"
            attempt_log.update(status="http_error", error=last_err)
            if metadata is not None:
                metadata.setdefault("attempts", []).append(attempt_log)
            if code in (401, 403):
                raise Blocked(f"AUTH {code}: {detail}")
            if code == 404 or (code == 400 and "model" in detail.lower()):
                continue  # model unavailable -> try next model immediately
        except Blocked:
            raise
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            attempt_log.update(status="request_error", error=last_err)
            if metadata is not None:
                metadata.setdefault("attempts", []).append(attempt_log)
        else:
            errors = list(response_check(parsed)) if response_check else []
            attempt_log.update(
                status="valid" if not errors else "invalid_response",
                response_model=body.get("model"), response_id=body.get("id"),
                finish_reason=choice.get("finish_reason"), usage=body.get("usage"),
                raw_length=len(content) if isinstance(content, str) else None, validation_error_count=len(errors))
            if errors:
                attempt_log["validation_errors"] = errors[:20]
                last_err = f"response validation failed ({len(errors)} errors)"
            if metadata is not None:
                metadata.setdefault("attempts", []).append(attempt_log)
                metadata["validation_errors"] = errors
            if not errors:
                return model, parsed, content
            last_rejected = (model, parsed, content)
        finally:
            attempt_log["latency_seconds"] = round(time.monotonic() - started, 3)
        if attempt + 1 < retries * len(models):
            time.sleep(min(2 ** attempt, 30) + random.random())
    if metadata is not None:
        metadata["last_error"] = last_err
    if last_rejected is not None:
        return last_rejected
    raise RuntimeError(last_err)

def load_done(path, key):
    done = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                done[r[key]] = r
    return done

def run(items, out_path, id_key, prompt_fn, verdict_fn, max_tok=MAX_TOK):
    done = load_done(out_path, id_key)
    todo = [it for it in items if it[id_key] not in done or
            done[it[id_key]].get("status") in ("error", "parse_error")]
    print(f"{out_path}: total={len(items)} done={len(done)} todo={len(todo)}")
    if not todo:
        return 0
    lock = threading.Lock()
    fp = open(out_path, "a", buffering=1)
    errs = [0]
    def work(it):
        try:
            model, parsed, raw = call_vlm(prompt_fn(it), it["_img"], max_tok=max_tok)
            row = verdict_fn(it, model, parsed, raw)
        except Blocked:
            raise
        except Exception as e:
            errs[0] += 1
            row = {id_key: it[id_key], "status": "error", "error": str(e)[:300]}
        with lock:
            fp.write(json.dumps(row) + "\n")
        return row
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(work, it) for it in todo]
        n = 0
        for fu in cf.as_completed(futs):
            fu.result()  # Blocked propagates here
            n += 1
            if n % 20 == 0:
                print(f"  ...{n}/{len(todo)}")
    fp.close()
    print(f"  finished {len(todo)} calls, {errs[0]} errors")
    return errs[0]

def crop_prompt(it):
    (x1, y1, x2, y2) = it["bbox"]
    return CROP_TMPL.format(cls=it["class"], conf=it["conf"], w=x2 - x1, h=y2 - y1)

def crop_verdict(it, model, parsed, raw):
    ok = isinstance(parsed, dict) and "verdict" in parsed and "true_class" in parsed
    return dict(crop_path=it["crop_path"], camera=it["camera"],
                frame_idx=it["frame_idx"], track_id=it["track_id"],
                model_class=it["class"], vlm_model=model,
                status="ok" if ok else "parse_error",
                **(parsed if ok else {}),
                **({} if ok else {"raw_tail": raw[-400:]}))

def frame_verdict(it, model, parsed, raw):
    ok = isinstance(parsed, dict) and isinstance(parsed.get("counts"), dict)
    return dict(frame_path=it["frame_path"], camera=it["camera"],
                frame_idx=it["frame_idx"], ts=it["ts"], vlm_model=model,
                model_counts=it["model_counts"],
                vlm_counts=parsed.get("counts") if ok else None,
                notes=parsed.get("notes") if ok else None,
                status="ok" if ok else "parse_error",
                **({} if ok else {"raw_tail": raw[-400:]}))

def main():
    crops = [json.loads(l) for l in open(os.path.join(AUDIT, "sample_manifest.jsonl"))]
    frames = [json.loads(l) for l in open(os.path.join(AUDIT, "frame_manifest.jsonl"))]
    for it in crops:
        it["_img"] = it["crop_path"]
    for it in frames:
        it["_img"] = it["frame_path"]
    t0 = time.time()
    e1 = run(crops, os.path.join(AUDIT, "verdicts_crops.jsonl"), "crop_path",
             crop_prompt, crop_verdict)
    e2 = run(frames, os.path.join(AUDIT, "verdicts_frames.jsonl"), "frame_path",
             lambda it: FRAME_TMPL, frame_verdict, max_tok=MAX_TOK_FRAME)
    print(f"elapsed {time.time() - t0:.0f}s crop_errors={e1} frame_errors={e2}")

if __name__ == "__main__":
    try:
        main()
    except Blocked as e:
        print("BLOCKED:", e)
        sys.exit(2)
