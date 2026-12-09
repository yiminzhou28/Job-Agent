"""Application dashboard: KPI cards, status donut, funnel, filterable list.

A single static HTML file (no server, no external libraries) built from the
SQLite tracker. Open output/dashboard.html in any browser.
"""
from __future__ import annotations

import html
import json
import math
from datetime import datetime
from pathlib import Path

from .db import Tracker

# status → (label, colour) ; order = order in the legend
GROUPS = [
    ("todo", "待投递", "#c8b273", ("new", "shortlisted", "letter_ready", "filled")),
    ("waiting", "等待回复", "#9aa5b1", ("applied",)),
    ("active", "进行中", "#3f8f5c", ("interview",)),
    ("offer", "Offer", "#2f6fd1", ("offer",)),
    ("closed", "已结束", "#b5473a", ("rejected",)),
]
STATUS_LABEL = {"new": "新发现", "shortlisted": "推荐", "letter_ready": "信已写好", "filled": "表已填",
                "applied": "已投递", "interview": "面试中", "offer": "Offer", "rejected": "已拒",
                "skipped": "跳过"}

CSS = """
:root{--bg:#f4f5f7;--card:#fff;--fg:#1d2433;--muted:#6b7280;--line:#e5e7eb;--chip:#f3f4f6;--acc:#2f6f4f}
@media (prefers-color-scheme:dark){:root{--bg:#14161a;--card:#1d2026;--fg:#e8eaee;--muted:#9aa1ac;--line:#2c3038;--chip:#262a31;--acc:#7cc39a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif}
main{max-width:1120px;margin:auto;padding:24px 16px 48px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:16px}
h1{font-size:22px;margin:0}.sub{color:var(--muted);font-size:12px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}
.chip{border:1px solid var(--line);background:var(--card);border-radius:99px;padding:4px 12px;font-size:12px;cursor:pointer;color:var(--fg)}
.chip.on{background:var(--fg);color:var(--card);border-color:var(--fg)}
.dot{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px;vertical-align:middle}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:12px}
@media (max-width:760px){.kpis{grid-template-columns:repeat(2,1fr)}}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.kpi span{display:block;font-size:12px;color:var(--muted)}.kpi b{font-size:26px;font-variant-numeric:tabular-nums}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:12px}
.panel h2{font-size:14px;margin:0 0 2px}.panel .sub{margin-bottom:12px}
.split{display:grid;grid-template-columns:220px 1fr;gap:24px;align-items:center}
@media (max-width:760px){.split{grid-template-columns:1fr}}
.bars div.row{display:grid;grid-template-columns:90px 36px 1fr;align-items:center;gap:8px;margin:6px 0;font-size:12px}
.track{height:6px;background:var(--chip);border-radius:3px;overflow:hidden}.track i{display:block;height:100%}
.funnel{display:flex;gap:8px;flex-wrap:wrap}.funnel div{flex:1;min-width:120px;background:var(--chip);border-radius:8px;padding:8px 10px}
.funnel b{font-size:18px;display:block}.funnel span{font-size:12px;color:var(--muted)}
input[type=search]{width:100%;padding:9px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);margin-bottom:10px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:11px;color:var(--muted);font-weight:600}td.n{font-variant-numeric:tabular-nums;font-weight:600;color:var(--acc)}
.pill{font-size:11px;padding:2px 8px;border-radius:99px;white-space:nowrap;color:#fff}
.why{font-size:11px;color:var(--muted)}a{color:var(--fg)}code{font-size:11px;color:var(--muted)}
@media (max-width:760px){.hide-s{display:none}}
"""

JS = """
const rows=[...document.querySelectorAll('#t tr')];let group='all';
function apply(){const q=document.getElementById('q').value.toLowerCase();
 rows.forEach(r=>{const okG=group==='all'||r.dataset.g===group;const okQ=!q||r.innerText.toLowerCase().includes(q);r.style.display=okG&&okQ?'':'none'});}
document.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{document.querySelectorAll('.chip').forEach(x=>x.classList.remove('on'));c.classList.add('on');group=c.dataset.g;apply()});
document.querySelectorAll('[data-pick]').forEach(e=>e.onclick=()=>{const c=document.querySelector('.chip[data-g="'+e.dataset.pick+'"]');if(c)c.click()});
document.getElementById('q').oninput=apply;
"""


def _group_of(status: str) -> str:
    for key, _, _, statuses in GROUPS:
        if status in statuses:
            return key
    return "skipped"


def _donut(counts: dict[str, int], total: int) -> str:
    r, c = 70, 2 * math.pi * 70
    offset, arcs = 0.0, []
    for key, label, color, _ in GROUPS:
        n = counts.get(key, 0)
        if not n:
            continue
        frac = n / total
        arcs.append(f'<circle r="{r}" cx="100" cy="100" fill="none" stroke="{color}" stroke-width="26" '
                    f'stroke-dasharray="{frac * c:.2f} {c:.2f}" stroke-dashoffset="{-offset * c:.2f}" '
                    f'transform="rotate(-90 100 100)" style="cursor:pointer" data-pick="{key}">'
                    f'<title>{label}: {n}</title></circle>')
        offset += frac
    return (f'<svg viewBox="0 0 200 200" width="200" height="200" role="img" aria-label="Statusverteilung">'
            f'<circle r="{r}" cx="100" cy="100" fill="none" stroke="var(--chip)" stroke-width="26"/>'
            f'{"".join(arcs)}<text x="100" y="98" text-anchor="middle" font-size="30" font-weight="700" '
            f'fill="currentColor">{total}</text><text x="100" y="120" text-anchor="middle" font-size="11" '
            f'fill="var(--muted)">份申请</text></svg>')


def build_report(tracker: Tracker, path: Path, limit: int = 500) -> Path:
    all_rows = [r for r in tracker.list(limit=limit) if r["status"] != "skipped"]
    counts: dict[str, int] = {}
    for r in all_rows:
        counts[_group_of(r["status"])] = counts.get(_group_of(r["status"]), 0) + 1
    total = len(all_rows)

    sent = counts.get("waiting", 0) + counts.get("active", 0) + counts.get("offer", 0) + counts.get("closed", 0)
    had_interview = tracker.conn.execute(
        "SELECT COUNT(DISTINCT substr(uid,1,8)) FROM events WHERE status IN ('interview','offer')").fetchone()[0]
    rate = f"{had_interview / sent:.0%}" if sent else "–"
    scores = [r["score"] for r in all_rows if r["score"] and r["score"] > 0]
    avg = f"{sum(scores) / len(scores):.0f}" if scores else "–"

    kpis = [("已投递", sent), ("待投递", counts.get("todo", 0)), ("进行中", counts.get("active", 0)),
            ("等待回复", counts.get("waiting", 0)), ("已结束", counts.get("closed", 0)),
            ("Offer", counts.get("offer", 0)), ("面试转化率", rate), ("平均匹配分", avg)]
    kpi_html = "".join(f'<div class=kpi><span>{k}</span><b>{v}</b></div>' for k, v in kpis)

    mx = max(counts.values()) if counts else 1
    bars = "".join(
        f'<div class=row data-pick="{key}" style="cursor:pointer"><span><i class=dot style="background:{color}"></i>{label}</span>'
        f'<b>{counts.get(key, 0)}</b><div class=track><i style="width:{counts.get(key, 0) / mx * 100:.0f}%;background:{color}"></i></div></div>'
        for key, label, color, _ in GROUPS)

    funnel = (f'<div><b>{total}</b><span>收录的岗位</span></div>'
              f'<div><b>{sent}</b><span>已投递</span></div>'
              f'<div><b>{had_interview}</b><span>拿到面试</span></div>'
              f'<div><b>{counts.get("offer", 0)}</b><span>Offer</span></div>')

    chips = '<button class="chip on" data-g="all">全部</button>' + "".join(
        f'<button class=chip data-g="{key}"><i class=dot style="background:{color}"></i>{label}</button>'
        for key, label, color, _ in GROUPS)

    color_of = {key: color for key, _, color, _ in GROUPS}
    trs = []
    for r in all_rows:
        g = _group_of(r["status"])
        reasons = ", ".join(json.loads(r["score_reasons"] or "[]"))[:200]
        link = r["apply_url"] or r["url"] or "#"
        date = (r["applied_at"] or r["first_seen"] or "")[:10]
        trs.append(
            f'<tr data-g="{g}"><td class=n>{(r["score"] or 0):.0f}</td>'
            f'<td><a href="{html.escape(link)}" target=_blank rel=noopener>{html.escape(r["title"])}</a>'
            f'<div class=why>{html.escape(reasons)}</div></td>'
            f'<td>{html.escape(r["company"] or "")}<div class=why>{html.escape(r["location"] or "")}</div></td>'
            f'<td><span class=pill style="background:{color_of.get(g, "#888")}">{STATUS_LABEL.get(r["status"], r["status"])}</span>'
            f'<br><code>{r["uid"][:8]}</code></td><td class=hide-s>{date}</td></tr>')

    doc = f"""<!doctype html><html lang=zh-CN><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>求职看板</title><style>{CSS}</style>
<main>
<header><div><h1>求职看板</h1><div class=sub>每一份申请：投了多少、卡在哪一步、下一步做什么 · 更新于 {datetime.now():%d.%m.%Y %H:%M}</div></div></header>
<div class=chips>{chips}</div>
<div class=kpis>{kpi_html}</div>
<div class=panel><h2>申请状态分布</h2><div class=sub>点环形图或图例，只看该状态的岗位</div>
<div class=split><div>{_donut(counts, total) if total else ''}</div><div class=bars>{bars}</div></div></div>
<div class=panel><h2>投递漏斗</h2><div class=sub>从收录到 Offer，每一步还剩多少</div><div class=funnel>{funnel}</div></div>
<div class=panel><h2>全部岗位</h2><div class=sub>按匹配分排序 · 点岗位名打开申请页 · 编号用于命令行（letter / apply / status）</div>
<input id=q type=search placeholder="搜索公司 / 职位 / 地点 …">
<table><thead><tr><th>分</th><th>职位</th><th>公司</th><th>状态</th><th class=hide-s>日期</th></tr></thead>
<tbody id=t>{''.join(trs)}</tbody></table></div>
</main><script>{JS}</script></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path
