# CloudGuard

**Website & API Monitoring · Incident Management · Cloud & DevOps**

[Live Demo](https://cloudguard-37w2.onrender.com/) | [API Documentation](https://cloudguard-37w2.onrender.com/docs)

CloudGuard is a Python-based monitoring platform for HTTP/HTTPS services. It tracks service availability, response times, failures and recovery events through an operations dashboard. The project demonstrates backend development, application monitoring, containerization, continuous integration and cloud deployment.

> The hosted version is a read-only portfolio demo with labelled sample data. Full administrator functionality and scheduled monitoring are available in the local setup. The free cloud instance may take time to start after inactivity.

## Key Features

- **Monitoring:** Create, update, delete, pause and resume website/API monitors in authenticated local mode, with scheduled and manual health checks.
- **Incident management:** Open incidents after two consecutive failed checks and resolve them when a successful recovery check is detected.
- **Dashboard:** Service status, response-time charts, check-based availability and incident history.
- **Alerts and reporting:** Local incident alerts, optional SMTP notifications and CSV export.
- **System health:** CPU, memory and disk metrics from the application runtime using psutil.
- **REST API:** 11 documented endpoints with interactive Swagger UI.
- **Test Lab:** Controlled failure and recovery testing locally; interactive simulation in the public demo.
- **Security and DevOps:** Session authentication, CSRF protection, URL validation, Docker Compose and automated CI checks.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.12, Flask, Gunicorn |
| Frontend | HTML, CSS, JavaScript, Bootstrap 5, Jinja2, Chart.js |
| Database | SQLite (WAL mode) |
| Monitoring | Requests, psutil |
| API | REST, OpenAPI 3.0, Swagger UI |
| Testing | Pytest |
| Cloud & DevOps | Docker, Docker Compose, Git, GitHub, GitHub Actions, Render |

## Architecture

```mermaid
flowchart LR
    B[Browser / REST API] <--> W[Flask + Gunicorn]
    W <--> D[(SQLite)]
    M[Monitoring worker] <--> D
    M <--> E[Websites / APIs]
    M <--> T[Local test server]
    M --> A[Incident alerts]
```

The local Docker Compose environment runs a web application, a monitoring worker and a controlled test server. The web and worker services share a named SQLite volume. The Render deployment runs only the web application in read-only demo mode.

## Getting Started

**Prerequisites:** Git and Docker with Docker Compose. Python 3.12 is required for optional non-Docker development and testing.

### Run locally with Docker

```bash
git clone https://github.com/chetanpdeshmukh2002/CloudGuard.git
cd CloudGuard
```

Repository access is required while it is private. In Windows PowerShell, create the configuration file if it does not already exist:

```powershell
Copy-Item .env.example .env
```

Configure a strong unique `ADMIN_PASSWORD`, a random `SECRET_KEY` and a separate random `TEST_SERVER_ADMIN_TOKEN` in `.env`. For local Docker execution, set `DEMO_MODE=false`, `ALLOW_TEST_SERVER=true` and `TEST_SERVER_URL=http://test-server:5001`. Never commit the actual `.env` file or use development fallback credentials in a public deployment.

```bash
docker compose up -d --build
```

Open **http://localhost:5000** and sign in with the configured administrator credentials. Local API documentation is available at `/docs`.

```bash
# Stop containers while preserving the database volume
docker compose down
```

## Testing & Continuous Integration

GitHub Actions runs automated tests and verifies the Docker image build on configured pushes and pull requests.

**CI verification: 6/6 automated tests passed; Docker build succeeded.**

Test coverage includes the health endpoint, authentication protection, REST CRUD and CSV export, unsafe URL rejection, incident lifecycle and public demo restrictions.

With Python dependencies installed, run the test suite from the project directory:

```bash
pytest -v
```

## Cloud Deployment

CloudGuard is deployed as a Docker-based web service on Render. The public demo provides dashboards, sample monitoring records, CSV export and API documentation without requiring visitors to sign in. Monitor modification operations are restricted by backend access controls, not just hidden UI buttons. Representative live checks confirmed successful reads and HTTP 403 responses for restricted actions.

## Limitations & Future Enhancements

- The free hosted demo uses ephemeral storage and does not run a continuous monitoring worker. Local mode supports actual scheduled monitoring.
- Availability is based on completed checks, not continuous uptime. Runtime metrics do not represent visitors' devices or external monitored services.
- The current application supports one administrator, not separate user accounts. Some demo timestamps and worker labels need refinement, and an intermittent HTTP 503 observed during API testing remains uninvestigated.
- SMTP delivery has not been manually verified. Security controls and functional tests are not a substitute for a full security audit.

Planned improvements include individual user registration, multi-tenant dashboards with data isolation, per-user monitoring limits, persistent cloud storage and continuous cloud monitoring.

## Author

**Chetan P. Deshmukh** · [GitHub](https://github.com/chetanpdeshmukh2002)

An AI-assisted portfolio project developed and tested as a practical learning exercise in Python backend development, cloud monitoring and DevOps.
