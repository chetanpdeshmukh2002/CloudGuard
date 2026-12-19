FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Create a non-root user and persistent data directory
RUN useradd --create-home --shell /bin/bash cloudguard && \
    mkdir -p /app/data && \
    chown -R cloudguard:cloudguard /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=cloudguard:cloudguard . .

USER cloudguard

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "app:app"]
