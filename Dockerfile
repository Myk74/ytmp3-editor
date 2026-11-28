# YTMP3 Editor als Docker-Container – Oberfläche im Browser unter http://<server>:8765
#   /data   Einstellungen, Profile, Verlauf, Temp-Dateien
#   /music  Zielordner für fertige Tracks (weitere Ordner beliebig einbinden, z. B. /downloads)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    YTMP3_CONTAINER=1 \
    YTMP3_HOME=/data \
    YTMP3_MUSIC_DIR=/music

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-docker.txt .
RUN pip install -r requirements-docker.txt

COPY ytmp3 ./ytmp3
COPY web ./web

RUN mkdir -p /data /music
VOLUME ["/data", "/music"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/', timeout=4)"

CMD ["python", "-m", "ytmp3", "--no-open", "--host", "0.0.0.0", "--port", "8765"]
