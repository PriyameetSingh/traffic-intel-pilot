"""Review-only reciprocal vehicle matching. No movement counts are written."""
import argparse
from collections import Counter, defaultdict
import hashlib
from html import escape
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .associate import candidate_graph, screen, millis, START, END, SHIFTS
from .vehicle_reid import events


def match(data, vectors, shift=0):
    entries, options, _ = candidate_graph(data, shift)
    audit = {r["entry"]: r for r in screen(data, shift)}
    forward, reverse = defaultdict(list), defaultdict(list)
    missing = set()
    by_id = {e["event_id"]: e for e in data}
    for entry in entries:
        a = entry["event_id"]
        for exit_event, lag in options[a]:
            b = exit_event["event_id"]
            if a not in vectors or b not in vectors:
                missing.update((a, b))
                continue
            cosine = float(vectors[a] @ vectors[b])
            # Small symmetric timing preference, not a calibrated distribution.
            score = cosine - .04 * abs(lag-8500)/7500
            forward[a].append((score, b, cosine, lag))
            reverse[b].append((score, a))
    for a, row in audit.items():
        if row["reason"] != "ambiguous":
            continue
        result = dict(entry=a, candidates=row["candidates"], status="unresolved")
        if a in missing:
            yield dict(result, reason="missing_crop")
            continue
        ranked = sorted(forward[a], reverse=True)
        score, b, cosine, lag = ranked[0]
        rivals = sorted(reverse[b], reverse=True)
        gap = score-ranked[1][0]
        if len(rivals) > 1:
            gap = min(gap, score-rivals[1][0])
        result.update(exit=b, cosine=cosine, margin=gap, lag_ms=lag, runner_up=ranked[1][1])
        if b in missing:
            reason = "missing_crop"
        elif rivals[0][1] != a:
            reason = "not_reciprocal"
        elif not 3000 <= lag <= 14000 or millis(by_id[a]["ts"])+lag < START+16000:
            reason = "edge"
        elif (by_id[b]["direction_check"] != "sustained"
              or by_id[a]["turn_status"] != "entry_without_exit"
              or by_id[b]["turn_status"] != "exit_without_entry"):
            reason = "weak_or_conflict"
        elif cosine < .7 or gap < .05:
            reason = "weak_similarity"
        else:
            reason = "review_lead"
            result["status"] = "unverified"
        yield dict(result, reason=reason)


def sheet(folder, rows, name):
    if not rows:
        return
    board = Image.new("RGB", (900, 137*((len(rows)+1)//2)), "#102030")
    draw = ImageDraw.Draw(board)
    for i, row in enumerate(rows):
        x, y = i%2*450, i//2*137
        draw.text((x+4,y), f"{row['case']}   cos {row['cosine']:.3f}   gap {row['margin']:.3f}   {row['lag_ms']/1000:.1f}s")
        for j, side in enumerate(("entry", "exit", "runner_up")):
            if side in row:
                key = hashlib.sha256(row[side].encode()).hexdigest()
                with Image.open(folder/(key+".jpg")) as im:
                    board.paste(im.resize((118,118)), (x+j*135,y+16))
    board.save(folder/(name+".jpg"), quality=92)


def gallery(folder, leads, by_id, diagnostic=False):
    page = ["""<!doctype html><meta charset=utf-8><title>Allenganj vehicle review</title>
    <style>body{background:#121f2c;color:white;font:16px system-ui;max-width:960px;margin:auto}
    article{border-top:1px solid #587386;padding:12px 0}figure{display:inline-block;margin:8px}
    img{width:208px;max-width:25vw}select{padding:8px}</style>
    <h1>Allenganj · 9 Dec 2026</h1><p>Unverified proposals only. Cosine similarity is not a probability.
    The gap includes timing and competition in both directions.</p>
    <select onchange="document.querySelectorAll('article').forEach(a=>a.hidden=this.value!='All'&&a.className!=this.value)">
    <option>All</option>"""]
    groups = Counter(by_id[r["entry"]]["rollup"] for r in leads)
    for group, count in groups.items():
        page.append(f'<option value="{escape(group)}">{escape(group)} ({count})</option>')
    page.append("</select>")
    if diagnostic:
        page.append("<p>Rejected comparisons ranked by cosine. Every pair below failed the similarity or margin test.</p>")
    else:
        page.append(f'<p>{len(leads)} review leads. <a style="color:skyblue" href="diagnostic.html">Inspect rejected comparisons</a></p>')
    for r in leads:
        group = escape(by_id[r["entry"]]["rollup"])
        page.append(f"""<article class="{group}"><b>#{r['case']} · {group}</b>
                    · {r['lag_ms']/1000:.2f}s · cosine {r['cosine']:.3f} · gap {r['margin']:.3f}<br>""")
        for side, title in (("entry", "Entry"), ("exit", "Proposed exit"), ("runner_up", "Other exit")):
            key = hashlib.sha256(r[side].encode()).hexdigest()
            event = by_id[r[side]]
            time = (millis(event["ts"])-START)//1000
            label = f"{escape(event['arm_id'])} · 13:{time//60:02}:{time%60:02} IST"
            page.append(f'<figure>{title}<br><img loading="lazy" src="{key}.jpg"><figcaption>{label}</figcaption></figure>')
        page.append("</article>")
    filename = "diagnostic.html" if diagnostic else "index.html"
    (folder/filename).write_text("".join(page), encoding="utf-8")


def review(data, folder, previous):
    with np.load(folder/"features.npz") as f:
        vectors = dict(zip(f["keys"].tolist(), f["vectors"], strict=True))
    reports = {shift: list(match(data, vectors, shift)) for shift in SHIFTS}
    common = set.intersection(*({r["entry"] for r in rows} for rows in reports.values()))
    counts = {shift: sum(r["entry"] in common and r["reason"] == "review_lead" for r in rows)
              for shift, rows in reports.items()}
    rows = reports[0]
    leads = sorted((r for r in rows if r["reason"] == "review_lead"),
                   key=lambda r: -r["cosine"])
    for i, row in enumerate(leads, 1):
        row["case"] = i
    by_id = {e["event_id"]: e for e in data}
    gallery(folder, leads, by_id)
    rejected = sorted((dict(r) for r in rows if r["reason"] == "weak_similarity"),
                      key=lambda r: -r["cosine"])
    for i, row in enumerate(rejected, 1):
        row["case"] = i
    gallery(folder, rejected, by_id, diagnostic=True)
    sheet(folder, rejected[:8]+rejected[49::50], "inspect")
    for start in range(0, len(leads), 16):
        sheet(folder, leads[start:start+16], f"review-{start//16:02}")
    summary = dict(features=len(vectors), ambiguous=len(rows), common=len(common),
                   controls=counts, reasons=Counter(r["reason"] for r in rows), verified=0)
    summary["by_group"] = {}
    summary["sensitivity"] = {
        threshold: {s: sum(r["entry"] in common and r["reason"] in ("weak_similarity", "review_lead")
                           and r["margin"] >= .05 and r["cosine"] >= threshold for r in report)
                    for s, report in reports.items()}
        for threshold in (.4, .5, .6, .7)}
    for group in sorted({by_id[r["entry"]]["rollup"] for r in rows}):
        keys = {r["entry"] for r in rows if by_id[r["entry"]]["rollup"] == group}
        summary["by_group"][group] = dict(
            ambiguous=len(keys), leads=sum(r["entry"] in keys for r in leads),
            common=len(keys & common),
            controls={s: sum(r["entry"] in common and r["entry"] in keys
                             and r["reason"] == "review_lead" for r in report)
                      for s, report in reports.items()})
    if previous:
        scores = []
        for pair in json.loads(previous.read_text()):
            a, b = (pair[s]["event_id"] for s in ("entry", "exit"))
            if a in vectors and b in vectors:
                scores.append(dict(case=pair["case"], entry=a, exit=b, lag_ms=pair["elapsed_ms"],
                                   cosine=float(vectors[a] @ vectors[b]), margin=0, visual=pair["visual"]))
        scores.sort(key=lambda r: -r["cosine"])
        (folder/"baseline.json").write_text(json.dumps(scores, indent=2))
        sheet(folder, scores, "baseline")
    (folder/"audit.json").write_text(json.dumps(rows, indent=2))
    (folder/"leads.json").write_text(json.dumps(leads, indent=2))
    (folder/"metrics.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    review(events(args.source), args.folder, args.previous)
