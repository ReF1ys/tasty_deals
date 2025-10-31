FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc libpq-dev librdkafka-dev \
    && rm -rf /var/lib/apt/lists/*

COPY functions/worker/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY functions/worker /app/functions/worker

CMD ["python", "-m", "functions.worker.main"]
