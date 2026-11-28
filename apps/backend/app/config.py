"""Runtime settings. Live trading is hard-off in this iteration."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"
FRONTEND_DIST = ROOT / "apps" / "frontend" / "dist"

# Local Vite, Railway preview hosts, Vercel previews/production, stampfill.com.
_DEFAULT_CORS_ORIGIN_REGEX = (
    r"https?://(localhost|127\.0\.0\.1)(:\d+)?|"
    r"https://.*\.up\.railway\.app|"
    r"https://.*\.vercel\.app|"
    r"https://([a-z0-9-]+\.)?stampfill\.com"
)


def normalize_database_url(url: str) -> str:
    """Accept Railway/Heroku-style postgres URLs for SQLAlchemy + psycopg."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url.split("://", 1)[0]:
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def cors_allow_origin_regex() -> str:
    """Build an origin regex from CORS_ORIGINS plus safe defaults."""
    extras = [part.strip() for part in os.environ.get("CORS_ORIGINS", "").split(",") if part.strip()]
    if not extras:
        return _DEFAULT_CORS_ORIGIN_REGEX
    escaped = "|".join(re.escape(origin.rstrip("/")) for origin in extras)
    return f"{_DEFAULT_CORS_ORIGIN_REGEX}|{escaped}"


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
