FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8090 \
    IBHAN_DATA_DIR=/app/data

WORKDIR /app

COPY site/ /app/site/
COPY tools/server.py /app/tools/server.py

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

USER appuser

VOLUME ["/app/data"]
EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8090\")}/healthz', timeout=3)"

# Single-instance, single-process runtime while SQLite and file writes remain local
CMD ["python", "tools/server.py"]
