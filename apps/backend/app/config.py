"""Runtime settings. Live trading is hard-off in this iteration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"
FRONTEND_DIST = ROOT / "apps" / "frontend" / "dist"


def normalize_database_url(url: str) -> str:
    """Accept Railway/Heroku-style postgres URLs for SQLAlchemy + psycopg."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url.split("://", 1)[0]:
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str
    proposal_ttl_seconds: int = 30
    demo_proposal_ttl_seconds: int = 120
    quote_move_tolerance_bps: int = 100
    quote_max_age_seconds: int = 90
    # Ignored if the environment tries to turn it on. Paper dispatch only.
    live_trading_enabled: bool = False


def get_settings() -> Settings:
    url = os.environ.get("DATABASE_URL")
    if not url:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{DATA_DIR / 'trading.db'}"
    else:
        url = normalize_database_url(url)
    return Settings(
        database_url=url,
        proposal_ttl_seconds=int(os.environ.get("PROPOSAL_TTL_SECONDS", "30")),
        demo_proposal_ttl_seconds=int(os.environ.get("DEMO_PROPOSAL_TTL_SECONDS", "120")),
        quote_move_tolerance_bps=int(os.environ.get("QUOTE_MOVE_TOLERANCE_BPS", "100")),
        quote_max_age_seconds=int(os.environ.get("QUOTE_MAX_AGE_SECONDS", "90")),
        live_trading_enabled=False,
    )
