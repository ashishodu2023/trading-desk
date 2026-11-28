"""Structured research note built only from signal evidence. No external model key."""

from __future__ import annotations


def build_research(strategy_key: str, rationale: str, evidence: list[dict], prediction: dict | None) -> dict:
    claims = [
        {
            "text": rationale,
            "sources": evidence,
        }
    ]
    if prediction is not None:
        claims.append(
            {
                "text": (
                    f"Local baseline {prediction['model']} v{prediction['version']} "
                    f"leans {prediction['direction']} with probability {prediction['probability']} "
                    f"and uncertainty {prediction['uncertainty']}."
                ),
                "sources": [{"source": "model:directional-baseline", "version": prediction["version"]}],
            }
        )
    return {
        "strategy_key": strategy_key,
        "summary": rationale,
        "claims": claims,
        "external_llm": False,
    }
