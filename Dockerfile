# ---------------------------------------------------------------------------
# Kisan Mitra — single container for Google Cloud Run.
#
# Two stages:
#   1) node  — build the React frontend into static files
#   2) python — run the FastAPI backend, which also serves those static files
#
# Result: ONE image, ONE Cloud Run URL serving both the UI and the /api routes.
# The frontend is built with VITE_API_BASE_URL="" so it calls the API on the
# same origin (no CORS juggling, no second deploy).
# ---------------------------------------------------------------------------

# ---- Stage 1: build the frontend ----
FROM node:20-slim AS frontend-build
WORKDIR /frontend

# Install deps first (better layer caching)
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

# Build. Empty API base => frontend calls /api/... on the same origin.
COPY frontend/ ./
ENV VITE_API_BASE_URL=""
RUN npm run build


# ---- Stage 2: python backend ----
FROM python:3.12-slim AS runtime
WORKDIR /app

# System certs for outbound HTTPS (Gemini + Open-Meteo). slim images are fine,
# but we keep pip lean and clean up apt caches.
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Install Python deps
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

# Copy backend source (agent.py + api.py)
COPY backend/ ./

# Copy the built frontend into ./static — api.py mounts this at "/"
COPY --from=frontend-build /frontend/dist ./static

# Cloud Run provides $PORT (defaults to 8080). Bind to it.
ENV PORT=8080
EXPOSE 8080

# Start the API. Cloud Run sets $PORT; we pass it to uvicorn.
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8080}"]
