from pathlib import Path

import json
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi import Request
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.core.config import ROOT, get_settings
from app.db.session import get_engine

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_engine()
    yield


app = FastAPI(
    title="FareRadar Pakistan",
    description="Domestic flight fare intelligence and LangChain tool-calling agent.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(router)

PRIVATE_KEYS = {
    "credits_spent", "budget", "monthly_budget", "month_used", "month_remaining", "hour_used",
    "hourly_limit", "reserved_credits", "credits_needed"
}
MAX_BODY_BYTES = 32 * 1024
RATE_LIMITS = {"/api/searches": 40, "/api/agent/query": 30, "/api/alerts/check": 20, "/api/clickout": 60}
RATE_WINDOW_SECONDS = 60
_hits: dict[tuple[str, str], deque] = defaultdict(deque)

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self' https://www.google.com; object-src 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self), payment=(), usb=()",
}


def _strip_private(value):
    if isinstance(value, str) and ("SerpApi credit" in value or "credit budget" in value.lower()):
        return "Live fare lookups are limited to protect the free quota."
    if isinstance(value, dict):
        return {k: _strip_private(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [_strip_private(v) for v in value]
    return value


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown"))


@app.middleware("http")
async def security_and_privacy(request: Request, call_next):
    path = request.url.path
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            response = JSONResponse(status_code=413, content={"detail": {"code": "PAYLOAD_TOO_LARGE", "message": "Request is too large. / Request bohat bari hai."}})
            for k, v in SECURITY_HEADERS.items():
                response.headers[k] = v
            return response
    limit = RATE_LIMITS.get(path)
    if os.environ.get("FARERADAR_DISABLE_RATE_LIMIT") == "1":
        limit = None
    if limit and request.method == "POST":
        now = time.monotonic()
        hits = _hits[(_client_key(request), path)]
        while hits and now - hits[0] > RATE_WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= limit:
            response = JSONResponse(status_code=429, content={"detail": {"code": "RATE_LIMITED", "message": "Too many requests. Please wait a minute and try again. / Bohat zyada requests. Ek minute baad dobara koshish karein."}})
            response.headers["Retry-After"] = "60"
            for k, v in SECURITY_HEADERS.items():
                response.headers[k] = v
            return response
        hits.append(now)

    response = await call_next(request)

    if path.startswith("/api") and "application/json" in response.headers.get("content-type", ""):
        body = b"".join([chunk async for chunk in response.body_iterator])
        try:
            data = json.loads(body)
            body = json.dumps(_strip_private(data), ensure_ascii=False).encode("utf-8")
        except ValueError:
            pass
        headers = dict(response.headers)
        headers.pop("content-length", None)
        response = Response(content=body, status_code=response.status_code, headers=headers, media_type="application/json")
    elif path.startswith("/api/") and response.status_code in (404, 405) and "text/html" in response.headers.get("content-type", ""):
        response = JSONResponse(status_code=response.status_code, content={"detail": {"code": "NOT_FOUND" if response.status_code == 404 else "METHOD_NOT_ALLOWED", "message": "This API path does not exist."}})
    for k, v in SECURITY_HEADERS.items():
        response.headers[k] = v
    return response


@app.exception_handler(Exception)
async def unhandled_error(_request: Request, exc: Exception):
    """Never send stack traces or internal details to the browser."""
    import logging

    logging.getLogger("fareradar").exception("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": {"code": "SERVER_ERROR", "message": "Something went wrong on our side. Please try again. / Hamari taraf se kuch masla ho gaya. Dobara koshish karein."}},
    )

FRONTEND_DIST = ROOT / "frontend" / "dist"


if FRONTEND_DIST.exists():
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.api_route("/api/{api_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def api_not_found(api_path: str, request: Request):
        full = "/api/" + api_path
        known = app.openapi().get("paths", {}).get(full)
        if known and request.method.lower() not in known:
            return JSONResponse(status_code=405, content={"detail": {"code": "METHOD_NOT_ALLOWED", "message": "This method is not allowed on this API path."}}, headers={"Allow": ", ".join(sorted(m.upper() for m in known))})
        return JSONResponse(status_code=404, content={"detail": {"code": "NOT_FOUND", "message": "This API path does not exist."}})

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        dist_root = FRONTEND_DIST.resolve()
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(dist_root):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    def root():
        return {
            "product": "FareRadar Pakistan",
            "docs": "/docs",
            "health": "/api/health/live",
            "note": "Frontend build not found. Run the Vite app or build frontend/dist.",
        }
