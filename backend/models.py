"""
Модели данных приложения.

CertificateRecord теперь строится напрямую из данных КриптоПро
(локальное хранилище сертификатов), без сопоставления с почтой.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional


class CertStatus(str, Enum):
    ACTIVE = "active"          # до истечения > порога (по умолчанию 30 дней)
    EXPIRING_SOON = "expiring" # до истечения <= порога
    EXPIRED = "expired"        # дата уже прошла
    UNKNOWN = "unknown"        # дату не удалось распарсить / источник недоступен


@dataclass
class CertificateRecord:
    """
    Запись о сертификате ЭЦП из локального хранилища КриптоПро.

    Все данные берутся напрямую из certmgr.exe (личное хранилище uMy/mMy).
    """
    full_name: str                        # ФИО из CN сертификата
    subject: Optional[str] = None         # Полный Subject сертификата
    serial_number: Optional[str] = None   # Серийный номер
    thumbprint: Optional[str] = None      # SHA1 отпечаток

    # Даты сертификата (открытая часть)
    cert_valid_from: Optional[datetime] = None  # Дата начала действия сертификата
    cert_valid_to: Optional[datetime] = None    # Дата окончания действия сертификата

    # Даты закрытого ключа (если указаны отдельно)
    key_valid_from: Optional[datetime] = None   # Дата начала действия закрытого ключа
    key_valid_to: Optional[datetime] = None     # Дата окончания действия закрытого ключа

    container: Optional[str] = None       # Контейнер закрытого ключа

    @property
    def valid_from(self) -> Optional[datetime]:
        """Дата начала действия (приоритет - закрытый ключ, иначе сертификат)."""
        return self.key_valid_from or self.cert_valid_from

    @property
    def valid_to(self) -> Optional[datetime]:
        """Дата окончания действия (приоритет - закрытый ключ, иначе сертификат)."""
        return self.key_valid_to or self.cert_valid_to

    @property
    def days_left(self) -> Optional[int]:
        """Количество дней до истечения (берётся наиболее ранняя дата)."""
        dates = [d for d in [self.cert_valid_to, self.key_valid_to] if d is not None]
        if not dates:
            return None
        earliest = min(dates)
        return (earliest - datetime.now()).days

    def status(self, soon_threshold_days: int = 30) -> CertStatus:
        """Определяет статус сертификата на основе даты истечения."""
        days = self.days_left
        if days is None:
            return CertStatus.UNKNOWN
        if days < 0:
            return CertStatus.EXPIRED
        if days <= soon_threshold_days:
            return CertStatus.EXPIRING_SOON
        return CertStatus.ACTIVE


@dataclass
class PasswordRecord:
    """
    Запись о пароле, импортированная из KeePass (.kdbx).

    Срок действия пароля считается фиксированным окном в 90 дней от даты
    последнего изменения записи (last_modified) - это организационное
    правило (регулярная смена пароля), а не дата, хранящаяся в самой базе.
    """
    title: str
    username: Optional[str] = None
    last_modified: Optional[datetime] = None
    group_path: Optional[str] = None  # путь к группе в KeePass, для контекста в UI
    validity_days: int = 90

    @property
    def expiry_date(self) -> Optional[datetime]:
        if self.last_modified is None:
            return None
        return self.last_modified + timedelta(days=self.validity_days)

    def status(self, soon_threshold_days: int = 30) -> CertStatus:
        expiry = self.expiry_date
        if expiry is None:
            return CertStatus.UNKNOWN
        days_left = (expiry - datetime.now()).days
        if days_left < 0:
            return CertStatus.EXPIRED
        if days_left <= soon_threshold_days:
            return CertStatus.EXPIRING_SOON
        return CertStatus.ACTIVE



@dataclass
class AppConfig:
    """Настройки приложения."""
    cert_threshold_days: int = 30        # порог оповещения для сертификатов (дней до истечения)
    password_threshold_days: int = 10    # порог оповещения для паролей (дней до истечения)
    poll_interval_hours: int = 2
    certmgr_path: str = "certmgr.exe"   # можно переопределить полным путём
    keepass_db_path: str = ""           # путь к базе KeePass с паролями
    password_validity_days: int = 90    # сколько дней пароль считается активным с момента смены
    keepass_master_password: str = ""   # зашифрованный мастер-пароль KeePass (если сохранён)
