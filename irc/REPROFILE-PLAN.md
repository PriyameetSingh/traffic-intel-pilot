# Re-profiling plan — IRC framework rollout

_Created 2026-11-05. Supersedes the ad-hoc `census_prompt.txt` outputs going forward._

## What already exists
- 241 camera profiles in `census/profiles/` (old schema, ~20 IRC items, coarse, with the
  known `*_visible: false` ambiguity — "this camera can't see it" recorded as junction-level false).
- `census/frames/` + `daynight/frames/` — stills already banked; **no fleet re-capture needed**
  for the re-profile pass.
- `analytics.sqlite` — sites/site_arms/cameras(vms_id resolved) for junction grouping.
- `irc/` — framework doc, JSON schema, new prompt.

## Steps (each gated)

1. **Prompt smoke test** — run `irc_profile_prompt.txt` on ~10 diverse frames from
   `census/frames/` (an IIT GATE box, a mid-block cam, a PTZ preset, a marginal/night-IR
   frame). Human review vs the frames: state-vocab discipline (no hallucinated "absent"),
   usable value granularity. Fix prompt until the 10/10 are clean.
2. **F-item re-profile pass** — `irc/step3_profile.py` (to write, reusing
   `audit/step2_vlm.py`'s call/retry/resume machinery): one call per camera using its
   existing census frame; output `irc/profiles/<vms_id>.json` (full `camera_view` blob).
   Volume ≈ 241 calls at 5 concurrency ≈ ≤2 h gateway time. Night frames (`daynight/`)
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
