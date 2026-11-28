# YTMP3 Editor als Docker-Container (Oberfläche im Browser unter http://localhost:8765)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    YTMP3_CONTAINER=1 \
    YTMP3_HOME=/data \
    YTMP3_HOST_ROOT=/host \
    YTMP3_BROWSE_ROOT=/host \
    YTMP3_MUSIC_DIR=/host/music/YTMP3

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-docker.txt .
RUN pip install -r requirements-docker.txt

COPY ytmp3 ./ytmp3
COPY web ./web

# /host: Laufwerke des Rechners (docker-start.bat), /data: Einstellungen, Verlauf, Temp
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8765/', timeout=4)"

CMD ["python", "-m", "ytmp3", "--no-open", "--host", "0.0.0.0", "--port", "8765"]
