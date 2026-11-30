"""n8nkit: build governed n8n workflows in code, and render a design PDF from them.

Shared by Kamran Qadir's automation projects. Workflows are generated so node names,
IDs and connections (including AI sub-node links) stay consistent, and governance
(human gates, autonomy switches, maker-checker, kill switch, redaction) is applied the
same way everywhere.
"""

from __future__ import annotations

import html
import re
import json
import uuid
from collections import Counter
from pathlib import Path

from layout import declutter

LC = "@n8n/n8n-nodes-langchain."
B = "n8n-nodes-base."
MODEL_REASONING = "claude-opus-5-5"   # agents, extraction from messy input, writing
MODEL_FAST = "claude-haiku-5-5"       # high-volume routing, language detection


def uid(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(parts)))


class Flow:
    DB = "postgres"                      # "postgres" | "oracle" | "mssql": where audit rows go
    AUDIT_TABLE = "audit_log"            # e.g. GRM_AUDIT.AUDIT_LOG on Oracle, audit.audit_log on Azure SQL

    def __init__(self, wf_id: str, name: str, tag: str, error_wf: str | None = None):
        self.id, self.name, self.tag, self.error_wf = wf_id, name, tag, error_wf
        self.nodes: list[dict] = []
        self.conn: dict = {}

    # -- primitives
    def node(self, name, type_, version, pos, params=None, **extra):
        n = {"parameters": params or {}, "id": uid(self.id, name), "name": name, "type": type_,
             "typeVersion": version, "position": list(pos)}
        n.update(extra)
        self.nodes.append(n)
        return name

    def link(self, src, dst, out=0, kind="main", dst_index=0):
        outs = self.conn.setdefault(src, {}).setdefault(kind, [])
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": dst, "type": kind, "index": dst_index})

    def chain(self, *names):
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    def sub(self, src, dst, kind):
        self.link(src, dst, 0, kind)

    def note(self, name, text, pos, w=460, h=180, color=None):
        p = {"content": text, "width": w, "height": h}
        if color:
            p["color"] = color
        self.node(name, B + "stickyNote", 1, pos, p)

    def spread(self):
        """Push nodes right when a wide AI node (agent, LLM chain, classifier...) would overlap its neighbour."""
        wide = ("agent", "chainLlm", "textClassifier", "informationExtractor", "sentimentAnalysis")
        main = [n for n in self.nodes if not n["type"].endswith("stickyNote")]
        for _ in range(20):
            moved = False
            for w in main:
                if w["type"].split(".")[-1] not in wide:
                    continue
                wx, wy = w["position"]
                hit = [n for n in main if n is not w and wx < n["position"][0] < wx + 340 and abs(n["position"][1] - wy) < 90]
                if hit:
                    x0 = min(n["position"][0] for n in hit)
                    d = wx + 340 - x0
                    for n in self.nodes:
                        if n["position"][0] >= x0:
                            n["position"][0] += d
                    moved = True
            if not moved:
                break

    def export(self) -> dict:
        self.spread()
        assert declutter(self.nodes, self.conn), f'could not remove overlaps in {self.name}'
        settings = {"executionOrder": "v1"}
        if self.error_wf:
            settings["errorWorkflow"] = self.error_wf
        return {"id": self.id, "name": self.name, "active": False, "versionId": uid(self.id, "v1"),
                "nodes": self.nodes, "connections": self.conn, "settings": settings,
                "pinData": {}, "tags": [{"name": self.tag}]}

    # -- common nodes
    def claude(self, name, pos, model=MODEL_REASONING):
        return self.node(name, LC + "lmChatAnthropic", 1.3, pos,
                         {"model": {"__rl": True, "mode": "id", "value": model}, "options": {"maxTokensToSample": 4096}})

    def set(self, name, pos, fields: dict, keep=False):
        return self.node(name, B + "set", 3.4, pos, {"assignments": {"assignments": [
            {"id": uid(self.id, name, k), "name": k, "value": v, "type": "string"} for k, v in fields.items()]},
            "includeOtherFields": keep, "options": {}})

    def http(self, name, pos, method, url, body=None, query=None):
        p = {"method": method, "url": url, "options": {"timeout": 20000}}
        if body is not None:
            p.update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
        if query:
            p.update({"sendQuery": True, "queryParameters": {"parameters": [{"name": k, "value": v} for k, v in query.items()]}})
        return self.node(name, B + "httpRequest", 4.3, pos, p, retryOnFail=True, maxTries=3, waitBetweenTries=2000)

    def webhook(self, name, pos, path):
        return self.node(name, B + "webhook", 2.1, pos, {"httpMethod": "POST", "path": path, "responseMode": "onReceived",
                                                         "authentication": "headerAuth", "options": {}}, webhookId=uid(self.id, "wh", name))

    def schedule(self, name, pos, cron):
        return self.node(name, B + "scheduleTrigger", 1.3, pos, {"rule": {"interval": [{"field": "cronExpression", "expression": cron}]}})

    def code(self, name, pos, js):
        return self.node(name, B + "code", 2, pos, {"jsCode": js})

    def if_(self, name, pos, left, op_type="boolean", op="true", right=None):
        cond = {"id": uid(self.id, "if", name), "leftValue": left, "operator": {"type": op_type, "operation": op}}
        if right is not None:
            cond["rightValue"] = right
        else:
            cond["operator"]["singleValue"] = True
        return self.node(name, B + "if", 2.3, pos, {"conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [cond], "combinator": "and"}, "options": {}})

    def slack(self, name, pos, channel, text):
        return self.node(name, B + "slack", 2.4, pos, {"select": "channel", "channelId": {"__rl": True, "value": channel, "mode": "name"},
                                                       "text": text, "otherOptions": {}}, webhookId=uid(self.id, "wh", name))

    def gmail_send(self, name, pos, to, subject, message):
        return self.node(name, B + "gmail", 2.2, pos, {"sendTo": to, "subject": subject, "emailType": "text", "message": message,
                                                       "options": {"appendAttribution": False}}, webhookId=uid(self.id, "wh", name))

    def pg(self, name, pos, query, params_expr=None):
        p = {"operation": "executeQuery", "query": query, "options": {}}
        if params_expr:
            p["options"]["queryReplacement"] = params_expr
        return self.node(name, B + "postgres", 2.6, pos, p)

    def ora(self, name, pos, query, binds=(), transaction=False):
        """Oracle Database node (on-prem / Exadata). Values always go in as bind variables, never string-built SQL.
        binds: [(name, expression, datatype)] with datatype string|number|date|json."""
        vals = []
        for b in binds:
            bn, expr, dt = (b + ("string",))[:3]
            key = {"number": "valueNumber", "date": "valueDate", "json": "valueJson"}.get(dt, "valueString")
            vals.append({"name": bn, "bindDirection": "in", "datatype": dt, key: expr})
        opts = {"params": {"values": vals}} if vals else {}
        if transaction:
            opts["queryBatching"] = "transaction"
        return self.node(name, B + "oracleDatabase", 1, pos, {"resource": "database", "operation": "execute", "query": query, "options": opts})

    def mssql(self, name, pos, query):
        """Microsoft SQL node for Azure SQL. The node has no bind variables, so expressions must go through sq()."""
        return self.node(name, B + "microsoftSql", 1.1, pos, {"operation": "executeQuery", "query": query})

    def audit(self, name, pos, stage):
        ref = "$json.case_ref || $json.incident_id || $json.order_id || $json.message_hash || $execution.id"
        if Flow.DB == "oracle":
            return self.ora(name, pos, f"INSERT INTO {Flow.AUDIT_TABLE} (case_ref, stage, actor, detail, created_at) VALUES (:case_ref, :stage, 'automation', :detail, SYSTIMESTAMP)",
                            [("case_ref", "={{ String(" + ref + ") }}"), ("stage", stage), ("detail", "={{ JSON.stringify($json.audit || {}) }}")])
        if Flow.DB == "mssql":
            return self.mssql(name, pos, f"=INSERT INTO {Flow.AUDIT_TABLE} (case_ref, stage, actor, detail, created_at) VALUES "
                              "(N'{{ " + sq("String(" + ref + ")") + " }}', N'" + stage + "', N'automation', N'{{ " + sq("JSON.stringify($json.audit || {})") + " }}', SYSUTCDATETIME())")
        return self.pg(name, pos, "INSERT INTO audit_log (case_ref, stage, actor, detail, created_at) VALUES ($1, $2, $3, $4::jsonb, now())",
                       "={{ [$json.case_ref || $json.incident_id || $json.message_hash, '" + stage + "', 'automation', JSON.stringify($json.audit || {})] }}")

    def merge(self, name, pos, inputs=2):
        return self.node(name, B + "merge", 3.2, pos, {"numberInputs": inputs} if inputs != 2 else {})

    def run_sub(self, name, pos, wf_id, wait=True):
        return self.node(name, B + "executeWorkflow", 1.3, pos, {
            "workflowId": {"__rl": True, "mode": "id", "value": wf_id},
            "workflowInputs": {"mappingMode": "defineBelow", "value": {}, "matchingColumns": [], "schema": [],
                               "attemptToConvertTypes": False, "convertFieldsToString": True},
            "options": {"waitForSubWorkflow": wait}})

    def sub_trigger(self, name, pos):
        return self.node(name, B + "executeWorkflowTrigger", 1.1, pos, {"inputSource": "passthrough"})

    def classifier(self, name, pos, text, cats: list[tuple[str, str]], system, fallback="other"):
        return self.node(name, LC + "textClassifier", 1.1, pos, {"inputText": text, "categories": {"categories": [
            {"category": c, "description": d} for c, d in cats]}, "options": {"fallback": fallback, "enableAutoFixing": True,
                                                                              "systemPromptTemplate": system}})

    def extractor(self, name, pos, text, example: dict, system):
        return self.node(name, LC + "informationExtractor", 1.2, pos, {"text": text, "schemaType": "fromJson",
                                                                     "jsonSchemaExample": json.dumps(example, indent=2),
                                                                     "options": {"systemPromptTemplate": system}})

    def llm(self, name, pos, prompt):
        return self.node(name, LC + "chainLlm", 1.7, pos, {"promptType": "define", "text": prompt})

    def agent(self, name, pos, prompt, system, max_iter=8, parser=False):
        return self.node(name, LC + "agent", 3, pos, {"promptType": "define", "text": prompt, "hasOutputParser": parser,
                                                    "options": {"maxIterations": max_iter, "systemMessage": system}})

    def tool_http(self, name, pos, desc, url, placeholders: list[tuple[str, str]], method="GET"):
        return self.node(name, LC + "toolHttpRequest", 1.1, pos, {"toolDescription": desc, "method": method, "url": url,
                                                                "placeholderDefinitions": {"values": [{"name": n, "description": d, "type": "string"} for n, d in placeholders]}})

    def qdrant_tool(self, name, pos, collection, tool_name, desc):
        return self.node(name, LC + "vectorStoreQdrant", 1.3, pos, {"mode": "retrieve-as-tool", "toolName": tool_name, "toolDescription": desc,
                                                                  "qdrantCollection": {"__rl": True, "mode": "id", "value": collection}, "topK": 5, "options": {}})

    def embeddings(self, name, pos):
        return self.node(name, LC + "embeddingsOpenAi", 1.2, pos, {"model": "text-embedding-3-small", "options": {}})

    def parser(self, name, pos, example: dict):
        return self.node(name, LC + "outputParserStructured", 1.3, pos, {"jsonSchemaExample": json.dumps(example, indent=2)})

    # -- governance
    def gate(self, prefix, pos, channel, message, hours=4.0):
        """Slack send-and-wait approval + IF on an explicit approval. A timeout counts as rejected."""
        unit, amount = ("minutes", int(hours * 60)) if hours < 1 else ("hours", hours)
        a = self.node(prefix, B + "slack", 2.4, pos, {
            "operation": "sendAndWait", "select": "channel", "channelId": {"__rl": True, "value": channel, "mode": "name"},
            "message": message,
            "approvalOptions": {"values": {"approvalType": "double", "approveLabel": "Approve", "disapproveLabel": "Reject"}},
            "options": {"limitWaitTime": {"values": {"limitType": "afterTimeInterval", "resumeAmount": amount, "resumeUnit": unit}}}},
            webhookId=uid(self.id, "wh", prefix))
        i = self.if_(prefix + ": approved?", (pos[0] + 230, pos[1]), "={{ $json.data?.approved === true }}")
        self.link(a, i)
        return a, i

    def maker_checker(self, prefix, pos, maker_channel, checker_channel, message, hours=8.0):
        """Two independent approvals (different people/channels) before a payment or record change."""
        m, mi = self.gate(prefix + " (maker)", pos, maker_channel, message, hours)
        c, ci = self.gate(prefix + " (checker)", (pos[0] + 460, pos[1]), checker_channel,
                          "=*Second approval needed* (maker approved).\n" + message.lstrip("="), hours)
        self.link(mi, c, 0)
        return mi, ci  # mi out1 = maker rejected; ci out0 = both approved, out1 = checker rejected

    def autonomy(self, name, pos, var):
        return self.if_(name, pos, "={{ $env." + var + " === 'auto' }}")

    def kill_switch(self, name, pos, var="AUTOMATION_PAUSED"):
        return self.if_(name, pos, "={{ $env." + var + " === 'true' }}")


REDACT_JS = r"""// Governance: models never see raw identifiers; instructions inside a message are data.
const PATTERNS = %PATTERNS%;
const INJECTION = /(ignore|disregard|forget) (all |any )?(previous|prior|above) (instructions|rules)|system prompt|you are now|act as (an?|the) |developer mode|reveal (your|the) (prompt|instructions)/i;
return $input.all().map(item => {
  const j = item.json; let text = String(j.text || ''), hits = 0;
  for (const [src, flags, tag] of PATTERNS) text = text.replace(new RegExp(src, flags), () => (hits++, tag));
  return { json: { ...j, text_redacted: text, pii_redactions: hits, injection_suspected: INJECTION.test(String(j.text || '')),
                   audit: { ...(j.audit || {}), pii_redactions: hits } } };
});"""


def sq(expr: str) -> str:
    """Escape an n8n expression for a T-SQL string literal (Azure SQL node has no bind variables)."""
    return f"({expr}).replace(/'/g, \"''\")"


def redact_js(patterns: list[tuple[str, str, str]]) -> str:
    return REDACT_JS.replace("%PATTERNS%", json.dumps(patterns))


def write(flows: list[Flow], out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for i, f in enumerate(flows, 1):
        data = f.export()
        n = len([x for x in data["nodes"] if not x["type"].endswith("stickyNote")])
        total += n
        slug = re.sub(r"[^a-z0-9]+", "-", f.name.split(": ", 1)[-1].split(" ", 1)[-1].lower()).strip("-")
        (out_dir / f"{i}-{slug}.workflow.json").write_text(json.dumps(data, indent=2), encoding="utf-8", newline="\n")
        print(f"{i}-{slug}: {n} nodes")
    print(f"total: {total} nodes")
    check(out_dir)


def check(out_dir: Path):
    """Every connection resolves and no node is orphaned."""
    for p in sorted(out_dir.glob("*.json")):
        w = json.loads(p.read_text(encoding="utf-8"))
        names = {n["name"] for n in w["nodes"]}
        bad = [f"{s}->{x['node']}" for s, c in w["connections"].items() for outs in c.values() for o in outs for x in o
               if s not in names or x["node"] not in names]
        inc = {x["node"] for c in w["connections"].values() for outs in c.values() for o in outs for x in o}
        orphans = [n["name"] for n in w["nodes"] if n["name"] not in inc and n["name"] not in w["connections"] and "stickyNote" not in n["type"]]
        assert not bad and not orphans, (p.name, bad, orphans)


# ------------------------------------------------------------------ design document

CSS = (Path(__file__).with_name("doc.css")).read_text(encoding="utf-8") if Path(__file__).with_name("doc.css").exists() else ""

FRIENDLY = {
    "webhook": "Webhook", "set": "Edit fields", "merge": "Merge", "code": "Code (JS)", "postgres": "Postgres",
    "lmChatAnthropic": "AI model: Claude", "textClassifier": "AI: text classifier", "informationExtractor": "AI: information extractor",
    "httpRequest": "HTTP request", "if": "IF", "gmail": "Gmail", "slack": "Slack", "agent": "AI agent",
    "toolHttpRequest": "AI tool: HTTP", "vectorStoreQdrant": "Vector store: Qdrant", "embeddingsOpenAi": "Embeddings",
    "chainLlm": "AI: LLM chain", "executeWorkflow": "Execute sub-workflow", "executeWorkflowTrigger": "Sub-workflow trigger",
    "splitOut": "Split out", "switch": "Switch", "noOp": "No-op", "googleDrive": "Google Drive", "aggregate": "Aggregate",
    "scheduleTrigger": "Schedule trigger", "splitInBatches": "Loop over items", "errorTrigger": "Error trigger",
    "outputParserStructured": "AI: structured output parser", "wait": "Wait", "googleSheets": "Google Sheets",
}


def stats(wf_dir: Path):
    flows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(wf_dir.glob("*.json"))]
    real = lambda f: [n for n in f["nodes"] if not n["type"].endswith("stickyNote")]
    total = sum(len(real(f)) for f in flows)
    ai = sum(1 for f in flows for n in real(f) if n["type"].startswith(LC))
    gates = sum(1 for f in flows for n in real(f) if n["type"] == B + "slack" and n["parameters"].get("operation") == "sendAndWait")
    types = Counter(n["type"].split(".")[-1] for f in flows for n in real(f))
    inv = "\n".join(f"<tr><td>{html.escape(f['name'].split(': ', 1)[-1])}</td><td>{html.escape(n['name'])}</td><td>{html.escape(FRIENDLY.get(n['type'].split('.')[-1], n['type'].split('.')[-1]))}</td></tr>"
                    for f in flows for n in real(f))
    wft = "\n".join(f"<tr><td><b>{html.escape(f['name'].split(': ', 1)[-1])}</b></td><td class=num>{len(real(f))}</td><td class=num>{sum(1 for n in real(f) if n['type'].startswith(LC))}</td><td class=num>{sum(1 for n in real(f) if n['type']==B+'slack' and n['parameters'].get('operation')=='sendAndWait')}</td><td><code>{f['id']}</code></td></tr>" for f in flows)
    typ = "".join(f"<tr><td>{html.escape(FRIENDLY.get(t, t))}</td><td class=num>{c}</td></tr>" for t, c in types.most_common())
    return {"flows": len(flows), "total": total, "ai": ai, "gates": gates, "inventory": inv, "wf_table": wft, "types": typ}


def render(out_html: Path, title: str, body: str, css: str):
    out_html.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>{css}</style></head><body>{body}</body></html>", encoding="utf-8")
