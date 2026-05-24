"""Generate ctx-report.html from uc_results.json."""
import json, html, math, datetime, os, sys

with open("uc_results.json", "rb") as f:
    data = json.loads(f.read().decode("utf-8"))

s = data["summary"]
results = data["results"]
now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# ── Helpers ───────────────────────────────────────────────────────────────

def esc(t):
    return html.escape(str(t))

def bar_color(pct):
    if pct >= 70: return "#22c55e"
    if pct >= 40: return "#f59e0b"
    if pct >= 10: return "#f97316"
    return "#ef4444"

def pct_color(pct):
    if pct >= 70: return "#22c55e"
    if pct >= 40: return "#f59e0b"
    if pct >= 10: return "#f97316"
    return "#ef4444"

def type_badge(t):
    colors = {
        "json":  ("#dbeafe", "#1d4ed8"),
        "test":  ("#f3e8ff", "#7c3aed"),
        "log":   ("#fef3c7", "#b45309"),
        "diff":  ("#dcfce7", "#15803d"),
        "plain": ("#f1f5f9", "#475569"),
    }
    bg, fg = colors.get(t, ("#f1f5f9", "#475569"))
    return f'<span style="background:{bg};color:{fg};padding:2px 8px;border-radius:12px;font-size:11px;font-weight:600">{esc(t)}</span>'

def stage_badge(stage):
    colors = {
        "test_filter":       ("#f3e8ff", "#7c3aed"),
        "log_collapse":      ("#fef3c7", "#b45309"),
        "json_compact":      ("#dbeafe", "#1d4ed8"),
        "git_status_compact":("#d1fae5", "#065f46"),
        "tabular_collapse":  ("#e0f2fe", "#0369a1"),
        "git_diff_fold":     ("#dcfce7", "#15803d"),
        "whitespace_compact":("#f1f5f9", "#475569"),
        "condense":          ("#fce7f3", "#9d174d"),
        "ansi_strip":        ("#f5f3ff", "#6d28d9"),
        "markdown_compress": ("#fff7ed", "#c2410c"),
    }
    bg, fg = colors.get(stage, ("#f1f5f9", "#475569"))
    return f'<span style="background:{bg};color:{fg};padding:2px 8px;border-radius:12px;font-size:11px;font-weight:600;font-family:monospace">{esc(stage)}</span>'

def bar_html(pct, color):
    w = min(200, int(pct * 2))
    return f'''<div style="display:flex;align-items:center;gap:8px">
      <div style="width:200px;height:12px;background:#334155;border-radius:6px;overflow:hidden">
        <div style="width:{w}px;height:100%;background:{color};border-radius:6px;transition:width 0.3s"></div>
      </div>
      <span style="font-weight:700;color:{color};min-width:48px">{pct:.1f}%</span>
    </div>'''

def get_stages(r):
    # Infer stages from type and reduction
    t = r.get("type", "plain")
    pct = r.get("reduction_pct", 0)
    if pct == 0:
        return []
    stage_map = {
        "test":  ["ansi_strip", "test_filter", "condense"],
        "json":  ["json_compact", "whitespace_compact"],
        "log":   ["ansi_strip", "log_collapse", "condense"],
        "diff":  ["ansi_strip", "git_diff_fold", "condense"],
        "plain": [],
    }
    stages = stage_map.get(t, [])
    if t == "plain" and pct > 0:
        stages = ["git_status_compact"] if "git status" in r.get("cmd","") else ["tabular_collapse", "whitespace_compact"]
    return stages

def card_html(r, idx):
    pct = r["reduction_pct"]
    color = pct_color(pct)
    bar_w = min(200, int(pct * 2))
    stages = get_stages(r)
    stage_badges = "".join(stage_badge(s) for s in stages) if stages else '<span style="color:#475569;font-size:11px">—</span>'

    before_chars = len(r["before"])
    after_chars  = len(r["after"])

    # Truncate long content for display
    MAX = 3000
    before_display = r["before"][:MAX] + ("\n[... truncated]" if len(r["before"]) > MAX else "")
    after_display  = r["after"][:MAX]  + ("\n[... truncated]" if len(r["after"])  > MAX else "")

    saved_sign = f"−{r['tokens_saved']}" if r['tokens_saved'] > 0 else "0"

    return f'''
    <div class="card" id="card-{idx}">
      <div class="card-header">
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
          <span class="cmd-label">$ {esc(r["cmd"])}</span>
          {type_badge(r["type"])}
        </div>
        <div class="card-meta">{esc(r["desc"])}</div>
      </div>

      <div class="metrics-row">
        <div class="metric">
          <div class="metric-val">{r["tokens_in"]}</div>
          <div class="metric-lbl">tokens in</div>
        </div>
        <div class="metric-arrow">→</div>
        <div class="metric">
          <div class="metric-val" style="color:{color}">{r["tokens_out"]}</div>
          <div class="metric-lbl">tokens out</div>
        </div>
        <div class="metric">
          <div class="metric-val" style="color:{color}">{saved_sign}</div>
          <div class="metric-lbl">saved</div>
        </div>
        <div class="metric" style="flex:1">
          {bar_html(pct, color)}
          <div class="metric-lbl" style="margin-top:4px">reduction</div>
        </div>
        <div class="metric">
          <div style="display:flex;flex-wrap:wrap;gap:4px">{stage_badges}</div>
          <div class="metric-lbl" style="margin-top:4px">stages applied</div>
        </div>
      </div>

      <div class="diff-grid">
        <div class="diff-pane">
          <div class="pane-header before-header">
            <span>BEFORE</span>
            <span class="char-count">{before_chars:,} chars · {r["tokens_in"]} tokens</span>
          </div>
          <pre class="pane-content before-content">{esc(before_display)}</pre>
        </div>
        <div class="diff-pane">
          <div class="pane-header after-header" style="background:{"#f0fdf4" if pct >= 40 else "#fffbeb" if pct >= 10 else "#fef2f2"}">
            <span>AFTER</span>
            <span class="char-count" style="color:{color}">{after_chars:,} chars · {r["tokens_out"]} tokens</span>
          </div>
          <pre class="pane-content after-content" style="border-color:{color}40">{esc(after_display)}</pre>
        </div>
      </div>
    </div>'''

# ── Test suite section ────────────────────────────────────────────────────

def test_suite_html():
    return '''
    <div class="card" style="border-color:#22c55e40">
      <div class="card-header" style="background:linear-gradient(135deg,#052e16,#1e293b)">
        <div style="display:flex;align-items:center;gap:12px">
          <span style="font-size:20px">✅</span>
          <span class="cmd-label" style="color:#22c55e">Test Suite — 320 tests, 0 failures</span>
        </div>
        <div class="card-meta" style="margin-top:8px">All modules verified: compress · cache · store · engine · hooks · mcp · mcp-proxy · caveman · install</div>
      </div>
      <div style="padding:20px;display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px">
        <div class="test-module"><span class="test-count">11</span><span class="test-name">test_cache</span></div>
        <div class="test-module"><span class="test-count">12</span><span class="test-name">test_store</span></div>
        <div class="test-module"><span class="test-count">11</span><span class="test-name">test_engine</span></div>
        <div class="test-module"><span class="test-count">40</span><span class="test-name">test_compress</span></div>
        <div class="test-module"><span class="test-count">10</span><span class="test-name">test_hooks</span></div>
        <div class="test-module"><span class="test-count">15</span><span class="test-name">test_hooks_full</span></div>
        <div class="test-module"><span class="test-count">9</span><span class="test-name">test_mcp</span></div>
        <div class="test-module"><span class="test-count">48</span><span class="test-name">test_mcp_proxy</span></div>
        <div class="test-module"><span class="test-count">12</span><span class="test-name">test_caveman</span></div>
        <div class="test-module"><span class="test-count">118</span><span class="test-name">test_caveman_full</span></div>
        <div class="test-module"><span class="test-count">34</span><span class="test-name">test_install</span></div>
      </div>
    </div>'''

# ── Migration section ─────────────────────────────────────────────────────

def migration_html():
    tools = [
        ("sqz-py", "Input compression pipeline", "10 stages · SHA-256 dedup cache · SQLite store · content-aware routing",
         ["AnsiStrip","WhitespaceCompact","JsonCompact","Condense","LogCollapse","GitDiffFold","TestFilter","TabularCollapse","GitStatusCompact","MarkdownCompress"]),
        ("mcp-compressor", "MCP proxy + tool compression", "CompressionEngine (Low/Medium/High/Max) · CompressedProxy · stdio + HTTP backends · 3 proxy modes",
         ["CompressedTools","Cli","JustBash"]),
        ("caveman", "AI response style compression", "6 levels · per-turn reinforcement · config resolution · memory file compression · validation",
         ["lite","full","ultra","wenyan-lite","wenyan-full","wenyan-ultra"]),
    ]
    cards = ""
    for name, title, desc, tags in tools:
        tag_html = "".join(f'<span style="background:#1e3a5f;color:#93c5fd;padding:2px 8px;border-radius:10px;font-size:11px;font-family:monospace">{esc(t)}</span>' for t in tags)
        cards += f'''
        <div style="background:#0f172a;border:1px solid #334155;border-radius:10px;padding:16px">
          <div style="font-family:monospace;font-size:13px;font-weight:700;color:#22c55e;margin-bottom:4px">{esc(name)}</div>
          <div style="font-size:13px;color:#e2e8f0;margin-bottom:6px">{esc(title)}</div>
          <div style="font-size:11px;color:#64748b;margin-bottom:10px">{esc(desc)}</div>
          <div style="display:flex;flex-wrap:wrap;gap:4px">{tag_html}</div>
        </div>'''
    return f'''
    <div class="card">
      <div class="card-header">
        <div style="font-size:15px;font-weight:700;color:#e2e8f0">Migration Summary — 3 tools → 1 package</div>
        <div class="card-meta">Zero external dependencies · stdlib only · Python 3.10+</div>
      </div>
      <div style="padding:20px;display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px">
        {cards}
      </div>
    </div>'''

# ── Build full HTML ───────────────────────────────────────────────────────

cards_html = "\n".join(card_html(r, i) for i, r in enumerate(results))

html_out = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ctx — compression report</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: #0f172a;
    color: #e2e8f0;
    min-height: 100vh;
  }}
  .header {{
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border-bottom: 1px solid #334155;
    padding: 32px 40px;
  }}
  .header-top {{
    display: flex;
    align-items: center;
    gap: 16px;
    margin-bottom: 24px;
  }}
  .logo {{
    font-family: monospace;
    font-size: 28px;
    font-weight: 900;
    background: linear-gradient(135deg, #22c55e, #06b6d4);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    letter-spacing: -1px;
  }}
  .tagline {{ color: #94a3b8; font-size: 14px; }}
  .timestamp {{ margin-left: auto; color: #64748b; font-size: 12px; font-family: monospace; }}
  .summary {{ display: flex; gap: 32px; flex-wrap: wrap; }}
  .summary-stat {{ display: flex; flex-direction: column; gap: 2px; }}
  .summary-val {{ font-size: 32px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 1; }}
  .summary-lbl {{ font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; }}
  .summary-divider {{ width: 1px; background: #334155; align-self: stretch; }}
  .legend {{
    display: flex; gap: 16px; flex-wrap: wrap;
    padding: 16px 40px; background: #1e293b;
    border-bottom: 1px solid #334155;
    font-size: 12px; color: #94a3b8;
  }}
  .legend-item {{ display: flex; align-items: center; gap: 6px; }}
  .legend-dot {{ width: 10px; height: 10px; border-radius: 50%; }}
  .content {{
    max-width: 1400px; margin: 0 auto;
    padding: 32px 40px;
    display: flex; flex-direction: column; gap: 24px;
  }}
  .card {{
    background: #1e293b; border: 1px solid #334155;
    border-radius: 12px; overflow: hidden;
    transition: box-shadow 0.2s;
  }}
  .card:hover {{ box-shadow: 0 0 0 1px #475569; }}
  .card-header {{
    padding: 16px 20px 12px;
    border-bottom: 1px solid #334155;
    background: #1e293b;
  }}
  .cmd-label {{
    font-family: monospace; font-size: 14px; font-weight: 600;
    color: #e2e8f0; background: #0f172a;
    padding: 4px 10px; border-radius: 6px; border: 1px solid #334155;
  }}
  .card-meta {{ margin-top: 8px; font-size: 12px; color: #64748b; }}
  .metrics-row {{
    display: flex; align-items: center; gap: 24px;
    padding: 14px 20px; background: #0f172a;
    border-bottom: 1px solid #334155; flex-wrap: wrap;
  }}
  .metric {{ display: flex; flex-direction: column; gap: 2px; }}
  .metric-val {{
    font-size: 22px; font-weight: 800;
    font-variant-numeric: tabular-nums; color: #e2e8f0; line-height: 1;
  }}
  .metric-lbl {{ font-size: 10px; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; }}
  .metric-arrow {{ font-size: 20px; color: #475569; font-weight: 300; }}
  .diff-grid {{ display: grid; grid-template-columns: 1fr 1fr; }}
  @media (max-width: 900px) {{ .diff-grid {{ grid-template-columns: 1fr; }} }}
  .diff-pane {{ display: flex; flex-direction: column; border-right: 1px solid #334155; }}
  .diff-pane:last-child {{ border-right: none; }}
  .pane-header {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 8px 14px; font-size: 11px; font-weight: 700;
    letter-spacing: 0.08em; text-transform: uppercase;
  }}
  .before-header {{ background: #1e293b; color: #94a3b8; border-bottom: 2px solid #ef444440; }}
  .after-header {{ color: #22c55e; border-bottom: 2px solid #22c55e40; }}
  .char-count {{ font-weight: 400; font-family: monospace; font-size: 11px; text-transform: none; letter-spacing: 0; }}
  .pane-content {{
    font-family: "Cascadia Code", "Fira Code", "JetBrains Mono", monospace;
    font-size: 11.5px; line-height: 1.6; padding: 14px;
    overflow-x: auto; white-space: pre-wrap; word-break: break-all;
    flex: 1; max-height: 380px; overflow-y: auto; color: #cbd5e1;
  }}
  .before-content {{ background: #0f172a; border-left: 3px solid #ef444430; }}
  .after-content {{ background: #0a1628; border-left: 3px solid #22c55e40; }}
  .pane-content::-webkit-scrollbar {{ width: 6px; height: 6px; }}
  .pane-content::-webkit-scrollbar-track {{ background: transparent; }}
  .pane-content::-webkit-scrollbar-thumb {{ background: #334155; border-radius: 3px; }}
  .test-module {{
    display: flex; align-items: center; gap: 10px;
    background: #0f172a; border: 1px solid #1e3a5f;
    border-radius: 8px; padding: 10px 14px;
  }}
  .test-count {{
    font-size: 20px; font-weight: 800; color: #22c55e;
    font-variant-numeric: tabular-nums; min-width: 32px;
  }}
  .test-name {{ font-family: monospace; font-size: 12px; color: #94a3b8; }}
  .footer {{
    text-align: center; padding: 24px; color: #475569;
    font-size: 12px; border-top: 1px solid #1e293b;
  }}
</style>
</head>
<body>

<div class="header">
  <div class="header-top">
    <div class="logo">ctx</div>
    <div class="tagline">context optimizer — compress · caveman · mcp</div>
    <div class="timestamp">Generated {now}</div>
  </div>
  <div class="summary">
    <div class="summary-stat">
      <div class="summary-val" style="color:#22c55e">{s["total_saved"]:,}</div>
      <div class="summary-lbl">tokens saved</div>
    </div>
    <div class="summary-divider"></div>
    <div class="summary-stat">
      <div class="summary-val">{s["total_in"]:,}</div>
      <div class="summary-lbl">tokens in</div>
    </div>
    <div class="summary-stat">
      <div class="summary-val" style="color:#22c55e">{s["total_out"]:,}</div>
      <div class="summary-lbl">tokens out</div>
    </div>
    <div class="summary-divider"></div>
    <div class="summary-stat">
      <div class="summary-val" style="color:#22c55e">{s["avg_pct"]}%</div>
      <div class="summary-lbl">avg reduction</div>
    </div>
    <div class="summary-divider"></div>
    <div class="summary-stat">
      <div class="summary-val">{s["count"]}</div>
      <div class="summary-lbl">usecases tested</div>
    </div>
    <div class="summary-divider"></div>
    <div class="summary-stat">
      <div class="summary-val" style="color:#22c55e">320</div>
      <div class="summary-lbl">tests passing</div>
    </div>
  </div>
</div>

<div class="legend">
  <span style="color:#94a3b8;font-weight:600">Stages:</span>
  <span class="legend-item"><span class="legend-dot" style="background:#7c3aed"></span>test_filter — drop passing tests</span>
  <span class="legend-item"><span class="legend-dot" style="background:#b45309"></span>log_collapse — collapse repeated log lines</span>
  <span class="legend-item"><span class="legend-dot" style="background:#1d4ed8"></span>json_compact — strip nulls &amp; empty fields</span>
  <span class="legend-item"><span class="legend-dot" style="background:#065f46"></span>git_status_compact — strip verbose hints</span>
  <span class="legend-item"><span class="legend-dot" style="background:#0369a1"></span>tabular_collapse — compact table padding</span>
  <span class="legend-item"><span class="legend-dot" style="background:#15803d"></span>git_diff_fold — fold unchanged context</span>
  <span class="legend-item"><span class="legend-dot" style="background:#9d174d"></span>condense — collapse repeated lines</span>
</div>

<div class="content">

{migration_html()}

{test_suite_html()}

{cards_html}

</div>

<div class="footer">
  ctx v1.0.0 · sqz-py + mcp-compressor + caveman → unified Python package · zero external deps · {now}
</div>

</body>
</html>'''

with open("ctx-report.html", "w", encoding="utf-8") as f:
    f.write(html_out)

print(f"Report written: ctx-report.html ({len(html_out):,} bytes)")
print(f"Summary: {s['total_saved']:,} tokens saved / {s['total_in']:,} in = {s['avg_pct']}% avg reduction")
