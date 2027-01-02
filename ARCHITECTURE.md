# Architecture

## Implemented phase: authenticated control center

```
Browser dashboard
    → HTTPS / same-origin API
        → FastAPI service (authentication + role checks + CSRF)
            → SQLite: users, sessions, projects, tasks, audit history
```

- Server-side password hashing (salted PBKDF2-HMAC-SHA256 with 600,000 iterations), opaque session tokens stored as hashes, expiration and logout, per-account and per-client-IP login throttling.
- Admin: all departments/projects; create projects and tasks, approve/reject and track execution.
- Department member: read tasks and associated projects for their own department; start only approved tasks and mark in-progress tasks complete.
- Each task status transition is enforced in one database write transaction and records an audit event. There is no destructive task-delete endpoint.
- Audit is application-level workflow history (not tamper-proof storage or a comprehensive compliance log).
- Same-origin JSON API, per-session CSRF tokens, conservative browser security headers, parameterized DB queries and text-safe DOM rendering.
- The eight original department identifiers and approval-first workflow remain. Company names on projects are informational; entity-level access separation is not yet implemented.

## Planned multi-agent design

```
User / PMO
    ↓
Orchestrator Agent (Project Management Coordinator)
    ↓
├─ Delivery Agent
├─ Finance Agent
├─ Resource / HR Agent
├─ Risk & Reporting Agent
└─ Procurement Agent (optional)
```

The original plan uses Grok Bots; the coordinator is **not yet implemented or connected**. Do not grant agents unrestricted access or send business records to an external model until explicitly authorized. Future agents should use bounded, authenticated server-side tools and structured handoffs against the shared project state.

## Principles for future phases

1. **Bounded roles** — each agent has a narrow job and limited tools.
2. **Structured handoffs** — agents exchange validated typed artifacts, not free-form chat.
3. **Human approval** for budget changes, scope changes, go/no-go, external communication and resource reassignments.
4. **Shared state** — one source of truth for project status.
5. **Explicit security boundaries** — enforce company and department access before broader integrations. AI-generated proposals must not bypass task approval.
6. **Secrets and auditability** — keep provider credentials on the server and record proposals/approvals separately from model output.

Human approval currently applies to task execution. Budget/forecast, scope/timeline, resource reallocation, go/no-go and external communications are future workflow types.

## Deployment limitations

SQLite supports the initial single-instance deployment. No high-availability cluster, tenancy isolation, MFA, SSO, automatic backups, or production hosting is included. Before processing sensitive project data, review these requirements and deploy with TLS, managed access, secure storage, and operational monitoring.
