# CloudGuard — Fresher Learning & Interview Guide

**Owner:** Chetan P. Deshmukh  
**Purpose:** Study guide to understand every line of CloudGuard and explain it confidently in Python, Cloud, and DevOps internship interviews within 25–30 days.

---

## 1. Real-World Problem & Solution

- **Problem:** Small teams and developers deploy websites and REST APIs, but often discover downtime only when users complain. They need automated uptime checks, latency tracking, incident history, and simple alerts without paying for expensive enterprise SaaS tools.
- **Solution:** CloudGuard runs a lightweight Python monitoring worker that periodically sends HTTP GET requests to registered URLs, logs response times in SQLite, opens incidents after two consecutive failures (avoiding false alarms from single-packet glitches), resolves them automatically on recovery, and visualizes everything in a Flask + Bootstrap + Chart.js dashboard.

---

## 2. Simple Architecture Diagram

```text
+--------------------+        HTTP / JSON / HTML        +----------------------+
|   Admin / Visitor  | <------------------------------> |  app.py (Flask Web)  |
|  Browser / Swagger |                                  |  Routes, Auth, APIs  |
+--------------------+                                  +----------+-----------+
                                                                   |
                                                         SQLite (WAL Mode)
                                                        data/cloudguard.db
                                                                   |
+--------------------+      HTTP GET Health Checks      +----------+-----------+
|  test_server.py    | <------------------------------- |  monitor.py (Worker) |
| (or Public URLs)   |                                  |  60s Loop, Incidents |
+--------------------+                                  +----------+-----------+
                                                                   |
                                                        Optional SMTP / Local Log
```

---

## 3. Purpose of Every Important File

- `database.py`: Initializes SQLite tables (`monitors`, `check_history`, `incidents`, `alert_logs`), configures safe locking (`WAL` + `busy_timeout`), and seeds `[DEMO]` data when `DEMO_MODE=true`.
- `monitor.py`: Contains SSRF URL validation (`validate_monitor_url`), HTTP health check execution (`perform_http_check`), incident state machine (`process_monitor_check`), email/local alert sender (`send_alert_notification`), and the single `time.sleep(2)` worker loop (`run_worker_forever`).
- `app.py`: Standard Flask app (`app = Flask(__name__)`) with session login/logout, `CSRFProtect`, page routes, REST API endpoints (`/api/monitors`, `/api/incidents`, `/api/history`, `/api/system`, `/health`), CSV export (`/api/export/csv`), and local Test Lab proxy endpoints.
- `test_server.py`: Independent lightweight Flask server whose responses (`200`, `500`, `503`, `slow`, `timeout`) can be switched via a token-protected `/admin/state` endpoint.
- `templates/` & `static/`: Jinja2 HTML pages using Bootstrap 5, Chart.js, Swagger UI, light/dark CSS variables, and Vanilla JS `fetch()` calls with `X-CSRFToken`.
- `openapi.yaml`: OpenAPI 3.0 YAML document describing CloudGuard's REST APIs.
- `Dockerfile` & `compose.yaml`: Packages CloudGuard as a non-root container and runs `web`, `worker`, and private-network `test-server` together.
- `.github/workflows/ci.yml`: Runs `pytest -v` and `docker build` automatically on push/PR.
- `tests/test_app.py`: Automated tests using temporary SQLite databases and mocked HTTP requests.

---

## 4. Complete Application Flow

1. Admin opens `/` → redirected to `/login` in Full Local Mode (`DEMO_MODE=false`).
2. Admin logs in → Flask verifies password hash with Werkzeug and sets `session["admin_logged_in"] = True`.
3. Admin adds a monitor on `/monitors` → `POST /api/monitors` validates URL (blocks private/loopback IPs except configured test server) and inserts a row into `monitors`.
4. `monitor.py` wakes up every 60 seconds (or every 2 seconds if `check_requested = 1` from **Check Now**), performs `requests.get()`, saves a row in `check_history`, and updates `monitors`.
5. On 2 consecutive failures, `monitor.py` inserts an `OPEN` row in `incidents` and logs an alert (SMTP or `LOCAL_RECORD`). On recovery (`UP`), it sets `status = 'RESOLVED'` and computes `duration_seconds`.
6. Dashboard (`/`) queries SQLite to render KPI cards, Chart.js graphs, recent checks, and incidents.

---

## 5. Explanation of Major Python Functions

- `get_connection(db_path)` (`database.py`): Opens SQLite with `timeout=15.0`, `PRAGMA foreign_keys = ON`, and `PRAGMA journal_mode = WAL` so `app.py` and `monitor.py` can access the database safely.
- `validate_monitor_url(url)` (`monitor.py`): Parses scheme/hostname, resolves DNS via `socket.getaddrinfo()`, and blocks private, loopback, link-local, or reserved IPs (SSRF protection).
- `perform_http_check(url, expected_status)` (`monitor.py`): Re-validates the URL, runs `requests.get(..., allow_redirects=False, verify=True, stream=True, timeout=5)`, caps downloaded bytes, and measures elapsed milliseconds with `time.perf_counter()`.
- `process_monitor_check(monitor_row)` (`monitor.py`): Inserts check history, increments/resets `consecutive_failures`, opens/resolves incidents without duplicates, and triggers `send_alert_notification()`.
- `verify_admin_credentials(username, password)` (`app.py`): Checks username and verifies password against `ADMIN_PASSWORD_HASH` or hashed `ADMIN_PASSWORD` using `werkzeug.security`.
- `get_dashboard_summary(conn)` (`app.py`): Runs SQL aggregates (`COUNT`, `AVG`, `SUM`) to compute KPIs and check-based uptime percentage.
- `api_export_csv()` (`app.py`): Uses Python's `csv.writer` and `io.StringIO` to stream `cloudguard_history.csv`.

---

## 6. Technologies Used and Why

- **Python & Flask:** Minimal, readable web framework ideal for learning HTTP routing, Jinja2, and REST APIs without hidden magic.
- **SQLite (`sqlite3`):** Zero-setup relational database built into Python; great for learning SQL (`JOIN`, `FOREIGN KEY`, parameterized queries) before moving to PostgreSQL.
- **Requests:** Cleanest standard HTTP client in Python for health checks and timeouts.
- **Psutil:** Cross-platform Python library for reading host/container CPU, RAM, and disk percentages.
- **Flask-WTF (`CSRFProtect`) & Werkzeug:** Industry-standard security basics for CSRF tokens and salted password hashing (`scrypt`/`pbkdf2`).
- **Bootstrap 5 & Chart.js:** Responsive dashboard layout and interactive charts without needing a heavy frontend build pipeline like React/Webpack.
- **Docker & Compose:** Packages the exact Python runtime and coordinates `web`, `worker`, and `test-server` cleanly.
- **Pytest & GitHub Actions:** Automated testing and continuous integration on every push.

---

## 7. Required Python Concepts

- Functions, default arguments, and dictionaries (`dict(row)`).
- Decorators (`@app.route`, `@require_admin_write` using `functools.wraps`).
- Context managers (`with smtplib.SMTP(...)`, `try ... finally: conn.close()`).
- Exception handling (`requests.Timeout`, `requests.RequestException`, `socket.gaierror`).
- Environment variables (`os.environ.get`).
- Date/time calculations (`datetime.fromisoformat`, `timezone.utc`, `time.perf_counter()`).

---

## 8. Flask Routing & Session Basics

- `@app.route("/path", methods=["GET", "POST"])` binds a URL and HTTP verb to a Python function.
- `session` stores signed cookie data (e.g., `session["admin_logged_in"] = True`) encrypted/signed with `app.config["SECRET_KEY"]`.
- `CSRFProtect(app)` requires a secret `csrf_token` in HTML forms and `X-CSRFToken` header in AJAX `POST`/`PUT`/`DELETE` requests so external websites cannot trick an admin's browser into making unwanted requests.

---

## 9. REST API Request–Response Flow

1. Frontend JS calls `apiRequest("/api/monitors", "POST", payload)`.
2. `app.py` reads JSON with `request.get_json(silent=True)`.
3. Validation returns `400 Bad Request` JSON (`{"error": "..."}`) if inputs or URLs are invalid.
4. Success returns `201 Created` (or `200 OK` / `202 Accepted`) via `jsonify(...)`.

---

## 10. SQLite Table Structure & Queries

- `monitors`: Stores registered URLs, `expected_status`, `enabled`, `consecutive_failures`, latest status, and `check_requested`.
- `check_history`: Stores every check result linked via `FOREIGN KEY (monitor_id) REFERENCES monitors(id) ON DELETE CASCADE`.
- `incidents`: Stores `OPEN` and `RESOLVED` outage records with `started_at`, `resolved_at`, `duration_seconds`, and alert flags.
- `alert_logs`: Stores `SMTP_SENT`, `SMTP_FAILED`, or `LOCAL_RECORD` entries.
- **Security Rule:** Every query uses `?` placeholders (parameterized SQL), never string concatenation/f-strings with user input.

---

## 11. Monitoring & Incident Logic

- **Failure 1:** `consecutive_failures` becomes `1` (no incident yet — prevents noisy alerts for single transient glitches).
- **Failure 2:** `consecutive_failures` becomes `2` → checks if an `OPEN` incident already exists → if not, inserts `OPEN` incident and sends alert.
- **Failure 3+:** `OPEN` incident already exists → no duplicate incident or duplicate open alert created.
- **Recovery (`UP`):** `consecutive_failures` resets to `0`, `OPEN` incident updates to `RESOLVED`, duration is calculated, and recovery alert is recorded.

---

## 12. Docker & Docker Compose Explanation

- **`Dockerfile`:** Starts from `python:3.12-slim`, creates a non-root user `cloudguard`, installs `requirements.txt`, copies project code, exposes port `5000`, and runs `gunicorn`.
- **`compose.yaml`:** Starts 3 containers from the same image:
  1. `web` (port `5000:5000`, Gunicorn Flask server),
  2. `worker` (`python monitor.py`),
  3. `test-server` (`python test_server.py` on private network `cloudguard_internal` with no public host port).
  Both `web` and `worker` mount `cloudguard_data:/app/data` so they share the same SQLite database.

---

## 13. GitHub Actions Workflow Explanation

`.github/workflows/ci.yml` runs on every `push` or `pull_request` to `main`/`master`:
1. Checks out code (`actions/checkout@v4`).
2. Installs Python 3.12 (`actions/setup-python@v5`).
3. Installs `requirements.txt`.
4. Runs `pytest -v` to verify all unit/integration tests pass.
5. Runs `docker build -t cloudguard:ci .` to verify the container builds cleanly.

---

## 14. Cloud Deployment Explanation

- Free hosting tiers (like Render Free Web Service) sleep after ~15 minutes of inactivity, wipe local disk on restart/redeploy, and don't offer free always-on background workers.
- Therefore, CloudGuard supports `DEMO_MODE=true` for free cloud hosting: it serves a fast, read-only portfolio showcase with clearly labelled `[DEMO]` data and disables write endpoints (`403 Forbidden`) and real test-server controls.
- For full live monitoring with `worker` and persistent volume, run `docker compose up --build` locally or on a VM.

---

## 15. Common Project Errors & Solutions

1. **`sqlite3.OperationalError: database is locked`**: Fixed by setting `timeout=15.0`, `PRAGMA journal_mode = WAL`, and keeping transactions short.
2. **`400 Bad Request: The CSRF token is missing`**: Fixed by sending `X-CSRFToken` from `<meta name="csrf-token">` in JS `fetch()` calls.
3. **SSRF block on local test server**: Fixed by enabling `ALLOW_TEST_SERVER=true` and matching `TEST_SERVER_URL` exactly (`http://127.0.0.1:5001` locally, `http://test-server:5001` in Docker).
4. **Login fails locally**: Ensure `.env` exists with `ADMIN_PASSWORD` set (never hardcoded in Python).
5. **Chart.js not showing**: Occurs cleanly as an empty state when `check_history` has 0 rows; run **Check Now** or wait 60s.

---

## 16. Thirty (30) Fresher-Level Interview Questions & Answers

1. **What problem does CloudGuard solve?** It monitors websites and APIs automatically, tracks latency, opens incidents after consecutive failures, and displays availability in a dashboard.
2. **Why did you use Flask instead of Django?** Flask is lightweight and transparent, making routes, sessions, and REST APIs easy to build and explain without heavy boilerplate.
3. **Why SQLite instead of PostgreSQL/MySQL?** SQLite is built into Python, requires zero external DB server, and works well for a single-host fresher project using WAL mode.
4. **How do you prevent SQL injection?** Every SQL statement uses parameterized `?` placeholders via `sqlite3`, never string formatting.
5. **How do you handle concurrent access between `app.py` and `monitor.py`?** Using SQLite WAL (`Write-Ahead Logging`) mode, a 15-second lock timeout, and closing connections in `finally:` blocks.
6. **Why wait for 2 consecutive failures before opening an incident?** To avoid false-positive alerts caused by brief single-request network blips.
7. **How do you prevent duplicate open incidents?** Before inserting an incident, `monitor.py` queries for an existing `OPEN` incident for that `monitor_id`.
8. **How is incident duration calculated?** By subtracting `started_at` from `resolved_at` (both UTC ISO timestamps) in seconds when a service recovers.
9. **How is uptime percentage calculated, and what is its limitation?** `(successful checks / total completed checks) * 100`. It measures check-based availability, not exact continuous uptime.
10. **What is SSRF and how does CloudGuard prevent it?** Server-Side Request Forgery tricks a server into calling internal URLs. CloudGuard validates schemes (`http`/`https`), resolves DNS, blocks private/loopback/link-local IPs, disables redirects, and caps response size.
11. **Why disable redirects during health checks?** An external URL could return HTTP 302 redirecting the server to an internal metadata IP like `169.254.169.254`.
12. **How does the manual "Check Now" button work without a second worker?** The API sets `check_requested = 1` in SQLite; the single `monitor.py` loop polls every 2 seconds for requested checks and runs them immediately.
13. **Why use `time.sleep(2)` ticks instead of `time.sleep(60)`?** Sleeping in 2-second ticks lets the worker check manual `Check Now` requests quickly while still running full scheduled checks every 60 seconds.
14. **How are passwords stored/verified?** Never hardcoded in code; loaded from env vars and verified using `werkzeug.security` salted password hashing.
15. **What is CSRF and how did you protect against it?** Cross-Site Request Forgery tricks a logged-in user's browser into sending unintended requests. `Flask-WTF`'s `CSRFProtect` validates tokens on forms and `X-CSRFToken` headers.
16. **How do email alerts work if SMTP is not configured?** If `SMTP_HOST` is empty, CloudGuard records a clearly labelled `LOCAL_RECORD` in `alert_logs` instead of pretending an email was sent.
17. **What does `psutil` monitor in CloudGuard?** CPU, RAM, and Disk usage of the host or container running CloudGuard—not remote cloud servers.
18. **Why does `Dockerfile` create a non-root user (`cloudguard`)?** Running containers as non-root limits damage if the application is ever compromised.
19. **Why do `web` and `worker` share a Docker volume?** Both containers need to read and write the same SQLite database file (`data/cloudguard.db`).
20. **Why is `test-server` only on `cloudguard_internal` network in Compose?** So external hosts cannot directly hit or manipulate the test server; only the authenticated CloudGuard app/worker can reach it.
21. **What is the difference between `CMD` in `Dockerfile` and `command:` in `compose.yaml`?** `Dockerfile` sets the default command (`gunicorn` for web), while `compose.yaml` overrides `command:` for `worker` (`python monitor.py`) and `test-server` (`python test_server.py`) using the same image.
22. **Why use Gunicorn instead of `app.run()` in Docker?** Flask's built-in server is only for local development; Gunicorn is a production WSGI server for Linux containers.
23. **What is `openapi.yaml`?** A machine-readable OpenAPI 3.0 specification describing CloudGuard's REST endpoints, rendered interactively via Swagger UI at `/docs`.
24. **What HTTP status codes do your APIs return?** `200` (OK), `201` (Created), `202` (Accepted/queued), `400` (Validation/SSRF error), `401` (Unauthenticated), `403` (Demo mode restriction), `404` (Not found), `429` (Cooldown active).
25. **How did you test external HTTP checks without calling real internet sites in Pytest?** Using `unittest.mock` / `monkeypatch` to mock `requests.get` and `socket.getaddrinfo` against a temporary SQLite database (`tmp_path`).
26. **What does your GitHub Actions workflow do?** On push/PR, it checks out the repo, installs dependencies, runs `pytest -v`, and builds the Docker image.
27. **Why didn't you call your GitHub Actions workflow a full CD pipeline?** Because it tests and builds the image in CI; actual cloud deployment requires connecting a hosting deploy hook.
28. **How does Public Portfolio Demo Mode keep free cloud hosting safe?** It seeds `[DEMO]` sample data, allows read-only browsing, and rejects all `POST`/`PUT`/`DELETE` requests with `403 Forbidden`.
29. **What happens if a check times out?** `requests.Timeout` is caught, recorded as `DOWN` with latency and timeout message, and increments `consecutive_failures`.
30. **What would you improve next in CloudGuard?** Add PostgreSQL support for multi-instance scaling, configurable check intervals per monitor, and Slack/Discord webhook alerts.

---

## 17. Small Coding Tasks You Can Implement Yourself

1. **Add a search filter box** on `monitors.html` using Vanilla JavaScript to filter monitors by name or URL.
2. **Add a status filter dropdown** (`All`, `OPEN`, `RESOLVED`) on `incidents.html`.
3. **Add a Discord/Slack webhook option** next to `send_alert_notification()` in `monitor.py` using `requests.post()`.
4. **Show per-monitor uptime %** on the Monitors table using a SQL `GROUP BY monitor_id` query.

---

## 18. Recommended Source-Code Learning Sequence

1. Read `database.py` (understand the 4 tables and `get_connection`).
2. Read `test_server.py` (understand how a tiny Flask server simulates errors).
3. Read `monitor.py` (trace URL validation → HTTP check → incident open/resolve → alert).
4. Read `app.py` (trace login, decorators, page routes, REST APIs, CSV export).
5. Read `templates/base.html`, `monitors.html`, and `dashboard.html` + `static/script.js` (see how Jinja2, CSRF, Bootstrap, and Chart.js connect to the backend).
6. Read `tests/test_app.py` (see how mocking and temporary databases test everything).
7. Read `Dockerfile`, `compose.yaml`, and `.github/workflows/ci.yml`.

---

*AI-Assisted Development Note: Built collaboratively with AI assistance for Chetan P. Deshmukh, intentionally keeping architecture simple and fresher-explainable.*
