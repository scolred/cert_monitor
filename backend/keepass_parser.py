"""
Чтение базы паролей KeePass (.kdbx) через библиотеку pykeepass.

Дата "последней смены пароля" берётся как `entry.mtime` (атрибут
изменения записи в самой базе KeePass, стандартное поле формата KDBX) -
именно по нему считается 90-дневный (настраиваемый) цикл действия пароля.

База открывается в режиме чтения; мастер-пароль или keyfile нужно
передать явно - без них прочитать .kdbx невозможно (это сделано
осознанно форматом KeePass, тут нет автоматического обхода).
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from .models import PasswordRecord


class KeePassAccessError(RuntimeError):
    """Не удалось открыть или прочитать базу KeePass."""


def parse_keepass_database(
    kdbx_path: str,
    password: Optional[str] = None,
    keyfile: Optional[str] = None,
    validity_days: int = 90,
) -> List[PasswordRecord]:
    """
    Открывает .kdbx файл в режиме только для чтения и возвращает список
    PasswordRecord по всем записям базы (включая вложенные группы).

    Поднимает KeePassAccessError с понятным сообщением, если файл не
    найден, не передан пароль/keyfile, или мастер-пароль неверный -
    GUI должен в этом случае запросить пароль у пользователя, а не падать.
    """
    try:
        import pykeepass
    except ImportError as exc:
        raise KeePassAccessError(
            "Библиотека pykeepass не установлена. Установите: pip install pykeepass"
        ) from exc

    path = Path(kdbx_path)
    if not path.exists():
        raise KeePassAccessError(f"Файл базы KeePass не найден: {kdbx_path}")

    if not password and not keyfile:
        raise KeePassAccessError("Для открытия базы KeePass нужен мастер-пароль или keyfile.")

    try:
        kp = pykeepass.PyKeePass(str(path), password=password, keyfile=keyfile)
    except Exception as exc:  # pykeepass поднимает разные исключения на разные ошибки
        raise KeePassAccessError(f"Не удалось открыть базу KeePass: {exc}") from exc

    records: List[PasswordRecord] = []
    for entry in kp.entries:
        # entry.path - список строк: имена групп по пути + название записи в конце
        group_path = "/".join(entry.path[:-1]) if entry.path and len(entry.path) > 1 else None

        # pykeepass всегда отдаёт mtime как timezone-aware (UTC) datetime,
        # а весь остальной код приложения (mbox_parser, cryptopro_wrapper)
        # работает с naive локальным временем - приводим к единому виду,
        # иначе сравнение с datetime.now() в PasswordRecord.status() упадёт
        # с TypeError (нельзя сравнивать aware и naive datetime).
        mtime = entry.mtime
        if mtime is not None and mtime.tzinfo is not None:
            mtime = mtime.astimezone().replace(tzinfo=None)

        records.append(
            PasswordRecord(
                title=entry.title or "(без названия)",
                username=entry.username,
                last_modified=mtime,
                group_path=group_path,
                validity_days=validity_days,
            )
        )

    return records


# ---------------------------------------------------------------------------
# MOCK-данные
# ---------------------------------------------------------------------------

def get_mock_password_data(validity_days: int = 90) -> List[PasswordRecord]:
    from datetime import datetime, timedelta

    now = datetime.now()
    return [
        PasswordRecord(
            title="Казначейство — портал АРМ",
            username="ivanov.ii",
            last_modified=now - timedelta(days=10),
            group_path="Госуслуги/Казначейство",
            validity_days=validity_days,
        ),
        PasswordRecord(
            title="1С: Бухгалтерия",
            username="petrova_ms",
            last_modified=now - timedelta(days=75),
            group_path="Внутренние системы",
            validity_days=validity_days,
        ),
        PasswordRecord(
            title="VPN-доступ к ЦОД",
            username="sidorov.pa",
            last_modified=now - timedelta(days=95),
            group_path="Сеть",
            validity_days=validity_days,
        ),
    ]
