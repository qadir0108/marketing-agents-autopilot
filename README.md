# Marketing Agents Autopilot

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![n8n](https://img.shields.io/badge/built%20with-n8n-ea4b71)](https://n8n.io)
[![Claude](https://img.shields.io/badge/AI-Claude-d97757)](https://www.anthropic.com/claude)

**By [Kamran Qadir](https://kamranqadir.com), software, AI and data consultant and founder of [Transynq](https://transynq.io), a transport management platform.** [Business process automation with n8n and AI consulting](https://kamranqadir.com/consulting/ai-automation/business-process-automation) | [AI integration and agents](https://kamranqadir.com/consulting/ai-automation/ai-integration-agents) | [kamranqadir.com](https://kamranqadir.com) | [transynq.io](https://transynq.io)

**Contents:** [Workflows](#workflows) | [Keeping false alarms down](#keeping-false-alarms-down) | [Governance](#governance) | [Run it](#run-it) | [FAQ](#faq) | [About the author](#about-the-author) | [Related guides and services](#related-guides-and-services) | [Overview in plain language](docs/overview.md)

A team of monitoring agents for a **fractional CMO agency**: **8 n8n workflows (127 nodes)** watch every client's marketing channels around the clock (Google Ads, CRM lead flow, tracking, Search Console, Google Business Profile, website and forms), alert the team on real problems, have **Claude** diagnose each incident and recommend one fix, and feed everything to the agency's CMO dashboard through its client data platform API. **Rules decide what is an incident, the model explains it, and people approve every change.**

![Solution architecture](docs/images/arch-00-marketing-agents.png)

## Workflows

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

## FAQ

### What is a marketing monitoring agent for a fractional CMO agency?

It is an automated watcher for one part of a client's marketing, such as Google Ads spend and CRM lead flow. This repository holds 8 n8n workflows (127 nodes) that check each client's channels around the clock, alert the team on real problems and have Claude explain each incident and recommend one fix. It is a reference design, not a hosted product.

### How can n8n and Claude monitor Google Ads, Search Console and Google Business Profile?

n8n workflows run on schedules (every 5, 15 or 30 minutes, or daily) and read from the Google Ads, Search Console, GA4 and Business Profile APIs, the call tracking and rank tracker tools, and the agency's client data platform API. Rules in code compare each client's numbers with its own baseline, and a Claude agent with read-only tools explains the cause. For help building this kind of automation, see [business process automation with n8n and AI](https://kamranqadir.com/consulting/ai-automation/business-process-automation).

### How does it avoid false alarms?

It uses per-client baselines by weekday and hour, and a condition must persist across two checks unless it is critical (site down, overspend, conversions stopped). Data freshness is checked before a drop is called real, planned changes in the agency changelog suppress expected swings for 48 hours, and there is one open incident per issue with a 12-hour cooldown after acknowledgement. A weekly precision review uses one-click useful or false-alarm feedback from the team.

### Can the AI change my ad accounts or website?

No. Version one never changes an ad account, profile or website: approved recommendations become tasks in the client data platform. The allowed actions are a fixed list checked in code, the model can't lower a severity set by rules, agent tools are read-only, and Slack approval gates fail closed. A kill switch, `MARKETING_AGENTS_PAUSED`, stops the AI while incidents still reach people.

### Who decides what counts as an incident?

Rules decide, the model explains, and people approve every change. Alerts fire on measured thresholds in code, kept in a versioned `thresholds` table that only the tuning workflow changes, and only after two approvals (maker-checker). Claude explains the likely cause and recommends one allowed action, and an account manager approves it.

### Can I adapt this to my own agency, stack or other channels?

Yes. The workflows are generated by `tools/build_workflows.py`, import into n8n inactive, and read from API URLs set as environment variables, so you point them at your own platform and credentials. The design leaves room for further channels and for agents for sales, project management, finance and the agency's own marketing.

### How does it connect to a CRM?

Lead flow by source comes from the agency's client data platform API, and approved recommendations go back to it as tasks. Spend running while leads stop is the first condition it watches. For CRM integration work, see [CRM consulting](https://kamranqadir.com/consulting/enterprise-systems/crm) and [system and API integration consulting](https://kamranqadir.com/consulting/enterprise-systems/system-integration).

### Who can build something like this for my business?

Kamran Qadir, the author of this design, builds AI agents and workflow automation for business systems. See [AI integration and agents consulting](https://kamranqadir.com/consulting/ai-automation/ai-integration-agents) or get in touch via [kamranqadir.com](https://kamranqadir.com).

---

## About the author

**Kamran Qadir** is a software, AI and data consultant and the founder of [Transynq](https://transynq.io), a transport management system. He has 18+ years of experience, is based in Islamabad and works remotely with clients worldwide. His work includes a national telecom CRM at PTCL, BISP social protection systems and the Transfocus transport platform.

- [Business process automation with n8n and AI](https://kamranqadir.com/consulting/ai-automation/business-process-automation)
- [MCP server development](https://kamranqadir.com/consulting/ai-automation/mcp-server-development)

- Website and consulting services: [kamranqadir.com](https://kamranqadir.com)
- Transport management platform: [transynq.io](https://transynq.io)
- LinkedIn: [linkedin.com/in/kamranqadir](https://www.linkedin.com/in/kamranqadir)
- GitHub: [@qadir0108](https://github.com/qadir0108)
- [More repositories](https://qadir0108.github.io/open-source/)

## Related guides and services

- [Business process automation with n8n and AI](https://kamranqadir.com/consulting/ai-automation/business-process-automation)
- [AI integration and agents consulting](https://kamranqadir.com/consulting/ai-automation/ai-integration-agents)
- [CRM consulting and integration](https://kamranqadir.com/consulting/enterprise-systems/crm)
- [System and API integration consulting](https://kamranqadir.com/consulting/enterprise-systems/system-integration)
- [Dashboards and BI consulting](https://kamranqadir.com/consulting/data-analytics/dashboards-bi)
- [MCP server development consulting](https://kamranqadir.com/consulting/ai-automation/mcp-server-development)
- [What Is an MCP Server?](https://kamranqadir.com/insights/what-is-an-mcp-server)
- [Transynq MCP server (26 read-only tools)](https://kamranqadir.com/projects/transynq-mcp-server)
- [All consulting services](https://kamranqadir.com/consulting)

## Licence

MIT. Copyright (c) 2026 [Kamran Qadir](https://kamranqadir.com). See [LICENSE](LICENSE). If you reuse this design in an article, talk or product, a link back to [kamranqadir.com](https://kamranqadir.com) or [transynq.io](https://transynq.io) is appreciated.

Reference design by Kamran Qadir. A plain-language overview is in [docs/overview.md](docs/overview.md).
