FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System deps for psycopg2 and confluent-kafka
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc libpq-dev librdkafka-dev \
    && rm -rf /var/lib/apt/lists/*

COPY functions/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# API code
COPY functions/api /app/functions/api

# Static frontend
COPY web /app/web

EXPOSE 8080
CMD ["uvicorn", "functions.api.app_server:app", "--host", "0.0.0.0", "--port", "8080"]
