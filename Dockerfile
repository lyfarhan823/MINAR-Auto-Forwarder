# Production Dockerfile for MINAR Auto Forwarder & File Store Bot (Render-ready)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install FFmpeg (includes ffprobe) and build deps temporarily for TgCrypto wheel compilation if needed.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    gcc \
    libc6-dev \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt \
    && apt-get purge -y --auto-remove gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

# Create non-root runtime user and writable temp working directory.
RUN groupadd --system minar && useradd --system --gid minar --create-home minar \
    && mkdir -p /tmp/minar_work/jobs /tmp/minar_work/client \
    && chown -R minar:minar /tmp/minar_work /app

COPY --chown=minar:minar bot ./bot

USER minar

CMD ["python", "-m", "bot.main"]
