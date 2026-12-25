FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 NEXUS_IMPORT_SNAPSHOT=1 NEXUS_DB=/data/nexus.db PLAYWRIGHT_BROWSERS_PATH=/ms-playwright XDG_CONFIG_HOME=/tmp/.config XDG_CACHE_HOME=/home/nexus/.cache
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium
COPY app ./app
COPY scripts ./scripts
COPY data ./data
RUN groupadd --gid 10001 nexus \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin nexus \
    && mkdir -p /data /ms-playwright \
    && chown -R nexus:nexus /app /data /ms-playwright
USER nexus
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
