# Treewise production image
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    TREEWISE_DATA_DIR=/data

WORKDIR /app

# gosu lets the entrypoint fix mounted-volume ownership as root and then drop
# privileges before starting the app.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system treewise \
    && useradd --system --gid treewise --home-dir /home/treewise --create-home treewise \
    && mkdir -p /data \
    && chown treewise:treewise /data

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=treewise:treewise app.py currencies.txt random-words.txt ./
COPY --chown=treewise:treewise treewise ./treewise
COPY --chown=treewise:treewise web ./web
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/api/health', timeout=3)" || exit 1

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]

# One worker: storage is JSON/JSONL with an in-process lock. Threads handle
# concurrent requests without introducing multiple file-writing processes.
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --timeout 60 --access-logfile - --error-logfile - --bind 0.0.0.0:${PORT:-8000} app:app"]
