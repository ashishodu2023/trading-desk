"""Alpaca paper trading only. Live hosts are refused and keys stay in the environment."""

from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx

from services.broker_adapters.base import BrokerNotConnected, LiveTradingDisabled

DEFAULT_PAPER_BASE = "https://paper-api.alpaca.markets"
LIVE_HOSTS = {"api.alpaca.markets"}
MISSING = "Paper credentials are not set"


def _clean(value: str | None) -> str:
    return (value or "").strip()


def credentials_configured() -> bool:
    return bool(_clean(os.environ.get("ALPACA_API_KEY")) and _clean(os.environ.get("ALPACA_SECRET_KEY")))


def paper_base_url() -> str:
    raw = _clean(os.environ.get("ALPACA_PAPER_BASE_URL")) or DEFAULT_PAPER_BASE
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host in LIVE_HOSTS or "paper" not in host:
        raise LiveTradingDisabled("Live broker submission is disabled. Alpaca is paper-only.")
    return raw.rstrip("/")


class AlpacaPaperBroker:
    """Talks only to the Alpaca paper API. live_trading is always false."""

    name = "alpaca"
    live_trading = False

    def __init__(self, client: httpx.Client | None = None):
        self._client = client

    def _http(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        if not credentials_configured():
            raise BrokerNotConnected(MISSING)
        base = paper_base_url()
        return httpx.Client(
            base_url=base,
            headers={
                "APCA-API-KEY-ID": _clean(os.environ.get("ALPACA_API_KEY")),
                "APCA-API-SECRET-KEY": _clean(os.environ.get("ALPACA_SECRET_KEY")),
            },
            timeout=5.0,
        )

    def connect(self) -> dict:
        if not credentials_configured():
            raise BrokerNotConnected(MISSING)
        paper_base_url()
        account = self._get("/v2/account")
        return {
            "broker": "alpaca",
            "connected": True,
            "live_trading": False,
            "mode": "paper",
            "account": _account_view(account),
        }

    def capabilities(self) -> dict:
        return {
            "broker": "alpaca",
            "connected": credentials_configured(),
            "live_trading": False,
            "can_submit_live": False,
            "status": "connected" if credentials_configured() else "not_connected",
            "mode": "paper",
            "asset_classes": ["equity", "etf", "crypto"],
            "credentials": credentials_configured(),
        }

    def balances(self) -> dict:
        account = self.connect()["account"]
        return account

    def positions(self) -> list[dict]:
        if not credentials_configured():
            raise BrokerNotConnected(MISSING)
        paper_base_url()
        rows = self._get("/v2/positions")
        if not isinstance(rows, list):
            return []
        return [_position_view(row) for row in rows]

    def quote(self, symbol: str) -> dict:
        raise BrokerNotConnected("Alpaca market data is not used. Quotes stay on the demo feed.")

    def submit_order(self, request: dict) -> dict:
        if request.get("live") is True or request.get("broker") not in (None, "alpaca", "alpaca_paper"):
            raise LiveTradingDisabled("Live order submission is disabled.")
        if not request.get("approved"):
            raise LiveTradingDisabled("Human approval is required before an Alpaca paper order.")
        if not credentials_configured():
            raise BrokerNotConnected(MISSING)
        base = paper_base_url()
        client_order_id = str(request["client_order_id"])[:48]
        existing = self._find_existing(client_order_id)
        if existing is not None:
            existing["replayed"] = True
            existing["live_trading"] = False
            existing["base_url"] = base
            return existing
        body = {
            "symbol": str(request["symbol"]),
            "qty": str(request["quantity"]),
            "side": str(request["side"]).lower(),
            "type": "market",
            "time_in_force": "day",
            "client_order_id": client_order_id,
        }
        created = self._request("POST", "/v2/orders", json=body)
        return {
            "id": created.get("id"),
            "client_order_id": created.get("client_order_id") or client_order_id,
            "status": created.get("status") or "accepted",
            "symbol": created.get("symbol") or body["symbol"],
            "side": body["side"],
            "quantity": body["qty"],
            "broker": "alpaca",
            "mode": "paper",
            "live_trading": False,
            "replayed": False,
            "base_url": base,
        }

    def get_order(self, client_order_id: str) -> dict:
        found = self._find_existing(str(client_order_id)[:48])
        if found is None:
            return {"found": False, "client_order_id": client_order_id, "live_trading": False}
        found["found"] = True
        return found

    def cancel_order(self, client_order_id: str) -> dict:
        raise LiveTradingDisabled("Cancel on Alpaca is disabled. Live order submission is off.")

    def _find_existing(self, client_order_id: str) -> dict | None:
        try:
            payload = self._request("GET", f"/v2/orders:by_client_order_id/{client_order_id}")
        except BrokerNotConnected as exc:
            if "not found" in str(exc).lower() or "404" in str(exc):
                return None
            raise
        if not isinstance(payload, dict) or not payload.get("id"):
            return None
        return {
            "id": payload.get("id"),
            "client_order_id": payload.get("client_order_id") or client_order_id,
            "status": payload.get("status"),
            "symbol": payload.get("symbol"),
            "side": payload.get("side"),
            "quantity": payload.get("qty"),
            "broker": "alpaca",
            "mode": "paper",
            "live_trading": False,
            "found": True,
        }

    def _get(self, path: str):
        return self._request("GET", path)

    def _request(self, method: str, path: str, json: dict | None = None):
        client = self._http()
        close = self._client is None
        headers = {}
        if credentials_configured():
            headers = {
                "APCA-API-KEY-ID": _clean(os.environ.get("ALPACA_API_KEY")),
                "APCA-API-SECRET-KEY": _clean(os.environ.get("ALPACA_SECRET_KEY")),
            }
        try:
            response = client.request(method, path, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise BrokerNotConnected("Alpaca paper could not be reached.") from exc
        finally:
            if close:
                client.close()
        if response.status_code == 404:
            raise BrokerNotConnected("not found")
        if response.status_code >= 400:
            raise BrokerNotConnected("Alpaca paper refused the request. Live trading stays off.")
        return response.json()


def _account_view(account: dict) -> dict:
    return {
        "status": account.get("status"),
        "currency": account.get("currency") or "USD",
        "cash": account.get("cash"),
        "equity": account.get("equity"),
        "buying_power": account.get("buying_power"),
        "mode": "paper",
        "live_trading": False,
    }


def _position_view(row: dict) -> dict:
    return {
        "symbol": row.get("symbol"),
        "quantity": row.get("qty"),
        "avg_price": row.get("avg_entry_price"),
        "market_value": row.get("market_value"),
        "unrealized_pnl": row.get("unrealized_pl"),
        "side": row.get("side"),
    }


def alpaca_summary(broker: AlpacaPaperBroker | None = None) -> dict:
    """Status for the Brokers screen. No secrets. No call when keys are missing."""
    if not credentials_configured():
        return {
            "id": "alpaca",
            "label": "ALPACA",
            "status": "not_connected",
            "connected": False,
            "live_trading": False,
            "mode": "paper",
            "credentials": False,
            "message": MISSING,
            "account": None,
            "positions": [],
        }
    adapter = broker or AlpacaPaperBroker()
    try:
        paper_base_url()
        account = adapter.balances()
        positions = adapter.positions()
    except LiveTradingDisabled:
        return {
            "id": "alpaca",
            "label": "ALPACA",
            "status": "not_connected",
            "connected": False,
            "live_trading": False,
            "mode": "paper",
            "credentials": True,
            "message": "Live broker submission is disabled. The paper URL was refused.",
            "account": None,
            "positions": [],
        }
    except BrokerNotConnected as exc:
        return {
            "id": "alpaca",
            "label": "ALPACA",
            "status": "not_connected",
            "connected": False,
            "live_trading": False,
            "mode": "paper",
            "credentials": True,
            "message": str(exc),
            "account": None,
            "positions": [],
        }
    return {
        "id": "alpaca",
        "label": "ALPACA",
        "status": "connected",
        "connected": True,
        "live_trading": False,
        "mode": "paper",
        "credentials": True,
        "message": "Connected to Alpaca paper host. Live trading is off.",
        "account": account,
        "positions": positions,
    }
