"""Offscreen smoke test for the PySide6 MainWindow."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from easypixiv.config import ConfigStore
from easypixiv.gui.main_window import MainWindow


def test_main_window_smoke_load_save_and_close(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    assert app is not None

    cfg_path = tmp_path / "pixiv_config.json"
    store = ConfigStore(config_path=cfg_path, base_dir=tmp_path)
    store.update_cookies(
        [{"name": "PHPSESSID", "value": "smoke", "domain": ".pixiv.net"}],
        saved_at="2026-12-08 02:00:00",
    )

    win = MainWindow(config_store=store)
    try:
        assert "已登录" in win.login_state_label.text()
        assert not hasattr(win, "selector_group")
        assert hasattr(win, "phpsessid_btn")

        win.url_edit.setPlainText("149312528")
        win.thread_spin.setValue(7)
        win.open_finish_check.setChecked(False)
        win.save_config()

        reloaded = store.load()
        assert reloaded.url == "149312528"
        assert reloaded.thread_count == 7
        assert reloaded.open_folder_on_finish is False

        win.clear_cookies()
        assert store.load().cookies == []
        assert "未保存有效登录态" in win.login_state_label.text()

        store.set_phpsessid("manual_cookie_val", saved_at="2026-12-08 02:10:00")
        win.refresh_login_state_label()
        assert "已登录" in win.login_state_label.text()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
