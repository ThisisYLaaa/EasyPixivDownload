"""Persistent configuration store for EasyPixivDownload."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from easypixiv.models import AppConfig

DEFAULT_CONFIG_FILENAME = "pixiv_config.json"
MIN_THREADS = 1
MAX_THREADS = 16

_KNOWN_KEYS = {
    "url",
    "thread_count",
    "download_dir",
    "open_folder_on_finish",
    "cookies_saved_at",
    "cookies",
}

_IGNORED_LEGACY_KEYS = {
    "expand_selector",
    "pic_selector",
    "title_selector",
}


def resolve_base_dir() -> Path:
    """Resolve the workspace/data directory from ``PIXIV_DL_HOME`` or cwd."""
    env_home = os.environ.get("PIXIV_DL_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return Path.cwd()


def clamp_thread_count(value: Any, default: int = 5) -> int:
    """Parse and clamp concurrency into ``[1, 16]``."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(MIN_THREADS, min(MAX_THREADS, parsed))


class ConfigStore:
    """Load and atomically persist ``pixiv_config.json``."""

    def __init__(
        self,
        config_path: Path | None = None,
        base_dir: Path | None = None,
    ) -> None:
        self.base_dir = (base_dir or resolve_base_dir()).resolve()
        self.config_path = (
            config_path.resolve()
            if config_path is not None
            else self.base_dir / DEFAULT_CONFIG_FILENAME
        )

    def load(self) -> AppConfig:
        """Load configuration from disk, falling back to defaults on missing/corrupt files."""
        if not self.config_path.exists():
            return AppConfig()
        try:
            raw_text = self.config_path.read_text(encoding="utf-8")
            raw = json.loads(raw_text)
        except Exception:
            return AppConfig()
        if not isinstance(raw, dict):
            return AppConfig()

        cookies_raw = raw.get("cookies")
        cookies = [c for c in cookies_raw if isinstance(c, dict)] if isinstance(cookies_raw, list) else []

        download_dir = str(raw.get("download_dir") or "download").strip() or "download"
        open_folder = raw.get("open_folder_on_finish")
        ignored = _KNOWN_KEYS | _IGNORED_LEGACY_KEYS
        extra = {k: v for k, v in raw.items() if k not in ignored}

        return AppConfig(
            url=str(raw.get("url") or "").strip(),
            thread_count=clamp_thread_count(raw.get("thread_count"), default=5),
            download_dir=download_dir,
            open_folder_on_finish=True if open_folder is None else bool(open_folder),
            cookies=cookies,
            cookies_saved_at=str(raw.get("cookies_saved_at") or "").strip(),
            extra=extra,
        )

    def save(self, config: AppConfig) -> None:
        """Atomically write ``AppConfig`` back to ``pixiv_config.json``."""
        payload: dict[str, Any] = dict(config.extra)
        payload.update(
            {
                "url": config.url,
                "thread_count": clamp_thread_count(config.thread_count),
                "download_dir": config.download_dir or "download",
                "open_folder_on_finish": bool(config.open_folder_on_finish),
                "cookies_saved_at": config.cookies_saved_at,
                "cookies": config.cookies,
            }
        )
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".pixiv_cfg_",
            suffix=".tmp",
            dir=str(self.config_path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp_path, self.config_path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def update_cookies(
        self,
        cookies: list[dict[str, Any]],
        saved_at: str | None = None,
    ) -> AppConfig:
        """Update stored cookies and timestamp while preserving other settings."""
        config = self.load()
        config.cookies = list(cookies)
        config.cookies_saved_at = saved_at or time.strftime("%Y-%m-%d %H:%M:%S")
        self.save(config)
        return config

    def set_phpsessid(self, phpsessid: str, saved_at: str | None = None) -> AppConfig:
        """Set or replace the ``PHPSESSID`` cookie from manual user input."""
        value = (phpsessid or "").strip()
        if value.upper().startswith("PHPSESSID="):
            value = value.split("=", 1)[1].strip()
        value = value.rstrip(";").strip()
        if not value:
            raise ValueError("PHPSESSID 不能为空。")

        config = self.load()
        remaining = [
            c for c in config.cookies
            if not (isinstance(c, dict) and c.get("name") == "PHPSESSID")
        ]
        remaining.append(
            {
                "name": "PHPSESSID",
                "value": value,
                "domain": ".pixiv.net",
                "path": "/",
                "expires": -1,
                "httpOnly": True,
                "secure": True,
            }
        )
        config.cookies = remaining
        config.cookies_saved_at = saved_at or time.strftime("%Y-%m-%d %H:%M:%S")
        self.save(config)
        return config

    def clear_cookies(self) -> AppConfig:
        """Clear saved cookies and timestamp while preserving other settings."""
        config = self.load()
        config.cookies = []
        config.cookies_saved_at = ""
        self.save(config)
        return config

    def resolve_download_dir(self, config: AppConfig | None = None) -> Path:
        """Resolve the configured download directory relative to ``base_dir``."""
        cfg = config if config is not None else self.load()
        target = Path(cfg.download_dir or "download").expanduser()
        if target.is_absolute():
            return target
        return (self.base_dir / target).resolve()
