"""Tests for configuration persistence and cookie utilities."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from easypixiv.config import ConfigStore
from easypixiv.cookies import (
    filter_valid_cookies,
    has_session_cookie,
    is_cookie_expired,
    is_pixiv_cookie,
    sanitize_browser_cookies,
    to_cookie_header,
    to_playwright_cookies,
)
from easypixiv.models import AppConfig


def test_cookie_helpers_filter_and_format():
    now = 1_700_000_000.0
    cookies = [
        {
            "name": "PHPSESSID",
            "value": "abc_123",
            "domain": ".pixiv.net",
            "path": "/",
            "expires": now + 3600,
            "httpOnly": True,
            "secure": True,
            "sameSite": "Lax",
            "extraCdpKey": "drop_me",
        },
        {
            "name": "expired_cookie",
            "value": "old",
            "domain": ".pixiv.net",
            "expires": now - 10,
        },
        {
            "name": "other_site",
            "value": "nope",
            "domain": ".example.com",
            "expires": now + 3600,
        },
        {
            "name": "__cf_ob",
            "value": "session_val",
            "domain": "www.pixiv.net",
            "expires": -1,
            "sameSite": "None",
        },
    ]

    assert is_pixiv_cookie(cookies[0]) is True
    assert is_pixiv_cookie(cookies[2]) is False
    assert is_cookie_expired(cookies[1], now=now) is True
    assert is_cookie_expired(cookies[3], now=now) is False

    valid = filter_valid_cookies(cookies, now=now)
    assert [c["name"] for c in valid] == ["PHPSESSID", "__cf_ob"]

    sanitized = sanitize_browser_cookies(cookies, now=now)
    assert "extraCdpKey" not in sanitized[0]
    assert has_session_cookie(sanitized, now=now) is True
    assert to_cookie_header(sanitized, now=now) == "PHPSESSID=abc_123; __cf_ob=session_val"

    pw_cookies = to_playwright_cookies(sanitized, now=now)
    assert pw_cookies[0]["expires"] == int(now + 3600)
    assert "expires" not in pw_cookies[1]


def test_config_store_loads_legacy_schema_omits_selectors_and_preserves_extra(tmp_path: Path):
    cfg_path = tmp_path / "pixiv_config.json"
    legacy = {
        "url": "https://www.pixiv.net/artworks/149312528",
        "expand_selector": "css:button.foo",
        "pic_selector": "css:a.bar",
        "title_selector": "css:h1.baz",
        "thread_count": 8,
        "cookies_saved_at": "2026-09-08 01:36:25",
        "cookies": [{"name": "PHPSESSID", "value": "tok", "domain": ".pixiv.net"}],
        "custom_extra": {"keep": True},
    }
    cfg_path.write_text(json.dumps(legacy), encoding="utf-8")

    store = ConfigStore(config_path=cfg_path, base_dir=tmp_path)
    loaded = store.load()
    assert loaded.url == legacy["url"]
    assert loaded.thread_count == 8
    assert loaded.download_dir == "download"
    assert loaded.extra == {"custom_extra": {"keep": True}}

    store.save(loaded)
    raw_saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert "expand_selector" not in raw_saved
    assert "pic_selector" not in raw_saved
    assert "title_selector" not in raw_saved
    assert raw_saved["custom_extra"] == {"keep": True}


def test_config_store_set_phpsessid_and_corrupt_json(tmp_path: Path):
    cfg_path = tmp_path / "pixiv_config.json"
    cfg_path.write_text("{corrupt", encoding="utf-8")

    store = ConfigStore(config_path=cfg_path, base_dir=tmp_path)
    assert store.load() == AppConfig()

    updated = store.set_phpsessid("PHPSESSID=84219031_secret;", saved_at="2026-12-08 02:10:00")
    assert has_session_cookie(updated.cookies) is True
    assert updated.cookies[0]["value"] == "84219031_secret"
    assert updated.cookies_saved_at == "2026-12-08 02:10:00"

    replaced = store.set_phpsessid("new_token_value", saved_at="2026-12-08 02:11:00")
    assert len(replaced.cookies) == 1
    assert replaced.cookies[0]["value"] == "new_token_value"

    with pytest.raises(ValueError):
        store.set_phpsessid("   ")

    cleared = store.clear_cookies()
    assert cleared.cookies == []
    assert cleared.cookies_saved_at == ""
