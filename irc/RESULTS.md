# IRC work results

_Updated: 2026-11-10T08:17:34.907926+00:00 · phase: **one_bounded_recovery_after_success**_

## Bounded staging

|Scope|Result|
|---|---|
|New profile statuses|{"error": 1, "invalid": 1, "ok": 8}|
|Independent comparisons|10/10 received: {"error": 4, "invalid": 1, "ok": 5}|
|Legacy 175 `ok` profiles|All fail the stricter contract; see `irc/validation_report.json`|
|Fleet migration|Not approved or launched|
|Human inventory review|Pending|

- Staging outputs: `irc/reprofile_next/`
- Comparisons: `irc/qa/`
- Worker log: `irc/worker.log`
- Initial bounded Kimi timeout: `irc/staging_profiles/IIT_GATE_TIRAHA__Box4.json`
- Qwen probe: model rejected (HTTP 400); `irc/staging_models/qwen-vl.probe.json`

## Gate state

This is bounded work, not a completed re-profile. No original `irc/profiles/` rows
are overwritten by this worker. The worker retries incomplete staging outputs once
only after at least one fresh successful extraction demonstrates a working response
path. No retries continue indefinitely, and no junction rollup is launched.

Human review of the revised prompt/images and measured provider reliability remain
required before processing all 268 frames. Test output and per-attempt provider
results are in `irc/worker.log` and the per-profile JSON artifacts above.

Stop this supervisor, if still running: `kill "$(cat irc/supervisor.pid)"`.
Monitor it after reconnecting: `tail -f irc/worker.log`.
