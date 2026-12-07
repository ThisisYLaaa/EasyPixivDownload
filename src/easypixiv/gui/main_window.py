"""PySide6 MainWindow for EasyPixivDownload v3."""

from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QCloseEvent, QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from easypixiv import __version__
from easypixiv.config import MAX_THREADS, MIN_THREADS, ConfigStore
from easypixiv.cookies import filter_valid_cookies, has_session_cookie
from easypixiv.downloader import open_directory
from easypixiv.gui.workers import DownloadWorker, LoginWorker, TaskSignals
from easypixiv.models import AppConfig, DownloadResult
from easypixiv.parser import parse_artwork_inputs


class MainWindow(QMainWindow):
    """Main GUI window for EasyPixivDownload."""

    def __init__(self, config_store: ConfigStore | None = None) -> None:
        super().__init__()
        self.config_store = config_store or ConfigStore()

        self.active_thread: Optional[QThread] = None
        self.active_worker: Optional[object] = None
        self.active_signals: Optional[TaskSignals] = None

        self.setWindowTitle(f"EasyPixivDownload v{__version__}")
        self.resize(720, 560)

        self._setup_ui()
        self._setup_signals()
        self.load_config()

    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        title_label = QLabel(f"EasyPixivDownload v{__version__}")
        title_font = QFont()
        title_font.setPointSize(15)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        # Artwork URL / ID batch input
        input_group = QGroupBox("作品 URL / ID（支持多行或空格/逗号分隔批量下载）")
        input_layout = QVBoxLayout(input_group)
        self.url_edit = QPlainTextEdit()
        self.url_edit.setPlaceholderText(
            "输入 Pixiv 作品链接或数字 ID，例如：\n"
            "https://www.pixiv.net/artworks/12345678\n"
            "或直接输入 12345678（每行一个可批量下载）"
        )
        self.url_edit.setFixedHeight(72)
        input_layout.addWidget(self.url_edit)
        layout.addWidget(input_group)

        # Login status row
        login_layout = QHBoxLayout()
        self.login_btn = QPushButton("🔐 登录 Pixiv")
        self.login_btn.setToolTip(
            "打开浏览器登录 Pixiv，保存 Cookie 到本地 pixiv_config.json，支持 R18 等需登录作品"
        )
        self.phpsessid_btn = QPushButton("🔑 填 PHPSESSID")
        self.phpsessid_btn.setToolTip("直接填入从浏览器复制的 PHPSESSID，无需弹出浏览器登录")
        self.clear_cookies_btn = QPushButton("清除登录态")
        self.login_state_label = QLabel("")
        self.login_state_label.setStyleSheet("color: #666;")
        login_layout.addWidget(self.login_btn)
        login_layout.addWidget(self.phpsessid_btn)
        login_layout.addWidget(self.clear_cookies_btn)
        login_layout.addWidget(self.login_state_label, 1)
        layout.addLayout(login_layout)

        # Download & concurrency settings
        settings_group = QGroupBox("下载设置")
        settings_layout = QFormLayout(settings_group)

        dir_row = QHBoxLayout()
        self.download_dir_edit = QLineEdit()
        self.browse_dir_btn = QPushButton("浏览…")
        self.open_dir_btn = QPushButton("打开目录")
        dir_row.addWidget(self.download_dir_edit, 1)
        dir_row.addWidget(self.browse_dir_btn)
        dir_row.addWidget(self.open_dir_btn)
        settings_layout.addRow("保存目录:", dir_row)

        opts_row = QHBoxLayout()
        self.thread_spin = QSpinBox()
        self.thread_spin.setRange(MIN_THREADS, MAX_THREADS)
        self.thread_spin.setValue(5)
        self.open_finish_check = QCheckBox("完成后打开目录")
        self.open_finish_check.setChecked(True)
        opts_row.addWidget(QLabel("并发线程:"))
        opts_row.addWidget(self.thread_spin)
        opts_row.addSpacing(16)
        opts_row.addWidget(self.open_finish_check)
        opts_row.addStretch()
        settings_layout.addRow("运行选项:", opts_row)
        layout.addWidget(settings_group)

        # Action bar
        action_row = QHBoxLayout()
        self.download_btn = QPushButton("⬇️ 开始下载")
        self.download_btn.setMinimumHeight(38)
        self.cancel_btn = QPushButton("⏹ 取消")
        self.cancel_btn.setMinimumHeight(38)
        self.cancel_btn.setEnabled(False)
        action_row.addWidget(self.download_btn, 3)
        action_row.addWidget(self.cancel_btn, 1)
        layout.addLayout(action_row)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setFormat("%p% (%v/%m)")
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        # Logs
        log_group = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 10))
        log_layout.addWidget(self.log_text)

        log_btn_row = QHBoxLayout()
        log_btn_row.addStretch()
        self.clear_log_btn = QPushButton("清空日志")
        log_btn_row.addWidget(self.clear_log_btn)
        log_layout.addLayout(log_btn_row)
        layout.addWidget(log_group, 1)

    def _setup_signals(self) -> None:
        self.browse_dir_btn.clicked.connect(self.choose_download_dir)
        self.open_dir_btn.clicked.connect(self.open_download_dir)
        self.phpsessid_btn.clicked.connect(self.prompt_phpsessid)
        self.clear_cookies_btn.clicked.connect(self.clear_cookies)
        self.clear_log_btn.clicked.connect(self.log_text.clear)

        self.download_btn.clicked.connect(self.start_download)
        self.cancel_btn.clicked.connect(self.cancel_active_task)
        self.login_btn.clicked.connect(self.start_login)

    def append_log(self, msg: str) -> None:
        self.log_text.append(msg)
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.log_text.setTextCursor(cursor)

    def load_config(self) -> None:
        cfg = self.config_store.load()
        if cfg.url:
            self.url_edit.setPlainText(cfg.url)
        self.download_dir_edit.setText(cfg.download_dir or "download")
        self.thread_spin.setValue(cfg.thread_count)
        self.open_finish_check.setChecked(cfg.open_folder_on_finish)
        self.refresh_login_state_label()
        if self.config_store.config_path.exists():
            self.append_log(f"已加载配置: {self.config_store.config_path.name}")
        else:
            self.append_log("未发现配置文件，已使用默认配置。")

    def collect_config_from_ui(self) -> AppConfig:
        existing = self.config_store.load()
        existing.url = self.url_edit.toPlainText().strip()
        existing.download_dir = self.download_dir_edit.text().strip() or "download"
        existing.thread_count = int(self.thread_spin.value())
        existing.open_folder_on_finish = bool(self.open_finish_check.isChecked())
        return existing

    def save_config(self) -> None:
        cfg = self.collect_config_from_ui()
        self.config_store.save(cfg)

    def refresh_login_state_label(self) -> None:
        cfg = self.config_store.load()
        valid = filter_valid_cookies(cfg.cookies)
        if not valid:
            self.login_state_label.setText("未保存有效登录态（请登录或填入 PHPSESSID）")
            self.login_state_label.setStyleSheet("color: #888;")
            return
        saved_at = f" · {cfg.cookies_saved_at}" if cfg.cookies_saved_at else ""
        if has_session_cookie(valid):
            self.login_state_label.setText(f"已登录：{len(valid)} 条有效 Cookie{saved_at}")
            self.login_state_label.setStyleSheet("color: #2e7d32;")
        else:
            self.login_state_label.setText(
                f"已保存 {len(valid)} 条 Cookie（缺少或已过期 PHPSESSID，建议重新登录）{saved_at}"
            )
            self.login_state_label.setStyleSheet("color: #c77800;")

    def _set_busy(self, busy: bool, cancellable: bool = False) -> None:
        for btn in (
            self.login_btn,
            self.phpsessid_btn,
            self.clear_cookies_btn,
            self.browse_dir_btn,
            self.download_btn,
        ):
            btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy and cancellable)

    def choose_download_dir(self) -> None:
        current = str(self.config_store.resolve_download_dir(self.collect_config_from_ui()))
        chosen = QFileDialog.getExistingDirectory(self, "选择下载目录", current)
        if chosen:
            self.download_dir_edit.setText(chosen)
            self.save_config()

    def open_download_dir(self) -> None:
        target = self.config_store.resolve_download_dir(self.collect_config_from_ui())
        target.mkdir(parents=True, exist_ok=True)
        open_directory(target)

    def prompt_phpsessid(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "填入 PHPSESSID",
            "粘贴 Pixiv 的 PHPSESSID 值（支持直接粘贴值或 PHPSESSID=...）：",
        )
        if not ok:
            return
        try:
            self.config_store.set_phpsessid(text)
        except ValueError as exc:
            QMessageBox.warning(self, "无效输入", str(exc))
            return
        self.refresh_login_state_label()
        self.append_log("🔑 已保存手动填入的 PHPSESSID。")

    def clear_cookies(self) -> None:
        self.config_store.clear_cookies()
        self.refresh_login_state_label()
        self.append_log("已清除本地保存的 Pixiv 登录 Cookie。")

    def start_download(self) -> None:
        if self.active_thread is not None:
            return
        raw_text = self.url_edit.toPlainText().strip()
        targets = parse_artwork_inputs(raw_text)
        if not targets:
            QMessageBox.warning(self, "输入无效", "请输入至少一个有效的 Pixiv 作品 URL 或数字 ID。")
            return

        self.save_config()

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximum(1)
        self._set_busy(True, cancellable=True)
        self.append_log(f"========== 开始下载（共 {len(targets)} 个作品）==========")

        signals = TaskSignals()
        worker = DownloadWorker(targets, self.config_store, signals)
        thread = QThread()
        worker.moveToThread(thread)

        signals.log.connect(self.append_log)
        signals.progress.connect(self._update_progress)
        signals.artwork_started.connect(self._on_artwork_started)
        signals.need_login.connect(self._on_need_login)
        signals.finished.connect(self._on_download_finished)
        signals.error.connect(self._on_download_error)

        thread.started.connect(worker.run)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_active_task)

        self.active_signals = signals
        self.active_worker = worker
        self.active_thread = thread
        thread.start()

    def start_login(self) -> None:
        if self.active_thread is not None:
            return
        self._set_busy(True, cancellable=False)
        self.append_log("========== 登录 Pixiv ==========")

        signals = TaskSignals()
        worker = LoginWorker(self.config_store, signals)
        thread = QThread()
        worker.moveToThread(thread)

        signals.log.connect(self.append_log)
        signals.need_login.connect(self._on_need_login)
        signals.finished.connect(self._on_login_finished)
        signals.error.connect(self._on_login_error)

        thread.started.connect(worker.run)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_active_task)

        self.active_signals = signals
        self.active_worker = worker
        self.active_thread = thread
        thread.start()

    def cancel_active_task(self) -> None:
        if self.active_worker is not None and hasattr(self.active_worker, "cancel"):
            self.append_log("正在取消当前任务…")
            self.cancel_btn.setEnabled(False)
            self.active_worker.cancel()  # type: ignore[attr-defined]

    def _clear_active_task(self) -> None:
        self.active_thread = None
        self.active_worker = None
        self.active_signals = None

    def _on_artwork_started(self, index: int, total: int, target: str) -> None:
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximum(1)
        self.setWindowTitle(f"EasyPixivDownload v{__version__} [{index}/{total}]")

    def _update_progress(self, current: int, total: int) -> None:
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(current)

    def _on_need_login(self, message: str) -> None:
        QMessageBox.information(self, "需要登录 Pixiv", message)
        if self.active_worker is not None and hasattr(self.active_worker, "login_event"):
            self.active_worker.login_event.set()  # type: ignore[attr-defined]

    def _on_download_finished(self, results: list[DownloadResult]) -> None:
        self.setWindowTitle(f"EasyPixivDownload v{__version__}")
        self.progress_bar.setVisible(False)
        self._set_busy(False)
        self.refresh_login_state_label()
        if not results:
            self.append_log("⏹ 任务已取消。")
            return
        total_dl = sum(r.downloaded for r in results)
        total_skip = sum(r.skipped for r in results)
        total_fail = sum(r.failed for r in results)
        self.append_log(
            f"🎉 全部任务结束：作品 {len(results)} 个 | 新增 {total_dl} | 跳过 {total_skip} | 失败 {total_fail}"
        )

    def _on_download_error(self, err_msg: str) -> None:
        self.setWindowTitle(f"EasyPixivDownload v{__version__}")
        self.progress_bar.setVisible(False)
        self._set_busy(False)
        self.refresh_login_state_label()
        self.append_log(f"❌ 下载出错: {err_msg}")
        QMessageBox.critical(self, "下载错误", err_msg)

    def _on_login_finished(self, _cookies: object) -> None:
        self._set_busy(False)
        self.refresh_login_state_label()
        self.append_log("✅ 登录流程完成。")

    def _on_login_error(self, err_msg: str) -> None:
        self._set_busy(False)
        self.refresh_login_state_label()
        self.append_log(f"❌ 登录失败: {err_msg}")
        QMessageBox.critical(self, "登录错误", err_msg)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.active_worker is not None and hasattr(self.active_worker, "cancel"):
            self.active_worker.cancel()  # type: ignore[attr-defined]
        if self.active_thread is not None:
            self.active_thread.quit()
            self.active_thread.wait(3000)
        super().closeEvent(event)


def run_gui(config_store: ConfigStore | None = None) -> int:
    """Start the PySide6 GUI application."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow(config_store=config_store)
    window.show()
    return app.exec()
