# Модуль планувальника сповіщень на основі APScheduler
# Запускає фонові задачі для перевірки дедлайнів і надсилання сповіщень

from datetime import datetime, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

# Єдиний екземпляр планувальника для всього додатку
_scheduler = BackgroundScheduler(timezone="UTC")


def start_scheduler() -> None:
    """
    Ініціалізує та запускає планувальник.

    Реєструє всі фонові задачі:
    - перевірка дедлайнів і відправка сповіщень (кожну хвилину, одразу при старті)
    - оновлення статусів прострочених завдань (кожні 5 хвилин, одразу при старті)
    """
    from scheduler.adaptive import check_and_notify, update_overdue_tasks

    # now() з timezone для APScheduler
    now = datetime.now(timezone.utc)

    # Задача 1: перевірка правил і відправка сповіщень
    # next_run_time=now — перший запуск одразу при старті сервера
    _scheduler.add_job(
        func=check_and_notify,
        trigger=IntervalTrigger(minutes=1),
        id="check_notifications",
        name="Перевірка та відправка сповіщень",
        replace_existing=True,
        misfire_grace_time=30,
        next_run_time=now,
    )

    # Задача 2: позначення прострочених завдань
    # next_run_time=now — перший запуск одразу при старті сервера
    _scheduler.add_job(
        func=update_overdue_tasks,
        trigger=IntervalTrigger(minutes=5),
        id="update_overdue",
        name="Оновлення статусів прострочених завдань",
        replace_existing=True,
        misfire_grace_time=60,
        next_run_time=now,
    )

    _scheduler.start()


def stop_scheduler() -> None:
    """
    Зупиняє планувальник при завершенні роботи додатку.

    wait=False — не чекати завершення поточних задач,
    щоб не блокувати shutdown FastAPI.
    """
    if _scheduler.running:
        _scheduler.shutdown(wait=False)


def get_scheduler() -> BackgroundScheduler:
    """
    Повертає екземпляр планувальника.

    Returns:
        BackgroundScheduler: активний планувальник.
    """
    return _scheduler
