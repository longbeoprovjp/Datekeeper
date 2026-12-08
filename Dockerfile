# Same Python version the app is developed and tested on
FROM python:3.14-slim

# tzdata so the TZ setting works (the food alarm uses the local clock)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# Run as an ordinary user, not root. uid 1000 is the usual first user on Linux, so a bind-mounted
# data folder stays owned by you instead of becoming root-owned.
RUN useradd --create-home --uid 1000 app \
    && mkdir /data \
    && chown app:app /data

WORKDIR /srv
# OCR=0 leaves out date reading from photos (saves about 200 MB): docker compose build --build-arg OCR=0
ARG OCR=1
COPY requirements.txt requirements-ocr.txt ./
RUN pip install --no-cache-dir -r "$([ "$OCR" = 1 ] && echo requirements-ocr.txt || echo requirements.txt)"
COPY app ./app
COPY scripts/reset_password.py ./scripts/

ENV DB_PATH=/data/calendar.db \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000

# `docker ps` shows (healthy) once the app answers (/api/auth works with or without a password set)
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/auth', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
