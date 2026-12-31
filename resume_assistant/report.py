"""Report generation — markdown + self-contained HTML score cards."""
from __future__ import annotations

import html as html_mod
from datetime import datetime


def _esc(s) -> str:
    return html_mod.escape(str(s), quote=True)


def markdown_report(run: dict) -> str:
    lines = []
    a = lines.append
    a(f"# ATS Optimization Report")
    a("")
    a(f"- **Target role:** {run['role']}")
    a(f"- **Target score:** {run['target']:g}%")
    a(f"- **Initial ATS score:** {run['initial_score']}%")
    a(f"- **Final ATS score:** **{run['final_score']}%** ({run['status']})")
    a(f"- **Iterations:** {run['iterations']}  |  **Engine:** {run.get('engine_used', 'rule')}"
      f"  |  **Duration:** {run.get('duration_sec', 0)}s")
    a(f"- Generated: {datetime.now():%Y-%m-%d %H:%M}")
    a("")
    a("## Score progression")
    a("")
    hist = run["history"]
    a("```")
    for i, h in enumerate(hist):
        bar = "█" * int(h // 4) + "░" * (25 - int(h // 4))
        a(f"  iter {i:>2}  {bar} {h:>5}%")
    a("```")
    a("")
    a("## Category breakdown (final)")
    a("")
    a("| Category | Points |")
    a("|---|---|")
    cats = run["checks_final"]["categories"]
    for cat, v in cats.items():
        a(f"| {cat} | {v['points']:g} / {v['max']:g} |")
    a("")
    a("## Checks")
    a("")
    a("| Check | Points | Status | Detail |")
    a("|---|---|---|---|")
    for c in run["checks_final"]["checks"]:
        icon = {"pass": "✅", "partial": "🟡", "fail": "❌"}[c["status"]]
        a(f"| {icon} {c['label']} | {c['points']:g}/{c['max']:g} | {c['status']} | {_esc_plain(c['detail'])} |")
    a("")
    a("## Change log")
    a("")
    for i, change in enumerate(run["change_log"], 1):
        a(f"### {i}. {change['group']}")
        for note in change["notes"]:
            a(f"- {note}")
        a("")
    if run["manual_suggestions"]:
        a("## Manual suggestions (only you can close these honestly)")
        a("")
        for m in run["manual_suggestions"]:
            a(f"- **{m['title']}** — {m['detail']}")
        a("")
    a("## Optimized resume")
    a("")
    a("```text")
    a(run["optimized_text"])
    a("```")
    return "\n".join(lines) + "\n"


def _esc_plain(s: str) -> str:
    return str(s).replace("|", "\\|")


# ---------------------------------------------------------------------------
def html_report(run: dict) -> str:
    """Self-contained HTML score card (inline CSS + SVG, no external assets)."""
    hist = run["history"]
    n = len(hist)
    width, height = 560, 160
    xs = [40 + (width - 80) * i / max(n - 1, 1) for i in range(n)]
    max_y, min_y = 100, max(40, min(hist) - 4)
    def y(v): return height - 20 - (v - min_y) / (max_y - min_y) * (height - 45)
    pts = " ".join(f"{x:.1f},{y(v):.1f}" for x, v in zip(xs, hist))
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y(v):.1f}" r="4" fill="#22d3ee"/>' for x, v in zip(xs, hist))
    labels = "".join(f'<text x="{x:.1f}" y="{height-2}" font-size="10" fill="#64748b" text-anchor="middle">{i}</text>'
                     for i, x in enumerate(xs))
    values = "".join(f'<text x="{x:.1f}" y="{y(v)-10:.1f}" font-size="11" fill="#22d3ee" text-anchor="middle">{v:g}</text>'
                     for x, v in zip(xs, hist))

    cats = run["checks_final"]["categories"]
    bars = ""
    for cat, v in cats.items():
        pct = 100 * v["points"] / v["max"] if v["max"] else 0
        color = "#34d399" if pct > 92 else (("#fbbf24") if pct > 70 else "#f87171")
        bars += f"""<div class="row"><div class="lbl">{_esc(cat)}</div>
        <div class="track"><div class="fill" style="width:{pct:.0f}%;background:{color}"></div></div>
        <div class="val">{v['points']:g}/{v['max']:g}</div></div>"""

    checks_rows = ""
    icons = {"pass": "✅", "partial": "🟡", "fail": "❌"}
    for c in run["checks_final"]["checks"]:
        checks_rows += (f"<tr><td>{icons[c['status']]} {_esc(c['label'])}</td>"
                        f"<td>{c['points']:g}/{c['max']:g}</td>"
                        f"<td class=\"dim\">{_esc(c['detail'])}</td></tr>")

    changes = ""
    for i, ch in enumerate(run["change_log"], 1):
        notes = "".join(f"<li>{_esc(n)}</li>" for n in ch["notes"])
        changes += f"<details open><summary><b>#{i} · {_esc(ch['group'])}</b></summary><ul>{notes}</ul></details>"

    manual = ""
    if run["manual_suggestions"]:
        items = "".join(f"<li><b>{_esc(m['title'])}</b> — {_esc(m['detail'])}</li>"
                        for m in run["manual_suggestions"])
        manual = f"<h2>Manual suggestions (only you can close these)</h2><ul class='manual'>{items}</ul>"

    delta = run["final_score"] - run["initial_score"]
    gauge_arc = _gauge(run["final_score"])
    status_color = "#34d399" if run["final_score"] >= run["target"] else "#fbbf24"

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ATS Report — {_esc(run['role'])}</title>
<style>
:root{{--bg:#0b1220;--card:#111a2e;--line:#1e293b;--text:#e2e8f0;--dim:#64748b;--accent:#22d3ee}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 -apple-system,'Segoe UI',Roboto,Arial,sans-serif;padding:32px}}
.wrap{{max-width:900px;margin:0 auto}}
h1{{font-size:26px;margin:0 0 4px}} h2{{font-size:18px;margin:28px 0 12px;color:var(--accent)}}
.grid{{display:grid;grid-template-columns:280px 1fr;gap:20px;align-items:center}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px;margin-top:16px}}
.badge{{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;
background:rgba(34,211,238,.12);color:{status_color};border:1px solid {status_color}55}}
.meta{{color:var(--dim);font-size:13px;margin-top:6px}}
.row{{display:flex;align-items:center;gap:12px;margin:10px 0}}
.lbl{{width:240px;font-size:13px;color:#cbd5e1}}
.track{{flex:1;height:10px;background:#1e293b;border-radius:6px;overflow:hidden}}
.fill{{height:100%;border-radius:6px}}
.val{{width:70px;text-align:right;font-size:13px;color:var(--dim)}}
table{{width:100%;border-collapse:collapse;font-size:13.5px}}
td{{padding:7px 10px;border-bottom:1px solid var(--line)}}
.dim{{color:var(--dim)}}
details{{margin:8px 0;background:#0e1628;border:1px solid var(--line);border-radius:10px;padding:10px 14px}}
summary{{cursor:pointer}} ul{{margin:8px 0 2px;padding-left:20px}} li{{margin:4px 0}}
.manual li{{margin:8px 0}}
pre{{white-space:pre-wrap;background:#0a0f1d;border:1px solid var(--line);border-radius:10px;padding:16px;font-size:12.5px;overflow:auto}}
</style></head><body><div class="wrap">
<h1>ATS Optimization Report</h1>
<div class="meta">Role: {_esc(run['role'])} · Target: {run['target']:g}% · Engine: {run.get('engine_used','rule')} · {datetime.now():%Y-%m-%d %H:%M}</div>
<div class="card"><div class="grid">
  <div>{gauge_arc}
    <div style="text-align:center;margin-top:6px">
      <span class="badge">{_esc(run['status'])}</span>
      <div class="meta">initial {run['initial_score']}% → final <b>{run['final_score']}%</b> ({'+' if delta>=0 else ''}{delta:.1f})</div>
    </div>
  </div>
  <div>
    <svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="score progression">
      <text x="10" y="18" font-size="11" fill="#64748b">ATS score per iteration</text>
      <line x1="40" y1="{height-20}" x2="{width-20}" y2="{height-20}" stroke="#1e293b"/>
      <polyline points="{pts}" fill="none" stroke="#22d3ee" stroke-width="2.5"/>
      {dots}{labels}{values}
    </svg>
    <div class="meta">History: {' → '.join(f'{h:g}' for h in hist)} · iterations: {run['iterations']}</div>
  </div>
</div></div>
<div class="card"><h2 style="margin-top:0">Category breakdown</h2>{bars}</div>
<div class="card"><h2 style="margin-top:0">Checks</h2><table>{checks_rows}</table></div>
<div class="card"><h2 style="margin-top:0">Change log</h2>{changes}</div>
{manual}
<div class="card"><h2 style="margin-top:0">Optimized resume</h2><pre>{_esc(run['optimized_text'])}</pre></div>
</div></body></html>"""


def _gauge(score: float) -> str:
    """SVG donut gauge for the final score."""
    pct = max(0, min(100, score)) / 100
    import math
    r = 70
    circumference = 2 * math.pi * r
    dash = circumference * pct
    color = "#34d399" if score >= 90 else ("#22d3ee" if score >= 75 else "#fbbf24")
    return f"""<svg viewBox="0 0 180 180" width="200" role="img" aria-label="final ATS score">
<circle cx="90" cy="90" r="{r}" fill="none" stroke="#1e293b" stroke-width="14"/>
<circle cx="90" cy="90" r="{r}" fill="none" stroke="{color}" stroke-width="14"
  stroke-linecap="round" stroke-dasharray="{dash:.1f} {circumference:.1f}" transform="rotate(-90 90 90)"/>
<text x="90" y="86" text-anchor="middle" font-size="34" font-weight="700" fill="{color}">{score:g}%</text>
<text x="90" y="110" text-anchor="middle" font-size="12" fill="#64748b">final ATS score</text>
</svg>"""
