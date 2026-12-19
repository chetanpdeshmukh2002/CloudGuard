# CloudGuard — Development Progress

## Project Requirements & Technology Stack
- **Project**: CloudGuard — Cloud Monitoring & Incident Management Platform
- **Owner**: Chetan P. Deshmukh
- **Level**: Beginner-friendly, job-ready fresher portfolio project (standard Flask, no Blueprints/Application Factory/SQLAlchemy/Redis/Celery/React).
- **Backend**: Python, Flask, Jinja2, REST APIs, `sqlite3` (WAL mode), `requests`, `time`/`datetime`, `psutil`, `smtplib`/`email`, `csv`, `Flask-WTF` (`CSRFProtect`), `Werkzeug` password hashing.
- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Bootstrap 5, Chart.js, simple SVG icons, Swagger UI (`/docs`).
- **DevOps & Testing**: Git/GitHub, Docker, Docker Compose, GitHub Actions, Pytest, Gunicorn.

## Completed Features
- SQLite database schema & helpers (`database.py`): `monitors`, `check_history`, `incidents`, `alert_logs`, plus `seed_demo_data()` for Public Portfolio Demo Mode.
- Flask web app & REST API (`app.py`): Session login/logout, CSRFProtect, `GET /health`, `GET/POST/PUT/DELETE /api/monitors`, `/api/monitors/<id>/toggle`, `/api/monitors/<id>/check`, `/api/incidents`, `/api/history`, `/api/export/csv`, `/api/system`, `/docs` + `/openapi.yaml`, and Test Lab proxy routes.
- Background monitoring worker (`monitor.py`): Single `time.sleep(2)` loop servicing 60s scheduled checks + manual `Check Now` requests, SSRF URL/IP validation, 2-consecutive-failure incident opening, duplicate incident prevention, auto-recovery + duration calculation, and SMTP/local alert logging.
- Controlled test server (`test_server.py`): Token-protected simulation modes (`healthy`, `error_500`, `error_503`, `slow`, `timeout`).
- SaaS UI (`templates/`, `static/`): Navy/slate/cyan/emerald theme, dark/light toggle, KPI cards, Chart.js graphs, Bootstrap modals, empty states, and interactive Test Lab walkthrough in Demo Mode.
- DevOps & CI: `Dockerfile` (non-root user), `compose.yaml` (`web`, `worker`, private-network `test-server`, shared volume), `.github/workflows/ci.yml`.
- Automated tests (`tests/test_app.py`): 6/6 Pytest cases passing.
- Documentation: `README.md`, `LEARNING_GUIDE.md` (with 30 interview Q&As and 18 sections), `openapi.yaml`.
- Live Multi-Process & Browser UI Verification: Verified login, Test Lab mode switching, real HTTP checks, incident open after 2 failures, auto-resolution on recovery, CSV export, Psutil metrics, Swagger UI, and Dark/Light mode.

## Pending Features / Unverified Items
- Docker image build and `docker compose up --build` runtime execution were not run locally because the Docker Desktop daemon was not running on the host during verification (`npipe:////./pipe/docker_engine` unavailable).

## Purpose of Each Important File
- `app.py`: Normal Flask app, session auth, CSRF protection, dashboard/page routes, REST API endpoints, CSV export, and Test Lab proxy.
- `database.py`: SQLite initialization, WAL configuration, and demo data seeding.
- `monitor.py`: Single monitoring worker loop, SSRF guard, incident state machine, and SMTP/local alerts.
- `test_server.py`: Controlled Flask demonstration service.
- `tests/test_app.py`: Pytest suite covering health, auth, CRUD, SSRF, incident lifecycle, uptime, and demo mode.

## Current Bugs and Errors
- None observed in Pytest or live local execution.

## Exact Next Development Steps
1. Start Docker Desktop on Windows and run `docker compose up --build` to verify container builds and Compose networking.
2. Push to GitHub to trigger `.github/workflows/ci.yml`.
3. Optionally deploy to Render Free Web Service with `DEMO_MODE=true`.

## Commands Required to Run the Project
```powershell
# Local virtual environment setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run automated tests
pytest -v

# Run with Docker Compose
docker compose up --build
```
