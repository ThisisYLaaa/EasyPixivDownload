"""Data models for EasyPixivDownload."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal


@dataclass(slots=True)
class AppConfig:
    """Application configuration persisted in ``pixiv_config.json``."""

    url: str = ""
    thread_count: int = 5
    download_dir: str = "download"
    open_folder_on_finish: bool = True
    cookies: list[dict[str, Any]] = field(default_factory=list)
    cookies_saved_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ArtworkInfo:
    """Resolved artwork metadata and image URLs ready for download."""

    artwork_id: str
    title: str
    image_urls: list[str]
    source: Literal["api", "browser_api", "ugoira"]
    is_ugoira: bool = False


@dataclass(slots=True)
class DownloadItemResult:
    """Outcome of downloading a single image or archive."""

    url: str
    path: Path | None
    status: Literal["downloaded", "skipped", "failed", "cancelled"]
    error: str = ""


@dataclass(slots=True)
class DownloadResult:
    """Summary of downloading a single artwork."""

    artwork_id: str
    title: str
    save_dir: Path
    total: int
    downloaded: int
    skipped: int
    failed: int
    cancelled: bool
    elapsed_seconds: float
    errors: list[str] = field(default_factory=list)
