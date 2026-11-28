# Stampfill API for Railway. Frontend deploys separately on Vercel.
FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PORT=8000

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY apps ./apps
COPY bot ./bot
COPY chart-desk ./chart-desk
COPY config ./config
COPY database ./database
COPY services ./services
COPY package.json ./

RUN mkdir -p /app/data \
    && useradd --create-home --uid 10001 stampfill \
    && chown -R stampfill:stampfill /app
USER stampfill

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn apps.backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
