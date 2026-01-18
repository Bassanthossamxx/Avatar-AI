## syntax=docker/dockerfile:1.6
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install system deps only if needed (kept minimal for faster, smaller image)
COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["gunicorn", "main:app","-k", "uvicorn.workers.UvicornWorker","--workers", "1","--bind", "0.0.0.0:8000","--timeout", "120","--keep-alive", "75"]
