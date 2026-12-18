"""Хэширование паролей. bcrypt работает с 72 байтами, поэтому длинный
пароль предварительно сводится SHA-256 к фиксированным 32 байтам."""

from __future__ import annotations

import hashlib

import bcrypt


def _prepare(password: str) -> bytes:
    return hashlib.sha256(password.encode("utf-8")).digest()


def hash_password(password: str, rounds: int = 12) -> str:
    return bcrypt.hashpw(_prepare(password), bcrypt.gensalt(rounds=rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_prepare(password), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False

