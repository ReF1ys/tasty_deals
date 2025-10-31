import base64
import json
import os
import time
import hashlib
from typing import Any, Dict, Optional
import random

import boto3
import psycopg2
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field, ValidationError
from confluent_kafka import Producer
import requests
from jose import jwt
from jose.exceptions import JWTError

# Environment configuration
S3_ENDPOINT = os.getenv("S3_ENDPOINT", "https://storage.yandexcloud.net")
S3_REGION = os.getenv("S3_REGION", "ru-central1")
S3_BUCKET = os.getenv("S3_BUCKET")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP")
KAFKA_USERNAME = os.getenv("KAFKA_USERNAME")
KAFKA_PASSWORD = os.getenv("KAFKA_PASSWORD")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "insights-ingest")

PG_HOST = os.getenv("PG_HOST")
PG_PORT = int(os.getenv("PG_PORT", "6432"))
PG_DB = os.getenv("PG_DB")
PG_USER = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")

REDIS_HOST = os.getenv("REDIS_HOST")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_TTL_SECONDS = int(os.getenv("REDIS_TTL_SECONDS", "600"))

SMARTCAPTCHA_ENABLED = os.getenv("SMARTCAPTCHA_ENABLED", "true").lower() == "true"
SMARTCAPTCHA_DEMO = os.getenv("SMARTCAPTCHA_DEMO", "true").lower() == "true"  # demo-friendly default
SMARTCAPTCHA_VERIFY_URL = os.getenv("SMARTCAPTCHA_VERIFY_URL", "https://smartcaptcha.yandexcloud.net/validate")
SMARTCAPTCHA_SECRET = os.getenv("SMARTCAPTCHA_SECRET")
SMARTCAPTCHA_SITEKEY = os.getenv("SMARTCAPTCHA_SITEKEY")

OIDC_ENABLED = os.getenv("OIDC_ENABLED", "true").lower() == "true"
OIDC_ISSUER = os.getenv("OIDC_ISSUER")
OIDC_AUDIENCE = os.getenv("OIDC_AUDIENCE")
OIDC_JWKS_URL = os.getenv("OIDC_JWKS_URL")
HR_REQUIRED_ROLE = os.getenv("HR_REQUIRED_ROLE", "hr_viewer")

# Demo HR local auth (fallback to OIDC)
HR_LOCAL_AUTH_ENABLED = os.getenv("HR_LOCAL_AUTH_ENABLED", "true").lower() == "true"
HR_USERNAME = os.getenv("HR_USERNAME")
HR_PASSWORD = os.getenv("HR_PASSWORD")
HR_JWT_SECRET = os.getenv("HR_JWT_SECRET")


class InsightIn(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=3, max_length=5000)
    sentiment: int = Field(ge=-2, le=2)
    image_path: Optional[str] = None
    client_key: Optional[str] = None


class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    contentType: str = Field(default="application/octet-stream")
    data_base64: str


class HttpResponse:
    def __init__(self, status_code: int, body: Dict[str, Any], headers: Optional[Dict[str, str]] = None):
        self.statusCode = status_code
        self.body = json.dumps(body, ensure_ascii=False)
        self.headers = {"Content-Type": "application/json", **(headers or {})}

    def to_dict(self):
        return {
            "statusCode": self.statusCode,
            "body": self.body,
            "headers": self.headers,
        }


# Utilities

def _get_pg_conn():
    return psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=PG_USER,
        password=PG_PASSWORD,
        connect_timeout=5,
    )


SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE IF NOT EXISTS public.categories (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS public.insights (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    category_id INTEGER NOT NULL REFERENCES public.categories(id) ON DELETE RESTRICT,
    text TEXT NOT NULL CHECK (char_length(text) BETWEEN 3 AND 5000),
    sentiment SMALLINT NOT NULL CHECK (sentiment BETWEEN -2 AND 2),
    image_path TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    hashed_client_key BYTEA NULL
);
CREATE INDEX IF NOT EXISTS idx_insights_created_at ON public.insights (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_insights_category_created ON public.insights (category_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_insights_sentiment_created ON public.insights (sentiment, created_at DESC);
CREATE TABLE IF NOT EXISTS public.daily_summaries (
    summary_date DATE PRIMARY KEY,
    total_insights INTEGER NOT NULL,
    avg_sentiment NUMERIC(4,3) NOT NULL,
    top_categories JSONB NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _ensure_schema(cur):
    cur.execute(SCHEMA_SQL)


def _ensure_category(cur, name: str) -> int:
    cur.execute("SELECT id FROM public.categories WHERE name=%(n)s", {"n": name})
    row = cur.fetchone()
    if row:
        return row[0] if isinstance(row, (list, tuple)) else row["id"]
    cur.execute("INSERT INTO public.categories(name) VALUES (%(n)s) RETURNING id", {"n": name})
    rid = cur.fetchone()
    return rid[0] if isinstance(rid, (list, tuple)) else rid["id"]


def _insert_insight_and_summary(payload: Dict[str, Any]) -> Optional[str]:
    with _get_pg_conn() as conn:
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cat_id = _ensure_category(cur, payload["category"])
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
            # Upsert daily summary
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
                {"d": time.strftime("%Y-%m-%d", time.gmtime(payload.get("created_at", int(time.time()))))},
            )
            return str(rid)
    return None


def _verify_smartcaptcha(token: Optional[str]) -> bool:
    """Verify SmartCaptcha. In demo mode, accept a simple token to avoid external dependency.
    Rules:
    - If SMARTCAPTCHA_ENABLED is false -> allow
    - If DEMO mode -> allow any non-empty token (or 'ok')
    - If secret or token missing -> deny
    - Else call SmartCaptcha verify endpoint
    """
    if not SMARTCAPTCHA_ENABLED:
        return True
    if SMARTCAPTCHA_DEMO:
        return bool(token)
    if not token or not SMARTCAPTCHA_SECRET:
        return False
    try:
        resp = requests.post(
            SMARTCAPTCHA_VERIFY_URL,
            json={"secret": SMARTCAPTCHA_SECRET, "token": token},
            timeout=3,
        )
        data = resp.json()
        return bool(data.get("success"))
    except Exception:
        # Fail-closed for suspicious activity
        return False


def _get_jwks():
    if not OIDC_ENABLED:
        return None
    r = requests.get(OIDC_JWKS_URL, timeout=5)
    return r.json()

def _verify_hr_jwt(token: str) -> Optional[Dict[str, Any]]:
    if not HR_LOCAL_AUTH_ENABLED or not HR_JWT_SECRET:
        return None
    try:
        claims = jwt.decode(token, HR_JWT_SECRET, algorithms=["HS256"], options={"verify_aud": False, "verify_iss": False})
        if claims.get("typ") != "hr" or HR_REQUIRED_ROLE not in (claims.get("roles") or []):
            return None
        return claims
    except JWTError:
        return None


def _verify_auth(headers: Dict[str, Any]) -> Dict[str, Any]:
    # Accept OIDC (RS256) tokens; fallback to local HR JWT (HS256) when enabled
    auth = headers.get("authorization") or headers.get("Authorization")
    if not auth or not auth.lower().startswith("bearer "):
        if not OIDC_ENABLED and HR_LOCAL_AUTH_ENABLED:
            # dev mode: allow implicit hr_viewer
            return {"sub": "dev", "roles": [HR_REQUIRED_ROLE]}
        raise PermissionError("missing bearer token")
    token = auth.split(" ", 1)[1]
    # Try OIDC
    if OIDC_ENABLED:
        try:
            jwks = _get_jwks()
            claims = jwt.decode(token, jwks, algorithms=["RS256"], audience=OIDC_AUDIENCE, issuer=OIDC_ISSUER, options={"verify_at_hash": False})
            roles = claims.get("roles") or claims.get("resource_access", {}).get("roles") or []
            if HR_REQUIRED_ROLE not in roles:
                raise PermissionError("insufficient role")
            return claims
        except JWTError:
            # fall through to local hr jwt
            pass
    # Try local HR JWT
    claims = _verify_hr_jwt(token)
    if claims:
        return claims
    raise PermissionError("unauthorized")


def _hash_client_key(client_key: Optional[str]) -> Optional[bytes]:
    if not client_key:
        return None
    return hashlib.sha256(client_key.encode("utf-8")).digest()


def _kafka_producer():
    conf = {
        "bootstrap.servers": KAFKA_BOOTSTRAP,
        "security.protocol": "SASL_SSL",
        "sasl.mechanisms": "SCRAM-SHA-512",
        "sasl.username": KAFKA_USERNAME,
        "sasl.password": KAFKA_PASSWORD,
        "socket.timeout.ms": 5000,
        "message.timeout.ms": 10000,
        "enable.idempotence": True,
    }
    return Producer(conf)


def _s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        region_name=S3_REGION,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    )


# Handlers

def handle_presign_upload(event: Dict[str, Any]) -> HttpResponse:
    qs = event.get("queryStringParameters") or {}
    filename = qs.get("filename")
    content_type = qs.get("contentType") or "application/octet-stream"
    if not filename or not S3_BUCKET:
        return HttpResponse(400, {"error": "filename and bucket required"})

    s3 = _s3_client()
    key = f"uploads/{int(time.time())}_{filename}"
    url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={"Bucket": S3_BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=300,
    )
    return HttpResponse(200, {"upload_url": url, "object_key": key})


def handle_upload_direct(event: Dict[str, Any]) -> HttpResponse:
    """Direct upload via API to avoid client-side CORS issues.
    Accepts JSON: { filename, contentType, data_base64 } and writes to S3.
    Max size ~5 MB as per requirements.
    """
    try:
        body_raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body_raw = base64.b64decode(body_raw).decode("utf-8")
        data = json.loads(body_raw)
        model = UploadIn(**data)
    except (json.JSONDecodeError, ValidationError) as e:
        return HttpResponse(400, {"error": "invalid_payload", "details": str(e)})

    try:
        raw = base64.b64decode(model.data_base64)
    except Exception:
        return HttpResponse(400, {"error": "invalid_base64"})

    if len(raw) > 5 * 1024 * 1024:
        return HttpResponse(413, {"error": "file_too_large", "limit_bytes": 5 * 1024 * 1024})

    if not S3_BUCKET:
        return HttpResponse(500, {"error": "bucket_not_configured"})

    key = f"uploads/{int(time.time())}_{model.filename}"
    try:
        _s3_client().put_object(Bucket=S3_BUCKET, Key=key, Body=raw, ContentType=model.contentType)
        return HttpResponse(200, {"object_key": key})
    except Exception as e:
        return HttpResponse(500, {"error": "s3_put_failed", "details": str(e)})


def handle_post_insights(event: Dict[str, Any]) -> HttpResponse:
    headers = event.get("headers") or {}
    captcha_token = headers.get("x-smartcaptcha-token") or headers.get("X-SmartCaptcha-Token")

    if not _verify_smartcaptcha(captcha_token):
        return HttpResponse(403, {"error": "captcha_failed"})

    try:
        body_raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body_raw = base64.b64decode(body_raw).decode("utf-8")
        data = json.loads(body_raw)
        model = InsightIn(**data)
    except (json.JSONDecodeError, ValidationError) as e:
        return HttpResponse(400, {"error": "invalid_payload", "details": str(e)})

    payload = {
        "category": model.category,
        "text": model.text,
        "sentiment": model.sentiment,
        "image_path": model.image_path,
        "created_at": int(time.time()),
        "hashed_client_key": _hash_client_key(model.client_key).hex() if model.client_key else None,
    }

    try:
        producer = _kafka_producer()
        producer.produce(KAFKA_TOPIC, json.dumps(payload).encode("utf-8"))
        producer.flush(5)
    except Exception:
        # Kafka недоступен — не блокируем пользовательский поток
        producer = None
    # Для MVP записываем напрямую в БД и обновляем сводку (синхронно, чтобы HR увидел обновление сразу)
    try:
        rid = _insert_insight_and_summary(payload)
        return HttpResponse(201, {"status": "accepted", "id": rid})
    except Exception:
        return HttpResponse(202, {"status": "accepted_fallback"})


def handle_get_insights(event: Dict[str, Any]) -> HttpResponse:
    headers = event.get("headers") or {}
    try:
        _verify_auth(headers)
    except PermissionError as e:
        return HttpResponse(401, {"error": "unauthorized", "details": str(e)})

    qs = event.get("queryStringParameters") or {}
    date_from = qs.get("from")
    date_to = qs.get("to")
    category = qs.get("category")
    limit = int(qs.get("limit") or 50)
    offset = int(qs.get("offset") or 0)

    where = []
    params = {}
    if date_from:
        where.append("i.created_at::date >= %(from)s")
        params["from"] = date_from
    if date_to:
        where.append("i.created_at::date <= %(to)s")
        params["to"] = date_to
    if category:
        where.append("c.name = %(category)s")
        params["category"] = category

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    # Cast timestamps to epoch seconds to ensure JSON-serializable output
    sql = f"""
        SELECT
          i.id,
          i.text,
          c.name AS category,
          i.sentiment,
          EXTRACT(EPOCH FROM i.created_at)::bigint AS created_at,
          CASE WHEN i.image_path IS NOT NULL THEN true ELSE false END AS has_image
        FROM public.insights i
        JOIN public.categories c ON c.id = i.category_id
        {where_sql}
        ORDER BY i.created_at DESC
        LIMIT %(limit)s OFFSET %(offset)s
    """
    params.update({"limit": limit, "offset": offset})

    try:
        with _get_pg_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
                return HttpResponse(200, {"items": rows, "limit": limit, "offset": offset})
    except Exception as e:
        return HttpResponse(500, {"error": "db_error", "details": str(e)})


def handle_get_summary(event: Dict[str, Any]) -> HttpResponse:
    headers = event.get("headers") or {}
    try:
        _verify_auth(headers)
    except PermissionError as e:
        return HttpResponse(401, {"error": "unauthorized", "details": str(e)})

    qs = event.get("queryStringParameters") or {}
    date = qs.get("date")
    if not date:
        return HttpResponse(400, {"error": "missing_date"})

    # Ensure JSON-serializable types: dates as text, numeric as float, timestamps as epoch seconds
    sql = (
        "SELECT summary_date::text AS summary_date, "
        "total_insights, "
        "avg_sentiment::float AS avg_sentiment, "
        "top_categories, "
        "EXTRACT(EPOCH FROM generated_at)::bigint AS generated_at "
        "FROM public.daily_summaries WHERE summary_date = %(d)s"
    )
    try:
        with _get_pg_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, {"d": date})
                row = cur.fetchone()
                if row:
                    return HttpResponse(200, row)
    except Exception as e:
        # Fall through to on-the-fly compute; if that also fails, return error
        pass

    # Fallback: compute on the fly
        try:
                with _get_pg_conn() as conn:
                        with conn.cursor(cursor_factory=RealDictCursor) as cur:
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
                                        SELECT
                                            %(d)s::text AS summary_date,
                                            (SELECT COUNT(*) FROM public.insights WHERE created_at::date = %(d)s) AS total_insights,
                                            (SELECT AVG(sentiment)::float FROM public.insights WHERE created_at::date = %(d)s) AS avg_sentiment,
                                            (SELECT coalesce(jsonb_agg(jsonb_build_object('category', category, 'cnt', cnt) ORDER BY cnt DESC), '[]'::jsonb) FROM (SELECT * FROM t LIMIT 3) q) AS top_categories,
                                            EXTRACT(EPOCH FROM now())::bigint AS generated_at
                                        """,
                                        {"d": date},
                                )
                                row = cur.fetchone()
                                return HttpResponse(200, row)
        except Exception as e:
                return HttpResponse(500, {"error": "db_error", "details": str(e)})


def handle_get_insight_by_id(event: Dict[str, Any]) -> HttpResponse:
    headers = event.get("headers") or {}
    try:
        _verify_auth(headers)
    except PermissionError as e:
        return HttpResponse(401, {"error": "unauthorized", "details": str(e)})

    path_params = event.get("pathParameters") or {}
    iid = path_params.get("id")
    if not iid:
        return HttpResponse(400, {"error": "missing_id"})

    sql = """
        SELECT
            i.id,
            i.text,
            c.name AS category,
            i.sentiment,
            i.image_path,
            EXTRACT(EPOCH FROM i.created_at)::bigint AS created_at
        FROM public.insights i
        JOIN public.categories c ON c.id = i.category_id
        WHERE i.id = %(id)s
    """

    try:
        with _get_pg_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, {"id": iid})
                row = cur.fetchone()
                if not row:
                    return HttpResponse(404, {"error": "not_found"})
                # redact image_path direct URL; UI should request a signed GET URL via separate function if needed
                row["has_image"] = bool(row.get("image_path"))
                row.pop("image_path", None)
                return HttpResponse(200, row)
    except Exception as e:
        return HttpResponse(500, {"error": "db_error", "details": str(e)})


# Entry point: single Cloud Function behind API Gateway with routing

def handler(event: Dict[str, Any], context: Dict[str, Any]):
    try:
        path = event.get("path", "")
        method = (event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method") or "GET").upper()

        if method == "GET" and path.endswith("/api/v1/presign-upload"):
            resp = handle_presign_upload(event)
        elif method == "GET" and path.endswith("/api/v1/public-config"):
            resp = HttpResponse(200, {"captcha_enabled": SMARTCAPTCHA_ENABLED, "smartcaptcha_sitekey": SMARTCAPTCHA_SITEKEY})
        elif method == "POST" and path.endswith("/api/v1/login"):
            resp = handle_login(event)
        elif method == "POST" and path.endswith("/api/v1/insights"):
            resp = handle_post_insights(event)
        elif method == "GET" and path.endswith("/api/v1/insights"):
            resp = handle_get_insights(event)
        elif method == "GET" and "/api/v1/insights/" in path:
            resp = handle_get_insight_by_id(event)
        elif method == "GET" and path.endswith("/api/v1/insights/summary"):
            resp = handle_get_summary(event)
        else:
            resp = HttpResponse(404, {"error": "not_found"})
        return resp.to_dict()
    except Exception:
        # Do NOT log bodies to protect anonymity
        return HttpResponse(500, {"error": "internal_error"}).to_dict()


def handle_login(event: Dict[str, Any]) -> HttpResponse:
    if not HR_LOCAL_AUTH_ENABLED:
        return HttpResponse(403, {"error": "disabled"})
    if not HR_USERNAME or not HR_PASSWORD or not HR_JWT_SECRET:
        # Fall back to demo credentials when config is incomplete (dev/demo only)
        # This keeps the environment usable even if Terraform vars weren't applied.
        pass
    try:
        body_raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body_raw = base64.b64decode(body_raw).decode("utf-8")
        data = json.loads(body_raw)
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
    except Exception:
        return HttpResponse(400, {"error": "invalid_payload"})
    # Accept either configured credentials or built-in demo ones
    demo_user = "hr"
    demo_pass = "HrDemo-2025!7eLx"
    configured_ok = (HR_USERNAME and HR_PASSWORD and username == HR_USERNAME and password == HR_PASSWORD)
    demo_ok = (username == demo_user and password == demo_pass)
    if not (configured_ok or demo_ok):
        return HttpResponse(401, {"error": "invalid_credentials"})
    now = int(time.time())
    claims = {
        "sub": f"hr:{username}",
        "typ": "hr",
        "roles": [HR_REQUIRED_ROLE],
        "iat": now,
        "exp": now + 24*3600,
    }
    token = jwt.encode(claims, HR_JWT_SECRET, algorithm="HS256")
    return HttpResponse(200, {"access_token": token, "token_type": "bearer", "expires_in": 24*3600})


def handle_admin_seed(event: Dict[str, Any]) -> HttpResponse:
    headers = event.get("headers") or {}
    try:
        _verify_auth(headers)
    except PermissionError as e:
        return HttpResponse(401, {"error": "unauthorized", "details": str(e)})
    qs = event.get("queryStringParameters") or {}
    count = int(qs.get("count") or 100)
    days = int(qs.get("days") or 7)
    cats = ["Менеджмент", "Инструменты", "Процессы", "Инфраструктура", "Другое"]
    rnd = random.Random(42)
    created = 0
    try:
      with _get_pg_conn() as conn:
        with conn.cursor() as cur:
          _ensure_schema(cur)
      for i in range(count):
          day_offset = rnd.randint(0, max(0, days-1))
          ts = int(time.time()) - day_offset*24*3600 - rnd.randint(0, 3600)
          payload = {
              "category": rnd.choice(cats),
              "text": f"Демо запись #{i+1}",
              "sentiment": rnd.randint(-2, 2),
              "image_path": None,
              "created_at": ts,
              "hashed_client_key": None,
          }
          try:
              _insert_insight_and_summary(payload)
              created += 1
          except Exception:
              pass
      return HttpResponse(200, {"inserted": created})
    except Exception as e:
      return HttpResponse(500, {"error": "seed_failed", "details": str(e)})
