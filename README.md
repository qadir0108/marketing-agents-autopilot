# Marketing Agents Autopilot

A team of monitoring agents for a **fractional CMO agency**: **8 n8n workflows (127 nodes)** watch every client's marketing channels around the clock (Google Ads, CRM lead flow, tracking, Search Console, Google Business Profile, website and forms), alert the team on real problems, have **Claude** diagnose each incident and recommend one fix, and feed everything to the agency's CMO dashboard through its client data platform API. **Rules decide what is an incident, the model explains it, and people approve every change.**

![Solution architecture](docs/images/arch-00-marketing-agents.png)

| # | Workflow | Runs | What it does | Gates |
|---|----------|------|--------------|-------|
| 1 | Spend & Lead-Flow Monitor | every 15 min | Spend, budgets and leads by source vs the client's own baseline: spend spike, overspend, leads drop while spend holds, cost-per-lead jump, stale data | — |
| 2 | Tracking Health Monitor | every 30 min | Silent lead sources, silent call-tracking numbers, conversions not recording while traffic continues | — |
| 3 | Search & Local Visibility | daily 06:00 | Search Console clicks and positions, tracked ranks, Business Profile reviews (redacted and screened) and status | — |
| 4 | Website Uptime & Forms | every 5 min | Site and lead-form checks; two failures in a row page the team at once | — |
| 5 | Diagnosis & Recommendation Agent | per incident | Claude agent with read-only tools (spend and lead history, changelog, Google Ads change history, Search Console) explains the cause and recommends one allowed action | account manager approves |
| 6 | CMO Dashboard Sync & Weekly Brief | every 15 min, Mondays 07:00 | Agent status per client to the dashboard; weekly brief from numbers computed in code | account lead approves the brief |
| 7 | False-Alarm Feedback & Threshold Tuning | feedback webhook, Sundays 18:00 | One-click useful / false-alarm feedback; noisy rules get a proposed threshold change | two approvals (maker-checker) |
| 8 | Error Handler | on failure | Slack alert + audit; a failing monitor is never "all quiet" | — |

**Design document** (architecture diagram per workflow, numbered workflow map and node guide for every workflow, gate register, running-cost drivers, phase 2 milestones): [docs/Marketing-Agents-Autopilot-Design.pdf](docs/Marketing-Agents-Autopilot-Design.pdf)

## Keeping false alarms down

- Per-client baselines by weekday and hour; relative and absolute thresholds in a versioned `thresholds` table.
- A condition must persist across two checks unless it is critical (site down, overspend, conversions stopped).
- Data freshness is checked before a drop is called real; stale data becomes a tracking incident.
- Planned changes in the agency changelog suppress expected swings for 48 hours.
- One open incident per issue, a 12-hour cooldown after acknowledgement, and a weekly precision review from team feedback.

## Governance

- Kill switch `MARKETING_AGENTS_PAUSED` (incidents still reach people, without AI).
- Version one never changes an ad account, profile or website: approved recommendations become tasks in the client data platform. Allowed actions are a fixed list checked in code, and the model can't lower a severity set by rules.
- Third-party text (reviews) is redacted and screened for prompt injection; agent tools are read-only; monitors work on aggregates, not individual leads' personal data.
- Slack approval gates fail closed; `audit_log` row on every path; error workflow on all flows.

## Run it

```bash
python tools/build_workflows.py      # workflows/*.json (8 workflows, validated: no broken links, no orphans, no overlaps)
python tools/build_doc.py            # docs/*.pdf via headless Chrome; diagrams from tools/archdiagrams.py
```

Import into n8n with `n8n import:workflow`. Set `CDP_API_URL`, `GOOGLE_ADS_API_URL`, `SEARCH_CONSOLE_API_URL`, `GBP_API_URL`, `ANALYTICS_DATA_API_URL`, `CALL_TRACKING_API_URL`, `RANK_TRACKER_API_URL` and `MAX_DATA_AGE_MIN`, plus credentials for the client data platform, Google (Ads, Search Console, GA4, Business Profile), call tracking, rank tracker, Slack, Postgres and Anthropic. Workflows import inactive.

Reference design by Kamran Qadir. MIT licence.

---

## About the author

**Kamran Qadir** is a software, AI and data consultant and the founder of [Transynq](https://transynq.io), a transport management system.

- [Business process automation with n8n and AI](https://kamranqadir.com/consulting/ai-automation/business-process-automation)
- [MCP server development](https://kamranqadir.com/consulting/ai-automation/mcp-server-development)

[kamranqadir.com](https://kamranqadir.com) · [More repositories](https://qadir0108.github.io/open-source/) · [LinkedIn](https://www.linkedin.com/in/kamranqadir)
