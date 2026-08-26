"""
Безопасное хранение мастер-пароля KeePass.

Пароль шифруется с использованием библиотеки cryptography (Fernet - симметричное шифрование).
Ключ шифрования генерируется на основе машинного ID, чтобы пароль был привязан к конкретному ПК.
"""

from __future__ import annotations

import base64
import hashlib
import platform
from pathlib import Path
from typing import Optional


def _get_machine_key() -> bytes:
    """
    Генерирует ключ шифрования на основе уникальных характеристик машины.
    Это делает зашифрованный пароль непереносимым на другие ПК.
    """
    machine_id = platform.node() + platform.machine() + platform.system()
    key_material = hashlib.sha256(machine_id.encode()).digest()
    return base64.urlsafe_b64encode(key_material)


def encrypt_password(password: str) -> str:
    """Шифрует пароль и возвращает base64-строку."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise RuntimeError(
            "Для безопасного хранения пароля требуется библиотека cryptography.\n"
            "Установите: pip install cryptography"
        )

    key = _get_machine_key()
    cipher = Fernet(key)
    encrypted = cipher.encrypt(password.encode('utf-8'))
    return base64.urlsafe_b64encode(encrypted).decode('ascii')


def decrypt_password(encrypted_password: str) -> Optional[str]:
    """
    Дешифрует пароль. Возвращает None, если расшифровать не удалось
    (неверный формат или пароль был зашифрован на другой машине).
    """
    try:
        from cryptography.fernet import Fernet, InvalidToken
    except ImportError:
        return None

    try:
        key = _get_machine_key()
        cipher = Fernet(key)
        encrypted_bytes = base64.urlsafe_b64decode(encrypted_password.encode('ascii'))
        decrypted = cipher.decrypt(encrypted_bytes)
        return decrypted.decode('utf-8')
    except (InvalidToken, Exception):
        return None


def save_encrypted_password(password: str, vault_path: Path) -> None:
    """Сохраняет зашифрованный пароль в файл."""
    encrypted = encrypt_password(password)
    vault_path.parent.mkdir(parents=True, exist_ok=True)
    vault_path.write_text(encrypted, encoding='utf-8')

    # Устанавливаем ограниченные права доступа (только для текущего пользователя)
    # На Windows это делается через icacls, но можем оставить базовую защиту
    try:
        import os
        os.chmod(vault_path, 0o600)  # rw------- (только владелец)
    except Exception:
        pass  # На Windows chmod может не работать как ожидается


def load_encrypted_password(vault_path: Path) -> Optional[str]:
    """Загружает и дешифрует пароль из файла. Возвращает None при ошибке."""
    if not vault_path.exists():
        return None

    try:
        encrypted = vault_path.read_text(encoding='utf-8').strip()
        return decrypt_password(encrypted)
    except Exception:
        return None


def delete_saved_password(vault_path: Path) -> None:
    """Удаляет сохранённый файл с паролем."""
    if vault_path.exists():
        vault_path.unlink()
