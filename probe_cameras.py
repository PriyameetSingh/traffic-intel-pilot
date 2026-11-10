#!/usr/bin/env python3
"""Probe every camera's RTSP port directly and compare with the API's
streamHealth field. No credentials needed: a camera that answers on port 554
(even with 401 on OPTIONS) is network-reachable; that is what we're auditing.

Outputs: census/probe_report.json
"""
import concurrent.futures as cf
import json
import re
import socket
import subprocess
import time
import base64
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


KEY = None  #
def _key():
    global KEY
    if KEY is None:
        mat = subprocess.run(
            ["docker", "exec", "vms-api-1", "printenv", "RTSP_ENCRYPTION_KEY"],
            capture_output=True, text=True, check=True).stdout.strip()
        KEY = hashlib.sha256(mat.encode()).digest()
    return KEY

def dec(s):
    if s and s.startswith("v1:"):
        raw = base64.b64decode(s[3:])
        return AESGCM(_key()).decrypt(raw[:12], raw[28:] + raw[12:28], None).decode()
    return s

def get_cameras():
    sql = (
        'SELECT id, name, "rtspUrl", "streamHealth", "streamLastActivityAt" '
        'FROM "Camera" WHERE enabled = true ORDER BY name'
    )
    out = subprocess.run(
        ["docker", "exec", "vms-postgres-1", "psql", "-U", "vms_app", "-d", "vms",
         "-t", "-A", "-F", "\t", "-c", sql],
        timeout=60, capture_output=True, text=True, check=True,
    ).stdout
    cams = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 5:
            continue
        cams.append(dict(id=p[0], name=p[1], url=dec(p[2]), health=p[3], last=p[4]))
    return cams


def hostport(url):
    m = re.match(r"^rtsps?://(?:[^@/]*@)?([0-9a-zA-Z.\-]+)(?::(\d+))?(/|$)", url)
    if not m:
        return None, None
    return m.group(1), int(m.group(2) or 554)


def probe_tcp(host, port):
    s = socket.socket()
    s.settimeout(3.0)
    t0 = time.time()
    try:
        s.connect((host, port))
        ms = (time.time() - t0) * 1000
        # optional: RTSP-level liveness (OPTIONS); many cameras 401 it, which is
        # still proof of life. Don't fail on it either way.
        try:
            s.sendall(f"OPTIONS rtsp://{host}:{port}/ RTSP/1.0\r\nCSeq: 1\r\n\r\n".encode())
            s.settimeout(2.0)
            banner = s.recv(200).decode(errors="replace")[:60].replace("\r\n", " ")
        except Exception:
            banner = None
        s.close()
        return True, round(ms), banner
    except Exception as e:
        s.close()
        return False, None, type(e).__name__


def main():
    cams = get_cameras()
    print(f"probing {len(cams)} cameras ...")
    results = {}
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=32) as ex:
        fut = {}
        for c in cams:
            h, p = hostport(c["url"])
            if not h:
                results[c["id"]] = dict(name=c["name"], health=c["health"], last=c["last"],
                                        reachable=False, error="bad_url", url_shape=re.sub(r'^[a-z]+://', '', c['url'])[:0] or 'unknown')
                continue
            fut[ex.submit(probe_tcp, h, p)] = (c, h, p)
        done = 0
        for f in cf.as_completed(fut):
            c, h, p = fut[f]
            ok, ms, info = f.result()
            results[c["id"]] = dict(name=c["name"], host=h, port=p,
                                    health=c["health"], last=c["last"],
                                    reachable=ok, rtt_ms=ms, rtsp_banner=info if ok else None,
                                    error=None if ok else info)
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(fut)} ({time.time()-t0:.0f}s)")

    # tally + cross-tab health vs reachability
    crosstab = {}
    for r in results.values():
        key = (r["health"], r["reachable"])
        crosstab[key] = crosstab.get(key, 0) + 1
    reachable = [r for r in results.values() if r["reachable"]]
    report = {
        "total": len(results),
        "reachable": len(reachable),
        "unreachable": len(results) - len(reachable),
        "crosstab": {f"{h}/{'up' if up else 'down'}": n for (h, up), n in sorted(crosstab.items())},
        "rtt_ms_median": sorted(r["rtt_ms"] for r in reachable)[len(reachable)//2] if reachable else None,
        "cameras": sorted(results.values(), key=lambda r: r["name"]),
    }
    with open("census/probe_report.json", "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "cameras"}, indent=2))


if __name__ == "__main__":
    main()
