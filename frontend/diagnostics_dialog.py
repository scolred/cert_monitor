"""Диалог диагностики КриптоПро для отладки проблем с сертификатами."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from backend.cryptopro_wrapper import find_certmgr


class CryptoProDiagnosticsDialog(QDialog):
    """Диалог с информацией о состоянии КриптоПро и возможных проблемах."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Диагностика КриптоПро")
        self.setMinimumSize(700, 500)

        layout = QVBoxLayout(self)

        info_label = QLabel(
            "Диагностика поможет выяснить, почему сертификаты не отображаются.\n"
            "Нажмите кнопку ниже для запуска проверки."
        )
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        self.run_btn = QPushButton("🔍 Запустить диагностику")
        self.run_btn.clicked.connect(self._run_diagnostics)
        layout.addWidget(self.run_btn)

        self.output_text = QTextEdit()
        self.output_text.setReadOnly(True)
        self.output_text.setFontFamily("Consolas, Courier New, monospace")
        layout.addWidget(self.output_text)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _run_diagnostics(self) -> None:
        """Выполняет диагностику и выводит результаты."""
        self.output_text.clear()
        self.run_btn.setEnabled(False)
        self._log("=" * 70)
        self._log("ДИАГНОСТИКА КРИПТОПРО")
        self._log("=" * 70)
        self._log("")

        # 1. Поиск certmgr.exe
        self._log("1. Поиск certmgr.exe...")
        certmgr_path = find_certmgr()
        if certmgr_path:
            self._log(f"   ✓ Найден: {certmgr_path}")
        else:
            self._log("   ✗ НЕ НАЙДЕН!")
            self._log("")
            self._log("   Проверьте стандартные пути установки:")
            self._log("     • C:\\Program Files\\Crypto Pro\\CSP\\certmgr.exe")
            self._log("     • C:\\Program Files (x86)\\Crypto Pro\\CSP\\certmgr.exe")
            self._log("")
            self._log("   ⚠ КриптоПро CSP не установлен или установлен в нестандартную папку.")
            self.run_btn.setEnabled(True)
            return

        self._log("")

        # 2. Проверка запуска certmgr
        self._log("2. Проверка запуска certmgr.exe...")
        try:
            proc = subprocess.run(
                [certmgr_path, "-list", "-store", "uMy"],
                capture_output=True,
                text=False,  # Получаем bytes для правильной обработки кодировки
                timeout=30,
            )
            self._log(f"   ✓ Запущен успешно (код возврата: {proc.returncode})")
        except Exception as exc:
            self._log(f"   ✗ Ошибка запуска: {exc}")
            self.run_btn.setEnabled(True)
            return

        self._log("")

        # 3. Декодирование вывода с правильной кодировкой
        self._log("3. Декодирование вывода...")
        output = None
        stderr = ""
        used_encoding = None

        for encoding in ['cp1251', 'cp866', 'utf-8', 'latin-1']:
            try:
                output = proc.stdout.decode(encoding)
                stderr = proc.stderr.decode(encoding) if proc.stderr else ""
                used_encoding = encoding
                self._log(f"   ✓ Успешно декодировано с кодировкой: {encoding}")
                break
            except (UnicodeDecodeError, LookupError):
                continue

        if output is None:
            self._log("   ✗ Не удалось декодировать вывод ни одной из кодировок!")
            self._log("   Попробованные кодировки: cp1251, cp866, utf-8, latin-1")
            self.run_btn.setEnabled(True)
            return

        self._log("")

        # 4. Анализ вывода
        self._log("4. Анализ вывода certmgr.exe...")

        if stderr.strip():
            self._log(f"   ⚠ Ошибки в stderr:")
            self._log(f"   {stderr.strip()}")
            self._log("")

        if not output.strip():
            self._log("   ✗ Вывод пустой!")
            self._log("")
            self._log("   Возможные причины:")
            self._log("     • В личном хранилище (uMy) нет установленных сертификатов")
            self._log("     • КриптоПро CSP не настроен")
            self._log("     • Нет прав доступа к хранилищу сертификатов")
            self._log("")
            self._log("   Решение:")
            self._log("     1. Установите сертификаты через контейнер закрытого ключа")
            self._log("     2. Проверьте наличие сертификатов в 'Пуск → КриптоПро CSP → Сертификаты'")
            self.run_btn.setEnabled(True)
            return

        # Подсчёт сертификатов
        import re
        blocks = re.split(r"^\d+-+\s*$", output, flags=re.MULTILINE)
        cert_count = len([b for b in blocks if "Subject" in b])

        self._log(f"   ✓ Найдено записей в выводе: {cert_count}")
        self._log("")

        # 5. Вывод сырых данных
        self._log("5. Полный вывод certmgr.exe (первые 3000 символов):")
        self._log("-" * 70)
        self._log(output[:3000])
        if len(output) > 3000:
            self._log(f"\n... (ещё {len(output) - 3000} символов)")
        self._log("-" * 70)
        self._log("")

        # 6. Парсинг сертификатов
        self._log("6. Попытка распарсить сертификаты...")
        try:
            from backend.cryptopro_wrapper import _parse_block
            parsed_count = 0
            failed_count = 0

            for i, block in enumerate(blocks):
                if not block.strip() or "Subject" not in block and "Субъект" not in block:
                    continue

                cert = _parse_block(block)
                if cert:
                    parsed_count += 1
                    self._log(f"   ✓ Сертификат #{parsed_count}:")
                    self._log(f"      ФИО: {cert.full_name}")
                    self._log(f"      Серийный номер: {cert.serial_number}")
                    self._log(f"      Выдан: {cert.cert_valid_from}")
                    self._log(f"      Истекает: {cert.cert_valid_to}")
                    self._log(f"      Контейнер: {cert.container or '(не указан)'}")

                    # Проверка на отсутствующие даты
                    if not cert.cert_valid_to:
                        self._log(f"      ⚠ ВНИМАНИЕ: Дата истечения не распознана!")
                    if not cert.cert_valid_from:
                        self._log(f"      ⚠ ВНИМАНИЕ: Дата выдачи не распознана!")
                    self._log("")
                else:
                    failed_count += 1
                    self._log(f"   ✗ Блок #{i+1} не распознан (содержит {len(block)} символов)")
                    # Показываем первые 300 символов проблемного блока
                    self._log(f"      Начало блока: {block[:300]}")
                    self._log("")

            if parsed_count == 0:
                self._log("   ✗ Не удалось распарсить ни одного сертификата!")
                self._log("")
                self._log("   Возможная причина: формат вывода certmgr.exe отличается от ожидаемого.")
                self._log("   Пожалуйста, сохраните вывод выше и отправьте разработчику.")
            else:
                self._log(f"   ✓ Успешно распарсено: {parsed_count} сертификатов")
                if failed_count > 0:
                    self._log(f"   ⚠ Не удалось распарсить: {failed_count} блоков")

        except Exception as exc:
            self._log(f"   ✗ Ошибка парсинга: {exc}")
            import traceback
            self._log(f"\n{traceback.format_exc()}")

        self._log("")
        self._log("=" * 70)
        self._log("ДИАГНОСТИКА ЗАВЕРШЕНА")
        self._log("=" * 70)

        self.run_btn.setEnabled(True)

    def _log(self, message: str) -> None:
        """Добавляет строку в лог."""
        self.output_text.append(message)
