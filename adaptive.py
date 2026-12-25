# Адаптивний алгоритм сповіщень
# ============================================================
# Серце магістерської роботи:
# "Методи та засоби автоматизації контролю виконання завдань
#  у розподілених системах на основі адаптивних алгоритмів сповіщення"
#
# Алгоритм обчислює для кожного завдання динамічний інтервал
# між сповіщеннями, враховуючи:
#   1. Час до дедлайну        → urgency_score
#   2. Пріоритет завдання     → priority_multiplier
#   3. Реакцію користувача    → responsiveness_factor
#   4. Час доби               → time_of_day_factor

from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from database import SessionLocal
import models
from models import now_utc


def _local_hour(timezone: str) -> int:
    """Повертає поточну годину у вказаному часовому поясі."""
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, KeyError):
        tz = ZoneInfo('UTC')
    return now_utc().replace(tzinfo=ZoneInfo('UTC')).astimezone(tz).hour
from scheduler.email_sender import send_notification_email
from scheduler.sms_sender import send_sms
from scheduler.action_token import make_token, BASE_URL


# ---------------------------------------------------------------------------
# Константи алгоритму
# ---------------------------------------------------------------------------

# Ваги пріоритетів: чим вищий пріоритет, тим коротший інтервал між сповіщеннями
PRIORITY_MULTIPLIER: dict[str, float] = {
    models.TaskPriority.LOW:      0.5,   # сповіщення вдвічі рідше норми
    models.TaskPriority.MEDIUM:   1.0,   # норма
    models.TaskPriority.HIGH:     1.5,   # на 50% частіше
    models.TaskPriority.CRITICAL: 2.5,   # у 2.5 рази частіше
}

# Базовий інтервал (у годинах) для стратегії FIXED
FIXED_BASE_INTERVAL_HOURS = 24.0

# Мінімально допустимий інтервал між сповіщеннями (хвилини → години)
MIN_INTERVAL_HOURS = 0.25  # 15 хвилин

# Максимальний інтервал між сповіщеннями
MAX_INTERVAL_HOURS = 72.0  # 3 доби


# ---------------------------------------------------------------------------
# Основні функції обчислення
# ---------------------------------------------------------------------------

def compute_urgency_score(hours_left: float) -> float:
    """
    Обчислює коефіцієнт терміновості залежно від часу до дедлайну.

    Функція нелінійна (гіперболічна): при наближенні до дедлайну
    терміновість зростає різко, а не рівномірно.

    Args:
        hours_left: кількість годин до дедлайну (може бути від'ємним).

    Returns:
        float: urgency_score у діапазоні [0.1, 10.0].
                0.1 — дедлайн далеко (> 7 днів),
               10.0 — дедлайн вже пройшов або менше 15 хвилин.
    """
    if hours_left <= 0:
        return 10.0  # прострочено — максимальна терміновість
    if hours_left <= 1:
        return 8.0   # < 1 години
    if hours_left <= 6:
        return 5.0   # < 6 годин
    if hours_left <= 24:
        return 3.0   # < 1 дня
    if hours_left <= 48:
        return 2.0   # < 2 днів
    if hours_left <= 168:
        return 1.0   # < 1 тижня
    return 0.5       # > 1 тижня — низька терміновість


def compute_responsiveness_factor(response_rate: float) -> float:
    """
    Обчислює коефіцієнт реакції користувача на основі його response_rate.

    Логіка:
      - Користувач ЗАВЖДИ реагує (rate=1.0) → коефіцієнт 0.7
        (трохи рідше, бо він і так уважний)
      - Середня реакція (rate=0.5) → коефіцієнт 1.0 (норма)
      - Користувач НІКОЛИ не реагує (rate=0.0) → коефіцієнт 2.0
        (вдвічі частіше, ескалація)

    Формула: factor = 2.0 - 1.3 * response_rate

    Args:
        response_rate: коефіцієнт реакції користувача [0.0, 1.0].

    Returns:
        float: responsiveness_factor у діапазоні [0.7, 2.0].
    """
    factor = 2.0 - 1.3 * response_rate
    return max(0.7, min(2.0, factor))


def compute_time_of_day_factor(timezone: str = 'UTC') -> float:
    """
    Обчислює поправку на час доби для надсилання сповіщень.

    Логіка (локальний час користувача за його часовим поясом):
      - 09:00–18:00 (робочий день) → фактор 1.0, сповіщення нормальні
      - 18:00–22:00 (вечір)        → фактор 0.6, рідше, щоб не турбувати
      - 22:00–09:00 (ніч)          → фактор 0.1, мінімум (лише критичні)

    Args:
        timezone: IANA-назва часового поясу (напр. 'Europe/Kyiv').

    Returns:
        float: time_of_day_factor у діапазоні [0.1, 1.0].
    """
    local_h = _local_hour(timezone)

    if 9 <= local_h < 18:
        return 1.0   # робочий день — повна активність
    if 18 <= local_h < 22:
        return 0.6   # вечір — помірна активність
    return 0.1       # ніч — майже не турбуємо


def compute_adaptive_interval(
    hours_left:    float,
    priority:      models.TaskPriority,
    response_rate: float,
    strategy:      models.NotificationStrategy,
    timezone:      str = 'UTC',
) -> float:
    """
    Головна функція алгоритму: обчислює інтервал між сповіщеннями.

    Залежно від стратегії використовує різну логіку:

    FIXED:
        Фіксований інтервал = 24год, незалежно від контексту.
        Множиться лише на priority_multiplier.

    ESCALATING:
        Інтервал скорочується ступінчасто в міру наближення дедлайну.
        Пороги: > 48год → 24год, 24-48год → 12год,
                6-24год → 4год, < 6год → 1год.
        Не враховує поведінку користувача.

    ADAPTIVE:
        Повністю динамічний алгоритм.
        Формула: interval = base / (urgency * priority_mult * responsiveness * time_factor)
        де base = 24год.
        Враховує всі чотири фактори одночасно.

    Args:
        hours_left:    годин до дедлайну.
        priority:      пріоритет завдання.
        response_rate: коефіцієнт реакції [0.0, 1.0].
        strategy:      стратегія сповіщень.
        timezone:      IANA часовий пояс користувача.

    Returns:
        float: рекомендований інтервал у годинах [0.25, 72.0].
    """
    if strategy == models.NotificationStrategy.FIXED:
        # Фіксована стратегія: базовий інтервал / пріоритет
        p_mult    = PRIORITY_MULTIPLIER.get(priority, 1.0)
        interval  = FIXED_BASE_INTERVAL_HOURS / p_mult

    elif strategy == models.NotificationStrategy.ESCALATING:
        # Ескалаційна стратегія: ступінчасте скорочення
        interval = _escalating_interval(hours_left, priority)

    else:
        # ADAPTIVE: повна формула з усіма факторами
        urgency       = compute_urgency_score(hours_left)
        p_mult        = PRIORITY_MULTIPLIER.get(priority, 1.0)
        responsiveness = compute_responsiveness_factor(response_rate)
        time_factor   = compute_time_of_day_factor(timezone)

        # Основна формула адаптивного алгоритму
        # base / (urgency * priority * responsiveness * time)
        denominator = urgency * p_mult * responsiveness * time_factor
        interval    = 24.0 / denominator  # чим вищий знаменник, тим частіше

    # Обмежуємо діапазон
    return max(MIN_INTERVAL_HOURS, min(MAX_INTERVAL_HOURS, interval))


def _escalating_interval(hours_left: float, priority: models.TaskPriority) -> float:
    """
    Ступінчаста ескалація: інтервал залежить від "зони" до дедлайну.

    Args:
        hours_left: годин до дедлайну.
        priority:   пріоритет завдання.

    Returns:
        float: інтервал у годинах.
    """
    p_mult = PRIORITY_MULTIPLIER.get(priority, 1.0)

    if hours_left > 48:
        base = 24.0
    elif hours_left > 24:
        base = 12.0
    elif hours_left > 6:
        base = 4.0
    else:
        base = 1.0

    # Пріоритет скорочує інтервал (більший множник = коротший інтервал)
    return base / p_mult


# ---------------------------------------------------------------------------
# Функція визначення: чи потрібно зараз надсилати сповіщення?
# ---------------------------------------------------------------------------

def should_notify(
    task:                 models.Task,
    last_notification_at: Optional[datetime],
) -> bool:
    """
    Визначає, чи настав час надіслати чергове сповіщення для завдання.

    Порівнює час від останнього сповіщення з рекомендованим інтервалом
    алгоритму. Також враховує нічний час: якщо не критичне, вночі мовчимо.

    Args:
        task:                 завдання для перевірки.
        last_notification_at: коли було останнє сповіщення (None = ніколи).

    Returns:
        bool: True якщо треба надіслати, False — ще рано.
    """
    now        = now_utc()
    hours_left = (task.deadline - now).total_seconds() / 3600

    # Прострочені завдання сповіщаємо незалежно від часу доби
    is_overdue = hours_left <= 0

    # Визначаємо ніч за локальним часом користувача (не за UTC)
    user_tz  = (task.assignee.timezone if task.assignee else None) or 'UTC'
    local_h  = _local_hour(user_tz)
    is_night = not (9 <= local_h < 22)
    if is_night and task.priority != models.TaskPriority.CRITICAL and not is_overdue:
        return False

    # Перше сповіщення — надсилаємо якщо до дедлайну менше 48 год або вже прострочено
    if last_notification_at is None:
        return hours_left <= 48

    # Для прострочених завдань — фіксований інтервал 60 хвилин між нагадуваннями
    elapsed_hours = (now - last_notification_at).total_seconds() / 3600
    if is_overdue:
        return elapsed_hours >= 1.0

    # Решта — адаптивний інтервал
    interval_hours = compute_adaptive_interval(
        hours_left=hours_left,
        priority=task.priority,
        response_rate=task.assignee.response_rate if task.assignee else 1.0,
        strategy=task.strategy,
        timezone=user_tz,
    )
    return elapsed_hours >= interval_hours


# ---------------------------------------------------------------------------
# Планувальник: головні задачі
# ---------------------------------------------------------------------------

def check_and_notify() -> None:
    """
    Головна задача планувальника (виконується кожні 15 хвилин).

    Розгалуження за стратегією:
      FIXED      → _process_fixed()    — кожне правило спрацьовує рівно один раз
      ESCALATING → _process_adaptive() — ступінчасте скорочення інтервалу
      ADAPTIVE   → _process_adaptive() — повна адаптивна формула
    """
    db = SessionLocal()
    try:
        now = now_utc()

        # OVERDUE виключено — сповіщення про прострочення надсилається один раз
        # через update_overdue_tasks(), щоб не дублювати листи
        active_tasks = (
            db.query(models.Task)
            .filter(models.Task.status.in_([
                models.TaskStatus.PENDING,
                models.TaskStatus.IN_PROGRESS,
            ]))
            .all()
        )

        sent_count = 0

        for task in active_tasks:
            hours_left = (task.deadline - now).total_seconds() / 3600

            if task.strategy == models.NotificationStrategy.FIXED:
                sent_count += _process_fixed(task, hours_left, now, db)
            else:
                sent_count += _process_adaptive(task, hours_left, now, db)

        db.commit()

        if sent_count:
            print(f"[Scheduler] Надіслано сповіщень: {sent_count}")

    finally:
        db.close()


def _process_fixed(task: models.Task, hours_left: float, now, db) -> int:
    """
    Обробка стратегії FIXED: кожне правило спрацьовує рівно один раз.

    Перебирає активні, ще не спрацьовані NotificationRule для завдання.
    Якщо hours_left ≤ rule.hours_before — надсилає сповіщення і
    фіксує triggered_at, щоб правило більше не спрацьовувало.

    Args:
        task:       завдання з strategy=FIXED.
        hours_left: годин до дедлайну (може бути від'ємним).
        now:        поточний київський час.
        db:         сесія БД.

    Returns:
        int: кількість надісланих сповіщень.
    """
    count = 0
    untriggered = (
        db.query(models.NotificationRule)
        .filter(
            models.NotificationRule.task_id == task.id,
            models.NotificationRule.is_active.is_(True),
            models.NotificationRule.triggered_at.is_(None),
        )
        .all()
    )

    for rule in untriggered:
        if hours_left <= rule.hours_before:
            notif_type = rule.notification_type
            message    = _build_message(task, notif_type, hours_left)

            db.add(models.Notification(
                task_id=task.id,
                user_id=task.assignee_id,
                type=notif_type,
                message=message,
            ))
            rule.triggered_at = now
            count += 1

            print(
                f"[Fixed] task_id={task.id} | "
                f"rule={rule.hours_before}h | type={notif_type.value}"
            )

            # Email — лише якщо канал правила це передбачає
            if task.assignee and task.assignee.email and rule.channel in ("email", "both"):
                send_notification_email(
                    task.assignee.email,
                    _email_subject(notif_type, task.title),
                    message,
                    action_html=_build_action_html(task.id, hours_left),
                )

            # SMS — якщо є номер телефону
            if task.assignee and task.assignee.phone:
                send_sms(task.assignee.phone, _sms_text(notif_type, task.title, hours_left))

    return count


def _process_adaptive(task: models.Task, hours_left: float, now, db) -> int:
    """
    Обробка стратегій ESCALATING та ADAPTIVE: інтервал розраховується алгоритмом.

    Знаходить останнє сповіщення, викликає should_notify() і, якщо час настав,
    формує та зберігає нове сповіщення.

    Args:
        task:       завдання з strategy=ESCALATING або ADAPTIVE.
        hours_left: годин до дедлайну.
        now:        поточний київський час (не використовується напряму,
                    should_notify() сам викликає now_utc()).
        db:         сесія БД.

    Returns:
        int: 1 якщо сповіщення надіслано, 0 — якщо ще рано.
    """
    last_notif = (
        db.query(models.Notification)
        .filter(models.Notification.task_id == task.id)
        .order_by(models.Notification.sent_at.desc())
        .first()
    )
    last_notif_at = last_notif.sent_at if last_notif else None

    if not should_notify(task, last_notif_at):
        return 0

    notif_type = _choose_notification_type(hours_left, task.priority)
    message    = _build_message(task, notif_type, hours_left)

    interval = compute_adaptive_interval(
        hours_left=hours_left,
        priority=task.priority,
        response_rate=task.assignee.response_rate if task.assignee else 1.0,
        strategy=task.strategy,
    )
    print(
        f"[{task.strategy.value.title()}] task_id={task.id} | "
        f"hours_left={hours_left:.1f} | interval={interval:.2f}h | "
        f"type={notif_type.value} | "
        f"response_rate={task.assignee.response_rate if task.assignee else 'N/A'}"
    )

    db.add(models.Notification(
        task_id=task.id,
        user_id=task.assignee_id,
        type=notif_type,
        message=message,
    ))

    if _should_send_email(task, db):
        if task.assignee and task.assignee.email:
            send_notification_email(
                task.assignee.email,
                _email_subject(notif_type, task.title),
                message,
                action_html=_build_action_html(task.id, hours_left),
            )

    if task.assignee and task.assignee.phone:
        send_sms(task.assignee.phone, _sms_text(notif_type, task.title, hours_left))

    return 1


def update_overdue_tasks() -> None:
    """
    Щогодинна задача: позначає прострочені завдання статусом OVERDUE.

    Завдання вважається простроченим якщо:
    - статус PENDING або IN_PROGRESS
    - now_utc() > task.deadline

    Для кожного нового простроченого завдання надсилає фінальне сповіщення.
    """
    db = SessionLocal()
    try:
        now = now_utc()

        # Завдання вважається простроченим після 1 хвилини від дедлайну (grace period)
        overdue_threshold = now - timedelta(minutes=1)

        newly_overdue = (
            db.query(models.Task)
            .filter(
                models.Task.deadline < overdue_threshold,
                models.Task.status.in_([
                    models.TaskStatus.PENDING,
                    models.TaskStatus.IN_PROGRESS,
                ])
            )
            .all()
        )

        for task in newly_overdue:
            task.status = models.TaskStatus.OVERDUE

            hours_overdue = (now - task.deadline).total_seconds() / 3600
            message = _build_message(task, models.NotificationType.OVERDUE, -hours_overdue)

            db.add(models.Notification(
                task_id=task.id,
                user_id=task.assignee_id,
                type=models.NotificationType.OVERDUE,
                message=message,
            ))

            # Email про прострочення надсилаємо завжди (незалежно від каналу)
            if task.assignee and task.assignee.email:
                subject = _email_subject(models.NotificationType.OVERDUE, task.title)
                send_notification_email(
                    task.assignee.email,
                    subject,
                    message,
                    action_html=_build_action_html(task.id, -hours_overdue),
                )

            # SMS про прострочення
            if task.assignee and task.assignee.phone:
                send_sms(
                    task.assignee.phone,
                    _sms_text(models.NotificationType.OVERDUE, task.title, -hours_overdue),
                )

        if newly_overdue:
            print(f"[Adaptive] Прострочено завдань: {len(newly_overdue)}")
            db.commit()

    finally:
        db.close()


# ---------------------------------------------------------------------------
# Допоміжні функції
# ---------------------------------------------------------------------------

def _choose_notification_type(
    hours_left: float,
    priority:   models.TaskPriority,
) -> models.NotificationType:
    """
    Вибирає тип сповіщення залежно від годин до дедлайну та пріоритету.

    Логіка:
      - CRITICAL priority і < 6год → ESCALATION завжди
      - < 1год → ESCALATION
      - < 24год → DEADLINE
      - інакше → REMINDER

    Args:
        hours_left: годин до дедлайну.
        priority:   пріоритет завдання.

    Returns:
        NotificationType: тип сповіщення.
    """
    if hours_left <= 0:
        return models.NotificationType.OVERDUE
    if hours_left <= 1 or (priority == models.TaskPriority.CRITICAL and hours_left <= 6):
        return models.NotificationType.ESCALATION
    if hours_left <= 24:
        return models.NotificationType.DEADLINE
    return models.NotificationType.REMINDER


def _build_message(
    task:       models.Task,
    notif_type: models.NotificationType,
    hours_left: float,
) -> str:
    """
    Формує текст сповіщення залежно від типу та часу до дедлайну.

    Args:
        task:       завдання.
        notif_type: тип сповіщення.
        hours_left: годин до дедлайну (від'ємне = прострочено).

    Returns:
        str: готовий текст повідомлення.
    """
    def _format_time(h: float) -> str:
        """Форматує кількість годин у читабельний рядок."""
        h = abs(h)
        if h < 1:
            return f"{int(h * 60)} хв"
        if h < 24:
            return f"{h:.0f} год"
        return f"{h / 24:.0f} дн."

    time_str = _format_time(hours_left)

    templates = {
        models.NotificationType.REMINDER: (
            f"Привіт! Просто нагадую — завдання «{task.title}» ще чекає на тебе.\n"
            f"До дедлайну лишилось {time_str}. Все встигнеш! 💪"
        ),
        models.NotificationType.DEADLINE: (
            f"Окей, це вже серйозно 😬\n"
            f"До дедлайну «{task.title}» лишилось {time_str}.\n"
            f"Зараз — ідеальний момент натиснути ✅."
        ),
        models.NotificationType.ESCALATION: (
            f"Лишилось {time_str} — це не жарт 🚨\n"
            f"«{task.title}» ще не виконано, і я починаю хвилюватись за нас обох.\n"
            f"Кидай усе, час настав!"
        ),
        models.NotificationType.OVERDUE: (
            f"«{task.title}» технічно прострочено на {time_str} 😅\n"
            f"Але «пізно» — краще, ніж «ніколи».\n"
            f"Давай закриємо це питання — кнопки нижче чекають!"
        ),
    }
    return templates.get(notif_type, f"Сповіщення по завданню «{task.title}».")


# ---------------------------------------------------------------------------
# Допоміжні функції для email-сповіщень
# ---------------------------------------------------------------------------

def _should_send_email(task: models.Task, db) -> bool:
    """
    Визначає, чи треба надіслати email для цього завдання.

    Логіка:
      - Якщо для завдання є хоча б одне активне правило з channel='email' або 'both' → True
      - Якщо правил взагалі немає → True (надсилаємо за замовчуванням)
      - Якщо всі правила мають channel='site' → False

    Args:
        task: завдання.
        db:   сесія БД для запиту правил.

    Returns:
        bool: True якщо треба надіслати email.
    """
    rules = (
        db.query(models.NotificationRule)
        .filter(
            models.NotificationRule.task_id == task.id,
            models.NotificationRule.is_active.is_(True),
        )
        .all()
    )

    # Немає правил — відправляємо (поведінка за замовчуванням)
    if not rules:
        return True

    # Є хоча б одне правило з email або both — відправляємо
    return any(r.channel in ("email", "both") for r in rules)


def _build_action_html(task_id: int, hours_left: float) -> str:
    """
    Генерує HTML-блок з кнопками зміни статусу для вставки в email-лист.

    Кожна кнопка — посилання з HMAC-підписом, що змінює статус за один клік.

    Args:
        task_id:    ідентифікатор завдання.
        hours_left: годин до дедлайну (від'ємне = прострочено).

    Returns:
        str: HTML-блок з кнопками.
    """
    actions = [
        ("in_progress", "🔄 Виконується", "#6366f1"),
        ("completed",   "✅ Виконано",    "#22c55e"),
        ("paused",      "⏸ Призупинити", "#f59e0b"),
        ("cancelled",   "❌ Скасувати",   "#ef4444"),
    ]

    buttons = ""
    for status, label, color in actions:
        token = make_token(task_id, status)
        url   = f"{BASE_URL}/api/tasks/{task_id}/quick-action?status={status}&token={token}"
        buttons += (
            f'<a href="{url}" style="display:inline-block;padding:9px 16px;'
            f'background:{color};color:#fff;border-radius:6px;text-decoration:none;'
            f'font-size:13px;font-weight:700;margin:3px;">{label}</a>'
        )

    deadline_note = ""
    if hours_left > 0:
        h = abs(hours_left)
        t = f"{int(h * 60)} хв" if h < 1 else (f"{h:.0f} год" if h < 24 else f"{h / 24:.0f} дн.")
        deadline_note = (
            f'<p style="margin:10px 0 0;font-size:12px;color:#888;">'
            f'📅 До дедлайну: <strong>{t}</strong></p>'
        )

    return (
        f'<div style="margin:20px 0;padding:16px;background:#f8fafc;'
        f'border-radius:10px;border:1px solid #e2e8f0;">'
        f'<p style="margin:0 0 10px;font-size:11px;font-weight:700;color:#888;'
        f'text-transform:uppercase;letter-spacing:.5px;">Змінити статус завдання</p>'
        f'{buttons}'
        f'{deadline_note}'
        f'</div>'
    )


def _email_subject(notif_type: models.NotificationType, task_title: str) -> str:
    """
    Формує тему листа залежно від типу сповіщення.

    Args:
        notif_type: тип сповіщення.
        task_title: назва завдання.

    Returns:
        str: тема листа.
    """
    prefixes = {
        models.NotificationType.REMINDER:   "⏰ Нагадую з любов'ю",
        models.NotificationType.DEADLINE:   "🔥 Час іде",
        models.NotificationType.ESCALATION: "🚨 Стоп. Читай зараз",
        models.NotificationType.OVERDUE:    "😅 Ну от...",
    }
    prefix = prefixes.get(notif_type, "Сповіщення")
    # Обрізаємо назву якщо дуже довга
    short_title = task_title if len(task_title) <= 50 else task_title[:47] + "..."
    return f"{prefix}: «{short_title}»"


def _sms_text(notif_type: models.NotificationType, task_title: str, hours_left: float) -> str:
    """
    Формує короткий текст SMS (до 160 символів).

    Args:
        notif_type: тип сповіщення.
        task_title: назва завдання.
        hours_left: годин до дедлайну (від'ємне = прострочено).

    Returns:
        str: текст SMS.
    """
    h = abs(hours_left)
    if h < 1:
        time_str = f"{int(h * 60)} хв"
    elif h < 24:
        time_str = f"{h:.0f} год"
    else:
        time_str = f"{h / 24:.0f} дн."

    title = task_title if len(task_title) <= 30 else task_title[:27] + "..."

    templates = {
        models.NotificationType.REMINDER:   f"⏰ Нагадування: «{title}» — через {time_str}. Все встигнеш!",
        models.NotificationType.DEADLINE:   f"🔥 Дедлайн «{title}» — {time_str}! Час діяти.",
        models.NotificationType.ESCALATION: f"🚨 Лишилось {time_str}! «{title}» — кидай усе!",
        models.NotificationType.OVERDUE:    f"😅 «{title}» прострочено на {time_str}. Закрий це питання!",
    }
    return templates.get(notif_type, f"Сповіщення: «{title}»")


# ---------------------------------------------------------------------------
# Утиліта: отримати поточний стан алгоритму для конкретного завдання
# (використовується API для відображення у дашборді)
# ---------------------------------------------------------------------------

def get_task_algorithm_state(task: models.Task) -> dict:
    """
    Повертає поточний стан адаптивного алгоритму для завдання.

    Корисно для дебагу та відображення у frontend: показує,
    які значення факторів зараз використовує алгоритм.

    Args:
        task: завдання.

    Returns:
        dict: словник з усіма проміжними значеннями алгоритму.
    """
    now        = now_utc()
    hours_left = (task.deadline - now).total_seconds() / 3600
    response_rate = task.assignee.response_rate if task.assignee else 1.0
    user_tz       = (task.assignee.timezone if task.assignee else None) or 'UTC'

    urgency        = compute_urgency_score(hours_left)
    p_mult         = PRIORITY_MULTIPLIER.get(task.priority, 1.0)
    responsiveness = compute_responsiveness_factor(response_rate)
    time_factor    = compute_time_of_day_factor(user_tz)
    interval       = compute_adaptive_interval(
        hours_left, task.priority, response_rate, task.strategy, user_tz
    )

    # Визначаємо рядок "наступне сповіщення"
    last_notif = max(
        (n.sent_at for n in task.notifications), default=None
    )

    if hours_left <= 0:
        # Завдання прострочено
        if last_notif is None:
            # Ще жодного сповіщення — надсилаємо негайно
            next_approx_str = "Негайно"
        else:
            # Наступне — через 60 хвилин від останнього
            next_approx_str = (last_notif + timedelta(hours=1.0)).strftime("%Y-%m-%d %H:%M (UTC)")
    else:
        # Завдання ще активне
        base_time   = last_notif if last_notif else now
        next_approx_str = (base_time + timedelta(hours=interval)).strftime("%Y-%m-%d %H:%M (UTC)")

    return {
        "task_id":              task.id,
        "strategy":             task.strategy.value,
        "hours_left":           round(hours_left, 2),
        "urgency_score":        urgency,
        "priority_multiplier":  p_mult,
        "responsiveness_factor": responsiveness,
        "time_of_day_factor":   time_factor,
        "recommended_interval_hours": round(interval, 2),
        "next_notification_approx": next_approx_str,
        "notification_type":    _choose_notification_type(hours_left, task.priority).value,
    }
