# Architecture

## Multi-Agent Design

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

## Principles

1. **Bounded roles** — each agent has a narrow job and limited tools.
2. **Structured handoffs** — agents exchange typed artifacts, not free-form chat.
3. **Human approval** for budget changes, scope changes, go/no-go, and resource reassignments.
4. **Shared state** — one source of truth for project status.

## Human-in-the-Loop Points

- Budget or forecast changes
- Scope or timeline changes
- Resource reallocation
- Go / No-Go decisions
- External communications
