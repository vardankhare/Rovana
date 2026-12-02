# Rovana Mobility — Backend Production Container (Single-Worker WebSocket Scope)
FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install only runtime dependencies cleanly before copying application code
ARG INSTALL_POSTGRES_DRIVER=false
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt && \
    if [ "$INSTALL_POSTGRES_DRIVER" = "true" ]; then \
      pip install --no-cache-dir "psycopg[binary]>=3.2,<4.0"; \
    fi

# Copy backend source and Alembic configuration cleanly (never .env or local .db)
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic
COPY backend/app /app/backend/app
COPY backend/docker_entrypoint.py /app/backend/docker_entrypoint.py

# Prepare non-root execution user and isolated writable SQLite mount directory
RUN addgroup --system --gid 10001 rovana && \
    adduser --system --uid 10001 --ingroup rovana rovana && \
    mkdir -p /data && \
    chown -R rovana:rovana /app /data

USER rovana

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=3).getcode() == 200 else 1)"

# IMPORTANT: Keep --workers 1 until WebSocket connection manager and diagnostics move to a shared Redis broker.
ENTRYPOINT ["python", "/app/backend/docker_entrypoint.py"]
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
