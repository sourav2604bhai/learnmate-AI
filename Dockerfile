FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/
COPY scripts/ scripts/


RUN mkdir -p /data/uploads

ENV LEARNMATE_DB_PATH=/data/learnmate.db \
    LEARNMATE_UPLOAD_DIR=/data/uploads \
    LEARNMATE_STORAGE_BACKEND=local \
    LEARNMATE_SECURE_COOKIES=true

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')" || exit 1

# Keep 1 worker when using SQLite + in-memory WebSocket room maps
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
