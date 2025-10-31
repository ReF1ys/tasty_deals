-- PostgreSQL schema for Anonymous Insights Platform
-- No PII: do not store IP, user-agent, employee_id, email, device IDs.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1) Categories dictionary
CREATE TABLE IF NOT EXISTS public.categories (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE
);

-- 2) Insights main table
CREATE TABLE IF NOT EXISTS public.insights (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    category_id     INTEGER NOT NULL REFERENCES public.categories(id) ON DELETE RESTRICT,
    text            TEXT NOT NULL CHECK (char_length(text) BETWEEN 3 AND 5000),
    sentiment       SMALLINT NOT NULL CHECK (sentiment BETWEEN -2 AND 2),
    image_path      TEXT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Service-only, optional: hashed_client_key allows dedup/abuse protection without deanonymization
    hashed_client_key BYTEA NULL
);

CREATE INDEX IF NOT EXISTS idx_insights_created_at ON public.insights (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_insights_category_created ON public.insights (category_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_insights_sentiment_created ON public.insights (sentiment, created_at DESC);

-- 3) Insight images (optional, for metadata/versioning)
CREATE TABLE IF NOT EXISTS public.insight_images (
    id           BIGSERIAL PRIMARY KEY,
    insight_id   UUID NOT NULL REFERENCES public.insights(id) ON DELETE CASCADE,
    object_key   TEXT NOT NULL,
    size_bytes   BIGINT NULL,
    mime_type    TEXT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_insight_images_insight_id ON public.insight_images (insight_id);

-- 4) Daily summaries
CREATE TABLE IF NOT EXISTS public.daily_summaries (
    summary_date     DATE PRIMARY KEY,
    total_insights   INTEGER NOT NULL,
    avg_sentiment    NUMERIC(4,3) NOT NULL,
    top_categories   JSONB NOT NULL,
    generated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 5) Materialized view for recent insights
CREATE MATERIALIZED VIEW IF NOT EXISTS public.mv_recent_insights AS
SELECT i.id,
       i.text,
       i.sentiment,
       i.image_path,
       i.created_at,
       c.name AS category
FROM public.insights i
JOIN public.categories c ON c.id = i.category_id
WHERE i.created_at >= now() - interval '7 days'
WITH NO DATA;

CREATE INDEX IF NOT EXISTS idx_mv_recent_insights_created ON public.mv_recent_insights (created_at DESC);

-- Helper function to refresh MV (can be run by scheduler/worker)
CREATE OR REPLACE FUNCTION public.refresh_mv_recent_insights()
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  REFRESH MATERIALIZED VIEW CONCURRENTLY public.mv_recent_insights;
END;$$;

-- Sample aggregation SQL (for worker)
-- INSERT INTO public.daily_summaries (summary_date, total_insights, avg_sentiment, top_categories, generated_at)
-- VALUES (
--   :date,
--   (SELECT COUNT(*) FROM public.insights WHERE created_at::date = :date),
--   (SELECT AVG(sentiment)::numeric(4,3) FROM public.insights WHERE created_at::date = :date),
--   (
--     SELECT jsonb_agg(x) FROM (
--       SELECT c.name AS category, COUNT(*) AS cnt
--       FROM public.insights i
--       JOIN public.categories c ON c.id = i.category_id
--       WHERE i.created_at::date = :date
--       GROUP BY c.name
--       ORDER BY cnt DESC
--       LIMIT 3
--     ) x
--   ),
--   now()
-- )
-- ON CONFLICT (summary_date) DO UPDATE SET
--   total_insights = EXCLUDED.total_insights,
--   avg_sentiment = EXCLUDED.avg_sentiment,
--   top_categories = EXCLUDED.top_categories,
--   generated_at = EXCLUDED.generated_at;
