"""DrissionPage browser wrapper for login, in-page API fetch, and DOM fallback."""

from __future__ import annotations

import json
import time
from typing import Any

from easypixiv.api import parse_illust_payload
from easypixiv.cookies import filter_valid_cookies, sanitize_browser_cookies
from easypixiv.models import ArtworkInfo, SelectorConfig
from easypixiv.parser import clean_title, organize_original_urls

PIXIV_LOGIN_URL = (
    "https://accounts.pixiv.net/login?return_to="
    "https%3A%2F%2Fwww.pixiv.net%2F"
)

PIXIV_COLLECT_JS = """(() => {
  const urls = new Set();
  const add = u => { if (u && u.indexOf('i.pximg.net') >= 0) urls.add(u); };
  const fromSet = v => { if (!v) return; v.split(',').forEach(x => add(x.trim().split(' ')[0])); };
  const fromAttrs = el => {
    fromSet(el.getAttribute('srcset'));
    fromSet(el.getAttribute('data-srcset'));
    ['src', 'data-src', 'data-original', 'data-lazy-src', 'data-image', 'href']
      .forEach(k => { const v = el.getAttribute && el.getAttribute(k); if (v) add(v); });
    const st = el.getAttribute && el.getAttribute('style');
    if (st) { const m = st.match(/url\\(["']?([^"')]+)["']?\\)/); if (m) add(m[1]); }
  };
  document.querySelectorAll('a[href]').forEach(a => fromAttrs(a));
  document.querySelectorAll('img').forEach(img => { add(img.currentSrc || img.src); fromAttrs(img); });
  document.querySelectorAll('source').forEach(s => fromAttrs(s));
  document.querySelectorAll('div[style]').forEach(d => fromAttrs(d));
  return Array.from(urls);
})()"""

PIXIV_CLICK_MORE_JS = """(() => {
  const keys = ['查看更多', '查看全部', 'view more', 'show more', 'more',
                '続きを見る', 'もっと見る', 'すべて見る'];
  const norm = s => (s || '').replace(/\\s+/g, '').toLowerCase();
  const els = document.querySelectorAll('button, [role="button"]');
  for (const el of els) {
    const t = norm(el.innerText);
    if (!t || t.length > 24) continue;
    if (keys.some(k => t === norm(k) || t.startsWith(norm(k)))) {
      el.click();
      return true;
    }
  }
  return false;
})()"""

PIXIV_TITLE_JS = """(() => {
  const el = document.querySelector('meta[property="og:title"]');
  if (el && el.content) return el.content;
  return document.title || '';
})()"""

_IN_PAGE_FETCH_JS = """return fetch(arguments[0], {
  credentials: 'include',
  headers: {'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'}
}).then(r => r.ok ? r.text() : null).catch(() => null);"""


class PixivBrowser:
    """Managed DrissionPage Chromium session for Pixiv authentication and fallback."""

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

    def _read_page_title(self) -> str:
        try:
            raw = self.page.run_js(PIXIV_TITLE_JS, as_expr=True)
            return clean_title(str(raw or ""))
        except Exception:
            return ""

    def _scroll_to_load(self) -> None:
        try:
            for _ in range(10):
                self.page.run_js("window.scrollBy(0, 900)", as_expr=True)
                time.sleep(0.1)
            self.page.run_js("window.scrollTo(0, 0)", as_expr=True)
        except Exception:
            pass

    def collect_via_dom(self, artwork_id: str) -> ArtworkInfo | None:
        """Fallback: expand artwork pages and collect image URLs directly from DOM."""
        raw_urls: list[str] = []
        for _ in range(3):
            try:
                clicked = bool(self.page.run_js(PIXIV_CLICK_MORE_JS, as_expr=True))
            except Exception:
                clicked = False
            self._scroll_to_load()
            try:
                collected = self.page.run_js(PIXIV_COLLECT_JS, as_expr=True) or []
            except Exception:
                collected = []
            raw_urls = [u for u in collected if isinstance(u, str) and "i.pximg.net" in u]
            if raw_urls or not clicked:
                break
            time.sleep(0.4)

        urls = organize_original_urls(raw_urls, artwork_id=artwork_id)
        if not urls:
            return None
        title = self._read_page_title() or f"artwork_{artwork_id}"
        return ArtworkInfo(
            artwork_id=artwork_id,
            title=title,
            image_urls=urls,
            source="dom",
            allow_ext_fallback=True,
            is_ugoira=False,
        )

    def collect_via_selectors(
        self,
        artwork_id: str,
        selectors: SelectorConfig,
    ) -> ArtworkInfo | None:
        """Last-resort fallback using user-configured CSS selectors."""
        if not selectors.has_download_selectors:
            return None
        if selectors.expand:
            btn = self.page.ele(selectors.expand, timeout=3)
            if btn:
                btn.click()
                time.sleep(0.8)

        elements = self.page.eles(selectors.pic) or []
        raw_urls: list[str] = []
        for el in elements:
            candidate = el.attr("href") or el.attr("src")
            if isinstance(candidate, str) and candidate.strip():
                raw_urls.append(candidate.strip())

        if not raw_urls:
            return None

        title = ""
        if selectors.title:
            title_ele = self.page.ele(selectors.title, timeout=2)
            if title_ele and getattr(title_ele, "text", None):
                title = clean_title(str(title_ele.text))
        if not title:
            title = self._read_page_title() or f"artwork_{artwork_id}"

        return ArtworkInfo(
            artwork_id=artwork_id,
            title=title,
            image_urls=raw_urls,
            source="selector",
            allow_ext_fallback=False,
            is_ugoira=False,
        )
