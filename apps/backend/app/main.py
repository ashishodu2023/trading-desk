"""FastAPI entrypoint for the Daymark paper trading desk."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from apps.backend.app.api import router
from apps.backend.app.config import FRONTEND_DIST
from apps.backend.app.platform_api import router as platform_router
from database.seed import seed
from database.session import init_db, session_scope
from services.workflow.machine import run_cycle


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with session_scope() as session:
        seed(session)
    if os.environ.get("TESTING") != "1":
        with session_scope() as session:
            run_cycle(session)
    yield


app = FastAPI(title="Daymark", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?|https://.*\.up\.railway\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api")
app.include_router(platform_router, prefix="/api")

_static_dir = FRONTEND_DIST if FRONTEND_DIST.is_dir() else None
_assets_dir = (_static_dir / "assets") if _static_dir else None


def _spa_index() -> FileResponse:
    assert _static_dir is not None
    return FileResponse(_static_dir / "index.html")


if _static_dir is not None:
    if _assets_dir is not None and _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

    @app.get("/")
    def index() -> FileResponse:
        return _spa_index()

    @app.get("/{full_path:path}")
    def spa(full_path: str) -> FileResponse:
        assert _static_dir is not None
        # Never shadow API routes (mounted above); this is a fallback for the SPA.
        candidate = (_static_dir / full_path).resolve()
        try:
            candidate.relative_to(_static_dir.resolve())
        except ValueError:
            return _spa_index()
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return _spa_index()
else:

    @app.get("/")
    def root() -> dict:
        return {
            "service": "daymark",
            "live_trading": False,
            "api": "/api/health",
            "note": "Build apps/frontend (npm run build) to serve the desk from this process.",
        }
