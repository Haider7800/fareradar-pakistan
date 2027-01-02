from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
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
    allow_origins=settings.cors_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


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
