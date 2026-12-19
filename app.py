"""CloudGuard — Cloud Monitoring & Incident Management Platform (Flask Web & REST API)."""

import csv
import io
import os
import secrets
from functools import wraps

import psutil
import requests
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_connection, init_db, rows_to_dicts, seed_demo_data, utc_now_iso
from monitor import validate_monitor_url


def load_local_env(filepath=".env"):
    """Load key=value pairs from .env if present without overwriting existing env vars."""
    if not os.path.exists(filepath):
        return
    with open(filepath, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


load_local_env()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Protect HTML forms and AJAX requests against Cross-Site Request Forgery.
csrf = CSRFProtect(app)

# Cache hashed admin password per raw value to avoid re-hashing on every login.
_CACHED_ADMIN_HASH = {"raw": None, "hash": None}


def is_demo_mode():
    """Return True when Public Portfolio Demo Mode is active."""
    return os.environ.get("DEMO_MODE", "false").lower() == "true"


def is_admin_logged_in():
    """Return True when the current session belongs to the authenticated admin."""
    return bool(session.get("admin_logged_in"))


def verify_admin_credentials(username, password):
    """Verify administrator username and password against environment configuration."""
    expected_user = os.environ.get("ADMIN_USERNAME", "admin")
    if username != expected_user:
        return False

    env_hash = os.environ.get("ADMIN_PASSWORD_HASH", "").strip()
    if env_hash:
        return check_password_hash(env_hash, password)

    raw_password = os.environ.get("ADMIN_PASSWORD", "")
    if not raw_password:
        return False

    if _CACHED_ADMIN_HASH["raw"] != raw_password:
        _CACHED_ADMIN_HASH["raw"] = raw_password
        _CACHED_ADMIN_HASH["hash"] = generate_password_hash(raw_password)
    return check_password_hash(_CACHED_ADMIN_HASH["hash"], password)


def require_page_access(view_func):
    """Allow read access in Demo Mode; otherwise require authenticated admin login."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if is_demo_mode() or is_admin_logged_in():
            return view_func(*args, **kwargs)
        return redirect(url_for("login_page"))
    return wrapper


def require_api_read(view_func):
    """Allow GET APIs in Demo Mode; otherwise require authenticated admin session."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if is_demo_mode() or is_admin_logged_in():
            return view_func(*args, **kwargs)
        return jsonify({"error": "Authentication required."}), 401
    return wrapper


def require_admin_write(view_func):
    """Block all mutations in Demo Mode and require admin session in Full Local Mode."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if is_demo_mode():
            return jsonify({"error": "Action disabled in Public Portfolio Demo Mode."}), 403
        if not is_admin_logged_in():
            return jsonify({"error": "Administrator authentication required."}), 401
        return view_func(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_global_context():
    """Make mode and authentication flags available to all Jinja2 templates."""
    return {
        "demo_mode": is_demo_mode(),
        "admin_logged_in": is_admin_logged_in(),
        "allow_test_server": os.environ.get("ALLOW_TEST_SERVER", "false").lower() == "true",
        "test_server_url": os.environ.get("TEST_SERVER_URL", "http://test-server:5001").rstrip("/"),
    }


def ensure_database_ready():
    """Initialize SQLite tables and seed clearly labelled demo records when in Demo Mode."""
    init_db()
    if is_demo_mode():
        seed_demo_data()


ensure_database_ready()


def get_dashboard_summary(conn):
    """Compute dashboard KPIs, uptime percentage, and recent records from SQLite."""
    monitors = rows_to_dicts(conn.execute("SELECT * FROM monitors ORDER BY id DESC").fetchall())
    total_monitors = len(monitors)
    online_count = sum(1 for m in monitors if m["last_status"] == "UP")
    offline_count = sum(1 for m in monitors if m["last_status"] == "DOWN")
    pending_count = sum(1 for m in monitors if m["last_status"] == "PENDING")

    active_incidents = conn.execute(
        "SELECT COUNT(*) FROM incidents WHERE status = 'OPEN'"
    ).fetchone()[0]

    stats_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_checks,
            SUM(CASE WHEN status = 'UP' THEN 1 ELSE 0 END) AS up_checks,
            AVG(response_time_ms) AS avg_ms
        FROM check_history
        """
    ).fetchone()

    total_checks = stats_row["total_checks"] or 0
    up_checks = stats_row["up_checks"] or 0
    avg_response_ms = round(stats_row["avg_ms"], 1) if stats_row["avg_ms"] is not None else None
    uptime_percent = round((up_checks / total_checks) * 100, 2) if total_checks > 0 else None

    recent_checks = rows_to_dicts(
        conn.execute(
            """
            SELECT ch.*, m.name AS monitor_name
            FROM check_history ch
            JOIN monitors m ON m.id = ch.monitor_id
            ORDER BY ch.id DESC
            LIMIT 25
            """
        ).fetchall()
    )
    recent_incidents = rows_to_dicts(
        conn.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT 10").fetchall()
    )
    return {
        "monitors": monitors,
        "total_monitors": total_monitors,
        "online_count": online_count,
        "offline_count": offline_count,
        "pending_count": pending_count,
        "active_incidents": active_incidents,
        "total_checks": total_checks,
        "up_checks": up_checks,
        "down_checks": total_checks - up_checks,
        "avg_response_ms": avg_response_ms,
        "uptime_percent": uptime_percent,
        "recent_checks": recent_checks,
        "recent_incidents": recent_incidents,
    }


def validate_monitor_payload(data):
    """Validate JSON payload for creating or updating a monitor."""
    if not isinstance(data, dict):
        return None, "Invalid JSON payload."
    name = str(data.get("name", "")).strip()
    url = str(data.get("url", "")).strip()
    if not name or len(name) > 80:
        return None, "Monitor name must be between 1 and 80 characters."

    valid_url, url_result = validate_monitor_url(url)
    if not valid_url:
        return None, url_result

    try:
        expected_status = int(data.get("expected_status", 200))
    except (TypeError, ValueError):
        return None, "Expected HTTP status must be a number."
    if expected_status < 100 or expected_status > 599:
        return None, "Expected HTTP status must be between 100 and 599."

    enabled = 1 if bool(data.get("enabled", True)) else 0
    return {
        "name": name,
        "url": url_result,
        "expected_status": expected_status,
        "enabled": enabled,
    }, None


# ---------------------------------------------------------------------------
# Authentication & Web Page Routes
# ---------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login_page():
    """Render administrator login page and authenticate session."""
    if is_demo_mode():
        return redirect(url_for("dashboard_page"))
    if is_admin_logged_in():
        return redirect(url_for("dashboard_page"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not os.environ.get("ADMIN_PASSWORD") and not os.environ.get("ADMIN_PASSWORD_HASH"):
            flash("ADMIN_PASSWORD is not configured in the environment.", "danger")
        elif verify_admin_credentials(username, password):
            session.clear()
            session["admin_logged_in"] = True
            session["admin_user"] = username
            return redirect(url_for("dashboard_page"))
        else:
            flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout_action():
    """Clear administrator session."""
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/", methods=["GET"])
@require_page_access
def dashboard_page():
    """Render the main CloudGuard monitoring dashboard."""
    conn = get_connection()
    try:
        summary = get_dashboard_summary(conn)
    finally:
        conn.close()
    return render_template("dashboard.html", summary=summary)


@app.route("/monitors", methods=["GET"])
@require_page_access
def monitors_page():
    """Render the monitors management view."""
    conn = get_connection()
    try:
        monitors = rows_to_dicts(conn.execute("SELECT * FROM monitors ORDER BY id DESC").fetchall())
    finally:
        conn.close()
    return render_template("monitors.html", monitors=monitors)


@app.route("/incidents", methods=["GET"])
@require_page_access
def incidents_page():
    """Render incidents and alert delivery records."""
    conn = get_connection()
    try:
        incidents = rows_to_dicts(conn.execute("SELECT * FROM incidents ORDER BY id DESC").fetchall())
        alerts = rows_to_dicts(conn.execute("SELECT * FROM alert_logs ORDER BY id DESC LIMIT 30").fetchall())
    finally:
        conn.close()
    return render_template("incidents.html", incidents=incidents, alerts=alerts)


@app.route("/system", methods=["GET"])
@require_page_access
def system_page():
    """Render application runtime system health metrics."""
    return render_template("system.html")


@app.route("/test-lab", methods=["GET"])
@require_page_access
def test_lab_page():
    """Render controlled Test Server controls (or safe walkthrough in Demo Mode)."""
    return render_template("test_lab.html")


@app.route("/docs", methods=["GET"])
def api_docs_page():
    """Render Swagger UI API documentation page."""
    return render_template("api_docs.html")


@app.route("/openapi.yaml", methods=["GET"])
def openapi_spec():
    """Serve the OpenAPI YAML specification file."""
    return send_from_directory(os.path.dirname(os.path.abspath(__file__)), "openapi.yaml")


# ---------------------------------------------------------------------------
# REST API Endpoints
# ---------------------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health_check():
    """Public health check endpoint for Docker and cloud hosting."""
    return jsonify({
        "status": "ok",
        "service": "CloudGuard",
        "mode": "demo" if is_demo_mode() else "local",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/api/monitors", methods=["GET"])
@require_api_read
def api_get_monitors():
    """Return all registered monitors."""
    conn = get_connection()
    try:
        monitors = rows_to_dicts(conn.execute("SELECT * FROM monitors ORDER BY id DESC").fetchall())
    finally:
        conn.close()
    return jsonify({"monitors": monitors}), 200


@app.route("/api/monitors", methods=["POST"])
@require_admin_write
def api_create_monitor():
    """Create a new website or API monitor after URL and limit validation."""
    cleaned, err = validate_monitor_payload(request.get_json(silent=True))
    if err:
        return jsonify({"error": err}), 400

    max_monitors = int(os.environ.get("MAX_MONITORS", "25"))
    conn = get_connection()
    try:
        count = conn.execute("SELECT COUNT(*) FROM monitors").fetchone()[0]
        if count >= max_monitors:
            return jsonify({"error": f"Monitor limit reached ({max_monitors})."}), 400

        cur = conn.execute(
            """
            INSERT INTO monitors (name, url, expected_status, enabled, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cleaned["name"], cleaned["url"], cleaned["expected_status"], cleaned["enabled"], utc_now_iso()),
        )
        conn.commit()
        created = dict(conn.execute("SELECT * FROM monitors WHERE id = ?", (cur.lastrowid,)).fetchone())
    finally:
        conn.close()
    return jsonify({"monitor": created}), 201


@app.route("/api/monitors/<int:monitor_id>", methods=["PUT"])
@require_admin_write
def api_update_monitor(monitor_id):
    """Update an existing monitor's details."""
    cleaned, err = validate_monitor_payload(request.get_json(silent=True))
    if err:
        return jsonify({"error": err}), 400

    conn = get_connection()
    try:
        existing = conn.execute("SELECT id FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Monitor not found."}), 404
        conn.execute(
            """
            UPDATE monitors
            SET name = ?, url = ?, expected_status = ?, enabled = ?
            WHERE id = ?
            """,
            (cleaned["name"], cleaned["url"], cleaned["expected_status"], cleaned["enabled"], monitor_id),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone())
    finally:
        conn.close()
    return jsonify({"monitor": updated}), 200


@app.route("/api/monitors/<int:monitor_id>", methods=["DELETE"])
@require_admin_write
def api_delete_monitor(monitor_id):
    """Delete a monitor and its cascading history and incidents."""
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM monitors WHERE id = ?", (monitor_id,))
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Monitor not found."}), 404
    finally:
        conn.close()
    return jsonify({"message": "Monitor deleted."}), 200


@app.route("/api/monitors/<int:monitor_id>/toggle", methods=["POST"])
@require_admin_write
def api_toggle_monitor(monitor_id):
    """Pause or resume monitoring for a specific monitor."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT enabled FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
        if not row:
            return jsonify({"error": "Monitor not found."}), 404
        new_enabled = 0 if row["enabled"] else 1
        conn.execute("UPDATE monitors SET enabled = ? WHERE id = ?", (new_enabled, monitor_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"enabled": bool(new_enabled)}), 200


@app.route("/api/monitors/<int:monitor_id>/check", methods=["POST"])
@require_admin_write
def api_check_monitor_now(monitor_id):
    """Request the single monitoring worker to perform an early check."""
    cooldown = int(os.environ.get("MIN_MANUAL_CHECK_COOLDOWN_SECONDS", "5"))
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, enabled, last_checked_at, check_requested FROM monitors WHERE id = ?",
            (monitor_id,),
        ).fetchone()
        if not row:
            return jsonify({"error": "Monitor not found."}), 404
        if not row["enabled"]:
            return jsonify({"error": "Resume this monitor before requesting a check."}), 400
        if row["check_requested"]:
            return jsonify({"message": "Check is already queued for the worker."}), 202

        if row["last_checked_at"]:
            from datetime import datetime
            elapsed = (datetime.fromisoformat(utc_now_iso()) - datetime.fromisoformat(row["last_checked_at"])).total_seconds()
            if elapsed < cooldown:
                wait_left = max(1, int(cooldown - elapsed))
                return jsonify({"error": f"Please wait {wait_left}s before requesting another check."}), 429

        conn.execute("UPDATE monitors SET check_requested = 1 WHERE id = ?", (monitor_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"message": "Immediate check requested for monitoring worker."}), 202


@app.route("/api/incidents", methods=["GET"])
@require_api_read
def api_get_incidents():
    """Return recorded incidents and alert logs."""
    conn = get_connection()
    try:
        incidents = rows_to_dicts(conn.execute("SELECT * FROM incidents ORDER BY id DESC").fetchall())
        alerts = rows_to_dicts(conn.execute("SELECT * FROM alert_logs ORDER BY id DESC LIMIT 30").fetchall())
    finally:
        conn.close()
    return jsonify({"incidents": incidents, "alerts": alerts}), 200


@app.route("/api/history", methods=["GET"])
@require_api_read
def api_get_history():
    """Return recent check history and check-based availability statistics."""
    conn = get_connection()
    try:
        summary = get_dashboard_summary(conn)
    finally:
        conn.close()
    return jsonify({
        "history": summary["recent_checks"],
        "stats": {
            "total_monitors": summary["total_monitors"],
            "online_count": summary["online_count"],
            "offline_count": summary["offline_count"],
            "pending_count": summary["pending_count"],
            "active_incidents": summary["active_incidents"],
            "total_checks": summary["total_checks"],
            "up_checks": summary["up_checks"],
            "down_checks": summary["down_checks"],
            "avg_response_ms": summary["avg_response_ms"],
            "uptime_percent": summary["uptime_percent"],
            "availability_note": "Check-based availability (successful checks / total completed checks * 100).",
        },
    }), 200


@app.route("/api/export/csv", methods=["GET"])
@require_api_read
def api_export_csv():
    """Export monitoring check history as a CSV download using Python's built-in csv module."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT ch.id, m.name AS monitor_name, m.url, ch.status, ch.status_code,
                   ch.response_time_ms, ch.error_message, ch.checked_at
            FROM check_history ch
            JOIN monitors m ON m.id = ch.monitor_id
            ORDER BY ch.id DESC
            LIMIT 1000
            """
        ).fetchall()
    finally:
        conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Monitor Name", "URL", "Status", "HTTP Code", "Response Time (ms)", "Error Message", "Checked At (UTC)"])
    for row in rows:
        writer.writerow([
            row["id"],
            row["monitor_name"],
            row["url"],
            row["status"],
            row["status_code"] if row["status_code"] is not None else "",
            row["response_time_ms"],
            row["error_message"] or "",
            row["checked_at"],
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=cloudguard_history.csv"},
    )


@app.route("/api/system", methods=["GET"])
@require_api_read
def api_get_system():
    """Return CPU, RAM, and Disk usage percentages for CloudGuard's runtime environment."""
    disk_root = os.path.abspath(os.sep)
    return jsonify({
        "cpu_percent": round(psutil.cpu_percent(interval=0.2), 1),
        "ram_percent": round(psutil.virtual_memory().percent, 1),
        "disk_percent": round(psutil.disk_usage(disk_root).percent, 1),
        "runtime_scope": "Metrics reported by psutil for the CloudGuard application host/container runtime.",
        "timestamp": utc_now_iso(),
    }), 200


# ---------------------------------------------------------------------------
# Controlled Local Test Server Proxy Routes
# ---------------------------------------------------------------------------

def _test_server_headers():
    return {"X-Test-Admin-Token": os.environ.get("TEST_SERVER_ADMIN_TOKEN", "local-test-lab-token")}


@app.route("/api/test-lab/status", methods=["GET"])
@require_api_read
def api_test_lab_status():
    """Read current simulation state from the controlled local test server."""
    if is_demo_mode():
        return jsonify({"demo_mode": True, "state": {"mode": "demo_walkthrough"}}), 200
    if os.environ.get("ALLOW_TEST_SERVER", "false").lower() != "true":
        return jsonify({"error": "Local test server is disabled."}), 403

    base_url = os.environ.get("TEST_SERVER_URL", "http://test-server:5001").rstrip("/")
    try:
        resp = requests.get(
            f"{base_url}/admin/state",
            headers=_test_server_headers(),
            proxies={"http": None, "https": None},
            timeout=3,
        )
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return jsonify({"error": f"Test server unreachable: {exc}"}), 502


@app.route("/api/test-lab/mode", methods=["POST"])
@require_admin_write
def api_test_lab_mode():
    """Change the local test server's simulated behaviour (Full Local Mode only)."""
    if os.environ.get("ALLOW_TEST_SERVER", "false").lower() != "true":
        return jsonify({"error": "Local test server is disabled."}), 403

    data = request.get_json(silent=True) or {}
    base_url = os.environ.get("TEST_SERVER_URL", "http://test-server:5001").rstrip("/")
    try:
        resp = requests.post(
            f"{base_url}/admin/state",
            json={"mode": data.get("mode", "")},
            headers=_test_server_headers(),
            proxies={"http": None, "https": None},
            timeout=3,
        )
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return jsonify({"error": f"Test server unreachable: {exc}"}), 502


@app.route("/api/test-lab/add-monitor", methods=["POST"])
@require_admin_write
def api_test_lab_add_monitor():
    """Register the local test server in CloudGuard monitors if not already present."""
    if os.environ.get("ALLOW_TEST_SERVER", "false").lower() != "true":
        return jsonify({"error": "Local test server is disabled."}), 403

    target_url = os.environ.get("TEST_SERVER_URL", "http://test-server:5001").rstrip("/") + "/health"
    conn = get_connection()
    try:
        existing = conn.execute("SELECT * FROM monitors WHERE url = ?", (target_url,)).fetchone()
        if existing:
            return jsonify({"monitor": dict(existing), "message": "Test server monitor already registered."}), 200

        cur = conn.execute(
            "INSERT INTO monitors (name, url, expected_status, enabled, created_at) VALUES (?, ?, 200, 1, ?)",
            ("Local Demo Test Server", target_url, utc_now_iso()),
        )
        conn.commit()
        created = dict(conn.execute("SELECT * FROM monitors WHERE id = ?", (cur.lastrowid,)).fetchone())
    finally:
        conn.close()
    return jsonify({"monitor": created, "message": "Local Demo Test Server registered."}), 201


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug_enabled = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_enabled)
