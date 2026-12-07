"""Cookie filtering, validation, and format conversion helpers."""

from __future__ import annotations

import time
from typing import Any

COOKIE_SAVE_KEYS = (
    "name",
    "value",
    "domain",
    "path",
    "expires",
    "httpOnly",
    "secure",
    "sameSite",
    "priority",
)

_VALID_SAME_SITE = {"Strict", "Lax", "None"}


def is_pixiv_cookie(cookie: dict[str, Any]) -> bool:
    """Return True if the cookie belongs to a pixiv.net or pximg.net domain."""
    if not isinstance(cookie, dict):
        return False
    domain = str(cookie.get("domain") or "").lower()
    return "pixiv.net" in domain or "pximg.net" in domain


def is_cookie_expired(cookie: dict[str, Any], now: float | None = None) -> bool:
    """Return True if the cookie has a positive numeric expiry in the past."""
    expires = cookie.get("expires")
    if isinstance(expires, (int, float)) and not isinstance(expires, bool) and expires > 0:
        current = time.time() if now is None else now
        return expires < current
    return False


def filter_valid_cookies(
    cookies: list[dict[str, Any]] | None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Keep valid, non-expired Pixiv cookies with required fields."""
    if not cookies:
        return []
    current = time.time() if now is None else now
    valid: list[dict[str, Any]] = []
    for cookie in cookies:
        if not isinstance(cookie, dict):
            continue
        if not is_pixiv_cookie(cookie):
            continue
        if not cookie.get("name") or not cookie.get("domain") or cookie.get("value") is None:
            continue
        if is_cookie_expired(cookie, now=current):
            continue
        valid.append(cookie)
    return valid


def sanitize_browser_cookies(
    raw_cookies: list[dict[str, Any]] | None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Strip unsupported CDP fields and keep only valid non-expired Pixiv cookies."""
    sanitized: list[dict[str, Any]] = []
    for cookie in filter_valid_cookies(raw_cookies, now=now):
        keep = {key: cookie[key] for key in COOKIE_SAVE_KEYS if key in cookie}
        sanitized.append(keep)
    return sanitized


def has_session_cookie(
    cookies: list[dict[str, Any]] | None,
    now: float | None = None,
) -> bool:
    """Return True when a valid non-empty PHPSESSID cookie is present."""
    for cookie in filter_valid_cookies(cookies, now=now):
        if cookie.get("name") == "PHPSESSID" and str(cookie.get("value") or "").strip():
            return True
    return False


def to_cookie_header(
    cookies: list[dict[str, Any]] | None,
    now: float | None = None,
) -> str:
    """Format valid cookies into an HTTP Cookie header value."""
    pairs = [
        f"{cookie['name']}={cookie['value']}"
        for cookie in filter_valid_cookies(cookies, now=now)
    ]
    return "; ".join(pairs)


def to_playwright_cookies(
    cookies: list[dict[str, Any]] | None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Convert stored cookies to the format expected by Playwright ``add_cookies``."""
    result: list[dict[str, Any]] = []
    for cookie in filter_valid_cookies(cookies, now=now):
        item: dict[str, Any] = {
            "name": str(cookie["name"]),
            "value": str(cookie.get("value") or ""),
            "domain": str(cookie["domain"]),
            "path": str(cookie.get("path") or "/"),
        }
        for key in ("httpOnly", "secure"):
            if cookie.get(key) is not None:
                item[key] = bool(cookie[key])
        same_site = cookie.get("sameSite")
        if same_site in _VALID_SAME_SITE:
            item["sameSite"] = same_site
        expires = cookie.get("expires")
        if isinstance(expires, (int, float)) and not isinstance(expires, bool) and expires > 0:
            item["expires"] = int(expires)
        result.append(item)
    return result
