# Роутер для управління профілем єдиного користувача системи
# GET / PATCH профілю, завантаження аватару

import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

import models
from database import get_db
from schemas import ProfileOut, ProfileUpdate

# Папка для збереження аватарів (відносно кореня проєкту)
AVATARS_DIR   = os.path.join("static", "avatars")
os.makedirs(AVATARS_DIR, exist_ok=True)

# Дозволені типи зображень
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_EXT   = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

# ID єдиного профілю — завжди 1
PROFILE_ID = 1

router = APIRouter()


def get_profile_or_404(db: Session) -> models.User:
    """Повертає профіль або кидає 404."""
    user = db.query(models.User).filter(models.User.id == PROFILE_ID).first()
    if not user:
        raise HTTPException(
            status_code=404,
            detail="Профіль не знайдено. Перезапустіть сервер."
        )
    return user


@router.get("/", response_model=ProfileOut)
def get_profile(db: Session = Depends(get_db)):
    """
    Повертає дані профілю єдиного користувача.

    Returns:
        ProfileOut: ім'я, email, аватар, бали, коефіцієнт реакції.
    """
    return get_profile_or_404(db)


@router.patch("/", response_model=ProfileOut)
def update_profile(data: ProfileUpdate, db: Session = Depends(get_db)):
    """
    Оновлює ім'я або email профілю.

    Args:
        data: поля для оновлення (всі необов'язкові).

    Returns:
        ProfileOut: оновлені дані профілю.
    """
    user = get_profile_or_404(db)

    update_data = data.model_dump(exclude_unset=True)

    # Якщо змінюється email — звільняємо його від інших користувачів (UNIQUE constraint)
    new_email = update_data.get("email")
    if new_email and new_email != user.email:
        duplicate = db.query(models.User).filter(
            models.User.email == new_email,
            models.User.id != PROFILE_ID,
        ).first()
        if duplicate:
            import uuid
            duplicate.email = f"freed_{uuid.uuid4().hex[:8]}@placeholder.local"
            db.flush()  # звільняємо email у БД до того, як встановимо новий

    email_changed = "email" in update_data and update_data["email"] != user.email
    old_email = user.email

    for field, value in update_data.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)

    # Підтверджувальний лист при зміні email
    if email_changed:
        _send_email_changed_confirmation(user.email, user.name, old_email)

    return user


def _send_email_changed_confirmation(new_email: str, name: str, old_email: str) -> None:
    """Надсилає підтверджувальний лист на нову адресу після зміни email у профілі."""
    try:
        from scheduler.email_sender import send_notification_email
        send_notification_email(
            new_email,
            "Email змінено — Система контролю завдань",
            f"Вітаємо, {name}!\n\n"
            f"Email вашого профілю успішно змінено.\n"
            f"Попередня адреса: {old_email}\n"
            f"Нова адреса: {new_email}\n\n"
            "Відтепер усі сповіщення надходитимуть на цю адресу.",
        )
    except Exception:
        pass  # не блокуємо відповідь API якщо email не відправився


@router.post("/test-email", response_model=dict)
def test_email(db: Session = Depends(get_db)):
    """
    Надсилає тестовий лист на поточний email профілю.

    Використовується для перевірки що адреса введена правильно
    і SMTP-надсилання працює.

    Returns:
        dict: {"ok": bool, "email": str}
    """
    from scheduler.email_sender import send_notification_email
    user = get_profile_or_404(db)
    ok = send_notification_email(
        user.email,
        "Тест сповіщень — Система контролю завдань",
        f"Вітаємо, {user.name}!\n\n"
        "Це тестове повідомлення. Якщо ви його отримали — "
        "email-сповіщення налаштовані правильно.\n\n"
        f"Поточна адреса профілю: {user.email}",
    )
    return {"ok": ok, "email": user.email}


@router.post("/avatar", response_model=ProfileOut)
async def upload_avatar(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    Завантажує фото профілю.

    Зберігає файл у static/avatars/, оновлює поле avatar у БД.

    Args:
        file: завантажений файл (multipart/form-data).

    Returns:
        ProfileOut: оновлений профіль з новим аватаром.

    Raises:
        HTTPException 400: якщо формат файлу не підтримується.
    """
    user = get_profile_or_404(db)

    ext = os.path.splitext(file.filename or "")[1].lower()
    if file.content_type not in ALLOWED_TYPES or ext not in ALLOWED_EXT:
        raise HTTPException(
            status_code=400,
            detail="Непідтримуваний формат. Дозволено: JPG, PNG, WebP, GIF"
        )

    # Видаляємо старий аватар, якщо є
    if user.avatar:
        old_path = os.path.join("static", user.avatar.lstrip("/static/"))
        if os.path.exists(old_path):
            os.remove(old_path)

    # Зберігаємо новий файл з унікальним ім'ям
    filename  = f"profile_{uuid.uuid4().hex}{ext}"
    save_path = os.path.join(AVATARS_DIR, filename)
    content   = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    user.avatar = f"/static/avatars/{filename}"
    db.commit()
    db.refresh(user)
    return user
