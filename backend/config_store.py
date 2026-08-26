"""
Загрузка и сохранение AppConfig в JSON-файл рядом с приложением
(например, %APPDATA%\\CertMonitor\\config.json на Windows).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

from .models import AppConfig

DEFAULT_CONFIG_DIR_NAME = "CertMonitor"
DEFAULT_CONFIG_FILE_NAME = "config.json"


def default_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    else:
        base = Path.home() / ".config"
    return base / DEFAULT_CONFIG_DIR_NAME / DEFAULT_CONFIG_FILE_NAME


def load_config(path: Path | None = None) -> AppConfig:
    path = path or default_config_path()
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppConfig(**{**asdict(AppConfig()), **data})
    except (json.JSONDecodeError, TypeError, OSError):
        # битый конфиг не должен валить приложение - откатываемся к дефолту
        return AppConfig()


def save_config(config: AppConfig, path: Path | None = None) -> None:
    path = path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(config), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
