"""Thread-safe image downloading and end-to-end artwork download orchestration."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

import requests
from requests.adapters import HTTPAdapter

from easypixiv.api import DEFAULT_USER_AGENT, PixivApiClient
from easypixiv.browser import PIXIV_LOGIN_URL, PixivBrowser
from easypixiv.config import ConfigStore, clamp_thread_count
from easypixiv.cookies import filter_valid_cookies, has_session_cookie, to_cookie_header
from easypixiv.models import AppConfig, ArtworkInfo, DownloadItemResult, DownloadResult
from easypixiv.parser import extract_artwork_id, normalize_artwork_url, safe_dir_name, safe_filename_from_url

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int], None]
PromptLoginCallback = Callable[[str], None]

_CHUNK_SIZE = 64 * 1024


def open_directory(path: Path) -> None:
    """Open a directory in the OS file explorer without blocking."""
    target = str(path.resolve())
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", target])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception:
        pass


class ImageDownloader:
    """Thread-safe streaming HTTP downloader with retry, skip, and atomic writes."""

    def __init__(
        self,
        session_factory: Callable[[], requests.Session] | None = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        retry_backoff: float = 0.5,
    ) -> None:
        self._session_factory = session_factory or requests.Session
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.retry_backoff = max(0.0, retry_backoff)

    def _build_session(self, max_workers: int, cookies: list[dict[str, Any]]) -> requests.Session:
        session = self._session_factory()
        adapter = HTTPAdapter(pool_connections=max_workers, pool_maxsize=max_workers)
        if hasattr(session, "mount"):
            session.mount("https://", adapter)
            session.mount("http://", adapter)
        headers: dict[str, str] = {
            "Referer": "https://www.pixiv.net/",
            "User-Agent": DEFAULT_USER_AGENT,
        }
        cookie_header = to_cookie_header(cookies)
        if cookie_header:
            headers["Cookie"] = cookie_header
        if hasattr(session, "headers"):
            session.headers.update(headers)
        return session

    def _download_single_url(
        self,
        session: requests.Session,
        url: str,
        save_dir: Path,
        index: int,
        cancel_event: threading.Event,
    ) -> DownloadItemResult:
        if cancel_event.is_set():
            return DownloadItemResult(url=url, path=None, status="cancelled")

        target_path = save_dir / safe_filename_from_url(url, index=index)
        if target_path.is_file() and target_path.stat().st_size > 0:
            return DownloadItemResult(url=url, path=target_path, status="skipped")

        part_path = save_dir / f".{target_path.name}.part"
        last_error = "下载失败"

        for attempt in range(self.max_retries):
            if cancel_event.is_set():
                part_path.unlink(missing_ok=True)
                return DownloadItemResult(url=url, path=None, status="cancelled")
            try:
                resp = session.get(url, stream=True, timeout=self.timeout)
                status_code = getattr(resp, "status_code", 200)
                if status_code == 429 or status_code >= 500:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
                    last_error = f"HTTP {status_code}"
                    if attempt + 1 < self.max_retries:
                        if cancel_event.wait(self.retry_backoff * (attempt + 1)):
                            return DownloadItemResult(url=url, path=None, status="cancelled")
                        continue
                    break
                if status_code >= 400:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
                    return DownloadItemResult(
                        url=url,
                        path=None,
                        status="failed",
                        error=f"HTTP {status_code}",
                    )

                try:
                    with open(part_path, "wb") as fh:
                        for chunk in resp.iter_content(chunk_size=_CHUNK_SIZE):
                            if cancel_event.is_set():
                                fh.close()
                                part_path.unlink(missing_ok=True)
                                return DownloadItemResult(url=url, path=None, status="cancelled")
                            if chunk:
                                fh.write(chunk)
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()

                os.replace(part_path, target_path)
                return DownloadItemResult(url=url, path=target_path, status="downloaded")

            except Exception as exc:
                part_path.unlink(missing_ok=True)
                last_error = str(exc)
                if attempt + 1 < self.max_retries:
                    if cancel_event.wait(self.retry_backoff * (attempt + 1)):
                        return DownloadItemResult(url=url, path=None, status="cancelled")
                    continue
                break

        return DownloadItemResult(url=url, path=None, status="failed", error=last_error)

    def download_artwork(
        self,
        artwork: ArtworkInfo,
        save_root: Path,
        cookies: list[dict[str, Any]],
        thread_count: int = 5,
        cancel_event: threading.Event | None = None,
        on_progress: ProgressCallback | None = None,
        on_log: LogCallback | None = None,
    ) -> DownloadResult:
        """Download all images of ``artwork`` into ``save_root/<safe_title>/``."""
        cancel = cancel_event or threading.Event()
        workers = clamp_thread_count(thread_count)
        dir_name = safe_dir_name(artwork.title, fallback=f"artwork_{artwork.artwork_id}")
        save_dir = save_root / dir_name
        save_dir.mkdir(parents=True, exist_ok=True)

        total = len(artwork.image_urls)
        start = time.monotonic()
        downloaded = 0
        skipped = 0
        failed = 0
        cancelled = False
        errors: list[str] = []

        if on_log:
            on_log(f"开始下载《{artwork.title}》，共 {total} 个文件 → {save_dir}")

        session = self._build_session(workers, cookies)
        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(
                        self._download_single_url,
                        session,
                        url,
                        save_dir,
                        idx,
                        cancel,
                    ): url
                    for idx, url in enumerate(artwork.image_urls)
                }
                completed = 0
                for future in as_completed(futures):
                    item = future.result()
                    completed += 1
                    if item.status == "downloaded":
                        downloaded += 1
                    elif item.status == "skipped":
                        skipped += 1
                    elif item.status == "cancelled":
                        cancelled = True
                    else:
                        failed += 1
                        msg = f"{item.url}: {item.error or '未知错误'}"
                        errors.append(msg)
                        if on_log:
                            on_log(f"❌ 下载失败: {msg}")
                    if on_progress:
                        on_progress(completed, total)
        finally:
            if hasattr(session, "close"):
                session.close()

        elapsed = time.monotonic() - start
        if on_log:
            if cancelled or cancel.is_set():
                on_log(f"⏹ 下载已取消（完成 {downloaded}，跳过 {skipped}，失败 {failed}）")
            else:
                on_log(
                    f"✅ 下载完成：新增 {downloaded}，跳过 {skipped}，失败 {failed}，耗时 {elapsed:.1f}s"
                )

        return DownloadResult(
            artwork_id=artwork.artwork_id,
            title=artwork.title,
            save_dir=save_dir,
            total=total,
            downloaded=downloaded,
            skipped=skipped,
            failed=failed,
            cancelled=cancelled or cancel.is_set(),
            elapsed_seconds=elapsed,
            errors=errors,
        )


class DownloadService:
    """Coordinator for pure HTTP API fetching and browser login/Cloudflare fallback."""

    def __init__(
        self,
        config_store: ConfigStore | None = None,
        api_client: PixivApiClient | None = None,
        browser_factory: Callable[[], PixivBrowser] | None = None,
        image_downloader: ImageDownloader | None = None,
        open_dir_fn: Callable[[Path], None] | None = None,
    ) -> None:
        self.config_store = config_store or ConfigStore()
        self.api_client = api_client or PixivApiClient()
        self.browser_factory = browser_factory or PixivBrowser
        self.image_downloader = image_downloader or ImageDownloader()
        self.open_dir_fn = open_dir_fn or open_directory

    def run_login(
        self,
        prompt_login: PromptLoginCallback,
        on_log: LogCallback | None = None,
    ) -> list[dict[str, Any]]:
        """Open browser to Pixiv login page, let user sign in, and persist cookies."""
        cfg = self.config_store.load()
        with self.browser_factory() as browser:
            restored = browser.restore_cookies(cfg.cookies)
            if restored and on_log:
                on_log(f"🔑 已恢复 {restored} 条本地 Cookie")
            if on_log:
                on_log("正在打开 Pixiv 登录页…")
            browser.open_url(PIXIV_LOGIN_URL)
            prompt_login(
                "请在浏览器窗口中完成 Pixiv 登录。\n"
                "登录成功后点击“确定”，程序会自动保存登录状态。"
            )
            if on_log:
                on_log("正在验证 Pixiv 首页登录态…")
            browser.open_url("https://www.pixiv.net/")
            cookies = browser.collect_cookies()
            if not cookies:
                raise RuntimeError("未采集到 Pixiv 相关 Cookie，可能尚未完成登录。")
            self.config_store.update_cookies(cookies)
            if on_log:
                on_log(f"💾 已保存 {len(cookies)} 条登录 Cookie → {self.config_store.config_path.name}")
            return cookies

    def download_one(
        self,
        url_or_id: str,
        on_log: LogCallback | None = None,
        on_progress: ProgressCallback | None = None,
        prompt_login: PromptLoginCallback | None = None,
        cancel_event: threading.Event | None = None,
        download_dir: str | None = None,
        thread_count: int | None = None,
        open_folder_on_finish: bool | None = None,
    ) -> DownloadResult:
        """Resolve an artwork via pure HTTP API first, falling back to browser API if needed."""
        cancel = cancel_event or threading.Event()
        artwork_id = extract_artwork_id(url_or_id)
        canonical_url = normalize_artwork_url(url_or_id)
        if not artwork_id or not canonical_url:
            raise ValueError(f"无效的 Pixiv 作品 URL 或 ID: {url_or_id!r}")

        cfg = self.config_store.load()
        valid_cookies = filter_valid_cookies(cfg.cookies)
        artwork: ArtworkInfo | None = None

        # Tier 1: Pure HTTP AJAX API with stored cookies (no browser needed).
        if valid_cookies and not cancel.is_set():
            if on_log:
                on_log(f"⚡ 尝试免浏览器直连 Pixiv 接口解析作品 {artwork_id}…")
            artwork = self.api_client.fetch_artwork(
                artwork_id=artwork_id,
                cookies=valid_cookies,
                log=on_log,
            )
            if artwork and on_log:
                on_log(f"📄 官方接口解析成功：{artwork.title}（{len(artwork.image_urls)} 个文件）")

        # Tier 2: Browser login / Cloudflare-safe in-page AJAX fallback.
        if artwork is None and not cancel.is_set():
            if on_log:
                on_log(f"🌐 接口直连未取到数据，启动浏览器辅助获取: {canonical_url}")
            with self.browser_factory() as browser:
                restored = browser.restore_cookies(cfg.cookies)
                if restored and on_log:
                    on_log(f"🔑 浏览器已加载 {restored} 条本地 Cookie")
                browser.open_url(canonical_url)

                artwork = browser.fetch_artwork_via_page_api(artwork_id)
                if artwork is None:
                    current_cookies = browser.collect_cookies()
                    needs_auth = browser.is_login_page() or not has_session_cookie(current_cookies)
                    if prompt_login is not None and (needs_auth or not valid_cookies):
                        if on_log:
                            on_log("🔐 需要登录或更新凭证，等待用户在浏览器中登录…")
                        prompt_login(
                            "作品需要登录或当前登录态已失效。\n"
                            "请在浏览器窗口中完成登录后点击“确定”继续下载。"
                        )
                        if cancel.is_set():
                            return DownloadResult(
                                artwork_id=artwork_id,
                                title=f"artwork_{artwork_id}",
                                save_dir=self.config_store.resolve_download_dir(cfg),
                                total=0,
                                downloaded=0,
                                skipped=0,
                                failed=0,
                                cancelled=True,
                                elapsed_seconds=0.0,
                            )
                        browser.open_url(canonical_url)
                        refreshed = browser.collect_cookies()
                        if refreshed:
                            cfg = self.config_store.update_cookies(refreshed)
                            if on_log:
                                on_log(f"💾 已更新 {len(refreshed)} 条登录 Cookie")
                        artwork = browser.fetch_artwork_via_page_api(artwork_id)

                if artwork is not None:
                    refreshed = browser.collect_cookies()
                    if refreshed:
                        cfg = self.config_store.update_cookies(refreshed)

        if cancel.is_set():
            return DownloadResult(
                artwork_id=artwork_id,
                title=artwork.title if artwork else f"artwork_{artwork_id}",
                save_dir=self.config_store.resolve_download_dir(cfg),
                total=len(artwork.image_urls) if artwork else 0,
                downloaded=0,
                skipped=0,
                failed=0,
                cancelled=True,
                elapsed_seconds=0.0,
            )

        if artwork is None or not artwork.image_urls:
            raise RuntimeError(
                f"未能获取作品 {artwork_id} 的图片链接。\n"
                "可能原因：\n"
                "1) 未登录或 PHPSESSID 已失效（可点击“登录 Pixiv”或手动填入 PHPSESSID，R18 作品需在账号设置开启浏览权限）；\n"
                "2) 作品已被删除、设为不公开或仅限关注者查看；\n"
                "3) 网络连接异常。"
            )

        save_root = self.config_store.resolve_download_dir(
            AppConfig(download_dir=download_dir if download_dir is not None else cfg.download_dir)
        )
        effective_threads = thread_count if thread_count is not None else cfg.thread_count
        effective_open = (
            open_folder_on_finish
            if open_folder_on_finish is not None
            else cfg.open_folder_on_finish
        )

        result = self.image_downloader.download_artwork(
            artwork=artwork,
            save_root=save_root,
            cookies=cfg.cookies,
            thread_count=effective_threads,
            cancel_event=cancel,
            on_progress=on_progress,
            on_log=on_log,
        )

        if effective_open and not result.cancelled and (result.downloaded > 0 or result.skipped > 0):
            self.open_dir_fn(result.save_dir)

        return result
