"""Automated Pytest suite for CloudGuard."""

import os
import re
from unittest.mock import MagicMock

import pytest
import requests

import app as cloudguard_app
import database
import monitor


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Provide an isolated Flask test client with a temporary SQLite database."""
    db_file = str(tmp_path / "test_cloudguard.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "testpass123")
    monkeypatch.setenv("ALLOW_TEST_SERVER", "true")
    monkeypatch.setenv("TEST_SERVER_URL", "http://127.0.0.1:5001")
    monkeypatch.setenv("SMTP_HOST", "")

    cloudguard_app._CACHED_ADMIN_HASH["raw"] = None
    cloudguard_app._CACHED_ADMIN_HASH["hash"] = None
    database.init_db(db_file)

    cloudguard_app.app.config["TESTING"] = True
    with cloudguard_app.app.test_client() as test_client:
        yield test_client, db_file


def extract_csrf_token(html_text):
    """Extract CSRF token from rendered HTML form or meta tag."""
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_text)
    if match:
        return match.group(1)
    meta_match = re.search(r'<meta name="csrf-token" content="([^"]+)">', html_text)
    return meta_match.group(1) if meta_match else ""


def login_admin(test_client):
    """Log in via /login with valid CSRF token and return a fresh API CSRF token."""
    login_page = test_client.get("/login")
    token = extract_csrf_token(login_page.get_data(as_text=True))
    resp = test_client.post(
        "/login",
        data={"username": "admin", "password": "testpass123", "csrf_token": token},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    return extract_csrf_token(resp.get_data(as_text=True))


def test_health_endpoint(client):
    test_client, _ = client
    resp = test_client.get("/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["mode"] == "local"


def test_authentication_protection(client):
    test_client, _ = client
    # Dashboard redirects to login when unauthenticated
    page_resp = test_client.get("/")
    assert page_resp.status_code == 302
    assert "/login" in page_resp.headers["Location"]

    # API requires login
    api_resp = test_client.get("/api/monitors")
    assert api_resp.status_code == 401

    # Post without login fails (400 CSRF or 401 auth)
    post_resp = test_client.post("/api/monitors", json={"name": "Test", "url": "https://example.com"})
    assert post_resp.status_code in (400, 401)


def test_rest_api_crud_and_csv(client, monkeypatch):
    test_client, _ = client
    csrf_token = login_admin(test_client)

    # Stub DNS resolution to return a public IP for example.com
    monkeypatch.setattr(
        monitor.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("93.184.216.34", 80))],
    )

    headers = {"X-CSRFToken": csrf_token}
    create_resp = test_client.post(
        "/api/monitors",
        json={"name": "Example Site", "url": "https://example.com/health", "expected_status": 200},
        headers=headers,
    )
    assert create_resp.status_code == 201
    monitor_id = create_resp.get_json()["monitor"]["id"]

    list_resp = test_client.get("/api/monitors")
    assert list_resp.status_code == 200
    assert len(list_resp.get_json()["monitors"]) == 1

    update_resp = test_client.put(
        f"/api/monitors/{monitor_id}",
        json={"name": "Example Updated", "url": "https://example.com/v2", "expected_status": 204, "enabled": True},
        headers=headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.get_json()["monitor"]["name"] == "Example Updated"

    toggle_resp = test_client.post(f"/api/monitors/{monitor_id}/toggle", headers=headers)
    assert toggle_resp.status_code == 200
    assert toggle_resp.get_json()["enabled"] is False

    # Re-enable and queue immediate check
    test_client.post(f"/api/monitors/{monitor_id}/toggle", headers=headers)
    check_resp = test_client.post(f"/api/monitors/{monitor_id}/check", headers=headers)
    assert check_resp.status_code == 202

    csv_resp = test_client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type

    del_resp = test_client.delete(f"/api/monitors/{monitor_id}", headers=headers)
    assert del_resp.status_code == 200


def test_unsafe_url_rejection(client, monkeypatch):
    test_client, _ = client
    csrf_token = login_admin(test_client)
    headers = {"X-CSRFToken": csrf_token}

    # Blocked schemes, metadata IP, loopback (non-test-server), and private IP
    bad_urls = [
        "file:///etc/passwd",
        "http://localhost:8080/admin",
        "http://127.0.0.1:9000/secret",
        "http://169.254.169.254/latest/meta-data/",
        "https://user:pass@example.com/",
    ]
    for bad_url in bad_urls:
        resp = test_client.post(
            "/api/monitors",
            json={"name": "Bad Target", "url": bad_url},
            headers=headers,
        )
        assert resp.status_code == 400

    # DNS resolving to private IP must also be rejected
    monkeypatch.setattr(
        monitor.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("10.0.0.5", 80))],
    )
    priv_resp = test_client.post(
        "/api/monitors",
        json={"name": "Internal DNS", "url": "http://internal.example.com/"},
        headers=headers,
    )
    assert priv_resp.status_code == 400


def _insert_test_monitor(db_file, url="https://example.com/health"):
    conn = database.get_connection(db_file)
    try:
        cur = conn.execute(
            "INSERT INTO monitors (name, url, expected_status, enabled, created_at) VALUES (?, ?, 200, 1, ?)",
            ("API Target", url, database.utc_now_iso()),
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM monitors WHERE id = ?", (cur.lastrowid,)).fetchone())
    finally:
        conn.close()


def test_monitoring_incident_lifecycle_and_uptime(client, monkeypatch):
    test_client, db_file = client
    csrf_token = login_admin(test_client)

    monkeypatch.setattr(
        monitor.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )

    def mock_response(status_code):
        resp = MagicMock()
        resp.status_code = status_code
        resp.iter_content.return_value = [b"ok"]
        return resp

    mon = _insert_test_monitor(db_file)

    # 1. Successful check -> UP
    monkeypatch.setattr(monitor.requests, "get", lambda *a, **kw: mock_response(200))
    status, code, _, _ = monitor.process_monitor_check(mon, db_path=db_file)
    assert status == "UP"
    assert code == 200

    # 2. First failure -> DOWN, consecutive_failures = 1, NO incident yet
    def refresh_mon():
        c = database.get_connection(db_file)
        try:
            return dict(c.execute("SELECT * FROM monitors WHERE id = ?", (mon["id"],)).fetchone())
        finally:
            c.close()

    monkeypatch.setattr(monitor.requests, "get", lambda *a, **kw: mock_response(500))
    monitor.process_monitor_check(refresh_mon(), db_path=db_file)
    assert refresh_mon()["consecutive_failures"] == 1
    assert len(test_client.get("/api/incidents").get_json()["incidents"]) == 0

    # 3. Second failure (timeout) -> consecutive_failures = 2 -> OPEN incident created
    def raise_timeout(*a, **kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(monitor.requests, "get", raise_timeout)
    status, _, _, err = monitor.process_monitor_check(refresh_mon(), db_path=db_file)
    assert status == "DOWN"
    assert "timed out" in err
    incidents = test_client.get("/api/incidents").get_json()["incidents"]
    assert len(incidents) == 1
    assert incidents[0]["status"] == "OPEN"

    # 4. Third failure -> must NOT create duplicate open incident
    monitor.process_monitor_check(refresh_mon(), db_path=db_file)
    incidents_after = test_client.get("/api/incidents").get_json()["incidents"]
    assert len(incidents_after) == 1

    # 5. Recovery -> resets failure counter and resolves incident
    monkeypatch.setattr(monitor.requests, "get", lambda *a, **kw: mock_response(200))
    monitor.process_monitor_check(refresh_mon(), db_path=db_file)
    assert refresh_mon()["consecutive_failures"] == 0
    resolved = test_client.get("/api/incidents").get_json()["incidents"][0]
    assert resolved["status"] == "RESOLVED"
    assert resolved["duration_seconds"] is not None

    # 6. Uptime calculation: 2 UP out of 5 total checks = 40.0%
    stats = test_client.get("/api/history").get_json()["stats"]
    assert stats["total_checks"] == 5
    assert stats["up_checks"] == 2
    assert stats["uptime_percent"] == 40.0


def test_public_demo_mode_restrictions(tmp_path, monkeypatch):
    db_file = str(tmp_path / "demo.db")
    monkeypatch.setenv("DATABASE_PATH", db_file)
    monkeypatch.setenv("DEMO_MODE", "true")
    database.init_db(db_file)
    database.seed_demo_data(db_file)

    cloudguard_app.app.config["TESTING"] = True
    with cloudguard_app.app.test_client() as demo_client:
        # Read-only dashboard and GET APIs work without login
        dash = demo_client.get("/")
        assert dash.status_code == 200
        assert "[DEMO]" in dash.get_data(as_text=True)

        monitors_resp = demo_client.get("/api/monitors")
        assert monitors_resp.status_code == 200
        assert len(monitors_resp.get_json()["monitors"]) >= 1

        # All modifying actions are strictly blocked with 403
        csrf_token = extract_csrf_token(dash.get_data(as_text=True))
        headers = {"X-CSRFToken": csrf_token}

        post_resp = demo_client.post(
            "/api/monitors",
            json={"name": "Unauthorized", "url": "https://example.com"},
            headers=headers,
        )
        assert post_resp.status_code == 403

        test_mode_resp = demo_client.post(
            "/api/test-lab/mode",
            json={"mode": "error_500"},
            headers=headers,
        )
        assert test_mode_resp.status_code == 403
