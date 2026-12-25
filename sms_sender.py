# Модуль надсилання SMS-сповіщень через Twilio
# Документація: https://www.twilio.com/docs/sms

import logging
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Конфігурація з .env
# ---------------------------------------------------------------------------

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN  = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")  # формат: +1XXXXXXXXXX

# Вмикач — змінюється через API без перезапуску
_sms_enabled: bool = os.environ.get("SMS_ENABLED", "false").lower() == "true"


def get_sms_enabled() -> bool:
    """Повертає поточний стан надсилання SMS."""
    return _sms_enabled


def set_sms_enabled(value: bool) -> None:
    """Вмикає або вимикає SMS без перезапуску сервера."""
    global _sms_enabled
    _sms_enabled = value


# ---------------------------------------------------------------------------
# Публічна функція
# ---------------------------------------------------------------------------

def send_sms(to_phone: str, message: str) -> bool:
    """
    Надсилає SMS через Twilio REST API.

    Якщо SMS_ENABLED=false або дані Twilio не задані — мовчки повертає False.

    Args:
        to_phone: номер отримувача у форматі E.164 (+380XXXXXXXXX).
        message:  текст повідомлення (до 160 символів для одного SMS).

    Returns:
        bool: True — SMS надіслано, False — пропущено або помилка.
    """
    if not _sms_enabled:
        return False

    if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_FROM_NUMBER:
        logger.warning(
            "[SMS] TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER "
            "не задані у .env — пропускаємо відправку"
        )
        return False

    to_phone = _normalize_phone(to_phone)
    if not to_phone:
        logger.warning("[SMS] Некоректний номер телефону — пропускаємо")
        return False

    try:
        from twilio.rest import Client
        from twilio.base.exceptions import TwilioRestException

        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        msg = client.messages.create(
            body=message,
            from_=TWILIO_FROM_NUMBER,
            to=to_phone,
        )
        logger.info(f"[SMS] ✉️  Надіслано → {to_phone} | SID: {msg.sid}")
        return True

    except Exception as exc:
        logger.error(f"[SMS] Помилка Twilio: {exc}")
        return False


# ---------------------------------------------------------------------------
# Допоміжна функція
# ---------------------------------------------------------------------------

def _normalize_phone(phone: str) -> str:
    """
    Нормалізує номер телефону до формату E.164.

    Підтримує українські номери:
        0671234567   → +380671234567
        380671234567 → +380671234567
        +380671234567 → без змін

    Args:
        phone: рядок з номером.

    Returns:
        str: нормалізований номер або порожній рядок якщо некоректний.
    """
    digits = "".join(c for c in phone if c.isdigit())

    if phone.startswith("+"):
        normalized = "+" + digits
    elif digits.startswith("380"):
        normalized = "+" + digits
    elif digits.startswith("0") and len(digits) == 10:
        normalized = "+38" + digits
    elif len(digits) >= 10:
        normalized = "+" + digits
    else:
        return ""

    return normalized if len(normalized) >= 10 else ""
