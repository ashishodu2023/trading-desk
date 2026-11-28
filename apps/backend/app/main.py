"""FastAPI entrypoint for the paper trading desk."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.backend.app.api import router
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


app = FastAPI(title="Daymark", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api")
app.include_router(platform_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {
        "service": "daymark",
        "product": "Daymark",
        "live_trading": False,
        "api": "/api/health",
        "react_desk": "http://127.0.0.1:5173",
        "chart_desk": "http://127.0.0.1:4173",
        "note": "Daymark never submits live broker orders from this process. Approve hashed proposals for paper fills only.",
    }
