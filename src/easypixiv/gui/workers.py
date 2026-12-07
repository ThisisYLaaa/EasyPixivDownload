"""Qt worker threads and signals for non-blocking downloads, login, and selector."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from easypixiv.config import ConfigStore
from easypixiv.downloader import DownloadService
from easypixiv.models import DownloadResult, SelectorConfig
from easypixiv.selector import ElementSelector


class TaskSignals(QObject):
    """Signals emitted by background workers to the Qt main thread."""

    log = Signal(str)
    progress = Signal(int, int)
    artwork_started = Signal(int, int, str)
    finished = Signal(object)
    error = Signal(str)
    need_login = Signal(str)


class DownloadWorker(QObject):
    """Sequential batch artwork download worker."""

    done = Signal()

    def __init__(
        self,
        targets: list[str],
        selectors: SelectorConfig,
        config_store: ConfigStore,
        signals: TaskSignals,
    ) -> None:
        super().__init__()
        self.targets = targets
        self.selectors = selectors
        self.config_store = config_store
        self.signals = signals
        self.cancel_event = threading.Event()
        self.login_event = threading.Event()

    def cancel(self) -> None:
        """Request cancellation and unblock any pending login prompt."""
        self.cancel_event.set()
        self.login_event.set()

    def _prompt_login(self, message: str) -> None:
        if self.cancel_event.is_set():
            return
        self.login_event.clear()
        self.signals.need_login.emit(message)
        self.login_event.wait()

    def run(self) -> None:
        service = DownloadService(config_store=self.config_store)
        results: list[DownloadResult] = []
        total_targets = len(self.targets)
        try:
            for idx, target in enumerate(self.targets, start=1):
                if self.cancel_event.is_set():
                    break
                self.signals.artwork_started.emit(idx, total_targets, target)
                if total_targets > 1:
                    self.signals.log.emit(f"--- [{idx}/{total_targets}] {target} ---")
                result = service.download_one(
                    url_or_id=target,
                    selectors=self.selectors,
                    on_log=self.signals.log.emit,
                    on_progress=self.signals.progress.emit,
                    prompt_login=self._prompt_login,
                    cancel_event=self.cancel_event,
                )
                results.append(result)
            self.signals.finished.emit(results)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.done.emit()


class LoginWorker(QObject):
    """Interactive Pixiv login worker."""

    done = Signal()

    def __init__(self, config_store: ConfigStore, signals: TaskSignals) -> None:
        super().__init__()
        self.config_store = config_store
        self.signals = signals
        self.cancel_event = threading.Event()
        self.login_event = threading.Event()

    def cancel(self) -> None:
        """Unblock pending login prompt on window close."""
        self.cancel_event.set()
        self.login_event.set()

    def _prompt_login(self, message: str) -> None:
        if self.cancel_event.is_set():
            return
        self.login_event.clear()
        self.signals.need_login.emit(message)
        self.login_event.wait()

    def run(self) -> None:
        service = DownloadService(config_store=self.config_store)
        try:
            cookies = service.run_login(
                prompt_login=self._prompt_login,
                on_log=self.signals.log.emit,
            )
            self.signals.finished.emit(cookies)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.done.emit()


class SelectorWorker(QObject):
    """Playwright visual element picker worker."""

    finished = Signal(dict)
    error = Signal(str)
    done = Signal()

    def __init__(self, url: str, config_store: ConfigStore) -> None:
        super().__init__()
        self.url = url
        self.config_store = config_store

    def run(self) -> None:
        try:
            cfg = self.config_store.load()
            selector = ElementSelector(self.url, cookies=cfg.cookies)
            result = selector.select_element()
            self.finished.emit(result)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.done.emit()
