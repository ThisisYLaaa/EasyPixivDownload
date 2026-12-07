"""Pixiv AJAX API client and payload parser."""

from __future__ import annotations

from typing import Any, Callable, Literal

import requests

from easypixiv.cookies import to_cookie_header
from easypixiv.models import ArtworkInfo
from easypixiv.parser import clean_title

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def parse_illust_payload(
    artwork_id: str,
    info_json: dict[str, Any] | None,
    pages_json: dict[str, Any] | None = None,
    ugoira_json: dict[str, Any] | None = None,
    source: Literal["api", "browser_api", "dom", "selector", "ugoira"] = "api",
) -> ArtworkInfo | None:
    """Parse Pixiv ``/ajax/illust/{id}`` (+ optional pages/ugoira) into ``ArtworkInfo``."""
    if not isinstance(info_json, dict) or info_json.get("error"):
        return None
    body = info_json.get("body")
    if not isinstance(body, dict) or not body:
        return None

    title = clean_title(str(body.get("title") or "")) or f"artwork_{artwork_id}"
    illust_type = body.get("illustType")

    if illust_type == 2 and isinstance(ugoira_json, dict) and not ugoira_json.get("error"):
        ugoira_body = ugoira_json.get("body")
        if isinstance(ugoira_body, dict):
            ugoira_url = ugoira_body.get("originalSrc") or ugoira_body.get("src")
            if isinstance(ugoira_url, str) and ugoira_url:
                return ArtworkInfo(
                    artwork_id=artwork_id,
                    title=title,
                    image_urls=[ugoira_url],
                    source="ugoira",
                    allow_ext_fallback=False,
                    is_ugoira=True,
                )

    urls: list[str] = []
    page_count = int(body.get("pageCount") or 0)
    if page_count > 1 and isinstance(pages_json, dict) and not pages_json.get("error"):
        pages_body = pages_json.get("body")
        if isinstance(pages_body, list):
            for page in pages_body:
                if not isinstance(page, dict):
                    continue
                page_urls = page.get("urls") or {}
                if not isinstance(page_urls, dict):
                    continue
                url = page_urls.get("original") or page_urls.get("regular")
                if isinstance(url, str) and url:
                    urls.append(url)

    if not urls:
        cover_urls = body.get("urls") or {}
        if isinstance(cover_urls, dict):
            single = cover_urls.get("original") or body.get("originalImageUrl")
            if isinstance(single, str) and single:
                urls.append(single)

    if not urls:
        return None

    return ArtworkInfo(
        artwork_id=artwork_id,
        title=title,
        image_urls=urls,
        source=source,
        allow_ext_fallback=False,
        is_ugoira=False,
    )


class PixivApiClient:
    """Direct HTTP client for Pixiv's JSON AJAX endpoints."""

    BASE_URL = "https://www.pixiv.net"

    def __init__(self, session: requests.Session | None = None) -> None:
        self._owns_session = session is None
        self.session = session or requests.Session()

    def close(self) -> None:
        """Close the underlying HTTP session if owned by this client."""
        if self._owns_session:
            self.session.close()

    def _get_json(
        self,
        endpoint_url: str,
        headers: dict[str, str],
        timeout: float,
        log: Callable[[str], None] | None = None,
    ) -> dict[str, Any] | None:
        try:
            resp = self.session.get(endpoint_url, headers=headers, timeout=timeout)
            if resp.status_code != 200:
                if log:
                    log(f"⚠️ 官方接口返回 HTTP {resp.status_code}: {endpoint_url}")
                return None
            data = resp.json()
            return data if isinstance(data, dict) else None
        except Exception as exc:
            if log:
                log(f"⚠️ 官方接口请求异常: {exc}")
            return None

    def fetch_artwork(
        self,
        artwork_id: str,
        cookies: list[dict[str, Any]],
        timeout: float = 20.0,
        log: Callable[[str], None] | None = None,
    ) -> ArtworkInfo | None:
        """Fetch artwork metadata and original URLs using stored cookies."""
        cookie_header = to_cookie_header(cookies)
        if not cookie_header:
            return None

        headers = {
            "Referer": f"{self.BASE_URL}/artworks/{artwork_id}",
            "User-Agent": DEFAULT_USER_AGENT,
            "Cookie": cookie_header,
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        }

        info_json = self._get_json(
            f"{self.BASE_URL}/ajax/illust/{artwork_id}",
            headers=headers,
            timeout=timeout,
            log=log,
        )
        if not info_json or info_json.get("error"):
            return None
        body = info_json.get("body")
        if not isinstance(body, dict) or not body:
            return None

        pages_json: dict[str, Any] | None = None
        ugoira_json: dict[str, Any] | None = None

        if body.get("illustType") == 2:
            ugoira_json = self._get_json(
                f"{self.BASE_URL}/ajax/illust/{artwork_id}/ugoira_meta",
                headers=headers,
                timeout=timeout,
                log=log,
            )
        elif int(body.get("pageCount") or 0) > 1:
            pages_json = self._get_json(
                f"{self.BASE_URL}/ajax/illust/{artwork_id}/pages",
                headers=headers,
                timeout=timeout,
                log=log,
            )

        return parse_illust_payload(
            artwork_id=artwork_id,
            info_json=info_json,
            pages_json=pages_json,
            ugoira_json=ugoira_json,
            source="api",
        )
