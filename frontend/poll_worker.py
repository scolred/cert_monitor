"""
QThread-воркер, который выполняет тяжёлую работу (вызов certmgr.exe,
чтение KeePass) вне основного UI-потока, чтобы GUI не подвисал на таймере.

Теперь работает ТОЛЬКО с двумя источниками:
  - КриптоПро (certmgr.exe) — локальные сертификаты ЭЦП
  - KeePass (.kdbx) — база паролей
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from backend.config_store import AppConfig
from backend.cryptopro_wrapper import (
    CertmgrError,
    get_mock_cryptopro_data,
    list_certificates,
)
from backend.models import CertificateRecord


class PollWorker(QObject):
    """
    Выполняется в отдельном QThread. По завершении эмитит finished с
    готовым списком CertificateRecord, либо error с текстом проблемы
    (например, certmgr.exe недоступен).
    """
    finished = pyqtSignal(list)          # List[CertificateRecord]
    error = pyqtSignal(str)
    warning = pyqtSignal(str)            # некритичная проблема, не прерывающая опрос

    def __init__(self, config: AppConfig, use_mock: bool = False):
        super().__init__()
        self.config = config
        self.use_mock = use_mock

    def run(self) -> None:
        try:
            if self.use_mock:
                records = get_mock_cryptopro_data()
                self.warning.emit(f"Режим демо-данных: загружено {len(records)} тестовых сертификатов")
            else:
                try:
                    self.warning.emit("Запуск проверки сертификатов КриптоПро...")
                    records = list_certificates(self.config.certmgr_path)

                    if not records:
                        self.warning.emit(
                            "⚠ КриптоПро запустился, но не нашёл сертификатов в личном хранилище (uMy).\n"
                            "Проверьте, что сертификаты установлены в систему."
                        )
                    else:
                        self.warning.emit(f"✓ Найдено сертификатов: {len(records)}")

                except CertmgrError as exc:
                    self.warning.emit(
                        f"⚠ КриптоПро недоступен: {exc}\n"
                        f"Используются демо-данные."
                    )
                    records = get_mock_cryptopro_data()

            self.finished.emit(records)
        except Exception as exc:  # noqa: BLE001 - воркер не должен молча падать
            import traceback
            error_details = f"{exc}\n\nПодробности:\n{traceback.format_exc()}"
            self.error.emit(error_details)


class PollController(QObject):
    """Обёртка для запуска PollWorker в QThread без утечек потоков."""

    finished = pyqtSignal(list)
    error = pyqtSignal(str)
    warning = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._thread: QThread | None = None
        self._worker: PollWorker | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start(self, config: AppConfig, use_mock: bool = False) -> None:
        if self.is_running:
            return  # не запускаем второй опрос поверх текущего

        self._thread = QThread()
        self._worker = PollWorker(config, use_mock=use_mock)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self.finished.emit)
        self._worker.error.connect(self.error.emit)
        self._worker.warning.connect(self.warning.emit)

        # корректная остановка потока после завершения работы воркера
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup)

        self._thread.start()

    def _cleanup(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        if self._thread is not None:
            self._thread.deleteLater()
        self._worker = None
        self._thread = None
