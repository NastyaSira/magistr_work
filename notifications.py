# Роутер для роботи зі сповіщеннями
# Перегляд, позначення як прочитані, перегляд правил

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
from database import get_db
from schemas import (
    NotificationOut, NotificationRuleCreate,
    NotificationRuleOut, MarkReadIn, MessageResponse
)
from models import now_utc

router = APIRouter()


@router.get("/", response_model=List[NotificationOut])
def get_notifications(
    user_id:           Optional[int] = Query(None, description="Фільтр за ID користувача"),
    task_id:           Optional[int] = Query(None, description="Фільтр за ID завдання"),
    unread:            bool          = Query(False, description="Показати лише непрочитані"),
    notification_type: Optional[str] = Query(None, description="Фільтр за типом: reminder, deadline, escalation, overdue"),
    skip:              int           = 0,
    limit:             int           = 100,
    db:                Session       = Depends(get_db),
):
    """
    Повертає список сповіщень з можливістю фільтрації.

    Args:
        user_id:           якщо задано — лише сповіщення цього користувача.
        task_id:           якщо задано — лише сповіщення по цьому завданню.
        unread:            якщо True — лише непрочитані.
        notification_type: фільтр за типом (reminder / deadline / escalation / overdue).
        skip:              зміщення для пагінації.
        limit:             максимум записів.
        db:                сесія бази даних.

    Returns:
        List[NotificationOut]: список сповіщень.
    """
    query = db.query(models.Notification)

    if user_id is not None:
        query = query.filter(models.Notification.user_id == user_id)
    if task_id is not None:
        query = query.filter(models.Notification.task_id == task_id)
    if unread:
        query = query.filter(models.Notification.is_read == False)  # noqa: E712
    if notification_type:
        query = query.filter(models.Notification.type == notification_type)

    return query.order_by(models.Notification.sent_at.desc()).offset(skip).limit(limit).all()


@router.post("/read", response_model=MessageResponse)
def mark_as_read(data: MarkReadIn, db: Session = Depends(get_db)):
    """
    Позначає сповіщення як прочитане.

    Також оновлює коефіцієнт реакції (response_rate) користувача,
    що використовується адаптивним алгоритмом.

    Args:
        data: містить notification_id.
        db:   сесія бази даних.

    Returns:
        MessageResponse: підтвердження.
    """
    notif = db.query(models.Notification).filter(
        models.Notification.id == data.notification_id
    ).first()

    if not notif:
        raise HTTPException(status_code=404, detail="Сповіщення не знайдено")

    if notif.is_read:
        return {"message": "Сповіщення вже позначено як прочитане"}

    # Позначаємо як прочитане
    notif.is_read = True
    notif.read_at = now_utc()

    # Оновлюємо response_rate користувача (ковзне середнє за 10 останніх)
    _update_response_rate(notif.user_id, db)

    db.commit()
    return {"message": "Сповіщення позначено як прочитане"}


def _update_response_rate(user_id: int, db: Session) -> None:
    """
    Оновлює коефіцієнт реакції користувача на основі останніх 10 сповіщень.

    Формула: response_rate = кількість_прочитаних / загальна_кількість_останніх_10

    Args:
        user_id: ID користувача.
        db:      сесія бази даних.
    """
    recent = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == user_id)
        .order_by(models.Notification.sent_at.desc())
        .limit(10)
        .all()
    )

    if not recent:
        return

    read_count = sum(1 for n in recent if n.is_read)
    new_rate   = read_count / len(recent)

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user:
        user.response_rate = new_rate


@router.delete("/{notification_id}", response_model=MessageResponse)
def delete_notification(notification_id: int, db: Session = Depends(get_db)):
    """
    Видаляє одне сповіщення за ID.

    Args:
        notification_id: ідентифікатор сповіщення.
        db:              сесія бази даних.

    Returns:
        MessageResponse: підтвердження видалення.
    """
    notif = db.query(models.Notification).filter(
        models.Notification.id == notification_id
    ).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Сповіщення не знайдено")
    db.delete(notif)
    db.commit()
    return {"message": f"Сповіщення #{notification_id} видалено"}


@router.delete("/", response_model=MessageResponse)
def delete_read_notifications(db: Session = Depends(get_db)):
    """
    Видаляє всі прочитані сповіщення.

    Returns:
        MessageResponse: кількість видалених записів.
    """
    count = (
        db.query(models.Notification)
        .filter(models.Notification.is_read.is_(True))
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"message": f"Видалено {count} прочитаних сповіщень"}


@router.get("/rules", response_model=List[NotificationRuleOut])
def get_rules(
    task_id: Optional[int] = Query(None, description="Фільтр за ID завдання"),
    db:      Session       = Depends(get_db),
):
    """
    Повертає список правил сповіщень.

    Args:
        task_id: якщо задано — лише правила цього завдання.
        db:      сесія бази даних.

    Returns:
        List[NotificationRuleOut]: список правил.
    """
    query = db.query(models.NotificationRule)
    if task_id is not None:
        query = query.filter(models.NotificationRule.task_id == task_id)
    return query.all()


@router.post("/rules", response_model=NotificationRuleOut)
def create_rule(rule_in: NotificationRuleCreate, db: Session = Depends(get_db)):
    """
    Додає нове правило сповіщень для завдання вручну.

    Args:
        rule_in: параметри правила (task_id, hours_before, type).
        db:      сесія бази даних.

    Returns:
        NotificationRuleOut: створене правило.
    """
    task = db.query(models.Task).filter(models.Task.id == rule_in.task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Завдання не знайдено")

    rule = models.NotificationRule(**rule_in.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", response_model=MessageResponse)
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    """
    Видаляє правило сповіщень за ID.

    Args:
        rule_id: ідентифікатор правила.
        db:      сесія бази даних.

    Returns:
        MessageResponse: підтвердження видалення.
    """
    rule = db.query(models.NotificationRule).filter(
        models.NotificationRule.id == rule_id
    ).first()

    if not rule:
        raise HTTPException(status_code=404, detail="Правило не знайдено")

    db.delete(rule)
    db.commit()
    return {"message": f"Правило #{rule_id} видалено"}
