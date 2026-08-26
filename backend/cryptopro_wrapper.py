"""
Обёртка над локальной утилитой КриптоПро (certmgr.exe).

certmgr.exe -list -store uMy выводит текстовый список сертификатов вида
(точный формат может немного отличаться между версиями CSP, поэтому
парсер ориентируется на ключевые слова, а не на жёсткие колонки):

    1-------
    Issuer  : E=...,CN=УЦ ФК,...
    Subject : E=...,CN=Иванов Иван Иванович,...
    Serial  : 0a1b2c3d4e5f...
    SHA1 Hash Of Certificate: ...
    Notice  :
        Container       : ...
        Provider        : Crypto-Pro GOST R 34.10-2012 CSP
        ...
    Not valid before : 11/07/2024 14:04:15 UTC
    Not valid after  : 11/07/2026 14:04:15 UTC
    ...

Дату "Not valid after" парсим через гибкий date_utils, т.к. локаль/формат
может отличаться (UTC suffix, AM/PM, разные разделители).
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import List, Optional

from .date_utils import parse_flexible_date
from .models import CertificateRecord

_SUBJECT_RE = re.compile(r"(?:Subject|Субъект)\s+:\s*(.+)", re.IGNORECASE)
_CN_RE = re.compile(r"CN=([^,]+)")
_SERIAL_RE = re.compile(r"(?:Serial|Серийный номер)\s+:\s*(?:0x)?([0-9A-Fa-f]+)", re.IGNORECASE)
_CONTAINER_RE = re.compile(r"(?:Container|Контейнер)\s+:\s*(.+)", re.IGNORECASE)
_NOT_BEFORE_RE = re.compile(r"(?:Not valid before|Выдан)\s+:\s*(.+)", re.IGNORECASE)
_NOT_AFTER_RE = re.compile(r"(?:Not valid after|Истекает)\s+:\s*(.+)", re.IGNORECASE)

# Блоки сертификатов в выводе certmgr разделены строками вида "1-------",
# "2-------" и т.д.
_BLOCK_SPLIT_RE = re.compile(r"^\d+-+\s*$", re.MULTILINE)


class CertmgrError(RuntimeError):
    """Не удалось вызвать certmgr.exe или распарсить его вывод."""


def find_certmgr() -> Optional[str]:
    """
    Ищет certmgr.exe в стандартных путях установки КриптоПро.
    Возвращает полный путь или None, если не найден.
    """
    # Стандартные пути установки КриптоПро на Windows
    possible_paths = [
        r"C:\Program Files\Crypto Pro\CSP\certmgr.exe",
        r"C:\Program Files (x86)\Crypto Pro\CSP\certmgr.exe",
        r"C:\Program Files\CryptoPro\CSP\certmgr.exe",
        r"C:\Program Files (x86)\CryptoPro\CSP\certmgr.exe",
    ]

    # Проверяем PATH
    if os.system("where certmgr.exe >nul 2>&1") == 0:
        return "certmgr.exe"

    # Проверяем стандартные пути
    for path in possible_paths:
        if Path(path).exists():
            return path

    return None


def _run_certmgr(certmgr_path: str = "certmgr.exe", timeout: int = 30) -> str:
    # Если путь не указан или это просто "certmgr.exe", пытаемся найти автоматически
    if not certmgr_path or certmgr_path == "certmgr.exe":
        found_path = find_certmgr()
        if found_path:
            certmgr_path = found_path
        else:
            raise CertmgrError(
                "КриптоПро CSP не найден!\n"
                "Проверьте, что КриптоПро установлен в стандартную папку:\n"
                "  • C:\\Program Files\\Crypto Pro\\CSP\\\n"
                "  • C:\\Program Files (x86)\\Crypto Pro\\CSP\\\n\n"
                "Или укажите путь к certmgr.exe вручную в Настройках."
            )

    try:
        # Скрываем консольное окно на Windows
        import sys
        startupinfo = None
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE

        proc = subprocess.run(
            [certmgr_path, "-list", "-store", "uMy"],
            capture_output=True,
            text=False,  # Получаем bytes вместо str для правильной обработки кодировки
            timeout=timeout,
            startupinfo=startupinfo,
        )

        # Пытаемся декодировать вывод с разными кодировками
        output = None
        for encoding in ['cp1251', 'cp866', 'utf-8', 'latin-1']:
            try:
                output = proc.stdout.decode(encoding)
                stderr = proc.stderr.decode(encoding) if proc.stderr else ""
                break
            except (UnicodeDecodeError, LookupError):
                continue

        if output is None:
            raise CertmgrError(
                "Не удалось декодировать вывод certmgr.exe.\n"
                "Попробуйте запустить от имени администратора."
            )

    except FileNotFoundError as exc:
        raise CertmgrError(
            f"Утилита '{certmgr_path}' не найдена.\n"
            f"Убедитесь, что КриптоПро CSP установлен или укажите путь в Настройках."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise CertmgrError(f"certmgr.exe не ответил за {timeout} секунд.") from exc

    if proc.returncode not in (0,):
        # certmgr может возвращать ненулевой код и при этом печатать
        # валидный список (зависит от версии) - не падаем сразу,
        # но если вывод пустой, считаем это ошибкой.
        if not output.strip():
            raise CertmgrError(
                f"certmgr.exe завершился с кодом {proc.returncode}.\n"
                f"Ошибка: {stderr.strip() if stderr else 'неизвестная ошибка'}"
            )

    return output


def _parse_block(block: str) -> Optional[CertificateRecord]:
    subject_match = _SUBJECT_RE.search(block)
    if not subject_match:
        return None
    subject_raw = subject_match.group(1).strip()

    cn_match = _CN_RE.search(subject_raw)
    full_name = cn_match.group(1).strip() if cn_match else None

    if not full_name:
        return None

    serial_match = _SERIAL_RE.search(block)
    container_match = _CONTAINER_RE.search(block)
    not_after_match = _NOT_AFTER_RE.search(block)
    not_before_match = _NOT_BEFORE_RE.search(block)

    not_after_raw = not_after_match.group(1).strip() if not_after_match else None
    not_before_raw = not_before_match.group(1).strip() if not_before_match else None

    return CertificateRecord(
        full_name=full_name,
        subject=subject_raw,
        serial_number=serial_match.group(1).strip() if serial_match else None,
        thumbprint=None,  # SHA1 hash можно добавить позже при необходимости
        cert_valid_to=parse_flexible_date(not_after_raw) if not_after_raw else None,
        cert_valid_from=parse_flexible_date(not_before_raw) if not_before_raw else None,
        key_valid_to=None,  # Срок закрытого ключа обычно не указывается в certmgr
        key_valid_from=None,
        container=container_match.group(1).strip() if container_match else None,
    )


def list_certificates(certmgr_path: str = "certmgr.exe") -> List[CertificateRecord]:
    """Возвращает список сертификатов, установленных в личном хранилище (uMy)."""
    raw_output = _run_certmgr(certmgr_path)
    blocks = _BLOCK_SPLIT_RE.split(raw_output)

    certs: List[CertificateRecord] = []
    for block in blocks:
        cert = _parse_block(block)
        if cert is not None:
            certs.append(cert)
    return certs


def get_cryptopro_license_expiry(certmgr_path: str = "certmgr.exe") -> Optional[str]:
    """
    Дата окончания лицензии КриптоПро. Реальная реализация обычно идёт через
    `cpconfig -license -view` либо чтение реестра
    (HKLM\\SOFTWARE\\Crypto Pro\\Cryptography\\LICENSES или аналог в зависимости
    от версии CSP). Т.к. ключи реестра версионно нестабильны, оставляем точку
    расширения здесь и в проде заменяем на реальный вызов/winreg.
    """
    try:
        proc = subprocess.run(
            ["cpconfig", "-license", "-view"],
            capture_output=True, text=True, timeout=15,
        )
        match = re.search(r"(?:Действ|valid)\w*\s*(?:до|until)?\s*:?\s*(.+)", proc.stdout, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


# ---------------------------------------------------------------------------
# MOCK-данные
# ---------------------------------------------------------------------------

def get_mock_cryptopro_data() -> List[CertificateRecord]:
    from datetime import datetime, timedelta

    now = datetime.now()
    return [
        CertificateRecord(
            full_name="Иванов Иван Иванович",
            subject="E=ivanov@example.ru, CN=Иванов Иван Иванович, O=Org, C=RU",
            serial_number="01A2B3C4D5E6",
            thumbprint="1A2B3C4D5E6F7890ABCDEF01",
            cert_valid_to=now + timedelta(days=15),
            cert_valid_from=now - timedelta(days=350),
            key_valid_to=now + timedelta(days=10),  # Ключ истекает раньше сертификата
            key_valid_from=now - timedelta(days=350),
            container="\\\\.\\HDIMAGE\\ivanov.000",
        ),
        CertificateRecord(
            full_name="Петрова М.С.",
            subject="E=petrova@example.ru, CN=Петрова М.С., O=Org, C=RU",
            serial_number="07F8E9D0C1B2",
            thumbprint="7F8E9D0C1B2A3456789ABCDE",
            cert_valid_to=now + timedelta(days=118),
            cert_valid_from=now - timedelta(days=247),
            key_valid_to=now + timedelta(days=118),
            key_valid_from=now - timedelta(days=247),
            container="\\\\.\\HDIMAGE\\petrova.000",
        ),
        CertificateRecord(
            full_name="Сидоров Петр Алексеевич",
            subject="E=sidorov@example.ru, CN=Сидоров Петр Алексеевич, O=Org, C=RU",
            serial_number="0A1B2C3D4E5F",
            thumbprint="0A1B2C3D4E5F67890ABCDEF1",
            cert_valid_to=now - timedelta(days=3),
            cert_valid_from=now - timedelta(days=368),
            key_valid_to=now - timedelta(days=5),  # Ключ просрочен
            key_valid_from=now - timedelta(days=368),
            container="\\\\.\\HDIMAGE\\sidorov.000",
        ),
    ]
