# Роутер для управління завданнями
# CRUD операції та додаткові дії зі статусами

from typing import List, Optional

from models import now_utc

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

import models
from database import get_db
from schemas import (
    TaskCreate, TaskUpdate, TaskOut,
    TaskOutWithAssignee, MessageResponse
)

# ID профілю — всі завдання автоматично прив'язуються до нього
PROFILE_ID = 1

router = APIRouter()


@router.get("/{task_id}/algorithm-state")
def get_algorithm_state(task_id: int, db: Session = Depends(get_db)):
    """
    Повертає поточний стан адаптивного алгоритму для завдання.

    Використовується frontend для відображення факторів алгоритму
    у панелі редагування завдання.

    Args:
        task_id: ідентифікатор завдання.
        db:      сесія бази даних.

    Returns:
        dict: urgency_score, priority_multiplier, responsiveness_factor,
              time_of_day_factor, recommended_interval_hours, next_notification_approx.
    """
    from scheduler.adaptive import get_task_algorithm_state
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Завдання не знайдено")
    return get_task_algorithm_state(task)


@router.post("/", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(task_in: TaskCreate, db: Session = Depends(get_db)):
    """
    Створює нове завдання і автоматично прив'язує його до профілю.

    При створенні автоматично генеруються правила сповіщень
    відповідно до обраної стратегії.

    Args:
        task_in: дані нового завдання (без assignee_id).
        db:      сесія бази даних.

    Returns:
        TaskOut: створене завдання.

    Raises:
        HTTPException 404: якщо профіль не знайдено.
    """
    # Перевіряємо існування профілю
    profile = db.query(models.User).filter(models.User.id == PROFILE_ID).first()
    if not profile:
        raise HTTPException(
            status_code=404,
            detail="Профіль не знайдено. Перезапустіть сервер."
        )

    # Створюємо завдання (channel — поле правил, не завдання)
    task = models.Task(
        title=task_in.title,
        description=task_in.description,
        deadline=task_in.deadline,
        priority=task_in.priority,
        strategy=task_in.strategy,
        assignee_id=PROFILE_ID,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # Email-підтвердження одразу при створенні завдання
    _send_task_created_email(task, profile)

    return task


def _send_task_created_email(task: models.Task, profile: models.User) -> None:
    """Надсилає підтверджувальний email при створенні нового завдання."""
    if not profile.email:
        return
    try:
        from scheduler.email_sender import send_notification_email
        from scheduler.action_token import make_token, BASE_URL
        from scheduler.adaptive import _build_action_html

        hours_left = (task.deadline - now_utc()).total_seconds() / 3600
        deadline_str = task.deadline.strftime("%d.%m.%Y о %H:%M")

        body = (
            f"Завдання «{task.title}» успішно створено.\n\n"
            f"Дедлайн: {deadline_str}\n"
            f"Пріоритет: {task.priority.value}\n"
            f"Стратегія сповіщень: {task.strategy.value}"
        )
        send_notification_email(
            profile.email,
            f"Нове завдання: «{task.title}»",
            body,
            action_html=_build_action_html(task.id, hours_left),
        )
    except Exception:
        pass


@router.get("/", response_model=List[TaskOutWithAssignee])
def get_tasks(
    skip:     int = 0,
    limit:    int = 100,
    status:   Optional[models.TaskStatus]   = Query(None, description="Фільтр за статусом"),
    priority: Optional[models.TaskPriority] = Query(None, description="Фільтр за пріоритетом"),
    db:       Session = Depends(get_db),
):
    """
    Повертає список завдань з фільтрацією та пагінацією.

    Args:
        skip:     зміщення для пагінації.
        limit:    максимум записів.
        status:   фільтр за статусом завдання.
        priority: фільтр за пріоритетом.
        db:       сесія бази даних.

    Returns:
        List[TaskOutWithAssignee]: список завдань з даними профілю.
    """
    query = db.query(models.Task)

    if status is not None:
        query = query.filter(models.Task.status == status)
    if priority is not None:
        query = query.filter(models.Task.priority == priority)

    return query.order_by(models.Task.deadline).offset(skip).limit(limit).all()


@router.get("/{task_id}", response_model=TaskOutWithAssignee)
def get_task(task_id: int, db: Session = Depends(get_db)):
    """
    Повертає детальну інформацію про завдання за ID.

    Args:
        task_id: ідентифікатор завдання.
        db:      сесія бази даних.

    Returns:
        TaskOutWithAssignee: дані завдання з профілем.
    """
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Завдання не знайдено")
    return task


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, task_in: TaskUpdate, db: Session = Depends(get_db)):
    """
    Частково оновлює завдання.

    При переході в статус 'completed' нараховує бали профілю:
        +3 якщо виконано вчасно, -1 якщо прострочено.

    Args:
        task_id: ідентифікатор завдання.
        task_in: поля для оновлення.
        db:      сесія бази даних.

    Returns:
        TaskOut: оновлені дані завдання.
    """
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Завдання не знайдено")

    update_data = task_in.model_dump(exclude_unset=True)

    # Фіксуємо час завершення та нараховуємо бали при переході в 'completed'
    new_status = update_data.get("status")
    if new_status == "completed" and task.status != models.TaskStatus.COMPLETED:
        now = now_utc()
        task.completed_at = now
        # +3 якщо встиг до дедлайну, -1 якщо запізнився
        delta   = 3 if now <= task.deadline else -1
        profile = db.query(models.User).filter(models.User.id == PROFILE_ID).first()
        if profile:
            profile.points = max(0, (profile.points or 0) + delta)

    for field, value in update_data.items():
        setattr(task, field, value)

    db.commit()
    db.refresh(task)
    return task


@router.get("/{task_id}/quick-action", response_class=HTMLResponse)
def quick_action(
    task_id: int,
    status:  str,
    token:   str,
    db:      Session = Depends(get_db),
):
    """
    Змінює статус завдання за одноразовим HMAC-посиланням з email-листа.

    Args:
        task_id: ідентифікатор завдання.
        status:  новий статус (pending / in_progress / completed / paused / cancelled).
        token:   HMAC-підпис для перевірки автентичності запиту.
        db:      сесія бази даних.

    Returns:
        HTMLResponse: сторінка підтвердження з інформацією про результат.
    """
    from scheduler.action_token import verify_token, BASE_URL

    if not verify_token(task_id, status, token):
        return HTMLResponse(_html_error("Недійсний або застарілий токен."), status_code=403)

    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        return HTMLResponse(_html_error("Завдання не знайдено."), status_code=404)

    try:
        new_status = models.TaskStatus(status)
    except ValueError:
        return HTMLResponse(_html_error(f"Невідомий статус: {status}"), status_code=400)

    old_status  = task.status
    task.status = new_status

    # Завершення завдання: фіксуємо час і нараховуємо бали
    if new_status == models.TaskStatus.COMPLETED and old_status != models.TaskStatus.COMPLETED:
        task.completed_at = now_utc()
        delta   = 3 if task.completed_at <= task.deadline else -1
        profile = db.query(models.User).filter(models.User.id == PROFILE_ID).first()
        if profile:
            profile.points = max(0, (profile.points or 0) + delta)

    db.commit()

    _ICONS = {
        "pending":     ("⏳", "Очікує",      "#6b7280"),
        "in_progress": ("🔄", "Виконується", "#6366f1"),
        "completed":   ("✅", "Виконано",    "#22c55e"),
        "paused":      ("⏸", "Призупинено", "#f59e0b"),
        "cancelled":   ("❌", "Скасовано",   "#ef4444"),
    }
    icon, label, color = _ICONS.get(status, ("📋", status, "#6366f1"))

    extra = ""
    if new_status == models.TaskStatus.PAUSED:
        now        = now_utc()
        hours_left = (task.deadline - now).total_seconds() / 3600
        if hours_left > 0:
            h = abs(hours_left)
            t = f"{int(h*60)} хв" if h < 1 else (f"{h:.0f} год" if h < 24 else f"{h/24:.0f} дн.")
            extra = (
                f'<p style="margin:12px 0 0;padding:12px 16px;background:#fef9ec;'
                f'border-radius:8px;border-left:3px solid #f59e0b;font-size:14px;color:#92400e;">'
                f'📅 До дедлайну залишається: <strong>{t}</strong><br>'
                f'<small>Щоб змінити дедлайн — відкрийте систему та відредагуйте завдання.</small></p>'
            )

    return HTMLResponse(_html_success(task.title, icon, label, color, extra, BASE_URL, task_id, status))


def _html_success(task_title: str, icon: str, label: str, color: str, extra: str, base_url: str, task_id: int, status: str) -> str:
    """
    Генерує HTML-сторінку успішної зміни статусу.

    Якщо сторінку відкрито з email (нова вкладка) — повідомляє головну
    вкладку через postMessage і закриває себе. Якщо головна вкладка не
    відкрита — перенаправляє туди через 2 секунди.
    """
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Статус змінено</title>
</head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <div id="wrap" style="max-width:480px;margin:60px auto;background:#fff;border-radius:16px;
              box-shadow:0 4px 24px rgba(0,0,0,.1);overflow:hidden;">
    <div style="background:{color};padding:32px;text-align:center;">
      <div style="font-size:3.5rem;line-height:1">{icon}</div>
      <h1 style="margin:12px 0 0;color:#fff;font-size:1.3rem;font-weight:700;">{label}</h1>
    </div>
    <div style="padding:28px 32px;">
      <p style="margin:0;font-size:15px;color:#333;line-height:1.6;">
        Статус завдання <strong>«{task_title}»</strong> успішно змінено на
        <strong style="color:{color};">{label}</strong>.
      </p>
      {extra}
      <p id="redirect-msg" style="margin:16px 0 0;font-size:13px;color:#888;text-align:center;">
        Вікно закриється автоматично…
      </p>
    </div>
  </div>
  <script>
    var taskId = {task_id};
    var newStatus = "{status}";
    var baseUrl = "{base_url}";

    function notifyAndClose() {{
      // Повідомляємо всі вкладки з головною сторінкою через BroadcastChannel
      try {{
        var ch = new BroadcastChannel('magistr_actions');
        ch.postMessage({{ action: 'status_changed', taskId: taskId, status: newStatus }});
        ch.close();
      }} catch(e) {{}}

      // Якщо відкрито через window.opener — повідомляємо і закриваємо
      if (window.opener && !window.opener.closed) {{
        try {{
          window.opener.postMessage({{ action: 'status_changed', taskId: taskId, status: newStatus }}, '*');
        }} catch(e) {{}}
        setTimeout(function() {{ window.close(); }}, 800);
      }} else {{
        // Головна вкладка не відкрита — перенаправляємо туди
        document.getElementById('redirect-msg').textContent = 'Перенаправлення до системи…';
        setTimeout(function() {{
          window.location.replace(baseUrl + '?status_changed=' + newStatus + '&task_id=' + taskId);
        }}, 1500);
      }}
    }}

    notifyAndClose();
  </script>
</body>
</html>"""


def _html_error(message: str) -> str:
    """Генерує HTML-сторінку з повідомленням про помилку."""
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Помилка</title>
</head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,sans-serif;">
  <div style="max-width:480px;margin:60px auto;background:#fff;border-radius:16px;
              box-shadow:0 4px 24px rgba(0,0,0,.1);overflow:hidden;">
    <div style="background:#ef4444;padding:32px;text-align:center;">
      <div style="font-size:3.5rem;line-height:1">⚠️</div>
      <h1 style="margin:12px 0 0;color:#fff;font-size:1.3rem;">Помилка</h1>
    </div>
    <div style="padding:28px 32px;">
      <p style="margin:0;font-size:15px;color:#333;">{message}</p>
    </div>
  </div>
</body>
</html>"""


@router.delete("/{task_id}", response_model=MessageResponse)
def delete_task(task_id: int, db: Session = Depends(get_db)):
    """
    Видаляє завдання та всі пов'язані сповіщення і правила.

    Args:
        task_id: ідентифікатор завдання.
        db:      сесія бази даних.

    Returns:
        MessageResponse: підтвердження видалення.
    """
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Завдання не знайдено")

    db.delete(task)  # cascade видалить пов'язані Notification і NotificationRule
    db.commit()
    return {"message": f"Завдання '{task.title}' успішно видалено"}
