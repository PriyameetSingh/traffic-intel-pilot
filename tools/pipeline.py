#!/usr/bin/env python3
"""End-to-end Phase-2 calibration driver.

  python tools/pipeline.py [--only FRAGMENT] [--skip-verify]

Runs the full chain for new/changed cameras:
  extract overlays -> geocode labels -> OSM arms -> arm match -> overlay fit
  -> previews -> VLM verify (--only filter supported downstream).
All stages cache aggressively; re-runs are cheap and idempotent.
"""
import os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.join(ROOT, "tools")

def run(name, argv):
    print(f"\n=== {name}: {' '.join(argv)}", flush=True)
    t0 = time.time()
    r = subprocess.run([sys.executable] + argv, cwd=ROOT)
    if r.returncode != 0:
        print(f"=== {name} FAILED ({r.returncode})", flush=True)
        sys.exit(r.returncode)
    print(f"=== {name} done in {time.time()-t0:.0f}s", flush=True)

def main():
    args = sys.argv[1:]
    only = args[args.index("--only") + 1] if "--only" in args else None
    skip_verify = "--skip-verify" in args
    run("extract overlays", [os.path.join(T, "geocode_pipeline.py"), "extract"])
    run("geocode", [os.path.join(T, "geocode_pipeline.py"), "geocode"])
    run("osm arms", [os.path.join(T, "osm_arms.py")])
    run("overlay fit", [os.path.join(T, "overlay_fit.py")])
    if not skip_verify:
        v = [os.path.join(T, "vlm_verify.py")]
        if only:
            v += ["--only", only]
        run("vlm verify", v)
    run("export handoff", [os.path.join(T, "export_handoff.py")])
    print("\n[pipeline] complete. Review: export/operator_queue.csv + geo/previews_fit/")

if __name__ == "__main__":
    main()
