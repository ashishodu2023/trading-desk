"""Engine and sessions. SQLite by default; PostgreSQL when DATABASE_URL says so."""

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from apps.backend.app.config import get_settings

engine = None
SessionLocal: sessionmaker[Session] | None = None
_current_url: str | None = None


def configure(url: str | None = None) -> None:
    global engine, SessionLocal, _current_url
    target = url or get_settings().database_url
    if engine is not None:
        engine.dispose()
    connect_args: dict = {}
    if target.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(target, connect_args=connect_args, future=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _sqlite_fk(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=True, future=True)
    _current_url = target


def get_engine():
    url = get_settings().database_url
    if engine is None or _current_url != url:
        configure(url)
    return engine


def get_sessionmaker() -> sessionmaker[Session]:
    get_engine()
    assert SessionLocal is not None
    return SessionLocal


def _ensure_columns() -> None:
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    json_type = "JSONB" if engine.dialect.name == "postgresql" else "JSON"

    def names(table: str) -> set[str]:
        if not inspector.has_table(table):
            return set()
        return {column["name"] for column in inspector.get_columns(table)}

    statements: list[str] = []
    instruments = names("instruments")
    if instruments and "multiplier" not in instruments:
        statements.append("ALTER TABLE instruments ADD COLUMN multiplier NUMERIC(18, 4) DEFAULT 1")
    if instruments and "session_calendar" not in instruments:
        statements.append("ALTER TABLE instruments ADD COLUMN session_calendar VARCHAR(32) DEFAULT 'us_cash'")
    if instruments and "trading_status" not in instruments:
        statements.append("ALTER TABLE instruments ADD COLUMN trading_status VARCHAR(16) DEFAULT 'open'")
    profiles = names("risk_profiles")
    if profiles and "max_gross_exposure_pct" not in profiles:
        statements.append(
            "ALTER TABLE risk_profiles ADD COLUMN max_gross_exposure_pct NUMERIC(12, 8) DEFAULT 0.5"
        )
    signals = names("signals")
    if signals and "research" not in signals:
        statements.append(f"ALTER TABLE signals ADD COLUMN research {json_type}")
    if not statements:
        return
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def _ensure_perf_indexes() -> None:
    from sqlalchemy import text

    statements = [
        "CREATE INDEX IF NOT EXISTS ix_market_quotes_instrument_as_of ON market_quotes (instrument_id, as_of)",
        "CREATE INDEX IF NOT EXISTS ix_market_bars_instrument_time ON market_bars (instrument_id, bar_time)",
        "CREATE INDEX IF NOT EXISTS ix_trade_proposals_status_expires ON trade_proposals (status, expires_at)",
        "CREATE INDEX IF NOT EXISTS ix_orders_account_status ON orders (account_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_signals_account_created ON signals (account_id, created_at)",
        "CREATE INDEX IF NOT EXISTS ix_approvals_proposal_created ON approvals (proposal_id, created_at)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def init_db() -> None:
    from database.models import Base, SchemaMigration
    from services.util import utcnow

    get_engine()
    Base.metadata.create_all(engine)
    _ensure_columns()
    _ensure_perf_indexes()
    session = get_sessionmaker()()
    try:
        for version in ("001_initial", "002_platform", "003_edges", "004_perf"):
            existing = session.query(SchemaMigration).filter_by(version=version).one_or_none()
            if existing is None:
                session.add(SchemaMigration(version=version, applied_at=utcnow()))
        session.commit()
    finally:
        session.close()


@contextmanager
def session_scope():
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
