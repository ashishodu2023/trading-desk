"""DATABASE_URL normalization and CORS helpers for Railway / Vercel."""

from apps.backend.app.config import cors_allow_origin_regex, normalize_database_url


def test_normalize_postgres_url() -> None:
    assert (
        normalize_database_url("postgresql://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )


def test_normalize_postgres_scheme() -> None:
    assert (
        normalize_database_url("postgres://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )


def test_normalize_keeps_psycopg() -> None:
    url = "postgresql+psycopg://u:p@host:5432/db"
    assert normalize_database_url(url) == url


def test_live_trading_stays_off(monkeypatch) -> None:
    monkeypatch.setenv("LIVE_TRADING", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from apps.backend.app.config import get_settings

    assert get_settings().live_trading_enabled is False


def test_cors_defaults_include_vercel_and_stampfill(monkeypatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    pattern = cors_allow_origin_regex()
    assert "vercel\\.app" in pattern
    assert "stampfill\\.com" in pattern


def test_cors_origins_env_appended(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://custom.example")
    pattern = cors_allow_origin_regex()
    assert "https://custom\\.example" in pattern

