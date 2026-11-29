FROM node:22-bookworm-slim AS web
WORKDIR /compilacion
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 SANJUANA_FRONTEND_DIR=/app/web CORS_ORIGINS=""
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt waitress==3.0.2
COPY backend/ ./
COPY --from=web /compilacion/dist/frontend/browser /app/web/browser
COPY iniciar-railway.sh /app/iniciar-railway.sh
USER 65534:65534
CMD ["/bin/sh", "/app/iniciar-railway.sh"]
