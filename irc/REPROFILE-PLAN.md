# Re-profiling plan — IRC framework rollout

_Created 2026-11-05. Supersedes the ad-hoc `census_prompt.txt` outputs going forward._

## Status checkpoint — 2026-11-10

- The first pass produced 268 artifacts: 175 parseable profiles, 92 parse errors,
  and one timeout. **All 175 legacy parseable profiles fail the stricter camera-profile
  schema** (confidence/envelope/coordinate and cross-field issues). They are not a
  validated completion claim and have not been overwritten during QA. The reproducible
  per-camera evidence is in `irc/validation_report.json`.
- Preliminary review of ten diverse day profiles found revisions needed in every sample.
  Direct image-capable human review is still required. Local image reads exposed no pixels
  to the reviewing model; any independent VLM comparison is assistance, not that gate.
  Night-IR is a separate later gate, not mixed into this day sample.
- `camera_profile.schema.json` and `profile_validation.py` now define structural checks
  and pixel-coordinate bounds. `step3_profile.py` retries rejected responses, records
  per-attempt diagnostics and prompt hashes, preserves rejected raw responses, and only
  resumes matching valid outputs. The prompt uses integer-pixel GCPs and explicit
  observation confidence; it permits fewer than six GCPs instead of inventing landmarks.
- Because the prompt changed and legacy files have no prompt hash, **the migration requires
  a fresh 268-frame day pass after quality approval, not merely 93 retries**. The legacy
  JSON remains available for historical comparison. Do not start that fleet pass before
  the human smoke-test gate approves the new prompt.
- No junction rollup, completeness measurement, or publishable inventory exists yet.
- The revised live IIT Gate smoke run is recorded in
  `irc/staging_profiles/IIT_GATE_TIRAHA__Box4.json`: both Kimi attempts ended in
  read timeouts (301.223 s and 301.214 s; 604.063 s total), with no profile returned.
  That is a bounded provider-timeout smoke result, not a successful new-profile result
  or a throughput benchmark. The single bounded Qwen vision capability probe is kept
  separately in `irc/staging_models/`; it is not a production-model selection.

Scoped checks and a bounded live smoke test:
```bash
.venv/bin/python -m pip install -r irc/requirements.txt
.venv/bin/python -m unittest discover -s irc -t irc -p 'test_*.py' -v
.venv/bin/python irc/step3_profile.py \
  --camera IIT_GATE_TIRAHA__Box4 --out-dir irc/staging_profiles
```

## What already exists
- 241 camera profiles in `census/profiles/` (old schema, ~20 IRC items, coarse, with the
  known `*_visible: false` ambiguity — "this camera can't see it" recorded as junction-level false).
- `census/frames/` + `daynight/frames/` — stills already banked; **no fleet re-capture needed**
  for the re-profile pass.
- `analytics.sqlite` — sites/site_arms/cameras(vms_id resolved) for junction grouping.
- `irc/` — framework doc, JSON schema, new prompt.

## Steps (each gated)

1. **Prompt smoke test** — run `irc_profile_prompt.txt` on ~10 diverse frames from
   `census/frames/` (covering an IIT GATE box, a mid-block cam, a PTZ preset, and
   marginal/glare/blur views). Night-IR remains a separate gate. Human review vs
   the frames: state-vocab discipline (no hallucinated "absent"), usable value granularity.
   Fix prompt until the 10/10 are clean; AI-assisted review is not a human substitute.
2. **F-item re-profile pass** — `irc/step3_profile.py` (implemented and gated on step 1,
   reusing `audit/step2_vlm.py`'s transport/retry machinery): one call per camera using its
   existing census frame; output `irc/profiles/<vms_id>.json` (full `camera_view` blob).
   Volume: 268 calls for the current banked day frames at 5 concurrency. The earlier
   241-call/≤2 h figure was an estimate, not a measured benchmark; use persisted attempt
   diagnostics for latency/token reporting. Night frames (`daynight/`)
   as a separate pass afterwards — separate gate, F21/I6 only valid there.
3. **Multi-frame robustness for F-group markings** — marking conditions (F1–F20) flicker;
   where ≥3 frames exist per camera (census + day/night), take median/majority per item
   in the rollup rather than trusting a single-still verdict.
4. **Junction rollup** — `irc_rollup.py`: merge `camera_view` blobs to arms (via
   `site_arms` + arm_assignment) then to junctions. Merge rule: present > absent >
   not_visible > unknown; "absent" at junction level only if a camera covering that
   spot says present-space-empty. Emit per-junction JSON + the N-group derived
   indicators + completeness metric. Output: `irc/inventory/*.json`.
5. **C-items** unlock per camera as its homography verifies (IIT GATE _BOX2-grade first,
   SAKET NAGAR fast path) — measurements taken off H, stored as `source: homography`
   observations on the arms.
6. **V-items** — after E2/E3 gates pass: track aggregates feed D12/D18, E4, H3/H5, C10
   as time-windowed observations (not inventory truths outside their window).
7. **S/L worklists** — generate `irc/operator_worklist.csv` from items stuck at
   unknown/not_visible + all S/L items (signal timings, posted limits, survey dims).
   Hand to ops; never blocks the pipeline.

## Decision points
- After step 1: is per-item granularity enough, or does the VLM conflate B2 lanes on
  divided roads? (If conflating: split B2 into two keys, re-run.)
- After step 4: target completeness ≥60% resolved per covered junction before this
  inventory is quoted in any planning doc.
- Old profiles: keep in place (historical record); consumers switch to `irc/inventory/`.
  Don't retro-fit old JSON into the new schema — the state vocab bug makes it unsalvageable.
