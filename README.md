# Polaris Group | Project Management Coordinator

A cross-department project control center for Polaris Group, with server-authoritative task assignment, human approval and execution tracking. The original multi-agent coordinator design is preserved in [ARCHITECTURE.md](ARCHITECTURE.md) and [PROMPTS.md](PROMPTS.md).

## Current implementation (Phase 1 foundation)

- Dark-themed dashboard with a project register, company/business-unit labels, task metrics, filters, priorities and deadlines.
- Eight departments: Finance, HR / Resources, Engineering, Operations, Marketing, Procurement, Risk & Reporting and Document Management.
- Administrator accounts can create projects, assign tasks, approve/reject tasks, track execution and review approval history.
- Department accounts see only tasks assigned to their department and cannot approve or reject tasks.
- Server-enforced task transitions: Pending → Approved → In progress → Completed, or Pending → Rejected.
- Shared SQLite database, authenticated sessions, password hashing, CSRF verification, sign-in rate limiting and timestamped audit records.
- No default accounts, passwords, API keys or production business data.

## Start the application

Follow [SETUP.md](SETUP.md) to install, create an administrator, optionally provision department accounts and run the Python backend.

For a new local development environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python server.py create-user administrator --role admin
PM_INSECURE_LOCAL_DEV=1 python -m uvicorn server:create_app --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Account passwords are requested interactively, not passed on the command line.

**The backend is required.** The previous browser-only dashboard is replaced with an authenticated API-driven interface. Static GitHub Pages cannot host the Python application or a central database. Do not enter real company information until you deploy securely.

## Development and validation

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

The test suite verifies authentication, session revocation, unauthorized access, CSRF, department isolation, approval transitions, auditing, rate limiting and persistence.

## Next phases

1. Deploy privately with HTTPS and persistent database storage; set up operational backups and access review.
2. Extend the project register with legal-entity access boundaries, milestones/dependencies, budgets, resources, documents and reporting.
3. Connect the existing planned orchestrator and specialist agents (Grok Bots or a separately approved provider), using restricted server-side integrations and human approvals. **No AI service is currently connected**, and no project data is sent to any model provider.
4. Add approved organization-specific integrations, notifications, and scheduled reports.

This initial implementation is for one organization with departmental access rules. Company/business-unit names are labels, not separate security tenants. Do not use it as an isolated multi-company system until entity-level authorization is implemented.

See [ARCHITECTURE.md](ARCHITECTURE.md) and [SETUP.md](SETUP.md) for design and operation. Existing examples remain available under `examples/`.
