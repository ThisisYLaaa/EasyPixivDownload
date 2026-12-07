"""Tests for ImageDownloader and DownloadService orchestration."""

from __future__ import annotations

import threading
from pathlib import Path

from easypixiv.config import ConfigStore
from easypixiv.downloader import DownloadService, ImageDownloader
from easypixiv.models import ArtworkInfo


class _MockStreamResponse:
    def __init__(self, status_code: int, chunks: list[bytes] | None = None):
        self.status_code = status_code
        self._chunks = chunks or []
        self.closed = False

    def iter_content(self, chunk_size: int = 65536):
        yield from self._chunks

    def close(self):
        self.closed = True


class _MockHttpSession:
    def __init__(self, handler):
        self.handler = handler
        self.headers: dict[str, str] = {}
        self._lock = threading.Lock()

    def mount(self, prefix: str, adapter) -> None:
        pass

    def get(self, url: str, stream: bool = True, timeout: float = 30.0):
        with self._lock:
            return self.handler(url)

    def close(self) -> None:
        pass


def test_image_downloader_skips_retries_and_extension_fallback(tmp_path: Path):
    save_dir = tmp_path / "Art Title"
    save_dir.mkdir(parents=True)
    existing = save_dir / "123_p0.jpg"
    existing.write_bytes(b"already-here")

    attempts: dict[str, int] = {}

    def handler(url: str):
        attempts[url] = attempts.get(url, 0) + 1
        if url.endswith("123_p1.jpg"):
            # Transient 500 on first try, then succeeds on retry
            if attempts[url] == 1:
                return _MockStreamResponse(500)
            return _MockStreamResponse(200, [b"page1-bytes"])
        if url.endswith("123_p2.jpg"):
            # Heuristic .jpg 404 -> falls back to .png
            return _MockStreamResponse(404)
        if url.endswith("123_p2.png"):
            return _MockStreamResponse(200, [b"page2-png"])
        return _MockStreamResponse(404)

    downloader = ImageDownloader(
        session_factory=lambda: _MockHttpSession(handler),  # type: ignore[arg-type]
        retry_backoff=0.0,
    )
    artwork = ArtworkInfo(
        artwork_id="123",
        title="Art Title",
        image_urls=[
            "https://i.pximg.net/img-original/img/123_p0.jpg",
            "https://i.pximg.net/img-original/img/123_p1.jpg",
            "https://i.pximg.net/img-original/img/123_p2.jpg",
        ],
        source="dom",
        allow_ext_fallback=True,
    )

    result = downloader.download_artwork(
        artwork=artwork,
        save_root=tmp_path,
        cookies=[{"name": "PHPSESSID", "value": "tok", "domain": ".pixiv.net"}],
        thread_count=2,
    )

    assert result.total == 3
    assert result.skipped == 1
    assert result.downloaded == 2
    assert result.failed == 0
    assert (save_dir / "123_p1.jpg").read_bytes() == b"page1-bytes"
    assert (save_dir / "123_p2.png").read_bytes() == b"page2-png"
    assert not list(save_dir.glob("*.part"))


def test_image_downloader_reports_partial_failures(tmp_path: Path):
    def handler(url: str):
        if url.endswith("p0.jpg"):
            return _MockStreamResponse(200, [b"ok"])
        return _MockStreamResponse(403)

    downloader = ImageDownloader(
        session_factory=lambda: _MockHttpSession(handler),  # type: ignore[arg-type]
        max_retries=1,
        retry_backoff=0.0,
    )
    artwork = ArtworkInfo(
        artwork_id="99",
        title="Partial",
        image_urls=[
            "https://i.pximg.net/img-original/img/99_p0.jpg",
            "https://i.pximg.net/img-original/img/99_p1.jpg",
        ],
        source="api",
        allow_ext_fallback=False,
    )

    result = downloader.download_artwork(artwork, tmp_path, cookies=[], thread_count=2)
    assert result.downloaded == 1
    assert result.failed == 1
    assert len(result.errors) == 1
    assert not list((tmp_path / "Partial").glob("*.part"))


def test_download_service_prefers_api_without_opening_browser(tmp_path: Path):
    store = ConfigStore(config_path=tmp_path / "pixiv_config.json", base_dir=tmp_path)
    store.update_cookies([{"name": "PHPSESSID", "value": "valid", "domain": ".pixiv.net"}])

    class _FakeApi:
        def fetch_artwork(self, artwork_id: str, cookies, log=None):
            return ArtworkInfo(
                artwork_id=artwork_id,
                title="Fast API Art",
                image_urls=["https://i.pximg.net/img-original/img/555_p0.png"],
                source="api",
            )

    def _forbid_browser():
        raise AssertionError("Browser should not be opened when API succeeds")

    opened_dirs: list[Path] = []
    downloader = ImageDownloader(
        session_factory=lambda: _MockHttpSession(lambda _u: _MockStreamResponse(200, [b"img"])),  # type: ignore[arg-type]
    )
    service = DownloadService(
        config_store=store,
        api_client=_FakeApi(),  # type: ignore[arg-type]
        browser_factory=_forbid_browser,
        image_downloader=downloader,
        open_dir_fn=opened_dirs.append,
    )

    result = service.download_one("555")
    assert result.downloaded == 1
    assert (tmp_path / "download" / "Fast API Art" / "555_p0.png").read_bytes() == b"img"
    assert opened_dirs == [tmp_path / "download" / "Fast API Art"]


def test_download_service_falls_back_to_browser_login_and_dom(tmp_path: Path):
    store = ConfigStore(config_path=tmp_path / "pixiv_config.json", base_dir=tmp_path)

    class _FakeApiMiss:
        def fetch_artwork(self, artwork_id: str, cookies, log=None):
            return None

    class _FakeBrowser:
        def __init__(self):
            self.logged_in = False

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            pass

        def restore_cookies(self, cookies):
            return 0

        def open_url(self, url: str):
            pass

        def is_login_page(self):
            return not self.logged_in

        def collect_cookies(self):
            if self.logged_in:
                return [{"name": "PHPSESSID", "value": "fresh", "domain": ".pixiv.net"}]
            return []

        def fetch_artwork_via_page_api(self, artwork_id: str):
            return None

        def collect_via_dom(self, artwork_id: str):
            return ArtworkInfo(
                artwork_id=artwork_id,
                title="DOM Art",
                image_urls=["https://i.pximg.net/img-original/img/888_p0.jpg"],
                source="dom",
                allow_ext_fallback=True,
            )

    browser = _FakeBrowser()
    prompt_calls: list[str] = []

    def prompt_login(msg: str):
        prompt_calls.append(msg)
        browser.logged_in = True

    downloader = ImageDownloader(
        session_factory=lambda: _MockHttpSession(lambda _u: _MockStreamResponse(200, [b"dom"])),  # type: ignore[arg-type]
    )
    service = DownloadService(
        config_store=store,
        api_client=_FakeApiMiss(),  # type: ignore[arg-type]
        browser_factory=lambda: browser,  # type: ignore[arg-type, return-value]
        image_downloader=downloader,
        open_dir_fn=lambda _p: None,
    )

    result = service.download_one("https://www.pixiv.net/artworks/888", prompt_login=prompt_login)
    assert len(prompt_calls) == 1
    assert result.downloaded == 1
    assert store.load().cookies[0]["value"] == "fresh"
