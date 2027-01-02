# Setup and operation

## Local development

Use Python 3.12. On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python server.py create-user administrator --role admin
python server.py create-user finance-team --role department --department finance
PM_INSECURE_LOCAL_DEV=1 python -m uvicorn server:create_app --factory --host 127.0.0.1 --port 8000
```

On Windows PowerShell use `py -3.12 -m venv .venv`, `.venv\Scripts\Activate.ps1`, then `$env:PM_INSECURE_LOCAL_DEV="1"` before the server command.

Visit http://127.0.0.1:8000 and sign in with the account you created. The CLI asks for a unique password (12–128 characters) interactively. Do not reuse example usernames or passwords across environments.

`PM_INSECURE_LOCAL_DEV=1` disables the Secure cookie attribute **only for local HTTP development**. Never set it on an internet-facing server. Secure, HttpOnly, SameSite=Strict session cookies are the default.

### Provision accounts

Use the CLI from a trusted server shell. Each account is either an administrator (all projects and departments) or a single-department member (no approval rights). Give every person their own account.

| Department | Code |
|---|---|
| Finance | finance |
| Human Resources / Resources | hr |
| Engineering | eng |
| Operations | ops |
| Marketing | mkt |
| Procurement | proc |
| Risk & Reporting | risk |
| Document Management | docs |

```bash
python server.py create-user unique-finance-account --role department --department finance
python server.py reset-password unique-finance-account
python server.py disable-user unique-finance-account
```

Resetting or disabling an account revokes its sessions immediately for subsequent requests. Disabling the last active administrator is prohibited. There is no public registration or password reset endpoint.

### First workflow

1. As an administrator, go to Projects and create a project with its company/business-unit label.
2. Open Overview, select the project and department, enter the task and optionally set a due date and priority.
3. Assign the task; its status starts as Pending approval.
4. Approve or reject as an administrator.
5. The relevant department member can start an approved task and mark it complete.
6. View the timestamped task and project event history in Approval history.

The existing browser prototype's localStorage tasks are not automatically imported. They remain on the device/browser that created them. Review and manually recreate legitimate tasks in the new project register as needed; old unverified approval states should not be trusted.

## Private server deployment

The repo is publicly visible. Keep passwords, database files, backups and private documents out of GitHub. Do not run this as a static GitHub Pages site.

Choose a private application host that supports Python, HTTPS and a persistent writable volume. This first version uses SQLite and is intended for a single application instance, not a multi-replica deployment.

1. Install the pinned requirements, using an isolated environment and a dedicated non-root service account.
2. Set `PM_DB_PATH` to an absolute database file path on persistent, access-controlled storage (for example `/var/lib/polaris/control-center.sqlite3`). Create the directory with restrictive permissions. Provision the first admin via the CLI using the same `PM_DB_PATH`.
3. Ensure `PM_INSECURE_LOCAL_DEV` is unset. Run the ASGI service behind a configured TLS reverse proxy, e.g.:

   ```bash
   python -m uvicorn server:create_app --factory --host 127.0.0.1 --port 8000
   ```

   The proxy should enforce HTTPS, set a 16 KiB request body limit, apply network-level abuse controls, and forward client IPs only from trusted proxies. Configure uvicorn's trusted proxy IPs to match the deployment; do not trust arbitrary forwarded headers. Restrict access to authorized users (prefer a private network/VPN/identity-aware proxy). No public demo credentials.

4. Configure restart/health monitoring (`GET /api/health`), review and patch dependencies, and test with staging data before use. Back up the DB with SQLite's backup API or a consistent offline snapshot; do not copy just the main file during active WAL writes. Test restore procedures and restrict backup permissions.
5. Conduct a deployment-specific security review, including TLS, proxy configuration, account recovery, authorization roles, backup retention and operational logging. For an internet-facing system, consider MFA/SSO and additional login abuse protections before exposing sensitive company records.

## AI integration (later phase)

The original planned Grok Bot coordinator is documented in [PROMPTS.md](PROMPTS.md) and [ARCHITECTURE.md](ARCHITECTURE.md). It is not connected to this application yet. Establish provider choice, credentials, data access permissions, and approval policy before enabling any external AI processing. Store credentials in a deployment secret manager, never in the browser or repository.

## Tests

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
