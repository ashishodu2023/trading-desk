"""Adapter boundary. Live submission is not implemented."""

from __future__ import annotations

from typing import Protocol


class LiveTradingDisabled(Exception):
    """Raised when any path tries to leave the paper broker."""


class BrokerNotConnected(Exception):
    pass


class BrokerAdapter(Protocol):
    name: str

    def connect(self) -> dict: ...

    def balances(self) -> dict: ...

    def positions(self) -> list[dict]: ...

    def quote(self, symbol: str) -> dict: ...

    def capabilities(self) -> dict: ...

    def submit_order(self, request: dict) -> dict: ...

    def get_order(self, client_order_id: str) -> dict: ...

    def cancel_order(self, client_order_id: str) -> dict: ...
