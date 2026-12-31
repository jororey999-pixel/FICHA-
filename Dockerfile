FROM denoland/deno:bin AS deno
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=deno /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py index.html ./

ENV PORT=5000 \
    DOWNLOAD_DIR=/tmp/ficha_downloads \
    AUTO_CLEANUP=1 \
    ALLOW_CORS=1 \
    MAX_FILESIZE=200MB

EXPOSE 5000
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 8 --timeout 120 app:app"]
