"""Small local directional baseline. No network and no training-set promotion."""

from __future__ import annotations

import math
from decimal import Decimal

from services.indicators.library import Bar, ema, relative_volume, rsi

MODEL_NAME = "directional-baseline"
MODEL_VERSION = 1
WEIGHTS = {
    "ema_spread": Decimal("1.4"),
    "ret_10": Decimal("8"),
    "rsi_tilt": Decimal("0.6"),
    "rvol": Decimal("0.25"),
}


def features(bars: list[Bar]) -> dict[str, Decimal]:
    closes = [bar.close for bar in bars]
    fast = ema(closes, 9) or closes[-1]
    slow = ema(closes, 21) or closes[-1]
    spread = (fast - slow) / closes[-1] if closes[-1] else Decimal("0")
    ret = (closes[-1] - closes[-10]) / closes[-10] if len(closes) >= 10 and closes[-10] else Decimal("0")
    rsi_value = rsi(closes, 14) or Decimal("50")
    rvol = relative_volume([bar.volume for bar in bars], 20) or Decimal("1")
    return {
        "ema_spread": spread,
        "ret_10": ret,
        "rsi_tilt": (rsi_value - Decimal("50")) / Decimal("50"),
        "rvol": rvol - Decimal("1"),
    }


def _sigmoid(score: float) -> float:
    if score > 20:
        return 1.0
    if score < -20:
        return 0.0
    return 1.0 / (1.0 + math.exp(-score))


def predict(bars: list[Bar]) -> dict:
    feats = features(bars)
    score = sum((WEIGHTS[name] * feats[name] for name in WEIGHTS), Decimal("0"))
    probability = _sigmoid(float(score))
    uncertainty = 1.0 - abs(2.0 * probability - 1.0)
    direction = "up" if probability >= 0.5 else "down"
    return {
        "model": MODEL_NAME,
        "version": MODEL_VERSION,
        "direction": direction,
        "probability": f"{probability:.6f}",
        "uncertainty": f"{uncertainty:.6f}",
        "features": {key: format(value, "f") for key, value in feats.items()},
        "promoted": False,
    }
