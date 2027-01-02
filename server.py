"""Polaris Project Control Center: server-authoritative workflow and accounts."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
DEPARTMENTS = {
    "finance": "Finance", "hr": "HR / Resources", "eng": "Engineering",
    "ops": "Operations", "mkt": "Marketing", "proc": "Procurement",
    "risk": "Risk & Reporting", "docs": "Document Management",
}
SESSION_SECONDS = 12 * 60 * 60
LOGIN_WINDOW = 15 * 60
PASSWORD_ITERATIONS = 600_000
COOKIE = "polaris_session"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','department')),
    department TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    CHECK((role='admin' AND department IS NULL) OR
          (role='department' AND department IS NOT NULL AND department IN ('finance','hr','eng','ops','mkt','proc','risk','docs')))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    csrf TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (
    key TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    department TEXT NOT NULL CHECK(department IN ('finance','hr','eng','ops','mkt','proc','risk','docs')),
    title TEXT NOT NULL,
    priority TEXT NOT NULL CHECK(priority IN ('low','normal','high','urgent')),
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
      CHECK(status IN ('pending','approved','rejected','in_progress','completed')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tasks_by_project ON tasks(project_id);
CREATE INDEX IF NOT EXISTS tasks_by_department ON tasks(department);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path():
    return Path(os.getenv("PM_DB_PATH", str(ROOT / "data" / "control-center.sqlite3")))


def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password, encoded):
    algorithm, iterations, salt, digest = encoded.split("$")
    if algorithm != "pbkdf2_sha256":
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(actual.hex(), digest)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def initialize(path):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with database(path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(SCHEMA)


@contextmanager
def database(path, *, write=False):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        if write:
            connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def normalize_username(username):
    return username.strip().lower()


def create_user(path, username, password, role, department=None):
    username = normalize_username(username)
    if not username or len(username) > 80 or not all(c.isascii() and (c.isalnum() or c in ".@_+-") for c in username):
        raise ValueError("Username must be 1–80 ASCII letters, numbers, or .@_+-")
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12–128 characters; use a unique passphrase.")
    if role not in ("admin", "department") or (role == "admin" and department is not None) or (role == "department" and department not in DEPARTMENTS):
        raise ValueError("Select admin without a department, or department with a valid department code.")
    with database(path, write=True) as db:
        db.execute("INSERT INTO users(username,password_hash,role,department) VALUES(?,?,?,?)",
                   (username, password_hash(password), role, department))


def reset_password(path, username, password):
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12–128 characters.")
    with database(path, write=True) as db:
        row = db.execute("SELECT id FROM users WHERE username=?", (normalize_username(username),)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash(password), row["id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))


def disable_user(path, username):
    with database(path, write=True) as db:
        row = db.execute("SELECT id, role, active FROM users WHERE username=?", (normalize_username(username),)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        if row["active"] and row["role"] == "admin" and db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0] <= 1:
            raise ValueError("Cannot disable the final active administrator.")
        db.execute("UPDATE users SET active=0 WHERE id=?", (row["id"],))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))


def audit(db, user, action, entity_type, entity_id, detail):
    db.execute("INSERT INTO audit(actor_id,action,entity_type,entity_id,detail,created_at) VALUES(?,?,?,?,?,?)",
               (user["id"], action, entity_type, entity_id, detail, utc_now()))


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class Login(Input):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class ProjectInput(Input):
    title: str = Field(min_length=1, max_length=150)
    company: str = Field(min_length=1, max_length=150)


class TaskInput(Input):
    project_id: int = Field(gt=0)
    department: str
    title: str = Field(min_length=1, max_length=500)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    due_date: date | None = None


class StatusInput(Input):
    status: Literal["approved", "rejected", "in_progress", "completed"]


def nonempty(value):
    value = value.strip()
    if not value:
        raise HTTPException(422, "Enter a non-empty value.")
    return value


def create_app(path=None, secure_cookie=None):
    path = Path(path) if path is not None else db_path()
    secure_cookie = os.getenv("PM_INSECURE_LOCAL_DEV", "0") != "1" if secure_cookie is None else secure_cookie
    initialize(path)
    dummy_hash = password_hash("invalid-account-placeholder")
    app = FastAPI(title="Polaris Project Control Center", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": "Invalid or missing input. Check the form fields."}, status_code=422)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            # Browser cross-origin forms cannot send this custom header or JSON.
            # No CORS middleware is enabled. All authenticated writes additionally
            # require a per-session CSRF token.
            if (request.headers.get("x-pm-client") != "dashboard"
                    or request.headers.get("sec-fetch-site") == "cross-site"):
                response = JSONResponse({"detail": "Request not permitted."}, status_code=403)
            elif request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                response = JSONResponse({"detail": "JSON required."}, status_code=415)
            else:
                try:
                    length = int(request.headers.get("content-length", "-1"))
                except ValueError:
                    length = -1
                if request.headers.get("transfer-encoding") or length < 0:
                    response = JSONResponse({"detail": "Content length required."}, status_code=411)
                elif length > 16_384:
                    response = JSONResponse({"detail": "Request too large."}, status_code=413)
                else:
                    response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        if secure_cookie:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def current_user(request: Request):
        token = request.cookies.get(COOKIE, "")
        if not token or len(token) > 128:
            raise HTTPException(401, "Please sign in.")
        with database(path) as db:
            row = db.execute(
                """SELECT u.id,u.username,u.role,u.department,s.csrf,s.token_hash
                   FROM sessions s JOIN users u ON s.user_id=u.id
                   WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""",
                (token_hash(token), int(time.time())),
            ).fetchone()
        if row is None:
            raise HTTPException(401, "Session expired. Please sign in.")
        return dict(row)

    def write_user(request: Request, user=Depends(current_user)):
        if not hmac.compare_digest(request.headers.get("x-csrf-token", "").encode(), user["csrf"].encode()):
            raise HTTPException(403, "Session verification failed; refresh and try again.")
        return user

    def admin(user=Depends(write_user)):
        if user["role"] != "admin":
            raise HTTPException(403, "Administrator access required.")
        return user

    def public_user(user):
        return {key: user[key] for key in ("id", "username", "role", "department", "csrf")}

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "index.html", media_type="text/html")

    @app.get("/app.js", include_in_schema=False)
    def javascript():
        return FileResponse(ROOT / "app.js", media_type="application/javascript")

    @app.get("/styles.css", include_in_schema=False)
    def stylesheet():
        return FileResponse(ROOT / "styles.css", media_type="text/css")

    @app.get("/api/health")
    def health():
        with database(path) as db:
            db.execute("SELECT 1")
        return {"status": "ok"}

    @app.post("/api/login")
    def login(payload: Login, request: Request, response: Response):
        username = normalize_username(payload.username)
        remote = request.client.host if request.client else "unknown"
        now = int(time.time())
        keys = [("account:" + username, 10), ("ip:" + remote, 30)]
        with database(path, write=True) as db:
            db.execute("DELETE FROM login_attempts WHERE expires_at<=?", (now,))
            for key, limit in keys:
                attempt = db.execute("SELECT attempts FROM login_attempts WHERE key=?", (key,)).fetchone()
                if attempt and attempt["attempts"] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
            row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            checked = verify_password(payload.password, row["password_hash"] if row else dummy_hash)
            if not (checked and row and row["active"]):
                for key, _ in keys:
                    db.execute("""INSERT INTO login_attempts(key,attempts,expires_at) VALUES(?,1,?)
                                  ON CONFLICT(key) DO UPDATE SET attempts=attempts+1""", (key, now + LOGIN_WINDOW))
                # Returning, rather than raising, ensures failures are committed.
                return JSONResponse({"detail": "Invalid username or password."}, status_code=401)
            db.execute("DELETE FROM login_attempts WHERE key=?", (keys[0][0],))
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            previous = request.cookies.get(COOKIE, "")
            if previous and len(previous) <= 128:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(previous),))
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions(token_hash,csrf,user_id,expires_at) VALUES(?,?,?,?)",
                       (token_hash(token), csrf, row["id"], now + SESSION_SECONDS))
        response.set_cookie(COOKIE, token, httponly=True, secure=secure_cookie,
                            samesite="strict", max_age=SESSION_SECONDS, path="/")
        return {"user": public_user({**dict(row), "csrf": csrf})}

    @app.get("/api/me")
    def me(user=Depends(current_user)):
        return {"user": public_user(user)}

    @app.post("/api/logout")
    def logout(response: Response, user=Depends(write_user)):
        with database(path, write=True) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (user["token_hash"],))
        response.delete_cookie(COOKIE, path="/", httponly=True, secure=secure_cookie, samesite="strict")
        return {"status": "signed_out"}

    @app.get("/api/dashboard")
    def dashboard(user=Depends(current_user)):
        query = """SELECT t.*,p.title AS project,p.company AS company,u.username AS assigned_by
                   FROM tasks t JOIN projects p ON t.project_id=p.id
                   JOIN users u ON t.created_by=u.id"""
        with database(path) as db:
            if user["role"] == "admin":
                tasks = db.execute(query + " ORDER BY t.id DESC").fetchall()
                projects = db.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
                depts = DEPARTMENTS
            else:
                tasks = db.execute(query + " WHERE t.department=? ORDER BY t.id DESC", (user["department"],)).fetchall()
                projects = db.execute("""SELECT DISTINCT p.* FROM projects p JOIN tasks t ON p.id=t.project_id
                                         WHERE t.department=? ORDER BY p.id DESC""", (user["department"],)).fetchall()
                depts = {user["department"]: DEPARTMENTS[user["department"]]}
        return {"departments": [{"id": k, "name": v} for k, v in depts.items()],
                "projects": [dict(p) for p in projects], "tasks": [dict(t) for t in tasks]}

    @app.post("/api/projects", status_code=201)
    def add_project(payload: ProjectInput, user=Depends(admin)):
        title, company = nonempty(payload.title), nonempty(payload.company)
        with database(path, write=True) as db:
            entity_id = db.execute("INSERT INTO projects(title,company,created_at) VALUES(?,?,?)",
                                   (title, company, utc_now())).lastrowid
            audit(db, user, "created", "project", entity_id, title)
        return {"id": entity_id}

    @app.post("/api/tasks", status_code=201)
    def add_task(payload: TaskInput, user=Depends(admin)):
        if payload.department not in DEPARTMENTS:
            raise HTTPException(422, "Invalid department.")
        title = nonempty(payload.title)
        now = utc_now()
        with database(path, write=True) as db:
            if not db.execute("SELECT id FROM projects WHERE id=?", (payload.project_id,)).fetchone():
                raise HTTPException(404, "Project not found.")
            entity_id = db.execute(
                """INSERT INTO tasks(project_id,department,title,priority,due_date,created_by,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (payload.project_id, payload.department, title, payload.priority,
                 payload.due_date.isoformat() if payload.due_date else None, user["id"], now, now),
            ).lastrowid
            audit(db, user, "assigned", "task", entity_id, title)
        return {"id": entity_id, "status": "pending"}

    @app.post("/api/tasks/{task_id}/status")
    def change_status(task_id: int, payload: StatusInput, user=Depends(write_user)):
        with database(path, write=True) as db:
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None or (user["role"] != "admin" and task["department"] != user["department"]):
                raise HTTPException(404, "Task not found.")
            if payload.status in ("approved", "rejected") and user["role"] != "admin":
                raise HTTPException(403, "Only administrators can approve or reject tasks.")
            transitions = {"pending": {"approved", "rejected"}, "approved": {"in_progress"},
                           "in_progress": {"completed"}, "completed": set(), "rejected": set()}
            if payload.status not in transitions[task["status"]]:
                raise HTTPException(409, "This status change is not allowed. Refresh for the latest status.")
            db.execute("UPDATE tasks SET status=?,updated_at=? WHERE id=?", (payload.status, utc_now(), task_id))
            audit(db, user, "status_changed", "task", task_id, f'{task["status"]} -> {payload.status}')
        return {"id": task_id, "status": payload.status}

    @app.get("/api/audit")
    def audit_log(user=Depends(current_user)):
        if user["role"] != "admin":
            raise HTTPException(403, "Administrator access required.")
        with database(path) as db:
            rows = db.execute("""SELECT a.*,u.username AS actor FROM audit a JOIN users u ON a.actor_id=u.id
                               ORDER BY a.id DESC LIMIT 100""").fetchall()
        return {"events": [dict(row) for row in rows]}

    return app


def cli():
    parser = argparse.ArgumentParser(description="Manage local Control Center accounts.")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("create-user")
    add.add_argument("username")
    add.add_argument("--role", required=True, choices=["admin", "department"])
    add.add_argument("--department", choices=DEPARTMENTS)
    reset = sub.add_parser("reset-password")
    reset.add_argument("username")
    disable = sub.add_parser("disable-user")
    disable.add_argument("username")
    args = parser.parse_args()
    path = db_path()
    initialize(path)
    try:
        if args.command == "disable-user":
            disable_user(path, args.username)
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Confirm password: "):
                raise ValueError("Passwords do not match.")
            if args.command == "create-user":
                create_user(path, args.username, password, args.role, args.department)
            else:
                reset_password(path, args.username, password)
    except (ValueError, sqlite3.IntegrityError) as exc:
        parser.exit(1, f"Account operation failed: {exc}\n")
    print("Account operation completed.")


if __name__ == "__main__":
    cli()
