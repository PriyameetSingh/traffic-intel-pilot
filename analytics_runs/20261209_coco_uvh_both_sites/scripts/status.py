#!/usr/bin/env python3
"""Write a secret-free, parent-readable exact-state checkpoint."""
from pathlib import Path
import json
from datetime import datetime,timezone
RUN=Path('/home/iitk-user/dev/traffic-intel-pilot/analytics_runs/20261209_coco_uvh_both_sites')
def read(p,default=None):
 try:return json.loads(p.read_text())
 except FileNotFoundError:return default
def main():
 full=read(RUN/'CHECKPOINT.json',{});conc=read(RUN/'CONCURRENCY_CHECKPOINT.json',{});source=read(RUN/'upload_verification/iit_source_transfer.json',{});prog=read(RUN/'upload_verification/iit_source_progress.json',{});final=read(RUN/'FINALIZATION_CHECKPOINT.json',{})
 expected={'IIT_GATE_TIRAHA':['BOX1__ch101','BOX2__ch102','PTZ__ch101'],'ALLENGANJ':['BOX1__ch101','BOX2__ch101','Box4__ch101','PTZ__ch101']}
 completed=[]
 for s,feeds in expected.items():
  for f in feeds:
   for m in ('coco','uvh26'):
    if (RUN/'artifacts/full'/s/f/m/'COMPLETE.json').is_file():completed.append(f'{s}/{f}/{m}')
 text=['# COCO/UVH both-site experiment — handoff checkpoint','',f"Updated UTC: {datetime.now(timezone.utc).isoformat()}",'',
 'All artifacts are under this run directory. Original footage and capture-agent files were never modified. No live camera/DB/PTZ action was used.','',
 '## State','',f"- Full controller: `{full.get('status','NOT_STARTED')}`; reconciled jobs: **{len(completed)}/14**.",f"- Full in progress: `{full.get('in_progress')}`; exact failure: `{full.get('failed')}`."]+([f"- Reconciled: `{x}`" for x in completed])+[
 f"- Concurrency: `{conc.get('status','NOT_STARTED')}`; completed cells: `{conc.get('completed',[])}`.",
 f"- IIT source local archive: 4,252,047,360 bytes; SHA256 `cfbcf18287a153639791aca60b5c739f2743043748578038bb0667ddc6ef7322`. Privacy/path/count checks passed.",f"- IIT source transfer: `{source.get('status')}`; chunk progress `{prog}`; final remote/hash fields `{source.get('remote_metadata')}` / `{source.get('downloaded_sha256')}`.",
 '- Governed tests: 48 Indian-vehicle +27 crossing-flow +17 video-benchmark =92 passed. Corrected real clips: COCO 412 and UVH457 valid track rows,30/30 scheduled each,strict identical timing.',
 '- IIT BOX2 gates: calibration coordinate checks pass; main_road mostly aligned/overlong; nh34_318 partial. All numeric analytic products are proposal/smoke; no E2/E3 accuracy claim.',
 '- Accuracy: no exact-compatible approved frozen labels; precision/recall null. E0 coverage failures retained; no PCU, speed, person-from-Others, whole-system-energy, or live-readiness claims.','',
 '## Exact pending / safe resume order','',
 '1. If full is stopped, inspect the exact failure. From `/home/iitk-user/dev/traffic-intel-pilot`, resume only with `.venv/bin/python analytics_runs/20261209_coco_uvh_both_sites/scripts/run_full.py`. Completed jobs skip. Fully raw four-phase output may be reconciliation-adopted without inference. Any partial protocol blocks rather than being rerun.',
 '2. Only after full status `ALL_SELECTED_FULL_JOBS_COMPLETE`, run `.venv/bin/python analytics_runs/20261209_coco_uvh_both_sites/scripts/run_concurrency.py` from the same repository root. One cell at a time; N workers only inside that bounded cell.',
 '3. Only after both complete, run `.venv/bin/python analytics_runs/20261209_coco_uvh_both_sites/scripts/finalize.py`. This refuses pending work and enforces deterministic gate replay + report/archive checks.',
 '4. In a FRESH anonymous owner-share browser, preflight the matching existing junction subfolder and capture 0600 scratch browser state (base, relative_file, digest, cookies, user_agent). Use `.venv/bin/python analytics_runs/20261209_coco_uvh_both_sites/scripts/upload_analysis.py --site SITE --auth /0600/scratch.json` from that repository root. For a new filename it enforces overwrite=false; healthy collisions stop; full redownload SHA256 is mandatory.',
 '5. Do not rerun `generate_configs.py` after jobs start: timing/input hashes are frozen by run manifests. Do not include original/derived .ts files, weights, raw process logs, invalidated outputs, auth state, or transfer scratch in analysis archives.','',
 '## Key files','', '- `configs/input_inventory.json`: ordered immutable inputs, per-segment PTS/host-anchor evidence and SHA256.',
 '- `checkpoints/smoke_validation_v2.json`: accepted real per-model smoke.',
 '- `artifacts/full/...`: raw cold/warm tracks,frames,telemetry,flows,previews,run manifests,validation.',
 '- `artifacts/concurrency_subset/manifest.json`: bounded copy-codec subset provenance; clip excluded from analysis archives.',
 '- `artifacts/gate_review/IIT_BOX2_sub102_review.json`: calibration-coordinate and visual gate status.',
 '- `scripts/finalize.py`: combined status stage gates and immutable packages.',
 '- `upload_verification/`: separate transfer evidence; never packed into analysis archives.','']
 (RUN/'PARENT_CHECKPOINT.md').write_text('\n'.join(text))
 print(str(RUN/'PARENT_CHECKPOINT.md'))
if __name__=='__main__':main()
