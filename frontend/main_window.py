"""Главное окно: вкладки, меню, статус-бар, системный трей и фоновый таймер."""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QAction, QCloseEvent, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QStyle,
    QSystemTrayIcon,
    QTabWidget,
    QWidget,
    QHBoxLayout,
)

from backend.config_store import load_config, save_config
from backend.models import AppConfig, CertStatus

from .certificates_tab import CertificatesTab
from .passwords_tab import PasswordsTab
from .poll_worker import PollController
from .settings_dialog import SettingsDialog
from .diagnostics_dialog import CryptoProDiagnosticsDialog


class MainWindow(QMainWindow):
    def __init__(self, use_mock: bool = False):
        super().__init__()
        self.setWindowTitle("Мониторинг ЭЦП")
        self.resize(960, 600)

        self.use_mock = use_mock
        self.config: AppConfig = load_config()
        self.poll_controller = PollController()
        self.poll_controller.finished.connect(self._on_poll_finished)
        self.poll_controller.error.connect(self._on_poll_error)
        self.poll_controller.warning.connect(self._on_poll_warning)

        self._build_ui()
        self._build_tray()
        self._build_timer()
        self.passwords_tab.records_updated.connect(self._on_passwords_updated)

        # первая проверка сразу при запуске, не дожидаясь таймера
        self.start_poll()
        self.passwords_tab.load_from_keepass(self.config.keepass_db_path, use_mock=self.use_mock)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        layout = QHBoxLayout(central)

        self.tabs = QTabWidget()
        self.certificates_tab = CertificatesTab(soon_threshold_days=self.config.cert_threshold_days)
        self.passwords_tab = PasswordsTab()
        self.passwords_tab.soon_threshold_days = self.config.password_threshold_days
        self.passwords_tab.validity_days = self.config.password_validity_days

        self.tabs.addTab(self.certificates_tab, "Сертификаты")
        self.tabs.addTab(self.passwords_tab, "Пароли")

        layout.addWidget(self.tabs)
        self.setCentralWidget(central)

        self._build_menu()

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        refresh_btn = QPushButton("Обновить сейчас")
        refresh_btn.clicked.connect(self.start_poll)
        self.status_bar.addPermanentWidget(refresh_btn)

        self._set_status("Готово")

    def _build_menu(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("Файл")

        settings_action = QAction("Настройки...", self)
        settings_action.triggered.connect(self.open_settings)
        file_menu.addAction(settings_action)

        file_menu.addSeparator()

        exit_action = QAction("Выход", self)
        exit_action.triggered.connect(self._quit_application)
        file_menu.addAction(exit_action)

        view_menu = menu_bar.addMenu("Вид")
        refresh_action = QAction("Обновить сейчас", self)
        refresh_action.triggered.connect(self.start_poll)
        view_menu.addAction(refresh_action)

        # Меню "Помощь" с диагностикой
        help_menu = menu_bar.addMenu("Помощь")
        diagnostics_action = QAction("🔧 Диагностика КриптоПро...", self)
        diagnostics_action.triggered.connect(self.open_diagnostics)
        help_menu.addAction(diagnostics_action)

    def _build_tray(self) -> None:
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Мониторинг ЭЦП")

        tray_menu = QMenu()

        show_action = QAction("Показать окно", self)
        show_action.triggered.connect(self._show_from_tray)
        tray_menu.addAction(show_action)

        refresh_action = QAction("Проверить сейчас", self)
        refresh_action.triggered.connect(self.start_poll)
        tray_menu.addAction(refresh_action)

        tray_menu.addSeparator()

        quit_action = QAction("Выход", self)
        quit_action.triggered.connect(self._quit_application)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _build_timer(self) -> None:
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.start_poll)
        self.poll_timer.timeout.connect(self.passwords_tab.refresh_silently)
        self._apply_timer_interval()

    def _apply_timer_interval(self) -> None:
        interval_ms = self.config.poll_interval_hours * 60 * 60 * 1000
        self.poll_timer.start(interval_ms)

    # ------------------------------------------------------------------
    # Опрос данных
    # ------------------------------------------------------------------
    def start_poll(self) -> None:
        if self.poll_controller.is_running:
            return
        self._set_status("Проверка сертификатов...")
        self.poll_controller.start(self.config, use_mock=self.use_mock)
        self.passwords_tab.refresh_silently()

    def _on_poll_finished(self, records: list) -> None:
        self.certificates_tab.set_records(records)
        self._set_status(f"Обновлено: {len(records)} записей")
        self._notify_expiring(records, kind="cert")

    def _on_poll_error(self, message: str) -> None:
        self._set_status("Ошибка при проверке")
        QMessageBox.warning(self, "Ошибка проверки", message)

    def _on_poll_warning(self, message: str) -> None:
        self.status_bar.showMessage(message, 8000)

    def _on_passwords_updated(self, records: list) -> None:
        self._notify_expiring(records, kind="password")

    def _notify_expiring(self, records: list, kind: str = "cert") -> None:
        """Трей-уведомление, если что-то истекает скоро или уже просрочено."""
        threshold = self.config.cert_threshold_days if kind == "cert" else self.config.password_threshold_days
        urgent = [
            r for r in records
            if r.status(threshold) in (CertStatus.EXPIRING_SOON, CertStatus.EXPIRED)
        ]
        if not urgent:
            return
        if kind == "cert":
            names = ", ".join(r.full_name for r in urgent[:5])
            title = "Истекающие сертификаты ЭЦП"
        else:
            names = ", ".join(r.title for r in urgent[:5])
            title = "Истекающие пароли"
        suffix = "..." if len(urgent) > 5 else ""
        self.tray_icon.showMessage(
            title,
            f"Требуют внимания ({len(urgent)}): {names}{suffix}",
            QSystemTrayIcon.MessageIcon.Warning,
            10000,
        )

    def _set_status(self, text: str) -> None:
        self.status_bar.showMessage(text)

    # ------------------------------------------------------------------
    # Настройки
    # ------------------------------------------------------------------
    def open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self)
        if dialog.exec():
            old_keepass_path = self.config.keepass_db_path
            old_validity_days = self.config.password_validity_days

            self.config = dialog.get_updated_config()
            save_config(self.config)
            self.certificates_tab.soon_threshold_days = self.config.cert_threshold_days
            self.passwords_tab.soon_threshold_days = self.config.password_threshold_days
            self.passwords_tab.validity_days = self.config.password_validity_days
            self._apply_timer_interval()
            self.start_poll()

            if self.config.keepass_db_path != old_keepass_path:
                self.passwords_tab._master_password = None
                self.passwords_tab.load_from_keepass(self.config.keepass_db_path, use_mock=self.use_mock)
            elif self.config.password_validity_days != old_validity_days:
                self.passwords_tab.apply_validity_days(self.config.password_validity_days)

    def open_diagnostics(self) -> None:
        """Открывает диалог диагностики КриптоПро."""
        dialog = CryptoProDiagnosticsDialog(self)
        dialog.exec()

    # ------------------------------------------------------------------
    # Трей / закрытие окна
    # ------------------------------------------------------------------
    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Закрытие окна сворачивает в трей, приложение продолжает работать в фоне."""
        event.ignore()
        self.hide()
        self.tray_icon.showMessage(
            "Мониторинг ЭЦП",
            "Приложение продолжает работать в фоне. Для выхода используйте меню трея.",
            QSystemTrayIcon.MessageIcon.Information,
            4000,
        )

    def _quit_application(self) -> None:
        self.tray_icon.hide()
        QApplication.instance().quit()
