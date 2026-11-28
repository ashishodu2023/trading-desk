"""Broker API-key save + connectivity stubs. Live stays off."""

from __future__ import annotations

from services.broker_adapters.credentials import normalize_alpaca_base_url


def test_normalize_alpaca_base_url_rejects_live_host():
    assert normalize_alpaca_base_url("") == "https://paper-api.alpaca.markets"
    assert normalize_alpaca_base_url("https://api.alpaca.markets") == "https://paper-api.alpaca.markets"
    assert normalize_alpaca_base_url("https://api.alpaca.markets (practice host)") == "https://paper-api.alpaca.markets"
    assert normalize_alpaca_base_url("paper-api.alpaca.markets") == "https://paper-api.alpaca.markets"
    assert normalize_alpaca_base_url("https://paper-api.alpaca.markets/") == "https://paper-api.alpaca.markets"


def test_save_alpaca_credentials_and_list(client, tmp_path, monkeypatch):
    from services.broker_adapters import credentials as creds

    path = tmp_path / "broker_credentials.json"
    monkeypatch.setattr(creds, "CREDS_PATH", path)

    missing = client.get("/api/brokers")
    assert missing.status_code == 200
    assert missing.json()["live_trading"] is False
    assert "alpaca" in missing.json()
    assert any(row["id"] == "robinhood" for row in missing.json()["brokers"])

    saved = client.post(
        "/api/brokers/alpaca/credentials",
        json={
            "api_key": "PK_TEST",
            "api_secret": "SK_TEST",
            # Live host must be coerced to the practice host on save.
            "base_url": "https://api.alpaca.markets",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["ok"] is True
    assert body["credentials"] is True
    assert body["live_trading"] is False
    assert body["status"] in {"ready", "not_connected"}
    assert "PK_TEST" not in saved.text
    stored = path.read_text(encoding="utf-8")
    assert "paper-api.alpaca.markets" in stored
    assert "api.alpaca.markets" not in stored.replace("paper-api.alpaca.markets", "")

    local = client.post("/api/brokers/local/test")
    assert local.status_code == 200
    assert local.json()["ok"] is True
    assert local.json()["status"] == "connected"

    stub = client.post("/api/brokers/ibkr/credentials", json={"api_key": "x", "api_secret": "y"})
    assert stub.status_code == 200
    assert stub.json()["live_trading"] is False

    test = client.post("/api/brokers/ibkr/test")
    assert test.status_code == 200
    assert test.json()["stub"] is True
    assert test.json()["live_trading"] is False

    rh = client.post("/api/brokers/robinhood/test")
    assert rh.status_code == 200
    assert rh.json()["live_trading"] is False
    assert rh.json()["live_orders_allowed_now"] is False
