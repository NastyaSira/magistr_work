# Роутер для управління користувачами системи
# CRUD операції: створення, перегляд, оновлення, видалення

import os
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, status
from sqlalchemy.orm import Session

import models
from database import get_db
from schemas import UserCreate, UserUpdate, UserOut, MessageResponse

# Папка для збереження аватарів (відносно кореня проєкту)
AVATARS_DIR = os.path.join("static", "avatars")
os.makedirs(AVATARS_DIR, exist_ok=True)

# Дозволені типи зображень
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_EXT   = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

router = APIRouter()


@router.post("/", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(user_in: UserCreate, db: Session = Depends(get_db)):
    """
    Створює нового користувача.

    Args:
        user_in: дані нового користувача (ім'я, email).
        db:      сесія бази даних.

    Returns:
        UserOut: створений користувач.

    Raises:
        HTTPException 400: якщо email вже зареєстрований.
    """
    # Перевіряємо, чи немає вже такого email
    existing = db.query(models.User).filter(models.User.email == user_in.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Користувач з email '{user_in.email}' вже існує",
        )

    user = models.User(name=user_in.name, email=user_in.email, role=user_in.role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/", response_model=List[UserOut])
def get_users(
    skip:  int            = 0,
    limit: int            = 100,
    role:  Optional[str]  = Query(None, description="Фільтр за роллю: admin або executor"),
    db:    Session        = Depends(get_db),
):
    """
    Повертає список усіх користувачів з пагінацією та фільтром по ролі.

    Args:
        skip:  кількість записів для пропуску (offset).
        limit: максимальна кількість записів у відповіді.
        role:  фільтр за роллю — 'admin' або 'executor'.
        db:    сесія бази даних.

    Returns:
        List[UserOut]: список користувачів.
    """
    query = db.query(models.User)
    if role:
        query = query.filter(models.User.role == role)
    return query.offset(skip).limit(limit).all()


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)):
    """
    Повертає дані одного користувача за ID.

    Args:
        user_id: ідентифікатор користувача.
        db:      сесія бази даних.

    Returns:
        UserOut: дані користувача.

    Raises:
        HTTPException 404: якщо користувача не знайдено.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Користувача з ID {user_id} не знайдено",
        )
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, user_in: UserUpdate, db: Session = Depends(get_db)):
    """
    Частково оновлює дані користувача.

    Args:
        user_id: ідентифікатор користувача.
        user_in: поля для оновлення (усі необов'язкові).
        db:      сесія бази даних.

    Returns:
        UserOut: оновлені дані користувача.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    update_data = user_in.model_dump(exclude_unset=True)

    # Перевіряємо унікальність нового email (якщо він змінився)
    new_email = update_data.get("email")
    if new_email and new_email != user.email:
        conflict = db.query(models.User).filter(
            models.User.email == new_email,
            models.User.id != user_id,
        ).first()
        if conflict:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Email '{new_email}' вже використовується іншим користувачем",
            )

    # Оновлюємо лише ті поля, що були передані (не None)
    for field, value in update_data.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/avatar", response_model=UserOut)
async def upload_avatar(
    user_id: int,
    file:    UploadFile = File(...),
    db:      Session    = Depends(get_db),
):
    """
    Завантажує фото профілю (аватар) для користувача.

    Зберігає файл у static/avatars/, оновлює поле avatar у БД.

    Args:
        user_id: ідентифікатор користувача.
        file:    завантажений файл (multipart/form-data).
        db:      сесія бази даних.

    Returns:
        UserOut: оновлений користувач з новим полем avatar.

    Raises:
        HTTPException 404: якщо користувача не знайдено.
        HTTPException 400: якщо формат файлу не підтримується.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    # Перевірка типу файлу
    ext = os.path.splitext(file.filename or "")[1].lower()
    if file.content_type not in ALLOWED_TYPES or ext not in ALLOWED_EXT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Непідтримуваний формат файлу. Дозволено: JPG, PNG, WebP, GIF",
        )

    # Видаляємо старий аватар, якщо є
    if user.avatar:
        old_path = os.path.join("static", user.avatar.lstrip("/static/"))
        if os.path.exists(old_path):
            os.remove(old_path)

    # Зберігаємо новий файл з унікальним ім'ям
    filename    = f"{user_id}_{uuid.uuid4().hex}{ext}"
    save_path   = os.path.join(AVATARS_DIR, filename)
    content     = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    # Оновлюємо запис у БД (зберігаємо URL-шлях)
    user.avatar = f"/static/avatars/{filename}"
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}", response_model=MessageResponse)
def delete_user(user_id: int, db: Session = Depends(get_db)):
    """
    Видаляє користувача за ID.

    Args:
        user_id: ідентифікатор користувача.
        db:      сесія бази даних.

    Returns:
        MessageResponse: підтвердження видалення.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    db.delete(user)
    db.commit()
    return {"message": f"Користувача '{user.name}' успішно видалено"}
