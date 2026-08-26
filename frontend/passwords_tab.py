"""
Вкладка "Пароли": реальный импорт из локальной базы KeePass (.kdbx).

Срок действия пароля = дата последнего изменения записи в KeePass +
настраиваемое окно (по умолчанию 90 дней). UI переиспользует ту же
визуальную логику статусов/фильтров, что и вкладка "Сертификаты"
(Активные / Ближайшие к истечению), чтобы оба раздела ощущались
единообразно.
"""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pathlib import Path

from backend.keepass_parser import KeePassAccessError, get_mock_password_data, parse_keepass_database
from backend.models import CertStatus, PasswordRecord
from backend.password_vault import load_encrypted_password, save_encrypted_password, delete_saved_password
from .master_password_dialog import MasterPasswordDialog

_STATUS_LABELS = {
    CertStatus.ACTIVE: "Активен",
    CertStatus.EXPIRING_SOON: "Истекает скоро",
    CertStatus.EXPIRED: "Просрочен",
    CertStatus.UNKNOWN: "Неизвестно",
}

_STATUS_COLORS = {
    CertStatus.ACTIVE: QColor("#d4edda"),
    CertStatus.EXPIRING_SOON: QColor("#fff3cd"),
    CertStatus.EXPIRED: QColor("#f8d7da"),
    CertStatus.UNKNOWN: QColor("#e2e3e5"),
}

_COLUMNS = ["Запись", "Логин", "Группа", "Дата смены", "Истекает", "Статус"]


def _fmt_date(dt) -> str:
    return dt.strftime("%d.%m.%Y %H:%M") if dt else "—"


class PasswordsTab(QWidget):
    """
    Загрузка происходит лениво: при первом обращении (если задан путь к
    .kdbx) запрашивается мастер-пароль через модальный диалог. Пароль
    держится в памяти (self._master_password) на время сессии приложения,
    чтобы повторные фоновые опросы не дёргали диалог каждые 2 часа.
    """

    records_updated = pyqtSignal(list)  # List[PasswordRecord], для уведомлений в трее

    def __init__(self, parent=None):
        super().__init__(parent)
        self.soon_threshold_days = 30
        self.validity_days = 90
        self._all_records: List[PasswordRecord] = []
        self._current_filter = "all"
        self._master_password: Optional[str] = None
        self._keepass_path: str = ""

        layout = QVBoxLayout(self)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Фильтр:"))

        self.filter_group = QButtonGroup(self)
        self.radio_all = QRadioButton("Все")
        self.radio_active = QRadioButton("Активные")
        self.radio_soon = QRadioButton("Ближайшие")
        self.radio_all.setChecked(True)
        for i, rb in enumerate((self.radio_all, self.radio_active, self.radio_soon)):
            self.filter_group.addButton(rb, i)
            filter_row.addWidget(rb)
        filter_row.addStretch()

        self.reload_btn = QPushButton("Обновить из KeePass")
        self.reload_btn.clicked.connect(self.reload_requested_signal_emit)
        filter_row.addWidget(self.reload_btn)

        self.summary_label = QLabel("")
        filter_row.addWidget(self.summary_label)

        layout.addLayout(filter_row)
        self.filter_group.idClicked.connect(self._on_filter_changed)

        self.status_label = QLabel(
            'База KeePass не настроена. Укажите путь к .kdbx файлу в Настройках.'
        )
        self.status_label.setStyleSheet("color: #888;")
        layout.addWidget(self.status_label)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

    # ------------------------------------------------------------------
    # Загрузка данных
    # ------------------------------------------------------------------
    def reload_requested_signal_emit(self) -> None:
        """Кнопка "Обновить" - перечитывает базу (запросит пароль заново, если он не в памяти)."""
        self.load_from_keepass(self._keepass_path, force_reprompt=False)

    def apply_validity_days(self, validity_days: int) -> None:
        """
        Меняет окно действия пароля (90 дней по умолчанию) на уже
        загруженных записях без повторного чтения базы и без запроса
        мастер-пароля заново.
        """
        self.validity_days = validity_days
        for record in self._all_records:
            record.validity_days = validity_days
        self._apply_filter()

    def load_from_keepass(self, kdbx_path: str, use_mock: bool = False, force_reprompt: bool = False) -> None:
        self._keepass_path = kdbx_path

        if use_mock or not kdbx_path:
            self._all_records = get_mock_password_data(self.validity_days)
            self.status_label.setText(
                "Демо-данные (путь к KeePass не настроен)." if not kdbx_path
                else "Демо-данные (mock-режим)."
            )
            self.status_label.setStyleSheet("color: #888;")
            self._apply_filter()
            self.records_updated.emit(self._all_records)
            return

        # Путь к файлу с зашифрованным паролем
        vault_path = Path.home() / ".cert_monitor" / "keepass.vault"

        password = self._master_password
        saved_password = None

        # Пытаемся загрузить сохранённый пароль
        if password is None and not force_reprompt:
            saved_password = load_encrypted_password(vault_path)
            if saved_password:
                password = saved_password

        # Если пароля нет или требуется переспросить, показываем диалог
        if password is None or force_reprompt:
            dialog = MasterPasswordDialog(kdbx_path, saved_password=saved_password, parent=self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self.status_label.setText("Открытие базы отменено пользователем.")
                self.status_label.setStyleSheet("color: #888;")
                return

            password = dialog.get_password()
            should_save = dialog.should_save_password()

            # Сохраняем или удаляем пароль в зависимости от выбора пользователя
            if should_save:
                try:
                    save_encrypted_password(password, vault_path)
                except Exception as exc:
                    self.status_label.setText(f"Предупреждение: не удалось сохранить пароль ({exc})")
            else:
                delete_saved_password(vault_path)

        try:
            records = parse_keepass_database(kdbx_path, password=password, validity_days=self.validity_days)
        except KeePassAccessError as exc:
            self._master_password = None
            # Если пароль был неверный, удаляем сохранённый
            if saved_password:
                delete_saved_password(vault_path)
            self.status_label.setText(f"Ошибка: {exc}")
            self.status_label.setStyleSheet("color: #b00;")
            return

        self._master_password = password
        self._all_records = records
        self.status_label.setText(f"База KeePass: {kdbx_path} (записей: {len(records)})")
        self.status_label.setStyleSheet("color: #444;")
        self._apply_filter()
        self.records_updated.emit(records)

    def refresh_silently(self) -> None:
        """
        Вызывается фоновым таймером опроса: если мастер-пароль уже введён
        в этой сессии, перечитывает базу молча (без диалога). Если пароля
        ещё нет в памяти - ничего не делает (не дёргает диалог из фона),
        пользователь сам обновит вкладку при необходимости.
        """
        if not self._keepass_path or self._master_password is None:
            return
        try:
            records = parse_keepass_database(
                self._keepass_path, password=self._master_password, validity_days=self.validity_days
            )
        except KeePassAccessError:
            return  # тихо игнорируем в фоне - ошибка будет видна при ручном обновлении
        self._all_records = records
        self._apply_filter()
        self.records_updated.emit(records)

    # ------------------------------------------------------------------
    # Фильтрация / отображение
    # ------------------------------------------------------------------
    def _on_filter_changed(self, button_id: int) -> None:
        self._current_filter = {0: "all", 1: "active", 2: "soon"}[button_id]
        self._apply_filter()

    def _apply_filter(self) -> None:
        if self._current_filter == "active":
            filtered = [r for r in self._all_records if r.status(self.soon_threshold_days) == CertStatus.ACTIVE]
        elif self._current_filter == "soon":
            filtered = [
                r for r in self._all_records
                if r.status(self.soon_threshold_days) in (CertStatus.EXPIRING_SOON, CertStatus.EXPIRED)
            ]
        else:
            filtered = self._all_records

        filtered = sorted(filtered, key=lambda r: (r.expiry_date is None, r.expiry_date))
        self._populate_table(filtered)
        self.summary_label.setText(f"Показано: {len(filtered)} из {len(self._all_records)}")

    def _populate_table(self, records: List[PasswordRecord]) -> None:
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            status = record.status(self.soon_threshold_days)
            values = [
                record.title,
                record.username or "—",
                record.group_path or "—",
                _fmt_date(record.last_modified),
                _fmt_date(record.expiry_date),
                _STATUS_LABELS[status],
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setBackground(_STATUS_COLORS[status])
                self.table.setItem(row, col, item)
