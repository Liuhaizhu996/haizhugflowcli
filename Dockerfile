# syntax=docker/dockerfile:1.7
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    GFLOW_CLI_HOME=/data/gflow \
    GFLOW_CLI_OUTPUT_DIR=/data/output

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gnupg tini xvfb \
       fonts-noto-cjk fonts-liberation \
    && curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
       | gpg --dearmor -o /usr/share/keyrings/google-chrome.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" \
       > /etc/apt/sources.list.d/google-chrome.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends google-chrome-stable \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN python -m pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin studio \
    && mkdir -p /data/gflow /data/output \
    && chown -R studio:studio /data /app

USER studio
EXPOSE 8000
VOLUME ["/data/gflow", "/data/output"]

HEALTHCHECK --interval=20s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]

ENTRYPOINT ["tini", "--"]
CMD ["xvfb-run", "-a", "gflow", "serve", "--host", "0.0.0.0", "--port", "8000"]
