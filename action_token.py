# Утиліта для генерації та перевірки HMAC-токенів
# Використовується для безпечних посилань зміни статусу в email-сповіщеннях

import hashlib
import hmac
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

_SECRET  = os.environ.get("ACTION_SECRET_KEY", "magistr-hmac-secret-2024").encode()
BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000")


def make_token(task_id: int, new_status: str) -> str:
    """
    Генерує HMAC-SHA256 токен для підтвердження зміни статусу завдання.

    Args:
        task_id:    ідентифікатор завдання.
        new_status: новий статус у рядковому вигляді.

    Returns:
        str: 24-символьний hex-токен.
    """
    msg = f"{task_id}:{new_status}".encode()
    return hmac.new(_SECRET, msg, hashlib.sha256).hexdigest()[:24]


def verify_token(task_id: int, new_status: str, token: str) -> bool:
    """
    Перевіряє HMAC-токен для захисту від підробки запитів.

    Args:
        task_id:    ідентифікатор завдання.
        new_status: очікуваний новий статус.
        token:      токен з URL-запиту.

    Returns:
        bool: True якщо токен дійсний.
    """
    expected = make_token(task_id, new_status)
    return hmac.compare_digest(expected, token)
