"""Вкладка "Сертификаты": таблица записей + фильтры + панель деталей по клику."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QRadioButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.models import CertificateRecord, CertStatus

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

_COLUMNS = ["ФИО", "Серийный номер", "Сертификат истекает", "Ключ истекает", "Осталось дней", "Статус"]


def _fmt_date(dt) -> str:
    return dt.strftime("%d.%m.%Y") if dt else "—"


class DetailsPanel(QGroupBox):
    """Панель с детальной информацией по выбранному сертификату."""

    def __init__(self, parent=None):
        super().__init__("Детали по выбранному сертификату", parent)
        layout = QVBoxLayout(self)

        self.name_label = QLabel("Выберите строку в таблице")
        self.name_label.setStyleSheet("font-weight: bold; font-size: 13px;")

        self.subject_label = QLabel("Субъект: —")
        self.serial_label = QLabel("Серийный номер: —")
        self.valid_from_label = QLabel("Выдан: —")
        self.valid_to_label = QLabel("Истекает: —")
        self.container_label = QLabel("Контейнер: —")
        self.days_left_label = QLabel("Осталось дней: —")

        for w in (
            self.name_label,
            self.subject_label,
            self.serial_label,
            self.valid_from_label,
            self.valid_to_label,
            self.container_label,
            self.days_left_label,
        ):
            layout.addWidget(w)
        layout.addStretch()

    def show_record(self, record: Optional[CertificateRecord]) -> None:
        if record is None:
            self.name_label.setText("Выберите строку в таблице")
            self.subject_label.setText("Субъект: —")
            self.serial_label.setText("Серийный номер: —")
            self.valid_from_label.setText("Выдан: —")
            self.valid_to_label.setText("Истекает: —")
            self.container_label.setText("Контейнер: —")
            self.days_left_label.setText("Осталось дней: —")
            return

        self.name_label.setText(record.full_name)
        self.subject_label.setText(f"Субъект: {record.subject or '—'}")
        self.serial_label.setText(f"Серийный номер: {record.serial_number or '—'}")
        self.valid_from_label.setText(f"Выдан: {_fmt_date(record.cert_valid_from)}")
        self.valid_to_label.setText(f"Истекает: {_fmt_date(record.cert_valid_to)}")
        self.container_label.setText(f"Контейнер: {record.container or '—'}")

        days_left = record.days_left
        if days_left is not None:
            self.days_left_label.setText(f"Осталось дней: {days_left}")
        else:
            self.days_left_label.setText("Осталось дней: —")


class CertificatesTab(QWidget):
    record_selected = pyqtSignal(object)  # CertificateRecord | None

    def __init__(self, soon_threshold_days: int = 30, parent=None):
        super().__init__(parent)
        self.soon_threshold_days = soon_threshold_days
        self._all_records: List[CertificateRecord] = []
        self._current_filter = "all"

        layout = QVBoxLayout(self)

        # --- Фильтры ---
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

        self.summary_label = QLabel("")
        filter_row.addWidget(self.summary_label)

        layout.addLayout(filter_row)

        self.filter_group.idClicked.connect(self._on_filter_changed)

        # --- Таблица + панель деталей ---
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)  # Включаем сортировку
        self.table.itemSelectionChanged.connect(self._on_selection_changed)

        self.details_panel = DetailsPanel()
        self.details_panel.setMinimumWidth(320)

        splitter.addWidget(self.table)
        splitter.addWidget(self.details_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

        layout.addWidget(splitter)

    def set_records(self, records: List[CertificateRecord]) -> None:
        self._all_records = records
        self._apply_filter()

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

        self._populate_table(filtered)
        self.summary_label.setText(f"Показано: {len(filtered)} из {len(self._all_records)}")

    def _populate_table(self, records: List[CertificateRecord]) -> None:
        # Отключаем сортировку на время заполнения для ускорения
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(records))

        for row, record in enumerate(records):
            status = record.status(self.soon_threshold_days)
            days_left = record.days_left

            # Показываем обе даты: сертификат и ключ
            cert_date = _fmt_date(record.cert_valid_to)
            key_date = _fmt_date(record.key_valid_to) if record.key_valid_to else cert_date

            values = [
                record.full_name,
                record.serial_number or "—",
                cert_date,  # Дата истечения сертификата
                key_date,   # Дата истечения ключа (или та же, если не указана)
                str(days_left) if days_left is not None else "—",
                _STATUS_LABELS[status],
            ]

            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setBackground(_STATUS_COLORS[status])

                # Для правильной сортировки сохраняем числовые значения
                if col == 0:  # ФИО - сохраняем объект записи
                    item.setData(Qt.ItemDataRole.UserRole, record)
                elif col == 2:  # Дата истечения сертификата
                    if record.cert_valid_to:
                        item.setData(Qt.ItemDataRole.UserRole, int(record.cert_valid_to.timestamp()))
                elif col == 3:  # Дата истечения ключа
                    key_date_obj = record.key_valid_to or record.cert_valid_to
                    if key_date_obj:
                        item.setData(Qt.ItemDataRole.UserRole, int(key_date_obj.timestamp()))
                elif col == 4:  # Осталось дней
                    if days_left is not None:
                        item.setData(Qt.ItemDataRole.UserRole, days_left)
                    else:
                        item.setData(Qt.ItemDataRole.UserRole, 999999)  # Для сортировки вниз

                self.table.setItem(row, col, item)

        # Включаем сортировку обратно
        self.table.setSortingEnabled(True)

    def _on_selection_changed(self) -> None:
        selected = self.table.selectedItems()
        if not selected:
            self.details_panel.show_record(None)
            self.record_selected.emit(None)
            return
        row = selected[0].row()
        record = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        self.details_panel.show_record(record)
        self.record_selected.emit(record)
