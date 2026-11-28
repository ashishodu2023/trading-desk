"""Broker API-key save + connectivity stubs. Live stays off."""

from __future__ import annotations


def test_save_alpaca_credentials_and_list(client, tmp_path, monkeypatch):
    from services.broker_adapters import credentials as creds

    path = tmp_path / "broker_credentials.json"
    monkeypatch.setattr(creds, "CREDS_PATH", path)

    missing = client.get("/api/brokers")
    assert missing.status_code == 200
    assert missing.json()["live_trading"] is False
    assert any(row["id"] == "robinhood" for row in missing.json()["brokers"])

    saved = client.post(
        "/api/brokers/alpaca/credentials",
        json={
            "api_key": "PK_TEST",
            "api_secret": "SK_TEST",
            "base_url": "https://paper-api.alpaca.markets",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["ok"] is True
    assert body["credentials"] is True
    assert body["live_trading"] is False
    assert "PK_TEST" not in saved.text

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
