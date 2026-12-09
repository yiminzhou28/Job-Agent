"""Static HTML dashboard of the tracker (open in any browser)."""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

from .db import Tracker

CSS = """
:root{--bg:#f7f7f5;--fg:#1d1d1b;--muted:#6b6b66;--card:#fff;--line:#e4e4df;--acc:#2f5d50;--hi:#e8f1ec}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--fg:#ecece8;--muted:#9a9a93;--card:#20201d;--line:#33332f;--acc:#8fc7b1;--hi:#23332d}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,sans-serif}
main{max-width:1100px;margin:auto;padding:24px 16px}
h1{font-size:22px;margin:0 0 4px}.sub{color:var(--muted);margin-bottom:20px}
.stats{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px}
.stat b{font-size:18px;display:block}
input{width:100%;box-sizing:border-box;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);margin-bottom:12px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;text-transform:uppercase;color:var(--muted)}
td.s{font-variant-numeric:tabular-nums;font-weight:600;color:var(--acc)}
.pill{font-size:12px;padding:2px 8px;border-radius:99px;background:var(--hi);white-space:nowrap}
.why{color:var(--muted);font-size:12px}
a{color:var(--acc)}code{font-size:12px;color:var(--muted)}
@media (max-width:700px){td:nth-child(4),th:nth-child(4){display:none}}
"""


def build_report(tracker: Tracker, path: Path, limit: int = 300) -> Path:
    rows = tracker.list(limit=limit)
    stats = tracker.stats()
    trs = []
    for r in rows:
        if r["status"] == "skipped":
            continue
        reasons = ", ".join(json.loads(r["score_reasons"] or "[]"))[:220]
        link = r["apply_url"] or r["url"]
        trs.append(
            f"<tr><td class=s>{r['score']:.0f}</td>"
            f"<td><a href='{html.escape(link)}' target=_blank>{html.escape(r['title'])}</a>"
            f"<div class=why>{html.escape(reasons)}</div></td>"
            f"<td>{html.escape(r['company'])}</td><td>{html.escape(r['location'] or '')}</td>"
            f"<td><span class=pill>{r['status']}</span><br><code>{r['uid'][:8]}</code></td></tr>")
    stat_html = "".join(f"<div class=stat><b>{n}</b>{s}</div>" for s, n in sorted(stats.items()))
    applied = sum(stats.get(s, 0) for s in ("applied", "interview", "offer", "rejected"))
    interviews = sum(stats.get(s, 0) for s in ("interview", "offer"))
    interviews += tracker.conn.execute(
        "SELECT COUNT(DISTINCT j.uid) FROM jobs j JOIN events e ON e.uid LIKE substr(j.uid,1,8) || '%' "
        "WHERE e.status='interview' AND j.status='rejected'").fetchone()[0]
    rate = f"{interviews / applied:.0%}" if applied else "–"
    stat_html += (f"<div class=stat><b>{applied} → {interviews} → {stats.get('offer', 0)}</b>"
                  f"Beworben → Interview → Angebot ({rate})</div>")
    doc = f"""<!doctype html><html lang=de><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Job Agent</title><style>{CSS}</style>
<main><h1>Job Agent</h1><div class=sub>Stand {datetime.now():%d.%m.%Y %H:%M} · sortiert nach Fit-Score</div>
<div class=stats>{stat_html}</div>
<input id=q placeholder="Filtern (Firma, Titel, Status …)">
<table><thead><tr><th>Score</th><th>Stelle</th><th>Firma</th><th>Ort</th><th>Status</th></tr></thead>
<tbody id=t>{''.join(trs)}</tbody></table></main>
<script>q.oninput=()=>{{const v=q.value.toLowerCase();for(const r of t.rows)r.style.display=r.innerText.toLowerCase().includes(v)?'':'none'}}</script>
</html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path
