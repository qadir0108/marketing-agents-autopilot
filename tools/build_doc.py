"""Marketing Agents Autopilot design document.  python tools/build_doc.py -> docs/Marketing-Agents-Autopilot-Design.pdf"""

from pathlib import Path

from archdiagrams import build as diagrams
from designdoc import build

ROOT = Path(__file__).resolve().parent.parent
SYSTEMS = {"CDP_API_URL": "Client data platform API (CMO dashboard)", "GOOGLE_ADS_API_URL": "Google Ads API", "SEARCH_CONSOLE_API_URL": "Google Search Console API",
           "GBP_API_URL": "Google Business Profile API", "ANALYTICS_DATA_API_URL": "GA4 Data API", "CALL_TRACKING_API_URL": "Call tracking API (CallRail-style)",
           "RANK_TRACKER_API_URL": "Rank tracker API", "HTTP": "Client websites and lead forms", "postgres": "Postgres: snapshots, thresholds, incidents, feedback, audit"}

BEFORE = """
<h2>1. The problem</h2>
<p>A fractional CMO agency runs the marketing department for many businesses at once. Each client has its own Google Ads account, CRM lead
flow, call tracking, Search Console property, Google Business Profile, website and offline campaigns. Problems are found late: a budget change
that doubles cost per lead over a weekend, a form that stops sending leads, a tracking tag that breaks after a site release, a Business Profile
edit by Google, a ranking that slides for two weeks before anyone notices. Account managers check dashboards by hand, client by client.</p>
<h2>2. What the agency asked for</h2>
<ul><li>Monitor every client channel around the clock: Google Ads, SEO, Google Business Profile, website, CRM lead flow, call tracking, direct mail and others.</li>
<li>Alert the team at once when something is wrong: spend spikes, leads drop, tracking breaks, rankings fall.</li>
<li>Recommend what to fix. In version one, agents recommend and the team approves every change.</li>
<li>Feed everything into the CMO dashboard, by client, through the existing client data platform API.</li>
<li>Leave room to grow into agents for sales, project management, finance and the agency's own marketing.</li></ul>
<h2>3. Design principles</h2>
<table><tr><th>Principle</th><th>What it means here</th></tr>
<tr><td>Rules decide, the model explains</td><td>Alerts fire on measured thresholds in code, per client. Claude explains the cause and recommends an action; it never decides whether something is an incident and can't lower a severity set by rules.</td></tr>
<tr><td>Fewer, better alerts</td><td>Per-client baselines by weekday and hour, persistence over two checks, freshness before drops, changelog suppression, one open incident per issue, cooldowns, and a weekly precision review from team feedback.</td></tr>
<tr><td>People approve every change</td><td>An account manager approves each recommendation in Slack; approved actions become tasks in the client data platform. Nothing is changed in an ad account automatically in version one.</td></tr>
<tr><td>Separate from the existing platform</td><td>The agents read from and write to the agency's client data platform only through its API, so the in-house platform stays the system of record and the CMO dashboard shows agent results by client.</td></tr>
<tr><td>Agency owns everything</td><td>All code, workflows, credentials and accounts belong to the agency from day one.</td></tr></table>
<h2>4. The agent team</h2>
<table><tr><th>#</th><th>Agent (n8n workflow)</th><th>Runs</th><th>Watches</th><th>Typical incidents</th></tr>
<tr><td>1</td><td>Spend &amp; lead-flow monitor</td><td>every 15 min</td><td>Google Ads spend and budgets, CRM leads by source (client data platform)</td><td>spend spike, budget overspend, leads drop while spend holds, cost-per-lead jump, stale data</td></tr>
<tr><td>2</td><td>Tracking health monitor</td><td>every 30 min</td><td>lead-source cadence, call-tracking numbers, GA4 conversions vs Google Ads clicks</td><td>source silent, call number silent, conversions stopped recording</td></tr>
<tr><td>3</td><td>Search &amp; local visibility</td><td>daily 06:00</td><td>Search Console, tracked ranks, Google Business Profile reviews and status</td><td>organic clicks drop, rank drop, 1–2 star reviews, profile problems</td></tr>
<tr><td>4</td><td>Website uptime &amp; forms</td><td>every 5 min</td><td>client sites and lead-form endpoints</td><td>site or form down (paged at once), slow responses</td></tr>
<tr><td>5</td><td>Diagnosis &amp; recommendation agent</td><td>per incident</td><td>Claude with read-only tools: spend and lead history, changelog, Google Ads change history, Search Console</td><td>likely cause, evidence, one allowed action, confidence; account manager approves</td></tr>
<tr><td>6</td><td>CMO dashboard sync &amp; weekly brief</td><td>every 15 min; Mondays 07:00</td><td>incidents and recommendations by client; weekly numbers</td><td>dashboard status; approved weekly brief per client</td></tr>
<tr><td>7</td><td>False-alarm feedback &amp; threshold tuning</td><td>on feedback; Sundays 18:00</td><td>useful / false-alarm marks from the team</td><td>proposed threshold changes, approved by two people</td></tr>
<tr><td>8</td><td>Error handler</td><td>on any failure</td><td>the other seven</td><td>a failing monitor is itself an alert</td></tr></table>
<h2>5. Which channel first, and why</h2>
<p><b>Google Ads spend together with CRM lead flow.</b> Spend running while leads stop is where client money is lost fastest, and the agency's
client data platform already exposes spend, budgets, leads by source and the changelog through its API, so the first agent can go live quickly
and show value in the first weeks. <b>Tracking health is second</b>, because broken tracking makes every other alert wrong. Then Search Console and
Google Business Profile, then website uptime and forms. Direct mail and other offline channels are added through the client data platform as
data sources become available (response codes, call tracking numbers per campaign).</p>
<h2>6. Data model (Postgres)</h2>
<table><tr><th>Table</th><th>Holds</th></tr>
<tr><td><code>clients</code></td><td>client id and name, account manager, ad account, Search Console site, Business Profile location, call-tracking account, GA4 property</td></tr>
<tr><td><code>snapshots</code></td><td>15-minute spend, budget, leads, clicks, conversions per client (baselines come from here)</td></tr>
<tr><td><code>thresholds</code></td><td>per-client rule thresholds, versioned; only the tuning workflow changes them, after two approvals</td></tr>
<tr><td><code>incidents</code></td><td>rule, channel, severity, observed vs expected, diagnosis, recommended action, status, cooldown</td></tr>
<tr><td><code>feedback</code></td><td>useful / false-alarm verdicts from the team</td></tr>
<tr><td><code>monitored_endpoints</code>, <code>endpoint_checks</code></td><td>sites and forms to check, and their results</td></tr>
<tr><td><code>audit_log</code></td><td>one row for every run, decision, approval and hand-off</td></tr></table>
"""

WORKFLOWS = {
    "MKASpendLeads001": dict(
        purpose="Every 15 minutes, for every active client: snapshot spend, budgets, leads and Google Ads metrics, compare with the client's own baseline, and raise only genuine, new incidents.",
        steps=["Kill switch <code>MARKETING_AGENTS_PAUSED</code>; active clients come from the client data platform API.",
               "Today's spend, budget and leads by source (client data platform) plus Google Ads campaign metrics (GAQL); data freshness is checked first, so stale data becomes a tracking incident instead of a false 'leads drop'.",
               "The snapshot is stored; the baseline is the same weekday and hour over the last 8 weeks; per-client thresholds come from the <code>thresholds</code> table.",
               "Rules in code: spend spike, budget overspend (critical), leads drop while spend holds, cost-per-lead jump.",
               "Persistence (two checks unless critical), de-duplication against open incidents, cooldown after acknowledgement, and suppression for 48 hours after a planned change in the agency changelog.",
               "New incidents are stored and passed to the diagnosis agent; an audit row closes every run."]),
    "MKATracking00001": dict(
        purpose="Finds broken tracking before it corrupts every other number: silent lead sources, silent call-tracking numbers, and conversions that stopped recording while traffic continues.",
        steps=["Per client: last lead per source with its typical gap, calls per tracked number (24 h), GA4 conversions and sessions today, Google Ads clicks today.",
               "Rules: a source silent for four times its normal gap while ads get clicks; a number that normally takes three or more calls a day with none; clicks and sessions with zero conversions (critical).",
               "Same persistence, de-duplication and hand-off to the diagnosis agent as the spend monitor."]),
    "MKASearchLocal01": dict(
        purpose="Daily check of organic search and local presence: Search Console, tracked ranks and Google Business Profile.",
        steps=["Search Console clicks and positions by page for 35 days (last 7 vs the prior 28), tracked keyword ranks, new reviews and profile status.",
               "Review text is third-party content: it is redacted (phone numbers, emails) and screened for prompt injection before anything else.",
               "Rules: organic clicks down 30%+, top-10 keyword dropping 5+ places, new 1–2 star reviews, profile disabled, closed or with pending Google edits (critical)."]),
    "MKAWebsiteUp0001": dict(
        purpose="Uptime and lead-form checks every 5 minutes; a site or form that is down pages the team immediately.",
        steps=["Monitored endpoints (sites and form endpoints) from Postgres; each is requested with a timeout and the result stored.",
               "Two consecutive failures = critical: Slack page to <code>#cmo-alerts</code> at once, then the normal incident path; slow responses over the endpoint's limit become medium incidents."]),
    "MKADiagnosis0001": dict(
        purpose="For each new incident, a Claude agent finds the likely cause with evidence and recommends one action; the account manager approves before anything happens.",
        steps=["Kill switch: while paused, incidents still reach people, without AI.",
               "Incident and client context from Postgres; incident text (including any review text) is redacted and screened for prompt injection; suspicious text goes to a person.",
               "Claude Opus agent with four read-only tools: spend and leads history, agency changelog, Google Ads change history, Search Console pages. Structured output: likely cause, evidence, impact, action, recommendation, confidence.",
               "Code validates: the action must be on the allowed list, evidence is required, and low confidence becomes 'investigate'. The model cannot change the severity set by rules.",
               "Slack approval gate for the account manager (4 h, fails closed). Approved: a task is created in the client data platform and the incident is marked actioned. Rejected or timed out: acknowledged with a 12-hour cooldown."]),
    "MKADashboard0001": dict(
        purpose="Keeps the CMO dashboard current and produces an approved weekly brief per client.",
        steps=["Every 15 minutes: open incidents, worst severity and the last 7 days of incidents and actions per client are pushed to the dashboard endpoint of the client data platform.",
               "Mondays 07:00: spend, leads and cost per lead week over week are computed in code; Claude writes the brief from those numbers and the week's incidents.",
               "The account lead approves each brief (24 h) before it is published to the dashboard."]),
    "MKATuning0000001": dict(
        purpose="Turns the team's one-click feedback into fewer false alarms, with two people approving any threshold change.",
        steps=["A webhook records 'useful' or 'false alarm' for any incident, from the dashboard or Slack.",
               "Sundays: precision per rule and client over 28 days; rules below 60% precision with at least five judged alerts get a 15% looser threshold proposed (critical rules are never loosened).",
               "Claude explains the proposal; a performance analyst and the head of performance both approve (maker-checker) before the versioned threshold table changes."]),
    "MKAErrorHandler1": dict(purpose="Error workflow for the other seven: Slack alert with an execution link and an audit row. A failing monitor is never treated as 'all quiet'."),
}

GOV = """
<table><tr><th>Control</th><th>How it is implemented</th></tr>
<tr><td>Kill switch</td><td><code>MARKETING_AGENTS_PAUSED=true</code> stops scheduled monitors and the weekly brief; incidents still reach people without AI.</td></tr>
<tr><td>Human approval</td><td>Account manager approves every recommendation; account lead approves every weekly brief; two people approve every threshold change.</td></tr>
<tr><td>No automatic changes</td><td>Version one never edits an ad account, profile or website; approved actions become tasks. Allowed actions are a fixed list checked in code.</td></tr>
<tr><td>False-alarm control</td><td>Per-client baselines, persistence, freshness checks, changelog suppression, de-duplication, cooldowns, weekly precision review.</td></tr>
<tr><td>Untrusted input</td><td>Review text and other third-party content is redacted and screened for prompt injection; agent tools are read-only.</td></tr>
<tr><td>Data minimisation</td><td>Monitors work on aggregates (spend, counts, positions); no individual lead's personal data is sent to the model.</td></tr>
<tr><td>Fail-closed gates</td><td>Slack send-and-wait with time limits; a timeout counts as not approved.</td></tr>
<tr><td>Audit</td><td><code>audit_log</code> row on every run and path, including pauses, hand-offs and approvals; error workflow on all flows.</td></tr></table>
"""

AFTER = """
<h2 class="pb">Monthly running cost (drivers)</h2>
<table><tr><th>Item</th><th>Driver</th><th>Notes</th></tr>
<tr><td>Claude (Anthropic API)</td><td>number of incidents diagnosed, weekly briefs per client</td><td>Rules filter first, so the model runs only on real incidents; a monthly spend limit is set on the API workspace. Measured in phase 1 from the agency's actual incident volume.</td></tr>
<tr><td>n8n</td><td>self-hosted on a small VM or n8n Cloud</td><td>Monitors are lightweight scheduled runs.</td></tr>
<tr><td>Postgres</td><td>managed instance</td><td>Snapshots every 15 minutes per client; older snapshots are rolled up daily.</td></tr>
<tr><td>Marketing APIs</td><td>Google Ads, Search Console, GA4, Business Profile</td><td>No per-call fees; Google Ads needs a developer token.</td></tr>
<tr><td>Call tracking and rank tracker</td><td>the agency's existing subscriptions</td><td>Read-only API access.</td></tr></table>
<h2>Phase 2 milestones</h2>
<table><tr><th>Milestone</th><th>Delivers</th><th>Accepted when</th></tr>
<tr><td>M1 Foundations + spend &amp; lead flow</td><td>Database, client data platform integration, workflow 1, diagnosis agent, Slack approvals, audit</td><td>Runs on all clients in shadow mode for one week; incidents reviewed with the team</td></tr>
<tr><td>M2 Tracking health</td><td>Workflow 2 with call tracking and GA4</td><td>A broken test form and a silent test number are caught within an hour</td></tr>
<tr><td>M3 Search &amp; local</td><td>Workflow 3 with Search Console, rank tracker and Business Profile</td><td>Daily run clean for all clients; review screening verified</td></tr>
<tr><td>M4 Website uptime &amp; forms</td><td>Workflow 4</td><td>A simulated outage pages the team within 10 minutes</td></tr>
<tr><td>M5 CMO dashboard + weekly brief</td><td>Workflow 6 and the dashboard widgets in the existing platform</td><td>Every client shows live agent status; first briefs approved</td></tr>
<tr><td>M6 Feedback, tuning + handover</td><td>Workflow 7, runbook, training</td><td>One tuning cycle completed; team runs it unaided</td></tr></table>
<h2>Room to grow</h2>
<p>The same foundation (client registry, incidents, approvals, audit, dashboard feed) supports later agents for sales (pipeline and follow-up),
project management (deadlines and deliverables), finance (budgets vs invoices, margin by client) and the agency's own marketing, each added as
new workflows with the same rules-first, people-approve pattern.</p>
<h2>Deployment</h2>
<p>n8n (queue mode for many clients) with credentials for the client data platform API, Google Ads (OAuth and developer token), Search Console,
GA4, Business Profile, call tracking, rank tracker, Slack and Postgres; Claude via the Anthropic API. Environment: <code>CDP_API_URL</code>,
<code>GOOGLE_ADS_API_URL</code>, <code>SEARCH_CONSOLE_API_URL</code>, <code>GBP_API_URL</code>, <code>ANALYTICS_DATA_API_URL</code>, <code>CALL_TRACKING_API_URL</code>,
<code>RANK_TRACKER_API_URL</code>, <code>MAX_DATA_AGE_MIN</code>, <code>MARKETING_AGENTS_PAUSED</code>. Workflows import inactive.</p>
"""

if __name__ == "__main__":
    wf = sorted((ROOT / "workflows").glob("*.json"))
    for p in (ROOT / "docs" / "images").glob("arch-*"):
        p.unlink()
    diagrams("Marketing Agents Autopilot", wf, ROOT / "docs" / "images", SYSTEMS, "marketing-agents", "Client data platform + marketing APIs + Postgres")
    build(dict(
        title="Marketing Agents Autopilot", kicker="Design document · n8n + Claude · fractional CMO agency · channel monitoring",
        subtitle="A team of agents that watches every client's marketing channels, alerts on real problems, recommends fixes for people to approve, and feeds the CMO dashboard.",
        disclaimer="Reference design by Kamran Qadir for a fractional CMO agency's monitoring agents (Upwork brief, 30 November 2026).",
        out=ROOT / "docs" / "Marketing-Agents-Autopilot-Design.html", images="images", wf_paths=wf, systems=SYSTEMS,
        triggers={"MKASpendLeads001": "Every 15 min", "MKATracking00001": "Every 30 min", "MKASearchLocal01": "Daily 06:00", "MKAWebsiteUp0001": "Every 5 min",
                  "MKADiagnosis0001": "Called per incident", "MKADashboard0001": "Every 15 min + Mondays 07:00", "MKATuning0000001": "Feedback webhook + Sundays 18:00",
                  "MKAErrorHandler1": "Any workflow error"},
        sections_before=BEFORE, workflows=WORKFLOWS, governance=GOV, sections_after=AFTER))
