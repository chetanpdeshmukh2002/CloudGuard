# CloudGuard — Cloud Monitoring & Incident Management Platform

**Project Owner:** Chetan P. Deshmukh  
**Target Role:** Python Backend / Cloud Computing / DevOps Internship Portfolio  

CloudGuard is a beginner-friendly, job-ready website and REST API monitoring platform built with Python, Flask, SQLite, Bootstrap 5, Chart.js, Docker, and GitHub Actions.

---

## Key Features

- **Operations Dashboard:** Real-time KPIs (total, online, offline, pending services, active incidents, average latency, check-based availability %), Chart.js response time & check-status graphs, and recent incidents.
- **Website & API Monitoring:** Add, edit, delete, pause/resume, and trigger immediate checks (`Check Now`) for HTTP/HTTPS endpoints using Python `requests`.
- **Single Background Worker (`monitor.py`):** Simple `time.sleep()` loop performing scheduled health checks every 60 seconds and servicing manual check requests immediately.
- **Incident Management:** Opens an incident automatically after **2 consecutive failed checks** (preventing duplicate open incidents), auto-resolves on recovery, and calculates downtime duration.
- **Email & Local Alerts:** Sends optional `smtplib` email notifications on incident open/resolve when SMTP env vars are set; otherwise records clearly labelled `LOCAL_RECORD` alerts in SQLite.
- **System Health (`psutil`):** Displays CPU, RAM, and Disk usage progress bars for the CloudGuard runtime host/container.
- **CSV Export & Swagger API Docs:** Exports monitoring history via Python's built-in `csv` module and documents REST endpoints via `openapi.yaml` + Swagger UI (`/docs`).
- **Controlled Test Lab (`test_server.py`):** Simulates HTTP 200, 500, 503, slow response, and timeout to demonstrate the full `Healthy → Failure → Incident Open → Recovery → Resolved` lifecycle.
- **Security Controls:** Session-based admin login, Werkzeug password hashing, Flask-WTF CSRF protection, parameterized SQLite queries, and SSRF protection (blocks private, loopback, and cloud metadata IPs unless explicitly matched to the local test server).

---

## Project Structure

```text
CloudGuard-simple/
├── app.py                  # Flask routes, session auth, CSRF, REST APIs, CSV export
├── database.py             # SQLite initialization, WAL config, parameterized helpers
├── monitor.py              # Single monitoring worker loop, SSRF guard, incidents, alerts
├── test_server.py          # Controlled Flask test server for failure/recovery demos
├── templates/              # Jinja2 HTML templates (Bootstrap 5 + Chart.js + Swagger UI)
├── static/                 # Custom CSS (light/dark SaaS theme) & Vanilla JS helpers
├── tests/
│   └── test_app.py         # Pytest suite covering API, auth, incidents, SSRF, demo mode
├── .github/workflows/
│   └── ci.yml              # GitHub Actions: Pytest + Docker build verification
├── openapi.yaml            # OpenAPI 3.0 specification
├── Dockerfile              # Non-root Python 3.12 container image
├── compose.yaml            # Web app + worker + private-network test server
├── requirements.txt        # Minimal Python dependencies
├── .env.example            # Environment variable template
├── LEARNING_GUIDE.md       # Complete fresher interview & code walkthrough guide
├── PROGRESS.md             # Development progress tracker
└── README.md               # Setup, Docker, testing, and deployment guide
```

> **Note on Core Line Count:** The four core Python files (`app.py`, `database.py`, `monitor.py`, `test_server.py`) total ~800+ lines because essential security checks (SSRF DNS/IP validation, response size limits, CSRF protection, password hashing, cooldown checks), Public Demo Mode seeding, and SMTP/local alert logging were kept explicit and readable instead of compressing statements.

---

## Quick Start (Local Python Virtual Environment)

1. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Create `.env` from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and set `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `TEST_SERVER_URL=http://127.0.0.1:5001` (for local non-Docker runs).

3. **Run the three processes in separate terminals:**
   ```powershell
   # Terminal 1: Web dashboard & REST API
   python app.py

   # Terminal 2: Background monitoring worker
   python monitor.py

   # Terminal 3: Controlled test server
   python test_server.py
   ```

4. **Open in browser:** `http://127.0.0.1:5000`

---

## Running with Docker Compose (Recommended Local Setup)

```bash
# Build and start web, worker, and private-network test-server
docker compose up --build

# Run in detached mode
docker compose up --build -d

# View logs
docker compose logs -f

# Stop containers (keeps SQLite data volume)
docker compose down

# Stop containers and delete persistent volume
docker compose down -v
```

Open `http://localhost:5000` and log in using `ADMIN_USERNAME` (`admin`) and `ADMIN_PASSWORD` (default `cloudguard123` in `compose.yaml` unless overridden in `.env`).

---

## Running Automated Tests

```bash
pytest -v
```

---

## GitHub Publishing & CI

1. Initialize Git and push to a new GitHub repository:
   ```bash
   git init
   git add .
   git commit -m "Initial CloudGuard fresher portfolio project"
   git branch -M main
   git remote add origin https://github.com/<your-username>/CloudGuard.git
   git push -u origin main
   ```
2. On every push or pull request to `main`/`master`, `.github/workflows/ci.yml` checks out the code, installs dependencies, runs `pytest -v`, and builds the Docker image.
   - Note: This CI workflow verifies tests and Docker image builds; it does not auto-deploy unless you add a Render deploy webhook step.

---

## Free Cloud Deployment (Public Portfolio Demo Mode)

Free cloud tiers (such as Render's Free Web Service) sleep after inactivity, provide ephemeral local disk storage, and do not include a free persistent background worker.

To showcase CloudGuard safely on free hosting, deploy it in **Public Portfolio Demo Mode**:

1. Push this repository to GitHub.
2. On Render, create a **New Web Service** connected to your GitHub repo.
3. Choose **Python** (or **Docker**):
   - **Build Command (Python):** `pip install -r requirements.txt`
   - **Start Command (Python):** `gunicorn --bind 0.0.0.0:$PORT --workers 2 app:app`
4. Set Environment Variables in Render:
   - `DEMO_MODE=true`
   - `SECRET_KEY=<generate-random-secret>`
   - `ALLOW_TEST_SERVER=false`
5. In `DEMO_MODE=true`:
   - Visitors see a responsive read-only dashboard with clearly labelled `[DEMO]` sample monitors, incidents, charts, and a safe client-side Test Lab walkthrough.
   - All `POST`, `PUT`, and `DELETE` modification endpoints return `403 Forbidden` so strangers cannot add arbitrary URLs or access admin controls.

---

## Security & Availability Limitations (Honest Documentation)

- **Availability Calculation:** Uptime percentage is **check-based availability** (`successful checks / total completed checks * 100`), not continuous second-by-second uptime.
- **SSRF Protection:** External URLs are validated against private, loopback, link-local (`169.254.169.254`), and reserved IP ranges, redirects are disabled, and response size is capped at 1 MB. Only the explicitly configured `TEST_SERVER_URL` is allowed as an internal target.
- **Single Admin Account:** Designed for a single administrator in Full Local Mode; no multi-tenant RBAC or OAuth.
- **SQLite Concurrency:** Configured with WAL mode and 15s busy timeout, suitable for one web server and one monitoring worker on a single host, not multi-server scaling.

---

## Attribution

Designed and implemented as an AI-assisted fresher portfolio project for **Chetan P. Deshmukh**, strictly scoped to beginner-friendly Python, Flask, SQLite, Docker, and GitHub Actions fundamentals.


## Known Issues

- Swagger UI currently does not include the required CSRF token in some state-changing API requests, resulting in HTTP 400 responses.
- Planned fix: Integrate CSRF headers into Swagger UI requests without disabling CSRF protection.
- Public cloud deployment and production security validation are pending.