"""Optional Robinhood MCP connectivity probe. Never places orders from here."""

from __future__ import annotations

from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MCP_URL = "https://agent.robinhood.com/mcp/trading"


def _probe_once(url: str, method: str, timeout: float) -> dict[str, Any]:
    data = b"{}" if method == "POST" else None
    req = Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "stampfill-bot/0.1",
        },
    )
    try:
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 — fixed vendor URL
            status = getattr(resp, "status", None) or resp.getcode()
            body = resp.read(200).decode("utf-8", errors="replace")
            return {
                "ok": False,
                "http_status": status,
                "message": f"unexpected HTTP {status} without auth",
                "body_preview": body[:120],
                "live_orders": False,
                "method": method,
            }
    except HTTPError as exc:
        status = exc.code
        # 401 = auth required; 405 on GET is common for MCP (POST-only) and still proves reachability
        healthy = status in {401, 405}
        if status == 401:
            note = "HTTP 401 — server reachable; sign in via Cursor MCP (robinhood-trading)."
        elif status == 405:
            note = (
                "HTTP 405 — endpoint reachable (method not allowed without MCP session). "
                "Sign in via Cursor MCP (robinhood-trading)."
            )
        else:
            note = f"HTTP {status} from Robinhood MCP"
        return {
            "ok": healthy,
            "http_status": status,
            "message": note,
            "live_orders": False,
            "method": method,
        }
    except URLError as exc:
        return {
            "ok": False,
            "http_status": None,
            "message": f"unreachable: {exc.reason}",
            "live_orders": False,
            "method": method,
        }
    except Exception as exc:  # pragma: no cover
        return {
            "ok": False,
            "http_status": None,
            "message": f"probe failed: {exc}",
            "live_orders": False,
            "method": method,
        }


def probe_mcp(url: str = MCP_URL, timeout: float = 8.0) -> dict[str, Any]:
    """Hit the MCP trading endpoint without credentials.

    Prefer a result that shows the server is up and waiting for Cursor OAuth.
    Unsigned probes commonly return HTTP 401; a GET may return 405 on POST-only MCP.
    Never places orders.
    """
    get_result = _probe_once(url, "GET", timeout)
    if get_result.get("http_status") == 401 or (
        get_result.get("ok") and get_result.get("http_status") == 405
    ):
        # If GET is 405, try POST once — often yields the clearer 401
        if get_result.get("http_status") == 405:
            post_result = _probe_once(url, "POST", timeout)
            if post_result.get("http_status") in {401, 405} or post_result.get("ok"):
                return post_result
        return get_result
    if get_result.get("http_status") is None:
        return get_result
    post_result = _probe_once(url, "POST", timeout)
    return post_result if post_result.get("http_status") is not None else get_result


def live_orders_allowed(config: dict[str, Any], user_message: str | None) -> bool:
    """Live orders require mode=live AND the exact phrase in the user message."""
    if str(config.get("mode", "paper")).lower() != "live":
        return False
    phrase = str(config.get("live_phrase", "place live orders"))
    if not user_message or phrase not in user_message:
        return False
    return True
