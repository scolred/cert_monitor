"""Диалог для ввода мастер-пароля KeePass с возможностью сохранения."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)


class MasterPasswordDialog(QDialog):
    """
    Диалог для ввода мастер-пароля базы KeePass.

    Поддерживает:
    - Ввод пароля (скрытый текст)
    - Чекбокс "Сохранить пароль" (зашифрованное хранение)
    - Отображение сохранённого пароля в виде звёздочек
    """

    def __init__(self, db_path: str, saved_password: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Мастер-пароль KeePass")
        self.setMinimumWidth(400)
        self.setModal(True)

        layout = QVBoxLayout(self)

        # Информация о базе
        info_label = QLabel(f"Введите мастер-пароль для базы:\n{db_path}")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        # Поле ввода пароля
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Мастер-пароль")

        # Если пароль уже сохранён, показываем звёздочки
        if saved_password:
            self.password_edit.setText(saved_password)
            self.password_edit.setReadOnly(True)
            self._saved_password = saved_password

            # Кнопка для изменения пароля
            self.change_btn_label = QLabel(
                '<a href="#change">Изменить пароль</a>'
            )
            self.change_btn_label.setTextFormat(Qt.TextFormat.RichText)
            self.change_btn_label.linkActivated.connect(self._enable_password_edit)
            layout.addWidget(self.change_btn_label)
        else:
            self._saved_password = None

        layout.addWidget(self.password_edit)

        # Чекбокс "Сохранить пароль"
        self.save_password_checkbox = QCheckBox("Сохранить пароль (зашифрованное хранение)")
        self.save_password_checkbox.setChecked(saved_password is not None)
        layout.addWidget(self.save_password_checkbox)

        # Предупреждение
        warning_label = QLabel(
            "⚠ Пароль будет зашифрован и сохранён на этом компьютере.\n"
            "При переносе на другой ПК потребуется ввести заново."
        )
        warning_label.setStyleSheet("color: #666; font-size: 10px;")
        warning_label.setWordWrap(True)
        layout.addWidget(warning_label)

        # Кнопки OK/Cancel
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.password_edit.setFocus()

    def _enable_password_edit(self):
        """Позволяет изменить сохранённый пароль."""
        self.password_edit.setReadOnly(False)
        self.password_edit.clear()
        self.password_edit.setFocus()
        self.change_btn_label.hide()

    def get_password(self) -> str:
        """Возвращает введённый пароль."""
        return self.password_edit.text()

    def should_save_password(self) -> bool:
        """Возвращает True, если пользователь хочет сохранить пароль."""
        return self.save_password_checkbox.isChecked()
