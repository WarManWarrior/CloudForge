"""SQLite persistence for the control plane.

Only the API service opens this database. The runner communicates with the API
over HTTP and never mounts or opens the SQLite file.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    email TEXT,
    full_name TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    token_version INTEGER NOT NULL DEFAULT 1,
    disabled INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS aws_accounts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    label TEXT NOT NULL,
    role_arn TEXT,
    aws_account_id TEXT,
    region TEXT NOT NULL,
    external_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'verified', 'error')),
    last_error TEXT,
    last_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_aws_accounts_owner ON aws_accounts(owner_id);

CREATE TABLE IF NOT EXISTS deployments (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    aws_account_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('dry_run', 'live')),
    status TEXT NOT NULL CHECK (status IN ('queued', 'compiling', 'validating', 'planned', 'applying', 'live', 'failed', 'destroying', 'destroyed')),
    region TEXT NOT NULL,
    cpu INTEGER NOT NULL,
    memory INTEGER NOT NULL,
    desired_count INTEGER NOT NULL,
    container_port INTEGER NOT NULL,
    health_check_path TEXT NOT NULL,
    env_vars_json TEXT NOT NULL DEFAULT '{}',
    plan_summary_json TEXT NOT NULL DEFAULT '{}',
    outputs_json TEXT NOT NULL DEFAULT '{}',
    logs_json TEXT NOT NULL DEFAULT '[]',
    error_message TEXT,
    last_event TEXT NOT NULL DEFAULT '',
    autoscaling_enabled INTEGER NOT NULL DEFAULT 1,
    min_tasks INTEGER NOT NULL DEFAULT 1,
    max_tasks INTEGER NOT NULL DEFAULT 4,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (aws_account_id) REFERENCES aws_accounts(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_deployments_owner ON deployments(owner_id);
CREATE INDEX IF NOT EXISTS idx_deployments_project ON deployments(project_id);
CREATE INDEX IF NOT EXISTS idx_deployments_aws_account ON deployments(aws_account_id);

CREATE TABLE IF NOT EXISTS deployment_scaling_events (
    id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    observed_cpu_pct REAL,
    observed_mem_pct REAL,
    observed_rps REAL,
    forecast_load REAL,
    previous_tasks INTEGER NOT NULL,
    desired_tasks INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('scale_out', 'scale_in', 'hold', 'error')),
    reason TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (deployment_id) REFERENCES deployments(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_scaling_events_deployment
    ON deployment_scaling_events(deployment_id, timestamp);

CREATE TABLE IF NOT EXISTS deployment_autoscaler_state (
    deployment_id TEXT PRIMARY KEY,
    tick INTEGER NOT NULL DEFAULT 0,
    l_cpu REAL NOT NULL DEFAULT 0,
    b_cpu REAL NOT NULL DEFAULT 0,
    l_mem REAL NOT NULL DEFAULT 0,
    b_mem REAL NOT NULL DEFAULT 0,
    delta_t_boot_seconds REAL NOT NULL DEFAULT 0,
    c_max_cpu_cores REAL NOT NULL,
    c_max_mem_bytes INTEGER NOT NULL,
    current_replicas INTEGER NOT NULL,
    last_scale_timestamp REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    repo_url TEXT NOT NULL,
    framework TEXT,
    status TEXT NOT NULL,
    compatibility_json TEXT NOT NULL DEFAULT '{}',
    source_kind TEXT NOT NULL DEFAULT 'github',
    builtin_app TEXT,
    network_policy_egress_json TEXT NOT NULL DEFAULT '[]',
    support_tier TEXT NOT NULL DEFAULT 'tier1_native',
    support_diagnostics_json TEXT NOT NULL DEFAULT '{}',
    stateless_confirmed INTEGER NOT NULL DEFAULT 0,
    relaxed_security_context INTEGER NOT NULL DEFAULT 0,
    port_override INTEGER,
    health_path_override TEXT,
    iac_enabled INTEGER NOT NULL DEFAULT 1,
    iac_config_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    metric_source TEXT NOT NULL,
    support_tier TEXT NOT NULL DEFAULT 'tier1_native',
    phase1_fallback INTEGER NOT NULL DEFAULT 0,
    startup_diagnostic TEXT,
    diagnostic_code TEXT,
    error_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL,
    media_type TEXT NOT NULL,
    validator_status_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS gate_evidence (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    gate TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    metric_source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    actor_id TEXT,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    ip TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    execution_mode TEXT NOT NULL,
    metric_source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS route_reports (
    run_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    routes_json TEXT NOT NULL,
    calibration_json TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    metric_source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_runs_owner ON pipeline_runs(owner_id);
CREATE INDEX IF NOT EXISTS idx_runs_project ON pipeline_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_owner ON artifacts(owner_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_run ON artifacts(run_id);
CREATE INDEX IF NOT EXISTS idx_gate_owner ON gate_evidence(owner_id);
CREATE INDEX IF NOT EXISTS idx_chat_owner ON chat_sessions(owner_id);
CREATE INDEX IF NOT EXISTS idx_refresh_hash ON refresh_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_pipeline_events_run ON pipeline_events(run_id, event_id);
"""


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


class Database:
    """Small parameterized SQLite repository used by the API only."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            parent.chmod(0o700)
        except OSError:
            pass
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(_SCHEMA)
            self._ensure_column(conn, "users", "email", "TEXT")
            self._ensure_column(conn, "users", "full_name", "TEXT")
            self._ensure_column(
                conn, "users", "token_version", "INTEGER NOT NULL DEFAULT 1"
            )
            self._ensure_column(conn, "users", "disabled", "INTEGER NOT NULL DEFAULT 0")
            is_active_added = self._ensure_column(
                conn, "users", "is_active", "INTEGER NOT NULL DEFAULT 1"
            )
            if is_active_added:
                conn.execute(
                    "UPDATE users SET is_active = CASE WHEN disabled = 0 THEN 1 ELSE 0 END"
                )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email "
                "ON users(email) WHERE email IS NOT NULL"
            )
            self._ensure_column(conn, "projects", "source_kind", "TEXT NOT NULL DEFAULT 'github'")
            self._ensure_column(conn, "projects", "builtin_app", "TEXT")
            self._ensure_column(
                conn,
                "projects",
                "network_policy_egress_json",
                "TEXT NOT NULL DEFAULT '[]'",
            )
            self._ensure_column(
                conn, "projects", "support_tier", "TEXT NOT NULL DEFAULT 'tier1_native'"
            )
            self._ensure_column(
                conn,
                "projects",
                "support_diagnostics_json",
                "TEXT NOT NULL DEFAULT '{}'",
            )
            self._ensure_column(
                conn, "projects", "stateless_confirmed", "INTEGER NOT NULL DEFAULT 0"
            )
            self._ensure_column(
                conn,
                "projects",
                "relaxed_security_context",
                "INTEGER NOT NULL DEFAULT 0",
            )
            self._ensure_column(conn, "projects", "port_override", "INTEGER")
            self._ensure_column(conn, "projects", "health_path_override", "TEXT")
            self._ensure_column(
                conn, "projects", "iac_enabled", "INTEGER NOT NULL DEFAULT 1"
            )
            self._ensure_column(
                conn, "projects", "iac_config_json", "TEXT NOT NULL DEFAULT '{}'"
            )
            self._ensure_column(
                conn,
                "pipeline_runs",
                "support_tier",
                "TEXT NOT NULL DEFAULT 'tier1_native'",
            )
            self._ensure_column(
                conn, "pipeline_runs", "phase1_fallback", "INTEGER NOT NULL DEFAULT 0"
            )
            self._ensure_column(conn, "pipeline_runs", "startup_diagnostic", "TEXT")
            self._ensure_column(conn, "pipeline_runs", "diagnostic_code", "TEXT")
            self._ensure_column(conn, "pipeline_runs", "pull_request_json", "TEXT")
            self._ensure_column(conn, "artifacts", "validator_status_json", "TEXT NOT NULL DEFAULT '{}'")
            self._ensure_column(
                conn, "deployments", "env_vars_json", "TEXT NOT NULL DEFAULT '{}'"
            )
            self._ensure_column(
                conn, "deployments", "logs_json", "TEXT NOT NULL DEFAULT '[]'"
            )
            self._ensure_column(
                conn,
                "deployments",
                "autoscaling_enabled",
                "INTEGER NOT NULL DEFAULT 1",
            )
            self._ensure_column(
                conn, "deployments", "min_tasks", "INTEGER NOT NULL DEFAULT 1"
            )
            self._ensure_column(
                conn, "deployments", "max_tasks", "INTEGER NOT NULL DEFAULT 4"
            )
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @staticmethod
    def _ensure_column(
        conn: sqlite3.Connection, table: str, column: str, declaration: str
    ) -> bool:
        columns = {
            row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
            return True
        return False

    @staticmethod
    def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    # Users
    def create_user(
        self,
        username: str,
        password_hash: str,
        role: str,
        *,
        email: str | None = None,
        full_name: str | None = None,
        is_active: bool = True,
    ) -> dict[str, Any]:
        user_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO users (id, username, email, full_name, password_hash, role, "
                "token_version, disabled, is_active, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    user_id,
                    username,
                    email,
                    full_name,
                    password_hash,
                    role,
                    int(not is_active),
                    int(is_active),
                    now,
                ),
            )
        return self.get_user_by_id(user_id)  # type: ignore[return-value]

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return self._dict(row)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
        return self._dict(row)

    def get_user_by_login(self, identifier: str) -> dict[str, Any] | None:
        cleaned = identifier.strip().lower()
        if "@" in cleaned:
            return self.get_user_by_email(cleaned)
        return self.get_user_by_username(cleaned)

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._dict(row)

    def update_user_role(self, user_id: str, role: str) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))

    def set_user_active(self, user_id: str, active: bool) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE users SET is_active = ?, disabled = ? WHERE id = ?",
                (int(active), int(not active), user_id),
            )

    def set_user_disabled(self, user_id: str, disabled: bool) -> None:
        self.set_user_active(user_id, not disabled)

    def update_user_password(self, user_id: str, password_hash: str) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (password_hash, user_id),
            )

    def bump_token_version(self, user_id: str) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE users SET token_version = token_version + 1 WHERE id = ?", (user_id,)
            )

    def count_active_admins(self) -> int:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM users WHERE role = 'admin' AND is_active = 1"
            ).fetchone()
        return int(row["count"]) if row else 0

    def list_users(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT u.id, u.username, u.email, u.full_name, u.role, "
                "u.is_active, u.created_at, "
                "(SELECT COUNT(*) FROM projects p WHERE p.owner_id = u.id) AS project_count "
                "FROM users u ORDER BY u.created_at LIMIT ?",
                (limit,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["is_active"] = bool(item["is_active"])
            item["disabled"] = not item["is_active"]
            result.append(item)
        return result

    def admin_overview(self) -> dict[str, int]:
        with self.connection() as conn:
            total_users = int(
                conn.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
            )
            active_projects = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM projects WHERE status = 'ready'"
                ).fetchone()["count"]
            )
            total_runs = int(
                conn.execute("SELECT COUNT(*) AS count FROM pipeline_runs").fetchone()["count"]
            )
            failed_runs = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM pipeline_runs WHERE status = 'failed'"
                ).fetchone()["count"]
            )
            connected_aws_accounts = 0
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'aws_accounts'"
            ).fetchone()
            if table is not None:
                connected_aws_accounts = int(
                    conn.execute(
                        "SELECT COUNT(*) AS count FROM aws_accounts WHERE status = 'verified'"
                    ).fetchone()["count"]
                )
            active_deployments = 0
            deployment_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'deployments'"
            ).fetchone()
            if deployment_table is not None:
                active_deployments = int(
                    conn.execute(
                        "SELECT COUNT(*) AS count FROM deployments WHERE status = 'live'"
                    ).fetchone()["count"]
                )
        return {
            "total_users": total_users,
            "active_projects": active_projects,
            "total_runs": total_runs,
            "failed_runs": failed_runs,
            "connected_aws_accounts": connected_aws_accounts,
            "active_deployments": active_deployments,
        }

    def list_admin_projects(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT p.id, p.owner_id, p.name, p.repo_url, p.framework, p.status, "
                "p.created_at, p.updated_at, u.username AS owner_username, "
                "(SELECT r.status FROM pipeline_runs r WHERE r.project_id = p.id "
                "ORDER BY r.created_at DESC LIMIT 1) AS latest_run_status "
                "FROM projects p JOIN users u ON u.id = p.owner_id "
                "ORDER BY p.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    # BYO-AWS accounts
    def create_pending_aws_onboarding(
        self, owner_id: str, region: str, external_id: str
    ) -> dict[str, Any]:
        account_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO aws_accounts "
                "(id, owner_id, label, role_arn, aws_account_id, region, external_id, "
                "status, last_error, last_verified_at, created_at, updated_at) "
                "VALUES (?, ?, ?, NULL, NULL, ?, ?, 'pending', NULL, NULL, ?, ?)",
                (account_id, owner_id, "Pending connection", region, external_id, now, now),
            )
        return self.get_aws_account(account_id, owner_id)  # type: ignore[return-value]

    def get_pending_aws_onboarding(
        self, owner_id: str, region: str
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM aws_accounts WHERE owner_id = ? AND region = ? "
                "AND status = 'pending' AND role_arn IS NULL "
                "ORDER BY created_at DESC LIMIT 1",
                (owner_id, region),
            ).fetchone()
        return self._dict(row)

    def find_pending_aws_onboarding_by_external_id(
        self, owner_id: str, external_id: str
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM aws_accounts WHERE owner_id = ? AND external_id = ? "
                "AND status = 'pending' AND role_arn IS NULL "
                "ORDER BY created_at DESC LIMIT 1",
                (owner_id, external_id),
            ).fetchone()
        return self._dict(row)

    def create_aws_account(
        self,
        owner_id: str,
        *,
        label: str,
        role_arn: str,
        aws_account_id: str,
        region: str,
        external_id: str,
        status: str,
        last_error: str | None = None,
        last_verified_at: str | None = None,
    ) -> dict[str, Any]:
        account_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO aws_accounts "
                "(id, owner_id, label, role_arn, aws_account_id, region, external_id, "
                "status, last_error, last_verified_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    account_id,
                    owner_id,
                    label,
                    role_arn,
                    aws_account_id,
                    region,
                    external_id,
                    status,
                    last_error,
                    last_verified_at,
                    now,
                    now,
                ),
            )
        return self.get_aws_account(account_id, owner_id)  # type: ignore[return-value]

    def update_aws_account_connection(
        self,
        account_id: str,
        owner_id: str,
        *,
        label: str,
        role_arn: str,
        aws_account_id: str,
        region: str,
        external_id: str,
        status: str,
        last_error: str | None,
        last_verified_at: str | None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE aws_accounts SET label = ?, role_arn = ?, aws_account_id = ?, "
                "region = ?, external_id = ?, status = ?, last_error = ?, "
                "last_verified_at = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                (
                    label,
                    role_arn,
                    aws_account_id,
                    region,
                    external_id,
                    status,
                    last_error,
                    last_verified_at,
                    utcnow_iso(),
                    account_id,
                    owner_id,
                ),
            )

    def get_aws_account(self, account_id: str, owner_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM aws_accounts WHERE id = ? AND owner_id = ?",
                (account_id, owner_id),
            ).fetchone()
        return self._dict(row)

    def list_aws_accounts(self, owner_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM aws_accounts WHERE owner_id = ? AND status != 'pending' "
                "ORDER BY created_at DESC",
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_aws_account_verification(
        self,
        account_id: str,
        owner_id: str,
        *,
        status: str,
        last_error: str | None,
        last_verified_at: str | None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE aws_accounts SET status = ?, last_error = ?, "
                "last_verified_at = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                (status, last_error, last_verified_at, utcnow_iso(), account_id, owner_id),
            )

    def delete_aws_account(self, account_id: str, owner_id: str) -> bool:
        with self.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM aws_accounts WHERE id = ? AND owner_id = ?",
                (account_id, owner_id),
            )
        return cursor.rowcount > 0

    # Deployments
    def create_deployment(
        self,
        project_id: str,
        owner_id: str,
        aws_account_id: str,
        *,
        mode: str,
        region: str,
        cpu: int,
        memory: int,
        desired_count: int,
        container_port: int,
        health_check_path: str,
        status: str = "queued",
        last_event: str = "Deployment queued.",
        env_vars_json: str = "{}",
        autoscaling_enabled: bool = True,
        min_tasks: int = 1,
        max_tasks: int = 4,
    ) -> dict[str, Any]:
        deployment_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO deployments "
                "(id, project_id, owner_id, aws_account_id, mode, status, region, "
                "cpu, memory, desired_count, container_port, health_check_path, "
                "env_vars_json, plan_summary_json, outputs_json, logs_json, error_message, last_event, "
                "autoscaling_enabled, min_tasks, max_tasks, "
                "created_at, updated_at, started_at, completed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', '[]', NULL, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                (
                    deployment_id,
                    project_id,
                    owner_id,
                    aws_account_id,
                    mode,
                    status,
                    region,
                    cpu,
                    memory,
                    desired_count,
                    container_port,
                    health_check_path,
                    env_vars_json,
                    last_event,
                    1 if autoscaling_enabled else 0,
                    min_tasks,
                    max_tasks,
                    now,
                    now,
                ),
            )
        return self.get_deployment(deployment_id, owner_id, is_admin=True)  # type: ignore[return-value]

    def get_deployment(
        self, deployment_id: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute(
                    "SELECT * FROM deployments WHERE id = ?", (deployment_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM deployments WHERE id = ? AND owner_id = ?",
                    (deployment_id, owner_id),
                ).fetchone()
        return self._dict(row)

    def list_deployments(
        self,
        owner_id: str,
        *,
        project_id: str | None = None,
        is_admin: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        values: list[Any] = []
        if not is_admin:
            clauses.append("owner_id = ?")
            values.append(owner_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            values.append(project_id)
        where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        values.append(limit)
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM deployments {where}ORDER BY created_at DESC LIMIT ?",
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def list_admin_deployments(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT d.*, p.name AS project_name, u.username AS owner_username "
                "FROM deployments d "
                "JOIN projects p ON p.id = d.project_id "
                "JOIN users u ON u.id = d.owner_id "
                "ORDER BY d.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_live_autoscaled_deployments(self) -> list[dict[str, Any]]:
        """Deployments the ECS autoscaler should evaluate on the next tick."""

        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM deployments "
                "WHERE status = 'live' AND autoscaling_enabled = 1"
            ).fetchall()
        return [dict(row) for row in rows]

    def update_deployment_autoscaling(
        self,
        deployment_id: str,
        *,
        enabled: bool | None = None,
        min_tasks: int | None = None,
        max_tasks: int | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[Any] = []
        if enabled is not None:
            fields.append("autoscaling_enabled = ?")
            values.append(1 if enabled else 0)
        if min_tasks is not None:
            fields.append("min_tasks = ?")
            values.append(min_tasks)
        if max_tasks is not None:
            fields.append("max_tasks = ?")
            values.append(max_tasks)
        if not fields:
            return
        fields.append("updated_at = ?")
        values.extend([utcnow_iso(), deployment_id])
        with self.connection() as conn:
            conn.execute(
                f"UPDATE deployments SET {', '.join(fields)} WHERE id = ?", values
            )

    def add_scaling_event(
        self,
        deployment_id: str,
        *,
        observed_cpu_pct: float | None,
        observed_mem_pct: float | None,
        observed_rps: float | None,
        forecast_load: float | None,
        previous_tasks: int,
        desired_tasks: int,
        action: str,
        reason: str = "",
    ) -> dict[str, Any]:
        event_id = new_id()
        timestamp = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO deployment_scaling_events "
                "(id, deployment_id, timestamp, observed_cpu_pct, observed_mem_pct, "
                "observed_rps, forecast_load, previous_tasks, desired_tasks, action, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    deployment_id,
                    timestamp,
                    observed_cpu_pct,
                    observed_mem_pct,
                    observed_rps,
                    forecast_load,
                    previous_tasks,
                    desired_tasks,
                    action,
                    reason,
                ),
            )
        return {
            "id": event_id,
            "deployment_id": deployment_id,
            "timestamp": timestamp,
            "observed_cpu_pct": observed_cpu_pct,
            "observed_mem_pct": observed_mem_pct,
            "observed_rps": observed_rps,
            "forecast_load": forecast_load,
            "previous_tasks": previous_tasks,
            "desired_tasks": desired_tasks,
            "action": action,
            "reason": reason,
        }

    def list_scaling_events(
        self, deployment_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM deployment_scaling_events WHERE deployment_id = ? "
                "ORDER BY timestamp DESC, rowid DESC LIMIT ?",
                (deployment_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_deployment_autoscaler_state(
        self, deployment_id: str
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM deployment_autoscaler_state WHERE deployment_id = ?",
                (deployment_id,),
            ).fetchone()
        return self._dict(row)

    def upsert_deployment_autoscaler_state(
        self,
        deployment_id: str,
        *,
        tick: int,
        l_cpu: float,
        b_cpu: float,
        l_mem: float,
        b_mem: float,
        delta_t_boot_seconds: float,
        c_max_cpu_cores: float,
        c_max_mem_bytes: int,
        current_replicas: int,
        last_scale_timestamp: float,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO deployment_autoscaler_state "
                "(deployment_id, tick, l_cpu, b_cpu, l_mem, b_mem, "
                "delta_t_boot_seconds, c_max_cpu_cores, c_max_mem_bytes, "
                "current_replicas, last_scale_timestamp, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(deployment_id) DO UPDATE SET "
                "tick = excluded.tick, l_cpu = excluded.l_cpu, "
                "b_cpu = excluded.b_cpu, l_mem = excluded.l_mem, "
                "b_mem = excluded.b_mem, "
                "delta_t_boot_seconds = excluded.delta_t_boot_seconds, "
                "c_max_cpu_cores = excluded.c_max_cpu_cores, "
                "c_max_mem_bytes = excluded.c_max_mem_bytes, "
                "current_replicas = excluded.current_replicas, "
                "last_scale_timestamp = excluded.last_scale_timestamp, "
                "updated_at = excluded.updated_at",
                (
                    deployment_id,
                    int(tick),
                    float(l_cpu),
                    float(b_cpu),
                    float(l_mem),
                    float(b_mem),
                    float(delta_t_boot_seconds),
                    float(c_max_cpu_cores),
                    int(c_max_mem_bytes),
                    int(current_replicas),
                    float(last_scale_timestamp),
                    utcnow_iso(),
                ),
            )

    def delete_deployment_autoscaler_state(self, deployment_id: str) -> None:
        with self.connection() as conn:
            conn.execute(
                "DELETE FROM deployment_autoscaler_state WHERE deployment_id = ?",
                (deployment_id,),
            )

    def update_deployment(
        self,
        deployment_id: str,
        *,
        status: str | None = None,
        plan_summary_json: str | None = None,
        outputs_json: str | None = None,
        logs_json: str | None = None,
        error_message: str | None = None,
        clear_error: bool = False,
        last_event: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> None:
        sets = ["updated_at = ?"]
        values: list[Any] = [utcnow_iso()]
        for column, value in (
            ("status", status),
            ("plan_summary_json", plan_summary_json),
            ("outputs_json", outputs_json),
            ("logs_json", logs_json),
            ("last_event", last_event),
            ("started_at", started_at),
            ("completed_at", completed_at),
        ):
            if value is not None:
                sets.append(f"{column} = ?")
                values.append(value)
        if error_message is not None:
            sets.append("error_message = ?")
            values.append(error_message)
        elif clear_error:
            sets.append("error_message = NULL")
        values.append(deployment_id)
        with self.connection() as conn:
            conn.execute(f"UPDATE deployments SET {', '.join(sets)} WHERE id = ?", values)

    def fail_interrupted_work(self) -> tuple[int, int]:
        """Close runs and deployments that a restart left unfinished."""

        now = utcnow_iso()
        message = "Interrupted by a CloudForge restart. Start it again."
        with self.connection() as conn:
            runs = conn.execute(
                """
                UPDATE pipeline_runs
                SET status = 'failed', stage = 'failed', startup_diagnostic = ?, updated_at = ?
                WHERE status IN ('queued', 'running')
                """,
                (message, now),
            ).rowcount
            deployments = conn.execute(
                """
                UPDATE deployments
                SET status = 'failed', error_message = ?, last_event = ?,
                    completed_at = ?, updated_at = ?
                WHERE status IN ('queued', 'compiling', 'validating', 'applying', 'destroying')
                """,
                (message, message, now, now),
            ).rowcount
        return runs, deployments

    def delete_deployment(self, deployment_id: str, owner_id: str) -> bool:
        with self.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM deployments WHERE id = ? AND owner_id = ?",
                (deployment_id, owner_id),
            )
        return cursor.rowcount > 0

    # Refresh tokens
    def create_refresh_token(self, user_id: str, token_hash: str, expires_at: str) -> None:
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO refresh_tokens (id, user_id, token_hash, expires_at, revoked, created_at) "
                "VALUES (?, ?, ?, ?, 0, ?)",
                (new_id(), user_id, token_hash, expires_at, utcnow_iso()),
            )

    def get_refresh_token(self, token_hash: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM refresh_tokens WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        return self._dict(row)

    def revoke_refresh_token(self, token_hash: str) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (token_hash,))

    def revoke_all_refresh_tokens(self, user_id: str) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE refresh_tokens SET revoked = 1 WHERE user_id = ?", (user_id,))

    # Projects
    def create_project(
        self,
        owner_id: str,
        name: str,
        repo_url: str,
        framework: str | None,
        status: str,
        compatibility_json: str,
        source_kind: str = "github",
        builtin_app: str | None = None,
        network_policy_egress_json: str = "[]",
        support_tier: str = "tier1_native",
        support_diagnostics_json: str = "{}",
        stateless_confirmed: bool = False,
        relaxed_security_context: bool = False,
        port_override: int | None = None,
        health_path_override: str | None = None,
        iac_enabled: bool = True,
        iac_config_json: str = "{}",
    ) -> dict[str, Any]:
        project_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO projects (id, owner_id, name, repo_url, framework, status, compatibility_json, source_kind, builtin_app, network_policy_egress_json, support_tier, support_diagnostics_json, stateless_confirmed, relaxed_security_context, port_override, health_path_override, iac_enabled, iac_config_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    owner_id,
                    name,
                    repo_url,
                    framework,
                    status,
                    compatibility_json,
                    source_kind,
                    builtin_app,
                    network_policy_egress_json,
                    support_tier,
                    support_diagnostics_json,
                    int(stateless_confirmed),
                    int(relaxed_security_context),
                    port_override,
                    health_path_override,
                    int(iac_enabled),
                    iac_config_json,
                    now,
                    now,
                ),
            )
        return self.get_project(project_id, owner_id, is_admin=True)  # type: ignore[return-value]

    def get_project(
        self, project_id: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                    (project_id, owner_id),
                ).fetchone()
        return self._dict(row)

    def list_projects(
        self, owner_id: str, *, is_admin: bool = False, limit: int = 200
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM projects ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM projects WHERE owner_id = ? ORDER BY created_at DESC LIMIT ?",
                    (owner_id, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def list_project_runs(
        self, project_id: str, owner_id: str, *, is_admin: bool = False, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs WHERE project_id = ? AND owner_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, owner_id, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def update_project(
        self,
        project_id: str,
        *,
        framework: str | None = None,
        status: str | None = None,
        compatibility_json: str | None = None,
        support_tier: str | None = None,
        support_diagnostics_json: str | None = None,
        stateless_confirmed: bool | None = None,
        relaxed_security_context: bool | None = None,
        port_override: int | None = None,
        health_path_override: str | None = None,
        iac_enabled: bool | None = None,
        iac_config_json: str | None = None,
        network_policy_egress_json: str | None = None,
        clear_port_override: bool = False,
        clear_health_path_override: bool = False,
    ) -> None:
        sets = ["updated_at = ?"]
        values: list[Any] = [utcnow_iso()]
        if clear_port_override:
            sets.append("port_override = NULL")
        if clear_health_path_override:
            sets.append("health_path_override = NULL")
        for column, value in (
            ("framework", framework),
            ("status", status),
            ("compatibility_json", compatibility_json),
            ("support_tier", support_tier),
            ("support_diagnostics_json", support_diagnostics_json),
            ("port_override", port_override),
            ("health_path_override", health_path_override),
            ("iac_config_json", iac_config_json),
            ("network_policy_egress_json", network_policy_egress_json),
        ):
            if value is not None:
                sets.append(f"{column} = ?")
                values.append(value)
        if stateless_confirmed is not None:
            sets.append("stateless_confirmed = ?")
            values.append(int(stateless_confirmed))
        if relaxed_security_context is not None:
            sets.append("relaxed_security_context = ?")
            values.append(int(relaxed_security_context))
        if iac_enabled is not None:
            sets.append("iac_enabled = ?")
            values.append(int(iac_enabled))
        values.append(project_id)
        with self.connection() as conn:
            conn.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", values)

    def delete_project(self, project_id: str) -> bool:
        """Delete a project; its runs, artifacts and deployments cascade."""
        with self.connection() as conn:
            cursor = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        return cursor.rowcount > 0

    # Pipeline runs
    def create_run(
        self,
        project_id: str,
        owner_id: str,
        execution_mode: str = "calibrated_simulation",
        metric_source: str = "simulated_samples",
        support_tier: str = "tier1_native",
        diagnostic_code: str | None = None,
    ) -> dict[str, Any]:
        run_id = new_id()
        now = utcnow_iso()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO pipeline_runs (id, project_id, owner_id, status, stage, execution_mode, metric_source, support_tier, diagnostic_code, created_at, updated_at) "
                "VALUES (?, ?, ?, 'queued', 'queued', ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    project_id,
                    owner_id,
                    execution_mode,
                    metric_source,
                    support_tier,
                    diagnostic_code,
                    now,
                    now,
                ),
            )
        return self.get_run(run_id, owner_id, is_admin=True)  # type: ignore[return-value]

    def list_admin_runs(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT r.*, p.name AS project_name, u.username AS owner_username
                FROM pipeline_runs r
                JOIN projects p ON p.id = r.project_id
                JOIN users u ON u.id = r.owner_id
                ORDER BY r.created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_run_mode(
        self, run_id: str, execution_mode: str, metric_source: str
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE pipeline_runs SET execution_mode = ?, metric_source = ?, updated_at = ? WHERE id = ?",
                (execution_mode, metric_source, utcnow_iso(), run_id),
            )

    def get_run(self, run_id: str, owner_id: str, *, is_admin: bool = False) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute("SELECT * FROM pipeline_runs WHERE id = ?", (run_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM pipeline_runs WHERE id = ? AND owner_id = ?",
                    (run_id, owner_id),
                ).fetchone()
        return self._dict(row)

    def list_runs(
        self, owner_id: str, *, is_admin: bool = False, limit: int = 200
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs WHERE owner_id = ? ORDER BY created_at DESC LIMIT ?",
                    (owner_id, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def set_run_pull_request(self, run_id: str, record: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE pipeline_runs SET pull_request_json = ? WHERE id = ?",
                (json.dumps(record, sort_keys=True), run_id),
            )

    def update_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        error_id: str | None = None,
        support_tier: str | None = None,
        phase1_fallback: bool | None = None,
        startup_diagnostic: str | None = None,
        diagnostic_code: str | None = None,
    ) -> None:
        sets = ["updated_at = ?"]
        values: list[Any] = [utcnow_iso()]
        if status is not None:
            sets.append("status = ?")
            values.append(status)
        if stage is not None:
            sets.append("stage = ?")
            values.append(stage)
        if error_id is not None:
            sets.append("error_id = ?")
            values.append(error_id)
        if support_tier is not None:
            sets.append("support_tier = ?")
            values.append(support_tier)
        if phase1_fallback is not None:
            sets.append("phase1_fallback = ?")
            values.append(int(phase1_fallback))
        if startup_diagnostic is not None:
            sets.append("startup_diagnostic = ?")
            values.append(startup_diagnostic)
        if diagnostic_code is not None:
            sets.append("diagnostic_code = ?")
            values.append(diagnostic_code)
        values.append(run_id)
        with self.connection() as conn:
            conn.execute(f"UPDATE pipeline_runs SET {', '.join(sets)} WHERE id = ?", values)

    # Artifacts
    def add_artifact(
        self,
        run_id: str,
        owner_id: str,
        name: str,
        content: str,
        sha256: str,
        media_type: str,
        path: str = "",
        validator_status: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        artifact_id = new_id()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO artifacts (id, run_id, owner_id, name, path, content, sha256, media_type, validator_status_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    artifact_id,
                    run_id,
                    owner_id,
                    name,
                    path,
                    content,
                    sha256,
                    media_type,
                    json.dumps(validator_status or {}, sort_keys=True),
                    utcnow_iso(),
                ),
            )
        return self.get_artifact(artifact_id, owner_id, is_admin=True)  # type: ignore[return-value]

    def get_artifact(
        self, artifact_id: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM artifacts WHERE id = ? AND owner_id = ?",
                    (artifact_id, owner_id),
                ).fetchone()
        return self._dict(row)

    def list_artifacts(
        self, run_id: str, owner_id: str, *, is_admin: bool = False
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at", (run_id,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM artifacts WHERE run_id = ? AND owner_id = ? ORDER BY created_at",
                    (run_id, owner_id),
                ).fetchall()
        return [dict(row) for row in rows]

    # Gate evidence
    def add_gate_evidence(
        self,
        project_id: str,
        owner_id: str,
        gate: str,
        content: str,
        sha256: str,
        execution_mode: str,
        metric_source: str,
        path: str = "",
    ) -> dict[str, Any]:
        evidence_id = new_id()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO gate_evidence (id, project_id, owner_id, gate, path, content, sha256, execution_mode, metric_source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    evidence_id,
                    project_id,
                    owner_id,
                    gate,
                    path,
                    content,
                    sha256,
                    execution_mode,
                    metric_source,
                    utcnow_iso(),
                ),
            )
        return self.get_gate_evidence(project_id, gate, owner_id, is_admin=True)  # type: ignore[return-value]

    def get_gate_evidence(
        self, project_id: str, gate: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute(
                    "SELECT * FROM gate_evidence WHERE project_id = ? AND gate = ? ORDER BY created_at DESC LIMIT 1",
                    (project_id, gate.upper()),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM gate_evidence WHERE project_id = ? AND gate = ? AND owner_id = ? ORDER BY created_at DESC LIMIT 1",
                    (project_id, gate.upper(), owner_id),
                ).fetchone()
        return self._dict(row)

    # Chat
    def create_chat_session(
        self, project_id: str, owner_id: str, provider: str
    ) -> dict[str, Any]:
        session_id = new_id()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO chat_sessions (id, project_id, owner_id, provider, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, project_id, owner_id, provider, utcnow_iso()),
            )
        return self.get_chat_session(session_id, owner_id, is_admin=True)  # type: ignore[return-value]

    def get_chat_session(
        self, session_id: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute(
                    "SELECT * FROM chat_sessions WHERE id = ?", (session_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM chat_sessions WHERE id = ? AND owner_id = ?",
                    (session_id, owner_id),
                ).fetchone()
        return self._dict(row)

    def add_chat_message(
        self, session_id: str, owner_id: str, role: str, content: str
    ) -> dict[str, Any]:
        message_id = new_id()
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO chat_messages (id, session_id, owner_id, role, content, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, session_id, owner_id, role, content, utcnow_iso()),
            )
            row = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (message_id,)).fetchone()
        return dict(row)  # type: ignore[arg-type]

    def list_chat_messages(self, session_id: str, owner_id: str, *, is_admin: bool = False) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at",
                    (session_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM chat_messages WHERE session_id = ? AND owner_id = ? ORDER BY created_at",
                    (session_id, owner_id),
                ).fetchall()
        return [dict(row) for row in rows]

    # Audit
    def log_audit(self, actor_id: str | None, action: str, target: str, ip: str | None) -> None:
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO audit_events (id, actor_id, action, target, ip, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), actor_id, action, target, ip, utcnow_iso()),
            )

    def list_audit(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT a.*, u.username AS actor_username
                FROM audit_events a LEFT JOIN users u ON u.id = a.actor_id
                ORDER BY a.created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_pipeline_event(
        self,
        run_id: str,
        owner_id: str,
        stage: str,
        status: str,
        detail: str,
        execution_mode: str,
        metric_source: str,
    ) -> dict[str, Any]:
        with self.connection() as conn:
            cursor = conn.execute(
                "INSERT INTO pipeline_events (run_id, owner_id, stage, status, detail, execution_mode, metric_source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    owner_id,
                    stage,
                    status,
                    detail,
                    execution_mode,
                    metric_source,
                    utcnow_iso(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM pipeline_events WHERE event_id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        return dict(row)  # type: ignore[arg-type]

    def list_pipeline_events(
        self,
        run_id: str,
        owner_id: str,
        *,
        after_event_id: int = 0,
        is_admin: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if is_admin:
                rows = conn.execute(
                    "SELECT * FROM pipeline_events WHERE run_id = ? AND event_id > ? ORDER BY event_id LIMIT ?",
                    (run_id, after_event_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pipeline_events WHERE run_id = ? AND owner_id = ? AND event_id > ? ORDER BY event_id LIMIT ?",
                    (run_id, owner_id, after_event_id, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def save_route_report(
        self,
        run_id: str,
        owner_id: str,
        routes: list[dict[str, Any]],
        calibration: dict[str, Any],
        execution_mode: str,
        metric_source: str,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO route_reports (run_id, owner_id, routes_json, calibration_json, execution_mode, metric_source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(run_id) DO UPDATE SET routes_json = excluded.routes_json, "
                "calibration_json = excluded.calibration_json, execution_mode = excluded.execution_mode, "
                "metric_source = excluded.metric_source, created_at = excluded.created_at",
                (
                    run_id,
                    owner_id,
                    json.dumps(routes, sort_keys=True),
                    json.dumps(calibration, sort_keys=True),
                    execution_mode,
                    metric_source,
                    utcnow_iso(),
                ),
            )

    def get_route_report(
        self, run_id: str, owner_id: str, *, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            if is_admin:
                row = conn.execute(
                    "SELECT * FROM route_reports WHERE run_id = ?", (run_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM route_reports WHERE run_id = ? AND owner_id = ?",
                    (run_id, owner_id),
                ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["routes"] = json.loads(result.pop("routes_json"))
        result["calibration"] = json.loads(result.pop("calibration_json"))
        return result
