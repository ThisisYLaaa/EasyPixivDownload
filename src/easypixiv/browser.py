"""DrissionPage browser wrapper for login cookie capture and in-page AJAX fallback."""

from __future__ import annotations

import json
from typing import Any

from easypixiv.api import parse_illust_payload
from easypixiv.cookies import filter_valid_cookies, sanitize_browser_cookies
from easypixiv.models import ArtworkInfo

PIXIV_LOGIN_URL = (
    "https://accounts.pixiv.net/login?return_to="
    "https%3A%2F%2Fwww.pixiv.net%2F"
)

_IN_PAGE_FETCH_JS = """return fetch(arguments[0], {
  credentials: 'include',
  headers: {'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'}
}).then(r => r.ok ? r.text() : null).catch(() => null);"""


class PixivBrowser:
    """Managed DrissionPage Chromium session for Pixiv login and API fallback."""

    def __init__(self) -> None:
        self.page: Any = None

    def __enter__(self) -> "PixivBrowser":
        import DrissionPage as Dp

        self.page = Dp.ChromiumPage()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the controlled browser tab/session safely."""
        if self.page is not None:
            try:
                self.page.close()
            except Exception:
                pass
            finally:
                self.page = None

    def open_url(self, url: str) -> None:
        """Navigate to the target URL."""
        self.page.get(url)

    def is_login_page(self) -> bool:
        """Return True if the browser is currently on Pixiv's login domain."""
        try:
            current_url = str(self.page.url or "")
        except Exception:
            return False
        return "accounts.pixiv.net" in current_url.lower()

    def restore_cookies(self, cookies: list[dict[str, Any]]) -> int:
        """Inject valid non-expired cookies into the browser session."""
        valid = filter_valid_cookies(cookies)
        if not valid:
            return 0
        self.page.set.cookies(valid)
        return len(valid)

    def collect_cookies(self) -> list[dict[str, Any]]:
        """Read and sanitize active Pixiv cookies from the browser."""
        raw = self.page.cookies(all_domains=True, all_info=True)
        return sanitize_browser_cookies(raw)

    def _fetch_json_in_page(self, endpoint_url: str) -> dict[str, Any] | None:
        try:
            raw_text = self.page.run_js(_IN_PAGE_FETCH_JS, endpoint_url)
            if not isinstance(raw_text, str) or not raw_text.strip():
                return None
            data = json.loads(raw_text)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def fetch_artwork_via_page_api(self, artwork_id: str) -> ArtworkInfo | None:
        """Call Pixiv AJAX endpoints from inside the browser context."""
        info_json = self._fetch_json_in_page(f"/ajax/illust/{artwork_id}")
        if not info_json or info_json.get("error"):
            return None
        body = info_json.get("body")
        if not isinstance(body, dict) or not body:
            return None

        pages_json: dict[str, Any] | None = None
        ugoira_json: dict[str, Any] | None = None
        if body.get("illustType") == 2:
            ugoira_json = self._fetch_json_in_page(f"/ajax/illust/{artwork_id}/ugoira_meta")
        elif int(body.get("pageCount") or 0) > 1:
            pages_json = self._fetch_json_in_page(f"/ajax/illust/{artwork_id}/pages")

        return parse_illust_payload(
            artwork_id=artwork_id,
            info_json=info_json,
            pages_json=pages_json,
            ugoira_json=ugoira_json,
            source="browser_api",
        )
