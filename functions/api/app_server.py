from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from typing import Dict

from .app import (
    handle_presign_upload,
    handle_upload_direct,
    handle_post_insights,
    handle_get_insights,
    handle_get_summary,
    handle_get_insight_by_id,
    handle_login,
    handle_admin_seed,
)

app = FastAPI(title="Insights API")

# Open CORS for demo. For production, restrict origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _req_to_event(request: Request, body_str: str | None = None, path_params: Dict[str, str] | None = None):
    headers = {k: v for k, v in request.headers.items()}
    qs = dict(request.query_params)
    event = {
        "httpMethod": request.method,
        "path": request.url.path,
        "headers": headers,
        "queryStringParameters": qs,
        "body": body_str,
        "isBase64Encoded": False,
        "pathParameters": path_params or {},
    }
    return event


@app.get("/api/v1/presign-upload")
async def presign_upload(request: Request):
    event = _req_to_event(request)
    resp = handle_presign_upload(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.get("/api/v1/public-config")
async def public_config():
    from .app import SMARTCAPTCHA_ENABLED, SMARTCAPTCHA_SITEKEY, SMARTCAPTCHA_DEMO
    sitekey = SMARTCAPTCHA_SITEKEY or ""
    # Consider a sitekey valid only if it looks like a real key (lengthy, not placeholder)
    def _looks_valid(sk: str) -> bool:
        try:
            return bool(sk) and len(sk.strip()) >= 24 and not sk.lower().startswith("sitekey-placeholder")
        except Exception:
            return False
    enabled = bool(SMARTCAPTCHA_ENABLED and _looks_valid(sitekey))
    return JSONResponse(status_code=200, content={
        "captcha_enabled": enabled,
        "smartcaptcha_sitekey": sitekey if enabled else None,
        "captcha_demo": bool(SMARTCAPTCHA_DEMO),
    })


@app.post("/api/v1/upload")
async def upload_direct(request: Request):
    body = await request.body()
    event = _req_to_event(request, body.decode("utf-8"))
    resp = handle_upload_direct(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.post("/api/v1/insights")
async def post_insights(request: Request):
    body = await request.body()
    event = _req_to_event(request, body.decode("utf-8"))
    resp = handle_post_insights(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.post("/api/v1/login")
async def login(request: Request):
    body = await request.body()
    event = _req_to_event(request, body.decode("utf-8"))
    resp = handle_login(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.get("/api/v1/insights")
async def get_insights(request: Request):
    event = _req_to_event(request)
    resp = handle_get_insights(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.get("/api/v1/insights/summary")
async def get_summary(request: Request):
    event = _req_to_event(request)
    resp = handle_get_summary(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.get("/api/v1/insights/{id}")
async def get_insight_by_id(id: str, request: Request):
    event = _req_to_event(request, path_params={"id": id})
    resp = handle_get_insight_by_id(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


@app.post("/api/v1/admin/seed")
async def admin_seed(request: Request):
    event = _req_to_event(request)
    resp = handle_admin_seed(event)
    return JSONResponse(status_code=resp.statusCode, content=resp.body and __import__("json").loads(resp.body))


# Serve static frontend from /app/web (mounted at root). API lives under /api/v1/*
app.mount("/", StaticFiles(directory="/app/web", html=True), name="web")
