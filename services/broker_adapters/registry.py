"""Broker registry. Non-paper venues are listed as not_connected and cannot trade."""

from __future__ import annotations

from sqlalchemy.orm import Session

from services.broker_adapters.alpaca_paper import AlpacaPaperBroker, credentials_configured
from services.broker_adapters.base import BrokerNotConnected, LiveTradingDisabled
from services.broker_adapters.credentials import has_credentials
from services.broker_adapters.paper import PaperBroker

NOT_CONNECTED = ("ibkr", "alpaca", "schwab", "oanda", "coinbase", "kraken", "robinhood")

# Capability stubs only. These names are not contacted for live orders.
STUB_ASSET_CLASSES = {
    "ibkr": ["equity", "etf", "option", "future", "forex"],
    "alpaca": ["equity", "etf", "crypto"],
    "schwab": ["equity", "etf", "option"],
    "oanda": ["forex"],
    "coinbase": ["crypto"],
    "kraken": ["crypto"],
    "robinhood": ["equity", "etf"],
}


class UnavailableBroker:
    live_trading = False

    def __init__(self, name: str):
        self.name = name

    def connect(self) -> dict:
        raise BrokerNotConnected(f"{self.name} is not connected.")

    def capabilities(self) -> dict:
        return {
            "broker": self.name,
            "connected": False,
            "live_trading": False,
            "can_submit_live": False,
            "status": "not_connected",
            "asset_classes": list(STUB_ASSET_CLASSES.get(self.name, [])),
            "credentials": False,
        }

    def balances(self) -> dict:
        raise BrokerNotConnected(f"{self.name} is not connected.")

    def positions(self) -> list:
        raise BrokerNotConnected(f"{self.name} is not connected.")

    def quote(self, symbol: str) -> dict:
        raise BrokerNotConnected(f"{self.name} is not connected.")

    def submit_order(self, request: dict) -> dict:
        raise LiveTradingDisabled(
            f"{self.name} is not connected. Live order submission is disabled."
        )

    def get_order(self, client_order_id: str) -> dict:
        raise BrokerNotConnected(f"{self.name} is not connected.")

    def cancel_order(self, client_order_id: str) -> dict:
        raise LiveTradingDisabled(
            f"{self.name} is not connected. Live order submission is disabled."
        )


def list_brokers(paper_connected: bool = True) -> list[dict]:
    from services.broker_adapters.credentials import apply_alpaca_env

    apply_alpaca_env()
    alpaca_ready = credentials_configured()
    rows = [
        {
            "id": "local",
            "status": "connected" if paper_connected else "not_connected",
            "connected": bool(paper_connected),
            "live_trading": False,
            "label": "Stampfill local book",
            "mode": "ready",
        }
    ]
    for name in NOT_CONNECTED:
        saved = has_credentials(name)
        row = {
            "id": name,
            "status": "not_connected",
            "live_trading": False,
            "label": "Robinhood MCP" if name == "robinhood" else name.upper(),
            "asset_classes": list(STUB_ASSET_CLASSES[name]),
            "credentials": saved,
            "supports_key_entry": True,
        }
        if name == "alpaca":
            row["mode"] = "ready"
            row["credentials"] = alpaca_ready or saved
            row["status"] = "ready" if (alpaca_ready or saved) else "not_connected"
            row["connected"] = bool(alpaca_ready or saved)
            row["message"] = (
                "Credentials are set. Connect to load balances, positions, and quotes."
                if (alpaca_ready or saved)
                else "Enter API key, secret, and optional base URL to connect."
            )
        elif name == "robinhood":
            row["mode"] = "ready"
            row["message"] = "Robinhood MCP stub. Connectivity test probes MCP only."
        else:
            row["mode"] = "stub"
            row["message"] = (
                "Credentials saved locally; connectivity test is a stub."
                if saved
                else "Enter API keys to save locally."
            )
        rows.append(row)
    return rows


def get_adapter(name: str, session: Session, account_id: int):
    if name in {"paper", "local"}:
        adapter = PaperBroker(session, account_id)
        adapter.connect()
        return adapter
    if name == "alpaca" and credentials_configured():
        return AlpacaPaperBroker()
    return UnavailableBroker(name)
