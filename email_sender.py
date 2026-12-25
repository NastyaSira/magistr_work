# Модуль надсилання email-сповіщень через SMTP
# Підтримує Gmail та будь-який SMTP-сервер з підтримкою STARTTLS

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# Завантажуємо .env якщо файл існує (python-dotenv)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Конфігурація SMTP із змінних середовища
# ---------------------------------------------------------------------------

SMTP_HOST     = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT     = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER     = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
# Адреса відправника (за замовчуванням — та сама, що SMTP_USER)
SMTP_FROM     = os.environ.get("SMTP_FROM", "") or SMTP_USER
# Вмикач: змінюється через API без перезапуску сервера
_email_enabled: bool = os.environ.get("EMAIL_ENABLED", "false").lower() == "true"


def get_email_enabled() -> bool:
    """Повертає поточний стан відправки email."""
    return _email_enabled


def set_email_enabled(value: bool) -> None:
    """Вмикає або вимикає відправку email під час роботи сервера."""
    global _email_enabled
    _email_enabled = value


# ---------------------------------------------------------------------------
# Публічна функція
# ---------------------------------------------------------------------------

def send_notification_email(
    to_email:    str,
    subject:     str,
    body:        str,
    action_html: str = "",
) -> bool:
    """
    Надсилає email-сповіщення через SMTP (STARTTLS, порт 587).

    Якщо EMAIL_ENABLED=false або SMTP-дані не задані — мовчки повертає False.

    Args:
        to_email:    адреса отримувача.
        subject:     тема листа.
        body:        текст повідомлення (plain text).
        action_html: HTML-блок з кнопками швидких дій (опціонально).

    Returns:
        bool: True — лист надіслано, False — пропущено або помилка.
    """
    if not _email_enabled:
        return False

    if not SMTP_USER or not SMTP_PASSWORD:
        logger.warning("[Email] SMTP_USER або SMTP_PASSWORD не задані — пропускаємо відправку")
        return False

    try:
        msg = _build_message(to_email, subject, body, action_html)

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_FROM, to_email, msg.as_string())

        logger.info(f"[Email] ✉️  Надіслано → {to_email} | {subject}")
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "[Email] Помилка автентифікації SMTP. "
            "Перевірте SMTP_USER та SMTP_PASSWORD у .env"
        )
    except smtplib.SMTPException as exc:
        logger.error(f"[Email] SMTP помилка: {exc}")
    except OSError as exc:
        logger.error(f"[Email] Мережева помилка: {exc}")

    return False


# ---------------------------------------------------------------------------
# Допоміжна функція: формування MIME-повідомлення
# ---------------------------------------------------------------------------

def _build_message(to_email: str, subject: str, body: str, action_html: str = "") -> MIMEMultipart:
    """
    Формує MIME-повідомлення з plain text і HTML-частинами.

    Args:
        to_email:    адреса отримувача.
        subject:     тема листа.
        body:        текст повідомлення.
        action_html: HTML-блок з кнопками зміни статусу.

    Returns:
        MIMEMultipart: готове повідомлення для відправки.
    """
    msg = MIMEMultipart("alternative")
    msg["From"]    = SMTP_FROM
    msg["To"]      = to_email
    msg["Subject"] = subject

    # --- Plain text ---
    msg.attach(MIMEText(body, "plain", "utf-8"))

    # --- HTML з оформленням і кнопками дій ---
    html = f"""<!DOCTYPE html>
<html lang="uk">
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0"
         style="max-width:600px;margin:32px auto;background:#fff;
                border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,.08);">
    <tr>
      <td style="background:#6366f1;border-radius:12px 12px 0 0;padding:24px 32px;">
        <h2 style="margin:0;color:#fff;font-size:18px;">
          Система контролю виконання завдань
        </h2>
      </td>
    </tr>
    <tr>
      <td style="padding:28px 32px;">
        <p style="margin:0;font-size:15px;line-height:1.7;color:#333;">
          {body.replace(chr(10), '<br>')}
        </p>
        {action_html}
      </td>
    </tr>
    <tr>
      <td style="padding:16px 32px 24px;border-top:1px solid #eee;">
        <p style="margin:0;font-size:12px;color:#999;">
          Це автоматичне повідомлення — не потрібно відповідати на нього.
        </p>
      </td>
    </tr>
  </table>
</body>
</html>"""

    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg
