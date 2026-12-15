
# Точка входу FastAPI-додатку
# Система автоматизації контролю виконання завдань
# у розподілених системах на основі адаптивних алгоритмів сповіщення

from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from database import create_tables, SessionLocal, get_db
from pydantic import BaseModel

from schemas import StatsOut, MessageResponse


# ---------------------------------------------------------------------------
# Ініціалізація профілю за замовчуванням
# ---------------------------------------------------------------------------

def init_profile() -> None:
    """
    Створює профіль за замовчуванням (id=1), якщо його ще немає.

    Викликається один раз при кожному старті сервера.
    Профіль є єдиним користувачем системи — власником завдань.
    """
    import models
    db = SessionLocal()
    try:
        existing = db.query(models.User).filter(models.User.id == 1).first()
        if not existing:
            profile = models.User(
                id=1,
                name="Мій профіль",
                email="user@example.com",
            )
            db.add(profile)
            db.commit()
            print("✅ Профіль за замовчуванням створено")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Lifecycle: дії при старті та зупинці сервера
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Керує життєвим циклом додатку.

    При старті:  створює таблиці в БД, ініціалізує профіль, запускає планувальник.
    При зупинці: коректно зупиняє планувальник.
    """
    # --- Старт ---
    create_tables()
    print("✅ Таблиці бази даних створено / перевірено")

    init_profile()

    from scheduler.scheduler import start_scheduler, stop_scheduler
    start_scheduler()
    print("✅ Планувальник сповіщень запущено")

    yield  # додаток працює

    # --- Зупинка ---
    stop_scheduler()
    print("🛑 Планувальник зупинено")


# ---------------------------------------------------------------------------
# Ініціалізація FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Система контролю виконання завдань",
    description=(
        "Магістерська робота: Методи та засоби автоматизації контролю "
        "виконання завдань у розподілених системах на основі адаптивних "
        "алгоритмів сповіщення"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Дозволяємо CORS для локальної розробки
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Роздача статичних файлів (HTML/JS/CSS frontend)
app.mount("/static", StaticFiles(directory="static"), name="static")


# ---------------------------------------------------------------------------
# Підключення роутерів
# ---------------------------------------------------------------------------

from routers import tasks, notifications, profile, friends, rewards  # noqa: E402

app.include_router(profile.router,        prefix="/api/profile",       tags=["Профіль"])
app.include_router(friends.router,        prefix="/api/friends",       tags=["Лідерборд"])
app.include_router(tasks.router,          prefix="/api/tasks",         tags=["Завдання"])
app.include_router(notifications.router,  prefix="/api/notifications", tags=["Сповіщення"])
app.include_router(rewards.router,        prefix="/api/rewards",       tags=["Нагороди"])


# ---------------------------------------------------------------------------
# Базові ендпоінти
# ---------------------------------------------------------------------------

@app.get("/", tags=["Загальне"])
async def root():
    """
    Кореневий ендпоінт — відкриває HTML-дашборд.

    Returns:
        FileResponse: головна сторінка frontend.
    """
    return FileResponse("static/index.html")


@app.get("/api/health", response_model=MessageResponse, tags=["Загальне"])
async def health_check():
    """
    Health-check ендпоінт для моніторингу стану сервера.

    Returns:
        MessageResponse: статус OK.
    """
    return {"message": "OK"}


@app.get("/api/stats", response_model=StatsOut, tags=["Загальне"])
async def get_stats():
    """
    Повертає зведену статистику системи.

    Використовується для відображення на дашборді.

    Returns:
        StatsOut: кількість завдань за статусами, сповіщень і друзів у лідерборді.
    """
    from sqlalchemy.orm import Session
    from sqlalchemy import func
    import models

    session: Session = SessionLocal()
    try:
        status_counts = dict(
            session.query(models.Task.status, func.count(models.Task.id))
            .group_by(models.Task.status)
            .all()
        )
        return StatsOut(
            total_tasks=session.query(models.Task).count(),
            pending_tasks=status_counts.get(models.TaskStatus.PENDING, 0),
            in_progress_tasks=status_counts.get(models.TaskStatus.IN_PROGRESS, 0),
            completed_tasks=status_counts.get(models.TaskStatus.COMPLETED, 0),
            overdue_tasks=status_counts.get(models.TaskStatus.OVERDUE, 0),
            total_notifications=session.query(models.Notification).count(),
            total_friends=session.query(models.Friend).count(),
        )
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Налаштування email-сповіщень (вмикання/вимикання під час роботи)
# ---------------------------------------------------------------------------

class EmailEnabledIn(BaseModel):
    enabled: bool


@app.get("/api/settings/email-enabled", tags=["Загальне"])
def email_enabled_get():
    """
    Повертає поточний стан відправки email-сповіщень.

    Returns:
        dict: {"enabled": bool}
    """
    from scheduler.email_sender import get_email_enabled
    return {"enabled": get_email_enabled()}


@app.post("/api/settings/email-enabled", tags=["Загальне"])
def email_enabled_set(data: EmailEnabledIn):
    """
    Вмикає або вимикає відправку email-сповіщень без перезапуску сервера.

    Args:
        data: {"enabled": true/false}

    Returns:
        dict: {"enabled": bool}
    """
    from scheduler.email_sender import set_email_enabled
    set_email_enabled(data.enabled)
    return {"enabled": data.enabled}


class SmsEnabledIn(BaseModel):
    enabled: bool


@app.get("/api/settings/sms-enabled", tags=["Загальне"])
def sms_enabled_get():
    """Повертає поточний стан SMS-сповіщень."""
    from scheduler.sms_sender import get_sms_enabled
    return {"enabled": get_sms_enabled()}


@app.post("/api/settings/sms-enabled", tags=["Загальне"])
def sms_enabled_set(data: SmsEnabledIn):
    """Вмикає або вимикає SMS-сповіщення без перезапуску сервера."""
    from scheduler.sms_sender import set_sms_enabled
    set_sms_enabled(data.enabled)
    return {"enabled": data.enabled}


@app.post("/api/profile/test-sms", tags=["Профіль"])
def test_sms(db=Depends(get_db)):
    """Надсилає тестове SMS на номер профілю."""
    from scheduler.sms_sender import send_sms, get_sms_enabled
    user = db.query(models.User).filter(models.User.id == 1).first()
    if not user or not user.phone:
        return {"ok": False, "detail": "Номер телефону не вказано в профілі"}
    if not get_sms_enabled():
        return {"ok": False, "detail": "SMS-сповіщення вимкнені. Увімкніть їх у налаштуваннях."}
    ok = send_sms(user.phone, f"Тест SMS — привіт, {user.name}! Сповіщення налаштовані правильно ✅")
    return {"ok": ok, "phone": user.phone}


# ---------------------------------------------------------------------------
# Запуск сервера (для локальної розробки)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
