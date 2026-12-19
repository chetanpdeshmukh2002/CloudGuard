"""Background monitoring worker, safe URL validation, incident engine, and alerts."""

import ipaddress
import os
import smtplib
import socket
import time
from datetime import datetime
from email.message import EmailMessage
from urllib.parse import urlparse

import requests

from database import get_connection, init_db, utc_now_iso


def get_config():
    """Read monitoring configuration from environment variables."""
    return {
        "check_interval": int(os.environ.get("CHECK_INTERVAL_SECONDS", "60")),
        "timeout": int(os.environ.get("REQUEST_TIMEOUT_SECONDS", "5")),
        "max_response_bytes": int(os.environ.get("MAX_RESPONSE_BYTES", "1048576")),
        "allow_test_server": os.environ.get("ALLOW_TEST_SERVER", "false").lower() == "true",
        "test_server_url": os.environ.get("TEST_SERVER_URL", "http://test-server:5001").rstrip("/"),
    }


def is_allowed_test_url(url, cfg=None):
    """Return True only when the URL matches the explicitly configured local test server."""
    cfg = cfg or get_config()
    if not cfg["allow_test_server"] or not cfg["test_server_url"]:
        return False
    parsed_target = urlparse(url)
    parsed_allowed = urlparse(cfg["test_server_url"])
    return (
        parsed_target.scheme == parsed_allowed.scheme
        and parsed_target.netloc.lower() == parsed_allowed.netloc.lower()
    )


def validate_monitor_url(url, cfg=None):
    """Validate HTTP/HTTPS URL and block private, loopback, and metadata IPs (SSRF guard)."""
    cfg = cfg or get_config()
    if not url or not isinstance(url, str):
        return False, "URL is required."

    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False, "Only http:// and https:// URLs are allowed."
    if not parsed.hostname:
        return False, "URL must include a valid hostname."
    if parsed.username or parsed.password:
        return False, "URLs with embedded credentials are not allowed."

    if is_allowed_test_url(url, cfg):
        return True, url

    hostname = parsed.hostname.lower()
    if hostname in ("localhost", "metadata.google.internal"):
        return False, "Localhost and internal metadata hostnames are blocked."

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f"Could not resolve hostname '{hostname}'."

    if not addr_info:
        return False, f"No IP addresses found for '{hostname}'."

    for entry in addr_info:
        ip_str = entry[4][0].split("%")[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return False, f"Destination IP {ip_str} is in a restricted network range."

    return True, url


def send_alert_notification(conn, incident_id, monitor_name, alert_type, message):
    """Send an optional SMTP email alert, or store a clearly labelled local alert record."""
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_from = os.environ.get("SMTP_FROM", "").strip()
    alert_to = os.environ.get("ALERT_TO", "").strip()
    now = utc_now_iso()

    if not smtp_host or not smtp_from or not alert_to:
        conn.execute(
            """
            INSERT INTO alert_logs (incident_id, monitor_name, alert_type, delivery_mode, message, created_at)
            VALUES (?, ?, ?, 'LOCAL_RECORD', ?, ?)
            """,
            (incident_id, monitor_name, alert_type, message, now),
        )
        return "LOCAL_RECORD"

    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USERNAME", "").strip()
    smtp_pass = os.environ.get("SMTP_PASSWORD", "").strip()
    use_tls = os.environ.get("SMTP_USE_TLS", "true").lower() == "true"

    email_msg = EmailMessage()
    email_msg["Subject"] = f"[CloudGuard] {alert_type}: {monitor_name}"
    email_msg["From"] = smtp_from
    email_msg["To"] = alert_to
    email_msg.set_content(message)

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if smtp_user and smtp_pass:
                server.login(smtp_user, smtp_pass)
            server.send_message(email_msg)
        delivery_mode = "SMTP_SENT"
    except Exception as exc:
        delivery_mode = "SMTP_FAILED"
        message = f"{message} (SMTP error: {exc})"

    conn.execute(
        """
        INSERT INTO alert_logs (incident_id, monitor_name, alert_type, delivery_mode, message, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (incident_id, monitor_name, alert_type, delivery_mode, message, now),
    )
    return delivery_mode


def perform_http_check(url, expected_status, cfg=None):
    """Execute one safe HTTP GET check and return status, code, latency, and error."""
    cfg = cfg or get_config()
    valid, result = validate_monitor_url(url, cfg)
    if not valid:
        return "DOWN", None, 0.0, f"Blocked destination: {result}"

    start = time.perf_counter()
    req_proxies = {"http": None, "https": None} if is_allowed_test_url(result, cfg) else None
    try:
        response = requests.get(
            result,
            timeout=cfg["timeout"],
            allow_redirects=False,
            verify=True,
            stream=True,
            proxies=req_proxies,
            headers={"User-Agent": "CloudGuard-Monitor/1.0"},
        )
        # Read only up to the configured response size limit.
        total_bytes = 0
        for chunk in response.iter_content(chunk_size=8192):
            total_bytes += len(chunk)
            if total_bytes > cfg["max_response_bytes"]:
                break
        response.close()

        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        if response.status_code == expected_status:
            return "UP", response.status_code, elapsed_ms, None
        return "DOWN", response.status_code, elapsed_ms, f"Expected HTTP {expected_status}, got HTTP {response.status_code}"
    except requests.Timeout:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return "DOWN", None, elapsed_ms, f"Request timed out after {cfg['timeout']}s"
    except requests.RequestException as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return "DOWN", None, elapsed_ms, f"Connection error: {exc}"


def process_monitor_check(monitor_row, db_path=None, cfg=None):
    """Run a check for one monitor, save history, and update incident state."""
    status, status_code, response_time_ms, error_message = perform_http_check(
        monitor_row["url"], monitor_row["expected_status"], cfg=cfg
    )
    now = utc_now_iso()
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO check_history (monitor_id, status, status_code, response_time_ms, error_message, checked_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (monitor_row["id"], status, status_code, response_time_ms, error_message, now),
        )

        if status == "UP":
            new_failures = 0
            open_incident = conn.execute(
                "SELECT id, started_at, resolved_alert_sent FROM incidents WHERE monitor_id = ? AND status = 'OPEN'",
                (monitor_row["id"],),
            ).fetchone()
            if open_incident:
                started_dt = datetime.fromisoformat(open_incident["started_at"])
                resolved_dt = datetime.fromisoformat(now)
                duration_seconds = max(0, int((resolved_dt - started_dt).total_seconds()))
                conn.execute(
                    """
                    UPDATE incidents
                    SET status = 'RESOLVED', resolved_at = ?, duration_seconds = ?, resolved_alert_sent = 1
                    WHERE id = ?
                    """,
                    (now, duration_seconds, open_incident["id"]),
                )
                if not open_incident["resolved_alert_sent"]:
                    send_alert_notification(
                        conn,
                        open_incident["id"],
                        monitor_row["name"],
                        "INCIDENT_RESOLVED",
                        f"Service '{monitor_row['name']}' recovered at {now}. Downtime duration: {duration_seconds}s.",
                    )
        else:
            new_failures = monitor_row["consecutive_failures"] + 1
            if new_failures >= 2:
                existing_open = conn.execute(
                    "SELECT id FROM incidents WHERE monitor_id = ? AND status = 'OPEN'",
                    (monitor_row["id"],),
                ).fetchone()
                if not existing_open:
                    reason = error_message or "Service failed consecutive health checks"
                    cur = conn.execute(
                        """
                        INSERT INTO incidents (monitor_id, monitor_name, failure_reason, status, started_at, alert_sent)
                        VALUES (?, ?, ?, 'OPEN', ?, 1)
                        """,
                        (monitor_row["id"], monitor_row["name"], reason, now),
                    )
                    send_alert_notification(
                        conn,
                        cur.lastrowid,
                        monitor_row["name"],
                        "INCIDENT_OPEN",
                        f"Service '{monitor_row['name']}' failed 2 consecutive checks at {now}. Reason: {reason}",
                    )

        conn.execute(
            """
            UPDATE monitors
            SET consecutive_failures = ?, last_status = ?, last_status_code = ?,
                last_response_time_ms = ?, last_error = ?, last_checked_at = ?, check_requested = 0
            WHERE id = ?
            """,
            (new_failures, status, status_code, response_time_ms, error_message, now, monitor_row["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return status, status_code, response_time_ms, error_message


def run_worker_cycle(only_requested=False, db_path=None):
    """Fetch enabled monitors (all or manually requested) and execute their checks."""
    conn = get_connection(db_path)
    try:
        if only_requested:
            monitors = conn.execute(
                "SELECT * FROM monitors WHERE enabled = 1 AND is_demo = 0 AND check_requested = 1"
            ).fetchall()
        else:
            monitors = conn.execute(
                "SELECT * FROM monitors WHERE enabled = 1 AND is_demo = 0"
            ).fetchall()
    finally:
        conn.close()

    for monitor in monitors:
        process_monitor_check(monitor, db_path=db_path)


def run_worker_forever(db_path=None):
    """Single monitoring worker loop: checks every 60s and services manual Check Now quickly."""
    init_db(db_path)
    interval = get_config()["check_interval"]
    last_full_run = 0.0
    print(f"[CloudGuard Worker] Started. Scheduled check interval: {interval}s")

    while True:
        try:
            now_mono = time.monotonic()
            if now_mono - last_full_run >= interval:
                run_worker_cycle(only_requested=False, db_path=db_path)
                last_full_run = time.monotonic()
            else:
                run_worker_cycle(only_requested=True, db_path=db_path)
        except Exception as exc:
            print(f"[CloudGuard Worker] Error during check cycle: {exc}")
        time.sleep(2)


if __name__ == "__main__":
    run_worker_forever()
