"""SQLite database initialization and simple SQL helper functions for CloudGuard."""

import os
import sqlite3
from datetime import datetime, timezone

DEFAULT_DB_PATH = os.environ.get("DATABASE_PATH", "data/cloudguard.db")


def utc_now_iso():
    """Return current UTC timestamp in ISO-8601 format without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path=None):
    """Open a configured SQLite connection with foreign keys and lock timeout."""
    path = db_path or os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def init_db(db_path=None):
    """Create database tables if they do not already exist."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS monitors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                expected_status INTEGER NOT NULL DEFAULT 200,
                enabled INTEGER NOT NULL DEFAULT 1,
                is_demo INTEGER NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                last_status TEXT NOT NULL DEFAULT 'PENDING',
                last_status_code INTEGER,
                last_response_time_ms REAL,
                last_error TEXT,
                last_checked_at TEXT,
                check_requested INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS check_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                monitor_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                status_code INTEGER,
                response_time_ms REAL NOT NULL,
                error_message TEXT,
                checked_at TEXT NOT NULL,
                FOREIGN KEY (monitor_id) REFERENCES monitors(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                monitor_id INTEGER NOT NULL,
                monitor_name TEXT NOT NULL,
                failure_reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                started_at TEXT NOT NULL,
                resolved_at TEXT,
                duration_seconds INTEGER,
                alert_sent INTEGER NOT NULL DEFAULT 0,
                resolved_alert_sent INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (monitor_id) REFERENCES monitors(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alert_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id INTEGER,
                monitor_name TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                delivery_mode TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE SET NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def seed_demo_data(db_path=None):
    """Insert clearly labelled demonstration records when running in Public Demo Mode."""
    conn = get_connection(db_path)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM monitors").fetchone()[0]
        if existing > 0:
            return
        now = utc_now_iso()
        demo_monitors = [
            ("[DEMO] CloudGuard Public Health", "https://example.com/health", 200, 1, 1, 0, "UP", 200, 118.4, None, now),
            ("[DEMO] Payment Gateway API", "https://api.example.com/status", 200, 1, 1, 0, "UP", 200, 245.2, None, now),
            ("[DEMO] Orders Service (Simulated Outage)", "https://orders.example.com/ping", 200, 1, 1, 2, "DOWN", 503, 512.0, "HTTP 503 Service Unavailable", now),
            ("[DEMO] Legacy Webhook (Paused)", "https://hooks.example.com/v1", 200, 0, 1, 0, "PENDING", None, None, None, None),
        ]
        monitor_ids = []
        for item in demo_monitors:
            cur = conn.execute(
                """
                INSERT INTO monitors (
                    name, url, expected_status, enabled, is_demo,
                    consecutive_failures, last_status, last_status_code,
                    last_response_time_ms, last_error, last_checked_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                item + (now,),
            )
            monitor_ids.append(cur.lastrowid)

        sample_checks = [
            (monitor_ids[0], "UP", 200, 112.0, None, "2026-12-14T11:50:00+00:00"),
            (monitor_ids[0], "UP", 200, 121.5, None, "2026-12-14T11:55:00+00:00"),
            (monitor_ids[0], "UP", 200, 118.4, None, now),
            (monitor_ids[1], "UP", 200, 230.1, None, "2026-12-14T11:50:00+00:00"),
            (monitor_ids[1], "DOWN", 500, 410.0, "HTTP 500 Internal Server Error", "2026-12-14T11:52:00+00:00"),
            (monitor_ids[1], "DOWN", 500, 425.0, "HTTP 500 Internal Server Error", "2026-12-14T11:53:00+00:00"),
            (monitor_ids[1], "UP", 200, 245.2, None, now),
            (monitor_ids[2], "DOWN", 503, 505.0, "HTTP 503 Service Unavailable", "2026-12-14T11:54:00+00:00"),
            (monitor_ids[2], "DOWN", 503, 512.0, "HTTP 503 Service Unavailable", now),
        ]
        conn.executemany(
            """
            INSERT INTO check_history (monitor_id, status, status_code, response_time_ms, error_message, checked_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            sample_checks,
        )

        cur1 = conn.execute(
            """
            INSERT INTO incidents (monitor_id, monitor_name, failure_reason, status, started_at, resolved_at, duration_seconds, alert_sent, resolved_alert_sent)
            VALUES (?, ?, ?, 'RESOLVED', '2026-12-14T11:53:00+00:00', ?, 240, 1, 1)
            """,
            (monitor_ids[1], "[DEMO] Payment Gateway API", "HTTP 500 Internal Server Error", now),
        )
        cur2 = conn.execute(
            """
            INSERT INTO incidents (monitor_id, monitor_name, failure_reason, status, started_at, alert_sent)
            VALUES (?, ?, ?, 'OPEN', ?, 1)
            """,
            (monitor_ids[2], "[DEMO] Orders Service (Simulated Outage)", "HTTP 503 Service Unavailable", now),
        )
        conn.executemany(
            """
            INSERT INTO alert_logs (incident_id, monitor_name, alert_type, delivery_mode, message, created_at)
            VALUES (?, ?, ?, 'LOCAL_RECORD', ?, ?)
            """,
            [
                (cur1.lastrowid, "[DEMO] Payment Gateway API", "INCIDENT_RESOLVED", "Demo incident resolved after recovery.", now),
                (cur2.lastrowid, "[DEMO] Orders Service (Simulated Outage)", "INCIDENT_OPEN", "Demo incident opened after 2 consecutive failures.", now),
            ],
        )
        conn.commit()
    finally:
        conn.close()


def rows_to_dicts(rows):
    """Convert sqlite3.Row objects into plain Python dictionaries."""
    return [dict(row) for row in rows]
