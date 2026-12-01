"""
Session persistence for PettyCash Pro.

Set DATABASE_URL to use PostgreSQL in production. Without it, local
development falls back to the existing SQLite database.
"""

import atexit
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import List, Optional

try:
    from pathlib import Path
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(dotenv_path=_env_path, override=False)
except ImportError:
    pass

try:
    from backend.migration_runner import apply_migrations
except ImportError:
    from migration_runner import apply_migrations

DATABASE_URL = os.getenv("DATABASE_URL")
DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "sessions.db",
)

if DATABASE_URL:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "DATABASE_URL is set, but psycopg is not installed. "
            "Install the backend requirements."
        ) from exc

_POOL = None


def get_pool():
    global _POOL
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING"):
        return None
    if DATABASE_URL and _POOL is None:
        try:
            from psycopg_pool import ConnectionPool
            _POOL = ConnectionPool(
                DATABASE_URL,
                min_size=2,
                max_size=12,
                timeout=10.0,
                max_idle=300.0,
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
                open=True,
            )
        except Exception:
            _POOL = None
    return _POOL


def close_pool():
    global _POOL
    if _POOL is not None:
        try:
            _POOL.close()
        except Exception:
            pass
        _POOL = None


atexit.register(close_pool)


@contextmanager
def get_connection():
    if DATABASE_URL:
        pool = get_pool()
        if pool is not None:
            with pool.connection() as conn:
                yield conn
            return
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row, prepare_threshold=None)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _placeholder() -> str:
    return "%s" if DATABASE_URL else "?"


def init_db():
    """Create persistence tables and seed global projects from existing sessions."""
    data_type = "JSONB" if DATABASE_URL else "TEXT"
    with get_connection() as conn:
        apply_migrations(conn)
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS sessions (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                opening_balance REAL NOT NULL DEFAULT 0,
                start_date  TEXT NOT NULL DEFAULT '',
                end_date    TEXT NOT NULL DEFAULT '',
                tx_count   INTEGER NOT NULL DEFAULT 0,
                data       {data_type} NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS project_categories (
                name       TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS database_backups (
                id          TEXT PRIMARY KEY,
                filename    TEXT NOT NULL,
                size_bytes  BIGINT NOT NULL,
                checksum_sha256 TEXT NOT NULL,
                file_data   TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                status      TEXT NOT NULL DEFAULT 'COMPLETED'
            )
            """
        )
        try:
            if DATABASE_URL:
                conn.execute("ALTER TABLE supporting_files ADD COLUMN IF NOT EXISTS file_data TEXT")
            else:
                conn.execute("ALTER TABLE supporting_files ADD COLUMN file_data TEXT")
        except Exception:
            pass
        conn.commit()
    seed_system_roles()
    _seed_project_categories()


def seed_system_roles():
    roles = (
        ("role-admin", "Director"),
        ("role-finance", "Finance"),
        ("role-manager", "Manager"),
        ("role-employee", "Employee"),
    )
    marker = _placeholder()
    with get_connection() as conn:
        for role_id, name in roles:
            conn.execute(
                f"""
                INSERT INTO roles (id, name, created_at)
                VALUES ({marker}, {marker}, {marker})
                ON CONFLICT (id) DO NOTHING
                """,
                (role_id, name, now_iso()),
            )
        conn.execute(
            f"""
            INSERT INTO categories (id, name, is_active, created_at, updated_at)
            VALUES ({marker}, {marker}, {marker}, {marker}, {marker})
            ON CONFLICT (id) DO NOTHING
            """,
            ("system-request-category", "__request_category__", 1, now_iso(), now_iso()),
        )
        conn.execute(
            f"""
            INSERT INTO cash_accounts
                (id, name, currency, opening_balance, minimum_balance, is_active, created_at, updated_at)
            VALUES ({marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker})
            ON CONFLICT (id) DO NOTHING
            """,
            (
                "system-main-cash",
                "Main Petty Cash",
                "INR",
                "0.00",
                "0.00",
                1,
                now_iso(),
                now_iso(),
            ),
        )
        conn.execute(
            f"""
            INSERT INTO cash_account_balances
                (cash_account_id, current_balance, version, updated_at)
            VALUES ({marker}, {marker}, {marker}, {marker})
            ON CONFLICT (cash_account_id) DO NOTHING
            """,
            ("system-main-cash", "0.00", 1, now_iso()),
        )
        conn.commit()


def _seed_project_categories():
    with get_connection() as conn:
        rows = conn.execute("SELECT data FROM sessions").fetchall()
        existing = {
            row["name"] for row in conn.execute(
                "SELECT name FROM project_categories"
            ).fetchall()
        }
        projects = set(existing)
        for row in rows:
            data = row["data"]
            if isinstance(data, str):
                data = json.loads(data)
            for transaction in data.get("transactions", []):
                project = str(transaction.get("project") or "").strip()
                if project:
                    projects.add(project)
        for project in projects - existing:
            marker = _placeholder()
            conn.execute(
                f"INSERT INTO project_categories (name, created_at) "
                f"VALUES ({marker}, {marker})",
                (project, now_iso()),
            )
        conn.commit()


_SESSION_LIST_CACHE = None
_SESSION_LIST_CACHE_TS = 0.0
_PROJECT_CATEGORIES_CACHE = None
_PROJECT_CATEGORIES_CACHE_TS = 0.0
_SESSION_DATA_CACHE = {}  # session_id -> (ts, data)


def invalidate_session_caches(session_id: Optional[str] = None):
    global _SESSION_LIST_CACHE, _PROJECT_CATEGORIES_CACHE, _SESSION_DATA_CACHE
    _SESSION_LIST_CACHE = None
    _PROJECT_CATEGORIES_CACHE = None
    if session_id:
        _SESSION_DATA_CACHE.pop(session_id, None)
    else:
        _SESSION_DATA_CACHE.clear()


def list_project_categories() -> List[str]:
    global _PROJECT_CATEGORIES_CACHE, _PROJECT_CATEGORIES_CACHE_TS
    is_testing = os.getenv("TESTING") == "1" or "PYTEST_CURRENT_TEST" in os.environ
    now = time.time()
    if not is_testing and _PROJECT_CATEGORIES_CACHE is not None and (now - _PROJECT_CATEGORIES_CACHE_TS < 60.0):
        return _PROJECT_CATEGORIES_CACHE

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT name FROM project_categories ORDER BY name"
        ).fetchall()
        result = [row["name"] for row in rows]
        if not is_testing:
            _PROJECT_CATEGORIES_CACHE = result
            _PROJECT_CATEGORIES_CACHE_TS = now
        return result


def add_project_category(name: str) -> str:
    global _PROJECT_CATEGORIES_CACHE
    _PROJECT_CATEGORIES_CACHE = None
    project = name.strip()
    if not project:
        return ""
    marker = _placeholder()
    with get_connection() as conn:
        existing = conn.execute(
            f"SELECT name FROM project_categories WHERE name={marker}",
            (project,),
        ).fetchone()
        if not existing:
            conn.execute(
                f"INSERT INTO project_categories (name, created_at) "
                f"VALUES ({marker}, {marker})",
                (project, now_iso()),
            )
            conn.commit()
    return project


def add_project_categories(names: List[str]):
    global _PROJECT_CATEGORIES_CACHE
    _PROJECT_CATEGORIES_CACHE = None
    for name in names:
        add_project_category(name)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_sessions(user_id: Optional[str] = None, role: Optional[str] = None) -> List[dict]:
    global _SESSION_LIST_CACHE, _SESSION_LIST_CACHE_TS
    is_testing = os.getenv("TESTING") == "1" or "PYTEST_CURRENT_TEST" in os.environ
    now = time.time()
    if not is_testing and _SESSION_LIST_CACHE is not None and (now - _SESSION_LIST_CACHE_TS < 45.0) and role in ("Finance", "Manager"):
        return _SESSION_LIST_CACHE

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, created_at, updated_at, opening_balance, "
            "start_date, end_date, tx_count, data FROM sessions "
            "ORDER BY updated_at DESC"
        ).fetchall()
        result = []
        for row in rows:
            row_dict = dict(row)
            data_raw = row_dict.pop("data", None)
            created_by = None
            if data_raw:
                try:
                    data_obj = json.loads(data_raw) if isinstance(data_raw, str) else data_raw
                    created_by = data_obj.get("created_by")
                except Exception:
                    pass
            row_dict["created_by"] = created_by
            if role == "Employee" and user_id:
                if created_by is not None and created_by != user_id:
                    continue
            result.append(row_dict)

        if not is_testing and role in ("Finance", "Manager"):
            _SESSION_LIST_CACHE = result
            _SESSION_LIST_CACHE_TS = now
        return result


def create_session(
    name: str,
    opening_balance: float,
    start_date: str,
    end_date: str,
    transactions: list,
    summary: dict,
    source_excel_base64: Optional[str] = None,
    source_excel_filename: Optional[str] = None,
    created_by: Optional[str] = None,
) -> dict:
    invalidate_session_caches()
    session_id = str(uuid.uuid4())
    ts = now_iso()
    tx_count = len(transactions)
    data_blob = {
        "transactions": transactions,
        "summary": summary,
        "source_excel_base64": source_excel_base64,
        "source_excel_filename": source_excel_filename,
        "created_by": created_by,
    }
    marker = _placeholder()

    with get_connection() as conn:
        conn.execute(
            f"""
            INSERT INTO sessions
                (id, name, created_at, updated_at, opening_balance,
                 start_date, end_date, tx_count, data)
            VALUES ({marker}, {marker}, {marker}, {marker}, {marker},
                    {marker}, {marker}, {marker}, {marker})
            """,
            (
                session_id,
                name,
                ts,
                ts,
                opening_balance,
                start_date,
                end_date,
                tx_count,
                json.dumps(data_blob),
            ),
        )
        conn.commit()
    return get_session(session_id)


def get_session(session_id: str) -> Optional[dict]:
    is_testing = os.getenv("TESTING") == "1" or "PYTEST_CURRENT_TEST" in os.environ
    now = time.time()
    if not is_testing and session_id in _SESSION_DATA_CACHE:
        cached_ts, cached_data = _SESSION_DATA_CACHE[session_id]
        if now - cached_ts < 60.0:
            return cached_data

    marker = _placeholder()
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT * FROM sessions WHERE id = {marker}", (session_id,)
        ).fetchone()
        if not row:
            return None

        data = dict(row)
        if isinstance(data["data"], str):
            data["data"] = json.loads(data["data"])
        if not is_testing:
            _SESSION_DATA_CACHE[session_id] = (now, data)
        return data


def update_session(
    session_id: str,
    opening_balance: float,
    start_date: str,
    end_date: str,
    transactions: list,
    summary: dict,
    name: Optional[str] = None,
    source_excel_base64: Optional[str] = None,
    source_excel_filename: Optional[str] = None,
) -> Optional[dict]:
    invalidate_session_caches(session_id)
    existing = get_session(session_id)
    created_by = None
    synced_fingerprints = []
    synced_entry_ids = {}
    synced_to_reports_at = None
    if existing and existing.get("data"):
        old_data = existing["data"]
        if source_excel_base64 is None:
            source_excel_base64 = old_data.get("source_excel_base64")
        if source_excel_filename is None:
            source_excel_filename = old_data.get("source_excel_filename")
        created_by = old_data.get("created_by")
        synced_fingerprints = old_data.get("synced_fingerprints") or []
        synced_entry_ids = old_data.get("synced_entry_ids") or {}
        synced_to_reports_at = old_data.get("synced_to_reports_at")

    ts = now_iso()
    tx_count = len(transactions)
    data_blob = {
        "transactions": transactions,
        "summary": summary,
        "source_excel_base64": source_excel_base64,
        "source_excel_filename": source_excel_filename,
        "created_by": created_by,
        "synced_fingerprints": synced_fingerprints,
        "synced_entry_ids": synced_entry_ids,
        "synced_to_reports_at": synced_to_reports_at,
    }
    marker = _placeholder()
    values = [
        ts,
        opening_balance,
        start_date,
        end_date,
        tx_count,
        json.dumps(data_blob),
    ]

    if name is not None:
        query = (
            f"UPDATE sessions SET updated_at={marker}, "
            f"opening_balance={marker}, start_date={marker}, end_date={marker}, "
            f"tx_count={marker}, data={marker}, name={marker} "
            f"WHERE id={marker}"
        )
        values.extend([name, session_id])
    else:
        query = (
            f"UPDATE sessions SET updated_at={marker}, "
            f"opening_balance={marker}, start_date={marker}, end_date={marker}, "
            f"tx_count={marker}, data={marker} WHERE id={marker}"
        )
        values.append(session_id)

    with get_connection() as conn:
        conn.execute(query, values)
        conn.commit()
    return get_session(session_id)


def rename_session(session_id: str, new_name: str) -> Optional[dict]:
    invalidate_session_caches(session_id)
    marker = _placeholder()
    with get_connection() as conn:
        conn.execute(
            f"UPDATE sessions SET name={marker}, updated_at={marker} "
            f"WHERE id={marker}",
            (new_name, now_iso(), session_id),
        )
        conn.commit()
    return get_session(session_id)


def delete_session(session_id: str) -> bool:
    invalidate_session_caches(session_id)
    marker = _placeholder()
    with get_connection() as conn:
        cur = conn.execute(
            f"DELETE FROM sessions WHERE id={marker}", (session_id,)
        )
        conn.commit()
        return cur.rowcount > 0
