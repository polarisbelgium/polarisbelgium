# Project Management Coordinator

Cross-department Project Management Coordinator built with **Grok Bots** and a multi-agent design.

It coordinates status, risks, resources, budgets, and reporting across Finance, HR, Engineering/Delivery, Operations, Marketing, Procurement, and other functions.

## Architecture Overview

- **Orchestrator Agent** (the only one you talk to)
- Specialist agents for:
  - Delivery / Engineering
  - Finance / Cost
  - HR / Resources
  - Risk & Reporting
  - Procurement (optional)

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

## Quick Start

1. Create a Grok Bot named **Project Management Coordinator**.
2. Give it the standing prompt from [PROMPTS.md](PROMPTS.md).
3. Connect the tools your team uses (Jira, Monday, Slack, Excel, ERP, etc.).
4. Ask it for a baseline status report.

## What It Can Do

- Maintain project memory across departments
- Generate structured status digests
- Surface blockers and decisions that need human approval
- Run scheduled routines (daily/weekly reports)

## Files

- `ARCHITECTURE.md` — detailed design and guardrails
- `PROMPTS.md` — ready-to-use agent prompts
- `SETUP.md` — configuration steps
- `examples/` — status report and risk register templates
