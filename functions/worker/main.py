import json
import os
import time
import logging
import psycopg2
from psycopg2.extras import RealDictCursor
from confluent_kafka import Consumer, KafkaError

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("worker")

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP")
KAFKA_USERNAME = os.getenv("KAFKA_USERNAME")
KAFKA_PASSWORD = os.getenv("KAFKA_PASSWORD")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "insights-ingest")
KAFKA_GROUP = os.getenv("KAFKA_GROUP", "insights-workers")

PG_HOST = os.getenv("PG_HOST")
PG_PORT = int(os.getenv("PG_PORT", "6432"))
PG_DB = os.getenv("PG_DB")
PG_USER = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")


def pg_conn():
    return psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=PG_USER,
        password=PG_PASSWORD,
        connect_timeout=5,
    )


def ensure_category(cur, name: str) -> int:
    cur.execute("SELECT id FROM public.categories WHERE name = %(n)s", {"n": name})
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("INSERT INTO public.categories (name) VALUES (%(n)s) RETURNING id", {"n": name})
    return cur.fetchone()[0]


def insert_insight(cur, payload: dict):
    cat_id = ensure_category(cur, payload["category"])
    cur.execute(
        """
        INSERT INTO public.insights (category_id, text, sentiment, image_path, created_at, hashed_client_key)
        VALUES (%(category_id)s, %(text)s, %(sentiment)s, %(image_path)s, to_timestamp(%(ts)s), decode(%(hck)s, 'hex'))
        RETURNING id
        """,
        {
            "category_id": cat_id,
            "text": payload["text"],
            "sentiment": payload["sentiment"],
            "image_path": payload.get("image_path"),
            "ts": payload.get("created_at", int(time.time())),
            "hck": payload.get("hashed_client_key"),
        },
    )
    rid = cur.fetchone()[0]
    return rid


def commit_summary(cur, date_str: str):
    cur.execute(
        """
        WITH t AS (
          SELECT c.name AS category, COUNT(*) AS cnt
          FROM public.insights i
          JOIN public.categories c ON c.id = i.category_id
          WHERE i.created_at::date = %(d)s
          GROUP BY c.name
          ORDER BY cnt DESC
        )
        INSERT INTO public.daily_summaries (summary_date, total_insights, avg_sentiment, top_categories, generated_at)
        VALUES (
          %(d)s::date,
          (SELECT COUNT(*) FROM public.insights WHERE created_at::date = %(d)s),
          (SELECT AVG(sentiment)::numeric(4,3) FROM public.insights WHERE created_at::date = %(d)s),
          (SELECT coalesce(jsonb_agg(jsonb_build_object('category', category, 'cnt', cnt) ORDER BY cnt DESC), '[]'::jsonb) FROM (SELECT * FROM t LIMIT 3) q),
          now()
        )
        ON CONFLICT (summary_date) DO UPDATE SET
          total_insights = EXCLUDED.total_insights,
          avg_sentiment = EXCLUDED.avg_sentiment,
          top_categories = EXCLUDED.top_categories,
          generated_at = EXCLUDED.generated_at
        """,
        {"d": date_str},
    )


def run():
    conf = {
        "bootstrap.servers": KAFKA_BOOTSTRAP,
        "security.protocol": "SASL_SSL",
        "sasl.mechanisms": "SCRAM-SHA-512",
        "sasl.username": KAFKA_USERNAME,
        "sasl.password": KAFKA_PASSWORD,
        "group.id": KAFKA_GROUP,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    }
    consumer = Consumer(conf)
    consumer.subscribe([KAFKA_TOPIC])

    while True:
        msg = consumer.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() == KafkaError._PARTITION_EOF:
                continue
            log.error("Kafka error: %s", msg.error())
            continue
        try:
            payload = json.loads(msg.value().decode("utf-8"))
            with pg_conn() as conn:
                with conn.cursor() as cur:
                    rid = insert_insight(cur, payload)
                    # Optional: moderation step could go here
                    # Refresh summaries lazily (per-message cheap write)
                    date_str = time.strftime("%Y-%m-%d", time.gmtime(payload.get("created_at", int(time.time()))))
                    commit_summary(cur, date_str)
            consumer.commit(msg)
        except Exception as e:
            log.exception("Failed to process message: %s", e)
            time.sleep(1)


if __name__ == "__main__":
    run()
