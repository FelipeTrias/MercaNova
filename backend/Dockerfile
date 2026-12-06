FROM python:3.12-slim

# uv instala las dependencias exactas de uv.lock (build reproducible).
COPY --from=astral/uv:0.12.8 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# ffmpeg: decodifica el audio del micrófono (webm/ogg/mp4) para faster-whisper.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Primero solo las dependencias, para aprovechar la caché de capas.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app

# Base de datos e índice de Chroma viven en un volumen (ver docker-compose.yml).
RUN mkdir -p /app/var /models/whisper

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
