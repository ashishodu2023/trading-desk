"""Local broker API-key store. Secrets stay on disk under data/; never returned by GET."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from apps.backend.app.config import ROOT
from bot.robinhood import MCP_URL, live_orders_allowed, probe_mcp
from bot.config import load_strategy

# Mutable for tests (monkeypatch). Runtime also honors BROKER_CREDENTIALS_PATH.
CREDS_PATH = ROOT / "data" / "broker_credentials.json"
DEFAULT_ALPACA_PAPER_BASE = "https://paper-api.alpaca.markets"
ALPACA_LIVE_HOSTS = {"api.alpaca.markets"}

# Fields accepted per broker. Values are never echoed back on read APIs.
BROKER_FIELDS: dict[str, list[str]] = {
    "alpaca": ["api_key", "api_secret", "base_url"],
    "ibkr": ["api_key", "api_secret", "host"],
    "schwab": ["api_key", "api_secret", "refresh_token"],
    "oanda": ["api_key", "account_id", "base_url"],
    "coinbase": ["api_key", "api_secret", "passphrase"],
    "kraken": ["api_key", "api_secret"],
    "robinhood": ["api_key", "api_secret"],
}


def _active_creds_path() -> Path:
    override = (os.environ.get("BROKER_CREDENTIALS_PATH") or "").strip()
    if override and CREDS_PATH == ROOT / "data" / "broker_credentials.json":
        return Path(override)
    return CREDS_PATH


def _ensure_parent() -> None:
    _active_creds_path().parent.mkdir(parents=True, exist_ok=True)


def _read_store() -> dict[str, Any]:
    path = _active_creds_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_store(data: dict[str, Any]) -> None:
    _ensure_parent()
    path = _active_creds_path()
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def normalize_alpaca_base_url(raw: str) -> str:
    """Coerce UI/env mistakes to the Alpaca practice host. Live hosts are never kept."""
    from urllib.parse import urlparse

    value = (raw or "").strip().split()[0] if (raw or "").strip() else ""
    if not value:
        return DEFAULT_ALPACA_PAPER_BASE
    if value.startswith("//"):
        value = f"https:{value}"
    elif "://" not in value:
        value = f"https://{value.lstrip('/')}"
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if host in ALPACA_LIVE_HOSTS or (host.endswith("alpaca.markets") and "paper" not in host):
        return DEFAULT_ALPACA_PAPER_BASE
    if parsed.scheme != "https" or "paper" not in host:
        return DEFAULT_ALPACA_PAPER_BASE
    return f"https://{host}{parsed.path or ''}".rstrip("/")


def save_credentials(broker_id: str, fields: dict[str, str]) -> dict[str, Any]:
    broker = broker_id.strip().lower()
    allowed = BROKER_FIELDS.get(broker)
    if allowed is None:
        return {"ok": False, "broker": broker, "message": "Unknown broker.", "live_trading": False}
    cleaned = {key: str(fields.get(key, "") or "").strip() for key in allowed}
    if broker == "alpaca" and "base_url" in cleaned:
        # Empty or live host → practice host so Save & connect can succeed.
        cleaned["base_url"] = normalize_alpaca_base_url(cleaned.get("base_url", ""))
    # Drop empty strings so partial updates do not wipe secrets unless explicit clear
    store = _read_store()
    previous = dict(store.get(broker) or {})
    for key, value in cleaned.items():
        if value:
            previous[key] = value
    if broker == "alpaca" and not previous.get("base_url"):
        previous["base_url"] = DEFAULT_ALPACA_PAPER_BASE
    store[broker] = previous
    _write_store(store)
    if broker == "alpaca":
        apply_alpaca_env()
    has_keys = bool(previous.get("api_key") and previous.get("api_secret"))
    return {
        "ok": True,
        "broker": broker,
        "saved_fields": [k for k, v in previous.items() if v],
        "credentials": has_keys,
        "status": "ready" if has_keys else "not_connected",
        "connected": False,
        "message": f"Saved credentials for {broker}. Secrets are not returned.",
        "live_trading": False,
    }


def clear_credentials(broker_id: str) -> dict[str, Any]:
    broker = broker_id.strip().lower()
    store = _read_store()
    store.pop(broker, None)
    _write_store(store)
    if broker == "alpaca":
        for key in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY", "ALPACA_PAPER_BASE_URL"):
            os.environ.pop(key, None)
    return {"ok": True, "broker": broker, "credentials": False, "live_trading": False}


def has_credentials(broker_id: str) -> bool:
    row = _read_store().get(broker_id.strip().lower()) or {}
    return bool(row.get("api_key") and row.get("api_secret"))


def credential_status(broker_id: str) -> dict[str, Any]:
    broker = broker_id.strip().lower()
    row = _read_store().get(broker) or {}
    fields = BROKER_FIELDS.get(broker, [])
    return {
        "broker": broker,
        "credentials": bool(row.get("api_key") and row.get("api_secret")),
        "fields_present": [name for name in fields if row.get(name)],
        "live_trading": False,
    }


def apply_alpaca_env() -> None:
    """Expose saved Alpaca keys to the process env used by the Alpaca adapter and data feed."""
    row = _read_store().get("alpaca") or {}
    if row.get("api_key"):
        os.environ["ALPACA_API_KEY"] = str(row["api_key"])
    if row.get("api_secret"):
        os.environ["ALPACA_SECRET_KEY"] = str(row["api_secret"])
    base = normalize_alpaca_base_url(str(row.get("base_url") or ""))
    os.environ["ALPACA_PAPER_BASE_URL"] = base


def test_connectivity(broker_id: str, *, live_phrase_message: str | None = None) -> dict[str, Any]:
    """Connectivity stub. Alpaca hits paper account; Robinhood probes MCP; others stub."""
    broker = broker_id.strip().lower()
    if broker in {"paper", "local"}:
        return {
            "ok": True,
            "broker": broker,
            "mode": "ready",
            "status": "connected",
            "connected": True,
            "message": "Stampfill local book is always available. No API keys required.",
            "credentials": False,
            "live_trading": False,
        }
    status = credential_status(broker)
    if broker == "alpaca":
        apply_alpaca_env()
        from services.broker_adapters.alpaca_paper import alpaca_summary

        summary = alpaca_summary()
        return {
            "ok": bool(summary.get("connected")),
            "broker": "alpaca",
            "mode": summary.get("mode") or "ready",
            "status": summary.get("status"),
            "connected": bool(summary.get("connected")),
            "message": summary.get("message"),
            "credentials": summary.get("credentials"),
            "live_trading": False,
            "account": summary.get("account"),
            "positions": summary.get("positions") or [],
            "quotes": summary.get("quotes") or [],
        }
    if broker == "robinhood":
        config = load_strategy()
        probe = probe_mcp(MCP_URL)
        live = live_orders_allowed(config, live_phrase_message)
        return {
            "ok": bool(probe.get("ok")),
            "broker": "robinhood",
            "mode": "ready",
            "status": "ready" if probe.get("ok") else "not_connected",
            "message": probe.get("message"),
            "mcp_probe": probe,
            "credentials": status["credentials"],
            "live_orders_allowed_now": False if not live else True,
            "live_gate": (
                'Live stays hard-off unless config mode is "live" and the message contains '
                f'the exact phrase "{config.get("live_phrase", "place live orders")}".'
            ),
            "live_trading": False,
            "note": "Robinhood stub never places orders from this connectivity test.",
        }
    if broker not in BROKER_FIELDS:
        return {"ok": False, "broker": broker, "message": "Unknown broker.", "live_trading": False}
    if not status["credentials"]:
        return {
            "ok": False,
            "broker": broker,
            "status": "not_connected",
            "message": "Credentials are not set. Save API keys first.",
            "credentials": False,
            "live_trading": False,
            "stub": True,
        }
    # Stub: pretend a lightweight reachability check without calling real APIs.
    return {
        "ok": True,
        "broker": broker,
        "status": "stub_ok",
        "message": (
            f"{broker.upper()} credentials are saved. Connectivity test is a stub — "
            "Stampfill does not call this broker API. Live trading stays off."
        ),
        "credentials": True,
        "live_trading": False,
        "stub": True,
    }


def probe_http(url: str, timeout: float = 5.0) -> dict[str, Any]:
    req = Request(url, method="GET", headers={"User-Agent": "stampfill/0.1"})
    try:
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return {"ok": True, "http_status": getattr(resp, "status", None) or resp.getcode()}
    except HTTPError as exc:
        return {"ok": exc.code < 500, "http_status": exc.code}
    except URLError as exc:
        return {"ok": False, "error": str(exc.reason)}
