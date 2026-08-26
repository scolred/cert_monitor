"""Диалог настроек: путь к KeePass, параметры опроса, путь к certmgr.exe."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from backend.models import AppConfig


def _path_row(initial: str, parent_for_dialog: QWidget) -> tuple[QWidget, QLineEdit]:
    """Строка из QLineEdit + кнопка "Обзор..." для выбора файла (используется для KeePass)."""
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)

    edit = QLineEdit(initial)
    edit.setPlaceholderText(r"C:\Users\<User>\Documents\Passwords.kdbx")
    browse_btn = QPushButton("Обзор...")

    def on_browse():
        path, _ = QFileDialog.getOpenFileName(
            parent_for_dialog, "Выберите файл базы KeePass", "", "KeePass (*.kdbx);;Все файлы (*)"
        )
        if path:
            edit.setText(path)

    browse_btn.clicked.connect(on_browse)

    layout.addWidget(edit)
    layout.addWidget(browse_btn)
    return container, edit


class SettingsDialog(QDialog):
    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        self.setMinimumWidth(540)
        self._config = config

        layout = QVBoxLayout(self)
        form = QFormLayout()

        info_label = QLabel(
            "Сертификаты ЭЦП читаются напрямую из локального хранилища КриптоПро (certmgr.exe). "
            "Пароли импортируются из базы KeePass."
        )
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        self.certmgr_path_edit = QLineEdit(config.certmgr_path)
        self.certmgr_path_edit.setPlaceholderText("certmgr.exe")
        form.addRow("Путь к certmgr.exe:", self.certmgr_path_edit)

        # Раздельные пороги для сертификатов и паролей
        self.cert_threshold_spin = QSpinBox()
        self.cert_threshold_spin.setRange(1, 365)
        self.cert_threshold_spin.setValue(config.cert_threshold_days)
        self.cert_threshold_spin.setSuffix(" дн.")
        form.addRow('Оповещать о сертификатах за (дней):', self.cert_threshold_spin)

        self.password_threshold_spin = QSpinBox()
        self.password_threshold_spin.setRange(1, 365)
        self.password_threshold_spin.setValue(config.password_threshold_days)
        self.password_threshold_spin.setSuffix(" дн.")
        form.addRow('Оповещать о паролях за (дней):', self.password_threshold_spin)

        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 24)
        self.interval_spin.setValue(config.poll_interval_hours)
        self.interval_spin.setSuffix(" ч.")
        form.addRow("Интервал фоновой проверки:", self.interval_spin)

        self.keepass_row, self.keepass_path_edit = _path_row(config.keepass_db_path, self)
        form.addRow("Файл базы KeePass (.kdbx):", self.keepass_row)

        self.password_validity_spin = QSpinBox()
        self.password_validity_spin.setRange(1, 365)
        self.password_validity_spin.setValue(config.password_validity_days)
        self.password_validity_spin.setSuffix(" дн.")
        form.addRow("Срок действия пароля (с момента смены):", self.password_validity_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_updated_config(self) -> AppConfig:
        """Возвращает новый AppConfig с учётом введённых значений (не мутирует исходный)."""
        return AppConfig(
            cert_threshold_days=self.cert_threshold_spin.value(),
            password_threshold_days=self.password_threshold_spin.value(),
            poll_interval_hours=self.interval_spin.value(),
            certmgr_path=self.certmgr_path_edit.text().strip() or "certmgr.exe",
            keepass_db_path=self.keepass_path_edit.text().strip(),
            password_validity_days=self.password_validity_spin.value(),
        )
