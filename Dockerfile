# Daymark: build React desk, then serve it from FastAPI/uvicorn.
FROM node:20-bookworm-slim AS frontend
WORKDIR /src/apps/frontend
COPY apps/frontend/package.json apps/frontend/package-lock.json ./
RUN npm ci
COPY apps/frontend/ ./
RUN npm run build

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
COPY --from=frontend /src/apps/frontend/dist ./apps/frontend/dist

RUN mkdir -p /app/data \
    && useradd --create-home --uid 10001 daymark \
    && chown -R daymark:daymark /app
USER daymark

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn apps.backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
