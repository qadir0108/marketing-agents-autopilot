"""Architecture diagrams generated from n8n workflow JSON (so they never drift from what n8n runs).

    scenario_svg(flows, title, systems)  -> one picture of the whole scenario: channels -> workflows -> systems,
                                            with Claude above and human gates + audit below.
    workflow_svg(flow, systems)          -> one picture per workflow: inputs -> guardrails -> AI -> human gates -> systems/outputs.
    build(name, wf_paths, out_dir, systems) writes SVGs (for the PDF) and PNGs (for Upwork) via headless Chrome.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

LC = "@n8n/n8n-nodes-langchain."
CHROME = next((p for p in [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                           r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"] if os.path.exists(p)), "chrome")
FONT = "Segoe UI, Arial, sans-serif"
COL = {  # header colour, fill, stroke, header text (Transynq brand palette)
    "in": ("#2563EB", "#EFF6FF", "#BFDBFE", "#FFFFFF"), "guard": ("#F59E0B", "#FFFBEB", "#FDE68A", "#0B1220"), "ai": ("#8B5CF6", "#F5F3FF", "#DDD6FE", "#FFFFFF"),
    "gate": ("#EF4444", "#FEF2F2", "#FECACA", "#FFFFFF"), "sys": ("#06B6D4", "#ECFEFF", "#A5F3FC", "#0B1220"), "out": ("#1F2937", "#F8FAFC", "#E5E7EB", "#FFFFFF"),
    "wf": ("#0B1220", "#FFFFFF", "#94A3B8", "#FFFFFF"),
}
TRIGGERS = {"webhook": "Webhook", "gmailTrigger": "Gmail trigger", "scheduleTrigger": "Schedule", "executeWorkflowTrigger": "Called by workflow",
            "errorTrigger": "Error trigger", "manualTrigger": "Manual run"}
AI_KIND = {"agent": "AI agent", "textClassifier": "classifier", "informationExtractor": "extractor", "chainLlm": "LLM chain",
           "sentimentAnalysis": "sentiment", "anthropic": "Claude vision", "toolHttpRequest": "agent tool", "vectorStoreQdrant": "Qdrant RAG",
           "vectorStoreAzureAISearch": "Azure AI Search RAG", "memoryRedisChat": "Redis memory",
           "memoryPostgresChat": "memory", "outputParserStructured": "structured output", "embeddingsOpenAi": "embeddings",
           "documentDefaultDataLoader": "doc loader", "textSplitterRecursiveCharacterTextSplitter": "text splitter"}
GUARD_RX = re.compile(r"kill switch|autonomy|redact|injection|tokeni|quarantine|pii|validate|consent|dedup|duplicate|risk decision|eligib", re.I)


def e(s):
    return html.escape(str(s), quote=True)


def short(name):
    return name.split(": ", 1)[-1]


def real(f):
    return [n for n in f["nodes"] if not n["type"].endswith("stickyNote")]


DB_TYPES = ("postgres", "oracleDatabase", "microsoftSql")


def system_of(n, systems):
    t = n["type"].split(".")[-1]
    if t in systems:
        return systems[t]
    if t == "httpRequest":
        m = re.match(r"=\{\{\s*\$env\.([A-Z_]+)", str(n["parameters"].get("url", "")))  # host comes from an env var
        key = m.group(1) if m else "HTTP"
        return systems.get(key, key.replace("_URL", "").replace("_API", "").replace("_", " ").title() + " API")
    return {"postgres": "Postgres", "oracleDatabase": "Oracle Database", "microsoftSql": "Azure SQL Database",
            "azureStorage": "Azure Blob Storage", "emailSend": "Email (SMTP)", "googleDrive": "Google Drive", "googleSheets": "Google Sheets", "gmail": "Gmail",
            "respondToWebhook": "Webhook reply", "slack": "Slack", "extractFromFile": "File extraction"}.get(t)


def classify(f, systems, names_by_id):
    """Split one workflow's nodes into architecture layers."""
    L = {k: [] for k in ("in", "guard", "ai", "gate", "sys", "out")}
    models, logic = set(), 0
    for n in real(f):
        t, p, name = n["type"].split(".")[-1], n["parameters"], n["name"]
        if t in TRIGGERS:
            L["in"].append(name if name.lower().startswith(TRIGGERS[t].lower()) else f"{TRIGGERS[t]}: {name}" if t in ("webhook", "scheduleTrigger") else TRIGGERS[t])
        elif t == "wait" and p.get("resume") == "webHook":
            L["in"].append(f"Callback: {name}")
        elif n["type"].startswith(LC):
            if t == "lmChatAnthropic":
                v = p.get("model", {})
                models.add(v.get("value") if isinstance(v, dict) else v)
            if t in ("vectorStoreAzureAISearch", "memoryRedisChat", "vectorStoreQdrant", "memoryPostgresChat"):
                L["sys"].append(systems.get(t, {"vectorStoreAzureAISearch": "Azure AI Search (policy RAG)", "memoryRedisChat": "Azure Cache for Redis (agent memory)",
                                               "vectorStoreQdrant": "Qdrant (vector store)", "memoryPostgresChat": "Postgres (agent memory)"}[t]))
            if t not in ("lmChatAnthropic", "embeddingsOpenAi", "embeddingsAzureOpenAi", "documentDefaultDataLoader", "textSplitterRecursiveCharacterTextSplitter", "outputParserStructured"):
                kind = AI_KIND.get(t, t)
                label = re.sub(r"^Tool:\s*", "tool: ", name)
                L["ai"].append(label if t == "toolHttpRequest" or kind.lower() in name.lower() or "tool:" in label else f"{name} ({kind})")
        elif t == "anthropic":
            L["ai"].append(f"{name} (Claude vision)")
        elif t == "slack" and p.get("operation") == "sendAndWait":
            L["gate"].append(f"{name.split(':', 1)[-1].strip()[:1].upper()}{name.split(':', 1)[-1].strip()[1:]} ({p.get('channelId', {}).get('value', '') if isinstance(p.get('channelId'), dict) else ''})".replace(" ()", ""))
        elif t in ("if", "code") and GUARD_RX.search(name) and not re.search(r"approved\?", name, re.I):
            L["guard"].append(name)
        elif t in DB_TYPES and name.lower().startswith("audit"):
            L["out"].append("Audit log (" + {"postgres": "Postgres", "oracleDatabase": "Oracle", "microsoftSql": "Azure SQL"}[t] + ")")
        elif t == "slack":
            L["out"].append("Slack notification")
        elif t == "executeWorkflow":
            wid = p.get("workflowId", {})
            wid = wid.get("value") if isinstance(wid, dict) else wid
            L["out"].append(f"Runs: {short(names_by_id.get(wid, str(wid)))}")
        elif system_of(n, systems):
            L["sys"].append(system_of(n, systems))
            if "Claude" in system_of(n, systems):
                L["ai"].append(f"{name} (Claude via API service)")
        else:
            logic += 1
    for k in L:  # de-duplicate, keep order, add counts
        seen = {}
        for x in L[k]:
            seen[x] = seen.get(x, 0) + 1
        L[k] = [x if c == 1 or k in ("in", "ai", "gate", "guard") else f"{x} ×{c}" for x, c in seen.items()]
    return L, sorted(m for m in models if m), logic


def wrap(text, width):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + ([cur] if cur else [])


def box(x, y, w, kind, title, items, chars, line=17):
    """A titled column box; returns (svg, height)."""
    hc, fill, stroke, tc = COL[kind]
    rows = []
    for it in items or ["—"]:
        for i, ln in enumerate(wrap(it, chars)):
            rows.append(("• " if i == 0 else "  ") + ln)
    h = 38 + len(rows) * line + 12
    s = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>',
         f'<rect x="{x}" y="{y}" width="{w}" height="30" rx="10" fill="{hc}"/><rect x="{x}" y="{y + 20}" width="{w}" height="10" fill="{hc}"/>',
         f'<text x="{x + 12}" y="{y + 20}" font-size="14" font-weight="700" fill="{tc}">{e(title)}</text>']
    for i, r in enumerate(rows):
        s.append(f'<text x="{x + 12}" y="{y + 50 + i * line}" font-size="13" fill="#1f2937" xml:space="preserve">{e(r)}</text>')
    return "\n".join(s), h


def arrow(x1, y1, x2, y2, color="#64748b", dash=False, label=None):
    mx = (x1 + x2) / 2
    d = f"M{x1},{y1} C{mx},{y1} {mx},{y2} {x2},{y2}"
    s = f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6" {"stroke-dasharray=\"5 4\"" if dash else ""} marker-end="url(#ah)"/>'
    if label:
        s += f'<text x="{mx}" y="{(y1 + y2) / 2 - 5}" font-size="11" fill="{color}" text-anchor="middle">{e(label)}</text>'
    return s


def svg_doc(w, h, body, title, subtitle):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="{FONT}">'
            '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M0,0 L10,5 L0,10 z" fill="#64748b"/></marker></defs>'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>'
            f'<text x="24" y="36" font-size="22" font-weight="700" fill="#0f172a">{e(title)}</text>'
            f'<text x="24" y="60" font-size="13" fill="#475569">{e(subtitle)}</text>{body}</svg>')


def workflow_svg(f, systems, names_by_id, scenario):
    L, models, logic = classify(f, systems, names_by_id)
    cols = [("in", "Inputs"), ("guard", "Guardrails"), ("ai", "AI (Claude)"), ("gate", "Human gates"), ("sys", "Systems"), ("out", "Outputs & audit")]
    cols = [c for c in cols if L[c[0]] or c[0] in ("in", "out")]
    W, gap, top = 1500, 26, 84
    cw = (W - 48 - gap * (len(cols) - 1)) // len(cols)
    parts, hs = [], []
    for i, (k, t) in enumerate(cols):
        items = list(L[k])
        if k == "ai" and models:
            items.append("Model: " + ", ".join(models))
        if k == "guard" and not items:
            items = ["—"]
        s, h = box(24 + i * (cw + gap), top, cw, k, t, items, max(18, cw // 8))
        parts.append(s)
        hs.append(h)
    for i in range(len(cols) - 1):
        x1 = 24 + i * (cw + gap) + cw
        parts.append(arrow(x1, top + 46, x1 + gap, top + 46))
    H = top + max(hs) + 60
    gates = len(L["gate"])
    foot = (f"{len(real(f))} nodes · {logic} deterministic rule / routing / mapping nodes not shown · "
            f"{gates} human gate{'s' if gates != 1 else ''} · Slack approvals time out to 'not approved' (fail-closed)")
    parts.append(f'<text x="24" y="{H - 22}" font-size="12" fill="#64748b">{e(foot)}</text>')
    return svg_doc(W, H, "\n".join(parts), short(f["name"]), f"{scenario} · workflow architecture · id {f['id']}"), W, H


def scenario_svg(flows, title, systems, names_by_id, channels_note=""):
    W = 1600
    info = []
    for f in flows:
        L, models, logic = classify(f, systems, names_by_id)
        calls = [x for x in L["out"] if x.startswith("Runs: ")]
        sysset = sorted({re.sub(r" ×\d+$", "", s) for s in L["sys"]})
        info.append({"f": f, "L": L, "models": models, "sys": sysset, "calls": [c[6:] for c in calls]})
    all_sys = sorted({s for i in info for s in i["sys"]})
    top, rowh = 150, 92
    H = top + max(len(flows) * rowh, len(all_sys) * 64) + 190
    p = []
    # Claude band (top)
    ai_flows = [i for i in info if i["L"]["ai"]]
    models = sorted({m for i in info for m in i["models"]})
    p.append(f'<rect x="470" y="78" width="660" height="50" rx="10" fill="{COL["ai"][1]}" stroke="{COL["ai"][2]}" stroke-width="1.5"/>'
             f'<text x="800" y="100" font-size="15" font-weight="700" fill="{COL["ai"][0]}" text-anchor="middle">Claude (Anthropic API)</text>'
             f'<text x="800" y="119" font-size="12" fill="#4c1d95" text-anchor="middle">{e(", ".join(models) or "—")} · used by {len(ai_flows)} of {len(flows)} workflows · only redacted text</text>')
    # workflows (centre)
    wx, ww = 520, 560
    pos = {}
    for r, i in enumerate(info):
        f, y = i["f"], top + r * rowh
        n_ai, n_g = len(i["L"]["ai"]), len(i["L"]["gate"])
        trig = ", ".join(x.split(":")[0] for x in i["L"]["in"]) or "—"
        p.append(f'<rect x="{wx}" y="{y}" width="{ww}" height="{rowh - 18}" rx="10" fill="#fff" stroke="#2563EB" stroke-width="1.8"/>')
        p.append(f'<text x="{wx + 14}" y="{y + 24}" font-size="15" font-weight="700" fill="#0f172a">{e(short(f["name"]))}</text>')
        p.append(f'<text x="{wx + 14}" y="{y + 44}" font-size="12" fill="#475569">{len(real(f))} nodes · {n_ai} AI steps · {n_g} human gate{"s" if n_g != 1 else ""} · trigger: {e(trig)}</text>')
        if i["calls"]:
            p.append(f'<text x="{wx + 14}" y="{y + 62}" font-size="12" fill="#2563EB">→ runs: {e(", ".join(i["calls"]))}</text>')
        pos[f["id"]] = y + (rowh - 18) / 2
        if n_ai:
            p.append(f'<path d="M{wx + ww - 30},{y} L{wx + ww - 30},128" stroke="{COL["ai"][2]}" stroke-width="1.2" stroke-dasharray="3 3"/>' if r == 0 else "")
    # channels (left)
    for i in info:
        y = pos[i["f"]["id"]]
        ins = i["L"]["in"][:3]
        p.append(f'<rect x="24" y="{y - 37}" width="420" height="{rowh - 18}" rx="10" fill="{COL["in"][1]}" stroke="{COL["in"][2]}" stroke-width="1.5"/>'
                 f'<rect x="24" y="{y - 37}" width="6" height="{rowh - 18}" rx="3" fill="{COL["in"][0]}"/>')
        y0 = y - (len(ins) - 1) * 9 + 5
        for j, t in enumerate(ins):
            p.append(f'<text x="44" y="{y0 + j * 18}" font-size="13" fill="#1e3a8a">{e(t[:58])}</text>')
        p.append(arrow(444, y, wx, y))
    # systems (right)
    sy = {}
    for k, s in enumerate(all_sys):
        y = top + k * 64
        lines = wrap(s, 40)[:2]
        p.append(f'<rect x="1180" y="{y}" width="396" height="52" rx="8" fill="{COL["sys"][1]}" stroke="{COL["sys"][2]}" stroke-width="1.5"/>')
        for j, ln in enumerate(lines):
            p.append(f'<text x="1196" y="{y + (31 if len(lines) == 1 else 22) + j * 18}" font-size="14" font-weight="600" fill="#0B1220">{e(ln)}</text>')
        sy[s] = y + 26
    for i in info:
        for s in i["sys"]:
            p.append(arrow(wx + ww, pos[i["f"]["id"]], 1180, sy[s], color="#94a3b8"))
    # human gates + audit (bottom)
    by = top + max(len(flows) * rowh, len(all_sys) * 64) + 20
    stores = sorted({re.sub(r" ×\d+$", "", x) for i in info for x in i["L"]["out"] if x.startswith("Audit log")})
    audit_store = " / ".join(stores) if stores else "Audit log"
    gates = sum(len(i["L"]["gate"]) for i in info)
    p.append(f'<rect x="24" y="{by}" width="760" height="64" rx="10" fill="{COL["gate"][1]}" stroke="{COL["gate"][2]}" stroke-width="1.5"/>'
             f'<text x="40" y="{by + 26}" font-size="15" font-weight="700" fill="{COL["gate"][0]}">Human gates in Slack: {gates}</text>'
             f'<text x="40" y="{by + 47}" font-size="12" fill="#881337">send-and-wait approvals · timeout = not approved · maker-checker for money and data changes</text>')
    p.append(f'<rect x="816" y="{by}" width="760" height="64" rx="10" fill="{COL["out"][1]}" stroke="{COL["out"][2]}" stroke-width="1.5"/>'
             f'<text x="832" y="{by + 26}" font-size="15" font-weight="700" fill="{COL["out"][0]}">{e(audit_store)} + error workflow</text>'
             f'<text x="832" y="{by + 47}" font-size="12" fill="#334155">every decision, approval and external write recorded · kill switch and autonomy switches in env</text>')
    total = sum(len(real(i["f"])) for i in info)
    sub = f"{len(flows)} n8n workflows · {total} nodes · {sum(len(i['L']['ai']) for i in info)} AI steps · {gates} human gates{(' · ' + channels_note) if channels_note else ''}"
    return svg_doc(W, by + 90, "\n".join(p), title, sub), W, by + 90


def to_png(svg_path: Path, w: int, h: int):
    svg_path = svg_path.resolve()
    png = svg_path.with_suffix(".png")
    page = svg_path.with_suffix(".view.html")
    page.write_text(f"<html><body style='margin:0'><img src='{svg_path.name}' width='{w}' height='{h}'></body></html>", encoding="utf-8")
    prof = Path(tempfile.mkdtemp(prefix="archdiag-chrome-"))
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={prof}", "--force-device-scale-factor=2",
                    f"--window-size={w},{h}", f"--screenshot={png}", page.as_uri()], check=True, capture_output=True, timeout=90)
    page.unlink()
    return png


def build(scenario: str, wf_paths: list[Path], out_dir: Path, systems: dict, slug: str, channels_note=""):
    out_dir.mkdir(parents=True, exist_ok=True)
    flows = [json.loads(p.read_text(encoding="utf-8")) for p in wf_paths]
    names = {f["id"]: f["name"] for f in flows}
    made = []
    svg, w, h = scenario_svg(flows, f"{scenario}: solution architecture", systems, names, channels_note)
    made.append((out_dir / f"arch-00-{slug}.svg", svg, w, h))
    for k, f in enumerate(flows, 1):
        svg, w, h = workflow_svg(f, systems, names, scenario)
        made.append((out_dir / f"arch-{k:02d}-{re.sub(r'[^a-z0-9]+', '-', short(f['name']).lower()).strip('-')}.svg", svg, w, h))
    for path, svg, w, h in made:
        path.write_text(svg, encoding="utf-8")
        to_png(path, w, h)
        print(f"  {path.name}  ({w}x{h})")
    return [m[0] for m in made]
