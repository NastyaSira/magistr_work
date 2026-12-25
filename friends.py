# Роутер для управління лідербордом друзів
# CRUD: додавання, перегляд, оновлення, видалення

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

import models
from database import get_db
from schemas import FriendCreate, FriendUpdate, FriendOut, MessageResponse

router = APIRouter()


@router.get("/", response_model=List[FriendOut])
def get_friends(db: Session = Depends(get_db)):
    """
    Повертає список друзів, відсортований за балами (спадання).

    Використовується для відображення таблиці лідерів.

    Returns:
        List[FriendOut]: список друзів від найбільших балів до найменших.
    """
    return (
        db.query(models.Friend)
        .order_by(models.Friend.points.desc(), models.Friend.name)
        .all()
    )


@router.post("/", response_model=FriendOut, status_code=status.HTTP_201_CREATED)
def create_friend(data: FriendCreate, db: Session = Depends(get_db)):
    """
    Додає нового друга до лідерборду.

    Args:
        data: ім'я, аватар (URL або emoji), початкова кількість балів.

    Returns:
        FriendOut: створений запис.
    """
    friend = models.Friend(**data.model_dump())
    db.add(friend)
    db.commit()
    db.refresh(friend)
    return friend


@router.patch("/{friend_id}", response_model=FriendOut)
def update_friend(friend_id: int, data: FriendUpdate, db: Session = Depends(get_db)):
    """
    Оновлює дані друга: ім'я, аватар або кількість балів.

    Args:
        friend_id: ідентифікатор запису.
        data:      поля для оновлення (всі необов'язкові).

    Returns:
        FriendOut: оновлений запис.

    Raises:
        HTTPException 404: якщо друга не знайдено.
    """
    friend = db.query(models.Friend).filter(models.Friend.id == friend_id).first()
    if not friend:
        raise HTTPException(status_code=404, detail="Друга не знайдено")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(friend, field, value)

    db.commit()
    db.refresh(friend)
    return friend


@router.delete("/{friend_id}", response_model=MessageResponse)
def delete_friend(friend_id: int, db: Session = Depends(get_db)):
    """
    Видаляє друга з лідерборду.

    Args:
        friend_id: ідентифікатор запису.

    Returns:
        MessageResponse: підтвердження видалення.

    Raises:
        HTTPException 404: якщо друга не знайдено.
    """
    friend = db.query(models.Friend).filter(models.Friend.id == friend_id).first()
    if not friend:
        raise HTTPException(status_code=404, detail="Друга не знайдено")

    name = friend.name
    db.delete(friend)
    db.commit()
    return {"message": f"Друга «{name}» видалено з лідерборду"}
