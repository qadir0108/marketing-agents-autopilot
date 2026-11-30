"""Design document builder shared by the automation projects (HTML -> PDF via headless Chrome).

Everything countable (nodes, AI steps, gates, gate register, inventory) is read from the workflow JSON,
so the PDF cannot drift from what n8n imports. Narrative comes from the project's build_doc.py.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from archdiagrams import CHROME, classify, real, short
from canvas import ROLE_COL, ROLE_TXT, guide_rows, numbered_map

LC = "@n8n/n8n-nodes-langchain."
FRIENDLY = {
    "webhook": "Webhook", "gmailTrigger": "Gmail trigger", "scheduleTrigger": "Schedule trigger", "executeWorkflowTrigger": "Sub-workflow trigger",
    "errorTrigger": "Error trigger", "manualTrigger": "Manual trigger", "set": "Edit fields", "merge": "Merge", "code": "Code (JS)",
    "postgres": "Postgres", "httpRequest": "HTTP request", "if": "IF", "switch": "Switch", "slack": "Slack", "gmail": "Gmail",
    "googleDrive": "Google Drive", "googleSheets": "Google Sheets", "aggregate": "Aggregate", "splitOut": "Split out", "wait": "Wait",
    "executeWorkflow": "Execute sub-workflow", "respondToWebhook": "Respond to webhook", "noOp": "No-op", "splitInBatches": "Loop over items",
    "extractFromFile": "Extract from file", "lmChatAnthropic": "AI model: Claude", "agent": "AI agent", "textClassifier": "AI: text classifier",
    "informationExtractor": "AI: information extractor", "chainLlm": "AI: LLM chain", "sentimentAnalysis": "AI: sentiment",
    "toolHttpRequest": "AI tool: HTTP", "vectorStoreQdrant": "Vector store: Qdrant", "embeddingsOpenAi": "Embeddings",
    "memoryPostgresChat": "AI memory: Postgres", "outputParserStructured": "AI: structured output parser", "anthropic": "AI: Claude vision",
    "oracleDatabase": "Oracle Database", "microsoftSql": "Azure SQL (Microsoft SQL)", "azureStorage": "Azure Blob Storage",
    "emailSend": "Email (SMTP)", "vectorStoreAzureAISearch": "Vector store: Azure AI Search", "embeddingsAzureOpenAi": "Embeddings: Azure OpenAI",
    "memoryRedisChat": "AI memory: Redis",
    "documentDefaultDataLoader": "AI: document loader", "textSplitterRecursiveCharacterTextSplitter": "AI: text splitter",
}


def e(s):
    return html.escape(str(s))


def is_gate(n):
    return n["type"].endswith(".slack") and n["parameters"].get("operation") == "sendAndWait"


def gate_rows(flows):
    rows = []
    for f in flows:
        for n in real(f):
            if not is_gate(n):
                continue
            p = n["parameters"]
            ch = p.get("channelId", {})
            ch = ch.get("value", "") if isinstance(ch, dict) else ch
            lim = (p.get("options") or {}).get("limitWaitTime", {})
            lim = lim.get("values", lim) if isinstance(lim, dict) else {}
            amt, unit = lim.get("resumeAmount"), lim.get("resumeUnit", "")
            to = f"{amt:g} {unit}" if isinstance(amt, (int, float)) else "—"
            role = "maker" if "(maker)" in n["name"] else "checker" if "(checker)" in n["name"] else "approval"
            rows.append(f"<tr><td>{e(short(f['name']))}</td><td>{e(n['name'].replace('Gate: ', ''))}</td><td><code>{e(ch)}</code></td><td>{role}</td><td>{e(to)}</td></tr>")
    return "\n".join(rows)


def inventory(flows):
    return "\n".join(f"<tr><td>{e(short(f['name']))}</td><td>{e(n['name'])}</td><td>{e(FRIENDLY.get(n['type'].split('.')[-1], n['type'].split('.')[-1]))}</td></tr>"
                     for f in flows for n in real(f))


def wf_table(flows, triggers):
    out = []
    for f in flows:
        ai = sum(1 for n in real(f) if n["type"].startswith(LC) and not n["type"].endswith(("lmChatAnthropic", "embeddingsOpenAi", "outputParserStructured")))
        g = sum(1 for n in real(f) if is_gate(n))
        out.append(f"<tr><td><b>{e(short(f['name']))}</b></td><td>{e(triggers.get(f['id'], ''))}</td><td class=num>{len(real(f))}</td><td class=num>{ai}</td><td class=num>{g}</td><td><code>{e(f['id'])}</code></td></tr>")
    return "\n".join(out)


def build(cfg: dict):
    """cfg keys: title, kicker, subtitle, out (Path to .html), images (rel dir), wf_paths, slug, systems,
    sections_before (html), workflows {id: {purpose, steps[], n8n, n8n_caption}}, triggers {id: text},
    governance (html), sections_after (html), disclaimer (str)"""
    flows = [json.loads(Path(p).read_text(encoding="utf-8")) for p in cfg["wf_paths"]]
    names = {f["id"]: f["name"] for f in flows}
    total = sum(len(real(f)) for f in flows)
    ai = sum(1 for f in flows for n in real(f) if n["type"].startswith(LC) and not n["type"].endswith(("lmChatAnthropic", "embeddingsOpenAi", "outputParserStructured")))
    gates = sum(1 for f in flows for n in real(f) if is_gate(n))
    img = cfg["images"]
    archs = sorted(Path(cfg["out"]).parent.joinpath(img).glob("arch-*.svg"))
    arch_by_idx = {int(re.match(r"arch-(\d+)", a.name).group(1)): a.name for a in archs}
    fig = [0]

    def figure(src, cap, style=""):
        fig[0] += 1
        return f'<figure><img src="{img}/{src}" {style}><figcaption>Figure {fig[0]}. {cap}</figcaption></figure>'

    body = [f"""<div class="cover"><div class="kicker">{e(cfg['kicker'])}</div><h1>{e(cfg['title'])}</h1>
<div class="sub">{e(cfg['subtitle'])}</div>
<div class="stats"><div class="stat"><b>{len(flows)}</b><span>n8n workflows</span></div><div class="stat"><b>{total}</b><span>nodes</span></div>
<div class="stat"><b>{ai}</b><span>AI steps (Claude)</span></div><div class="stat"><b>{gates}</b><span>human gates</span></div></div>
<div class="meta">{e(cfg.get('author', 'Kamran Qadir · AI Automation Expert & AI Transformation Lead'))} · {e(cfg.get('date', 'November 2026'))}<br>{e(cfg.get('disclaimer', ''))}</div></div>"""]
    body.append(cfg.get("sections_before", ""))
    body.append('<h2 class="pb">Solution architecture</h2>')
    body.append(figure(arch_by_idx[0], "Solution architecture generated from the workflow JSON: inputs on the left, workflows in the middle, systems on the right; Claude above, human gates and audit below."))
    body.append(f"""<table><tr><th>Workflow</th><th>Trigger</th><th>Nodes</th><th>AI</th><th>Gates</th><th>n8n id</th></tr>{wf_table(flows, cfg.get('triggers', {}))}</table>""")
    for k, f in enumerate(flows, 1):
        w = cfg["workflows"].get(f["id"], {})
        L, models, logic = classify(f, cfg["systems"], names)
        body.append(f'<h2 class="pb">Workflow {k}: {e(re.sub(r"^\d+\s+", "", short(f["name"])))}</h2>')
        if w.get("purpose"):
            body.append(f"<p>{w['purpose']}</p>")
        if k in arch_by_idx:
            body.append(figure(arch_by_idx[k], f"Architecture of “{e(short(f['name']))}”: {len(real(f))} nodes, {len(L['gate'])} human gate(s); {logic} rule and mapping nodes are summarised, not drawn."))
        if w.get("steps"):
            body.append("<h3>How it works</h3><ol>" + "".join(f"<li>{s}</li>" for s in w["steps"]) + "</ol>")
        if L["gate"]:
            body.append('<div class="box warn"><b>Human gates in this workflow:</b> ' + "; ".join(e(g) for g in L["gate"]) + ". A gate that times out counts as not approved.</div>")
        cdir = Path(cfg["out"]).parent / "canvas"
        cdir.mkdir(exist_ok=True)
        order, W, H = numbered_map(f, cdir / f"wf{k}-map.svg")
        fig[0] += 1
        legend = " ".join(f'<span class="lg"><i style="background:{c}"></i>{r}</span>' for r, c in ROLE_COL.items())
        rows = "".join(f'<tr><td class="num"><span class="nb" style="background:{ROLE_COL[ro]};color:{ROLE_TXT[ro]}">{i}</span></td><td><b>{e(nm)}</b></td><td>{e(ro)}</td><td>{e(ty)}</td><td>{e(de)}</td></tr>'
                       for i, nm, ro, ty, de in guide_rows(f, order))
        body.append(f'<section class="wide"><div class="wide-h">Workflow {k}: {e(re.sub(r"^[0-9]+ +", "", short(f["name"])))} · workflow map</div>'
                    f'<img class="map" src="canvas/wf{k}-map.svg"><div class="wide-c">Figure {fig[0]}. The whole n8n workflow as it is laid out in the editor, drawn from the exported workflow JSON. '
                    f'Every node carries a number in flow order; the node guide below explains each one. {legend}</div>'
                    f'<h3 class="guide">Node guide ({len(order)} nodes)</h3><table class="guide"><tr><th>#</th><th>Node</th><th>Role</th><th>Type</th><th>What it does</th></tr>{rows}</table></section>')
    body.append(f'<h2 class="pb">Governance and human gates</h2>{cfg.get("governance", "")}'
                f'<h3>Gate register ({gates} gates, read from the workflows)</h3>'
                f'<table><tr><th>Workflow</th><th>Gate</th><th>Slack channel</th><th>Role</th><th>Timeout</th></tr>{gate_rows(flows)}</table>')
    body.append(cfg.get("sections_after", ""))
    body.append(f'<h2 class="pb">Appendix A. Node inventory ({total} nodes)</h2><table class="small"><tr><th>Workflow</th><th>Node</th><th>Type</th></tr>{inventory(flows)}</table>')
    css = (Path(__file__).parent / "doc.css").read_text(encoding="utf-8") + EXTRA_CSS
    out = Path(cfg["out"]).resolve()
    out.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>{e(cfg['title'])}</title><style>{css}</style></head><body>{''.join(body)}</body></html>", encoding="utf-8")
    pdf = out.with_suffix(".pdf")
    prof = Path(tempfile.mkdtemp(prefix="designdoc-chrome-"))
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", out.as_uri()], check=True, capture_output=True, timeout=180)
    if not pdf.exists() or pdf.stat().st_mtime < out.stat().st_mtime:
        raise RuntimeError(f"Chrome did not write {pdf}")
    print(f"{pdf}  ({len(flows)} workflows, {total} nodes, {ai} AI steps, {gates} gates)")
    return pdf


EXTRA_CSS = """
@page wide { size: A4 landscape; margin: 9mm 10mm; }
section.wide { page: wide; break-before: page; }
section.wide img.map { display: block; max-width: 100%; max-height: 158mm; margin: 0 auto; border: 1px solid #d0d7de; border-radius: 4px; }
section.wide h3.guide { margin-top: 10pt; break-after: avoid; }
table.guide td { font-size: 8.6pt; padding: 2.5pt 5pt; } table.guide td:last-child { color: #374151; }
.nb { display: inline-block; min-width: 17pt; padding: 1pt 3pt; border-radius: 9pt; color: #fff; font-weight: 700; text-align: center; font-size: 8pt; }
.lg { white-space: nowrap; margin-right: 8pt; } .lg i { display: inline-block; width: 8pt; height: 8pt; border-radius: 4pt; margin: 0 3pt -1pt 0; }
.wide-h { font-weight: 700; color: #2563EB; font-size: 11pt; margin-bottom: 4pt; }
.wide-c { font-size: 8.5pt; color: #57606a; margin-top: 3pt; }
ol { margin: 0 0 8pt 16pt; padding: 0; } li { margin-bottom: 3pt; }
figure img[src$='.svg'] { width: 100%; }
table.small td { font-size: 8.4pt; padding: 2pt 5pt; }
"""
