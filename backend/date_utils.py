"""
Гибкий парсер дат.

Письма Казначейства и вывод certmgr.exe используют разные форматы дат,
поэтому вместо одного жёсткого strptime пробуем по очереди набор
известных шаблонов + лёгкую regex-эвристику для "мусорных" обёрток
вида "по 11.07.2026 14:04:15" или "Valid to: 11/07/2026 2:04:15 PM".
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

# Порядок важен: сначала более специфичные/длинные форматы.
#
# ВАЖНО про неоднозначность XX/XX/YYYY: точка (.) в этом проекте всегда
# означает российский формат ДД.ММ.ГГГГ (письма Казначейства), а слэш (/)
# зарезервирован под формат certmgr.exe на англ. локали ММ/ДД/ГГГГ
# (типично для Windows-утилит с системной EN-локалью). Эти два набора
# форматов НЕ перемешиваются, чтобы избежать тихой путаницы дня и месяца
# (11/07/2026 как "7 ноября" vs "11 июля" - неразличимо без этого допущения).
_RU_DOT_FORMATS = [
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
]

_US_SLASH_FORMATS = [
    "%d/%m/%Y %H:%M:%S UTC",  # 23/01/2026 02:21:47 UTC (КриптоПро с UTC)
    "%d/%m/%Y %H:%M:%S",      # 23/01/2026 02:21:47 (КриптоПро без UTC)
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %I:%M %p",
    "%m/%d/%Y",
]

_ISO_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
    "%Y.%m.%d",
]

_KNOWN_FORMATS = _RU_DOT_FORMATS + _US_SLASH_FORMATS + _ISO_FORMATS

_RU_MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}

# Вытаскивает первую "похожую на дату" подстроку из произвольного текста,
# например из "по 11.07.2026 14:04:15" или "Действителен до 11.07.2026".
#
# Разделитель кодирует формат (см. комментарий выше про _RU_DOT_FORMATS /
# _US_SLASH_FORMATS): точка -> ДД.ММ.ГГГГ, слэш -> ММ/ДД/ГГГГ. Это разные
# именованные группы (d_dot/m_dot vs m_slash/d_slash), чтобы вызывающий код
# не мог случайно перепутать день и месяц.
_DATE_FINDER = re.compile(
    r"""
    (?P<d_dot>\d{1,2})\.(?P<m_dot>\d{1,2})\.(?P<y_dot>\d{4})       # 11.07.2026 (RU: ДД.ММ.ГГГГ)
    (?:\s+(?P<time_dot>\d{1,2}:\d{2}(?::\d{2})?))?
    |
    (?P<m_slash>\d{1,2})/(?P<d_slash>\d{1,2})/(?P<y_slash>\d{4})   # 11/07/2026 (US: ММ/ДД/ГГГГ)
    (?:\s+(?P<time_slash>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?))?
    |
    (?P<y2>\d{4})-(?P<m2>\d{1,2})-(?P<d2>\d{1,2})                 # 2026-07-11 (ISO)
    (?:\s+(?P<time2>\d{1,2}:\d{2}(?::\d{2})?))?
    |
    (?P<d3>\d{1,2})\s+(?P<month_ru>[а-яё]+)\s+(?P<y3>\d{4})       # 11 июля 2026
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _try_ru_month(text: str) -> Optional[datetime]:
    m = _DATE_FINDER.search(text)
    if not m or not m.group("month_ru"):
        return None
    month = _RU_MONTHS.get(m.group("month_ru").lower())
    if not month:
        return None
    try:
        return datetime(int(m.group("y3")), month, int(m.group("d3")))
    except ValueError:
        return None


def parse_flexible_date(text: str) -> Optional[datetime]:
    """
    Пытается извлечь дату (и время, если есть) из произвольной строки.
    Возвращает None, если ничего похожего на дату не найдено - вызывающий
    код должен трактовать это как "дата неизвестна", а не падать с исключением.
    """
    if not text:
        return None

    text = text.strip()

    # 1. Прямая попытка по известным форматам (на случай, если строка
    #    уже "чистая", без лишних слов).
    for fmt in _KNOWN_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    # 2. Русский месяц словом.
    ru_result = _try_ru_month(text)
    if ru_result:
        return ru_result

    # 3. Поиск даты внутри произвольного текста через regex.
    m = _DATE_FINDER.search(text)
    if not m:
        return None

    try:
        if m.group("d_dot"):
            day, month, year = int(m.group("d_dot")), int(m.group("m_dot")), int(m.group("y_dot"))
            time_part = m.group("time_dot")
            time_fmt_ampm = False
        elif m.group("m_slash"):
            month, day, year = int(m.group("m_slash")), int(m.group("d_slash")), int(m.group("y_slash"))
            time_part = m.group("time_slash")
            time_fmt_ampm = True
        elif m.group("y2"):
            year, month, day = int(m.group("y2")), int(m.group("m2")), int(m.group("d2"))
            time_part = m.group("time2")
            time_fmt_ampm = False
        else:
            return _try_ru_month(text)

        if time_part:
            time_part = time_part.strip()
            if time_fmt_ampm and ("AM" in time_part.upper() or "PM" in time_part.upper()):
                clock, ampm = time_part.rsplit(maxsplit=1)
                time_fmt = "%I:%M:%S %p" if clock.count(":") == 2 else "%I:%M %p"
                t = datetime.strptime(f"{clock} {ampm}", time_fmt).time()
            else:
                time_fmt = "%H:%M:%S" if time_part.count(":") == 2 else "%H:%M"
                t = datetime.strptime(time_part, time_fmt).time()
            return datetime(year, month, day, t.hour, t.minute, t.second)
        return datetime(year, month, day)
    except (ValueError, TypeError):
        return None
