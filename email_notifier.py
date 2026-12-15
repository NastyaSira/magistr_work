"""
Скрипт для надсилання email-сповіщень через Gmail SMTP.

Підтримує два режими:
  - за точним часом: "08:30"
  - через кількість хвилин: 15

Запуск у фоновому потоці через threading.
"""

import os
import smtplib
import threading
import logging
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from typing import Union, Optional
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from dotenv import load_dotenv

# --- Завантаження змінних середовища ---
load_dotenv()

GMAIL_USER     = os.getenv("GMAIL_USER")
GMAIL_PASSWORD = os.getenv("GMAIL_PASSWORD")
RECIPIENT      = os.getenv("RECIPIENT_EMAIL", GMAIL_USER)

# --- Логування ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Відправка листа
# ---------------------------------------------------------------------------

def send_email(subject: str, body: str) -> None:
    """
    Надсилає email через Gmail SMTP (TLS, порт 587).

    Args:
        subject: Тема листа.
        body:    Текст листа.
    """
    if not GMAIL_USER or not GMAIL_PASSWORD:
        logger.error("Не задані GMAIL_USER або GMAIL_PASSWORD у .env файлі")
        return

    sent_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    full_body = f"{body}\n\n---\nЧас відправки: {sent_at}"

    msg = MIMEMultipart()
    msg["From"]    = GMAIL_USER
    msg["To"]      = RECIPIENT
    msg["Subject"] = subject
    msg.attach(MIMEText(full_body, "plain", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(GMAIL_USER, GMAIL_PASSWORD)
            server.sendmail(GMAIL_USER, RECIPIENT, msg.as_string())
        logger.info("Email успішно надіслано на %s о %s", RECIPIENT, sent_at)
    except smtplib.SMTPAuthenticationError:
        logger.error(
            "Помилка автентифікації Gmail. "
            "Переконайтеся, що використовуєте App Password, а не звичайний пароль."
        )
    except smtplib.SMTPException as exc:
        logger.error("SMTP помилка: %s", exc)
    except OSError as exc:
        logger.error("Мережева помилка: %s", exc)


# ---------------------------------------------------------------------------
# Планування
# ---------------------------------------------------------------------------

def schedule_by_time(time_str: str, subject: str, body: str) -> None:
    """
    Планує щоденне сповіщення за точним часом у форматі "HH:MM".

    Args:
        time_str: Час у форматі "HH:MM" (наприклад, "08:30").
        subject:  Тема листа.
        body:     Текст листа.
    """
    try:
        hour, minute = map(int, time_str.strip().split(":"))
    except ValueError:
        logger.error("Невірний формат часу: '%s'. Очікується 'HH:MM'.", time_str)
        return

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        func=send_email,
        trigger=CronTrigger(hour=hour, minute=minute, timezone="UTC"),
        kwargs={"subject": subject, "body": body},
        id="daily_email",
        name=f"Email о {time_str}",
        misfire_grace_time=60,
    )
    scheduler.start()
    logger.info("Заплановано щоденне сповіщення о %s (UTC)", time_str)
    return scheduler


def schedule_after_minutes(minutes: int, subject: str, body: str) -> None:
    """
    Планує одноразове сповіщення через задану кількість хвилин.

    Args:
        minutes: Кількість хвилин до надсилання.
        subject: Тема листа.
        body:    Текст листа.
    """
    run_at = datetime.now() + timedelta(minutes=minutes)
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        func=send_email,
        trigger=DateTrigger(run_date=run_at),
        kwargs={"subject": subject, "body": body},
        id="once_email",
        name=f"Email через {minutes} хв",
    )
    scheduler.start()
    logger.info(
        "Заплановано одноразове сповіщення о %s",
        run_at.strftime("%Y-%m-%d %H:%M:%S"),
    )
    return scheduler


# ---------------------------------------------------------------------------
# Фоновий потік (необов'язково — для інтеграції в більший застосунок)
# ---------------------------------------------------------------------------

class EmailNotifierThread(threading.Thread):
    """
    Запускає планувальник у фоновому daemon-потоці.
    Зупиняється через метод stop().
    """

    def __init__(self, mode: str, value: Union[str, int], subject: str, body: str):
        """
        Args:
            mode:    "time" або "minutes".
            value:   "HH:MM" для mode="time" або ціле число для mode="minutes".
            subject: Тема листа.
            body:    Текст листа.
        """
        super().__init__(daemon=True, name="EmailNotifier")
        self.mode    = mode
        self.value   = value
        self.subject = subject
        self.body    = body
        self._scheduler: Optional[BackgroundScheduler] = None

    def run(self) -> None:
        """Запускає планувальник у потоці."""
        if self.mode == "time":
            self._scheduler = schedule_by_time(self.value, self.subject, self.body)
        elif self.mode == "minutes":
            self._scheduler = schedule_after_minutes(int(self.value), self.subject, self.body)
        else:
            logger.error("Невідомий режим: '%s'. Використовуйте 'time' або 'minutes'.", self.mode)

    def stop(self) -> None:
        """Зупиняє планувальник."""
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("Планувальник зупинено.")


# ---------------------------------------------------------------------------
# Точка входу
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import time

    # --- Налаштування сповіщення ---
    SUBJECT = "Нагадування про завдання"
    BODY    = "Це автоматичне сповіщення від системи контролю завдань."

    # Варіант 1: за точним часом (щоденно)
    # MODE  = "time"
    # VALUE = "08:30"

    # Варіант 2: через N хвилин (одноразово)
    MODE  = "minutes"
    VALUE = 1           # надіслати через 1 хвилину

    notifier = EmailNotifierThread(
        mode=MODE,
        value=VALUE,
        subject=SUBJECT,
        body=BODY,
    )
    notifier.start()
    logger.info("Notifier запущено. Натисніть Ctrl+C для зупинки.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        notifier.stop()
        logger.info("Завершено.")
