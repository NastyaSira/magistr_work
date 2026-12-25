# Роутер для управління зверненнями до підтримки
# Користувач надсилає запит, адмін відповідає та змінює статус

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload, subqueryload

import models
from database import get_db
from schemas import (
    SupportTicketCreate, SupportTicketUpdate,
    SupportTicketOut, MessageResponse,
    SupportMessageCreate, SupportMessageOut,
)

router = APIRouter()


@router.post("/", response_model=SupportTicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(ticket_in: SupportTicketCreate, db: Session = Depends(get_db)):
    """
    Створює нове звернення до підтримки.

    Args:
        ticket_in: дані звернення (user_id, subject, message).
        db:        сесія бази даних.

    Returns:
        SupportTicketOut: створене звернення з даними користувача.

    Raises:
        HTTPException 404: якщо користувача не знайдено.
    """
    user = db.query(models.User).filter(models.User.id == ticket_in.user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Користувача з ID {ticket_in.user_id} не знайдено",
        )

    ticket = models.SupportTicket(**ticket_in.model_dump())
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/", response_model=List[SupportTicketOut])
def get_tickets(
    ticket_status: Optional[models.TicketStatus] = Query(None, description="Фільтр за статусом"),
    user_id:       Optional[int]                 = Query(None, description="Фільтр за користувачем"),
    skip:          int = 0,
    limit:         int = 100,
    db:            Session = Depends(get_db),
):
    """
    Повертає список звернень до підтримки з фільтрацією.

    Args:
        ticket_status: фільтр за статусом (new / in_progress / resolved).
        user_id:       фільтр за ID користувача.
        skip:          зміщення для пагінації.
        limit:         максимум записів.
        db:            сесія бази даних.

    Returns:
        List[SupportTicketOut]: список звернень.
    """
    query = db.query(models.SupportTicket)

    if ticket_status is not None:
        query = query.filter(models.SupportTicket.status == ticket_status)
    if user_id is not None:
        query = query.filter(models.SupportTicket.user_id == user_id)

    return (
        query
        .options(
            joinedload(models.SupportTicket.user),
            subqueryload(models.SupportTicket.messages),
        )
        .order_by(models.SupportTicket.created_at.desc())
        .offset(skip).limit(limit).all()
    )


@router.get("/{ticket_id}", response_model=SupportTicketOut)
def get_ticket(ticket_id: int, db: Session = Depends(get_db)):
    """
    Повертає деталі конкретного звернення за ID.

    Args:
        ticket_id: ідентифікатор звернення.
        db:        сесія бази даних.

    Returns:
        SupportTicketOut: дані звернення.
    """
    ticket = (
        db.query(models.SupportTicket)
        .options(
            joinedload(models.SupportTicket.user),
            subqueryload(models.SupportTicket.messages),
        )
        .filter(models.SupportTicket.id == ticket_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Звернення не знайдено")
    return ticket


@router.patch("/{ticket_id}", response_model=SupportTicketOut)
def update_ticket(
    ticket_id:  int,
    ticket_in:  SupportTicketUpdate,
    db:         Session = Depends(get_db),
):
    """
    Оновлює статус та/або додає відповідь адміністратора.

    Args:
        ticket_id:  ідентифікатор звернення.
        ticket_in:  поля для оновлення (status, admin_reply).
        db:         сесія бази даних.

    Returns:
        SupportTicketOut: оновлене звернення.
    """
    ticket = db.query(models.SupportTicket).filter(
        models.SupportTicket.id == ticket_id
    ).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Звернення не знайдено")

    for field, value in ticket_in.model_dump(exclude_unset=True).items():
        setattr(ticket, field, value)

    db.commit()
    db.refresh(ticket)
    return ticket


@router.post("/{ticket_id}/messages", response_model=SupportMessageOut,
             status_code=status.HTTP_201_CREATED)
def add_message(
    ticket_id: int,
    msg_in:    SupportMessageCreate,
    db:        Session = Depends(get_db),
):
    """
    Додає нове повідомлення до ланцюжку звернення.

    Args:
        ticket_id: ідентифікатор звернення.
        msg_in:    дані повідомлення (is_admin, sender_name, text).
        db:        сесія бази даних.

    Returns:
        SupportMessageOut: збережене повідомлення.

    Raises:
        HTTPException 404: якщо звернення не знайдено.
    """
    ticket = db.query(models.SupportTicket).filter(
        models.SupportTicket.id == ticket_id
    ).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Звернення не знайдено")

    msg = models.SupportMessage(ticket_id=ticket_id, **msg_in.model_dump())
    db.add(msg)

    # Якщо адмін відповідає — автоматично переводимо статус у 'in_progress'
    if msg_in.is_admin and ticket.status == models.TicketStatus.NEW:
        ticket.status = models.TicketStatus.IN_PROGRESS

    db.commit()
    db.refresh(msg)
    return msg


@router.delete("/{ticket_id}", response_model=MessageResponse)
def delete_ticket(ticket_id: int, db: Session = Depends(get_db)):
    """
    Видаляє звернення до підтримки.

    Args:
        ticket_id: ідентифікатор звернення.
        db:        сесія бази даних.

    Returns:
        MessageResponse: підтвердження видалення.
    """
    ticket = db.query(models.SupportTicket).filter(
        models.SupportTicket.id == ticket_id
    ).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Звернення не знайдено")

    db.delete(ticket)
    db.commit()
    return {"message": f"Звернення #{ticket_id} видалено"}
