# Моделі бази даних для системи контролю виконання завдань
# Кожна модель відповідає окремій таблиці в SQLite

from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import (
    Column, Integer, String, Text, DateTime,
    Boolean, Float, ForeignKey, Enum
)
from sqlalchemy.orm import relationship

from database import Base


def now_utc() -> datetime:
    """Повертає поточний UTC-час (naive datetime) — однаковий для всіх часових поясів."""
    return datetime.utcnow()


# ---------------------------------------------------------------------------
# Перелічення (Enums)
# ---------------------------------------------------------------------------

class TaskStatus(str, PyEnum):
    """Статуси виконання завдання."""
    PENDING     = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED   = "completed"
    OVERDUE     = "overdue"
    PAUSED      = "paused"
    CANCELLED   = "cancelled"


class TaskPriority(str, PyEnum):
    """Пріоритет завдання впливає на частоту сповіщень."""
    LOW      = "low"
    MEDIUM   = "medium"
    HIGH     = "high"
    CRITICAL = "critical"


class NotificationType(str, PyEnum):
    """Тип сповіщення — за яким приводом воно надіслане."""
    REMINDER   = "reminder"
    DEADLINE   = "deadline"
    OVERDUE    = "overdue"
    ESCALATION = "escalation"


class NotificationStrategy(str, PyEnum):
    """Стратегія надсилання сповіщень для конкретного завдання."""
    FIXED      = "рівномірно"
    ESCALATING = "наростаючи"
    ADAPTIVE   = "розумна"


# ---------------------------------------------------------------------------
# Профіль єдиного користувача системи
# ---------------------------------------------------------------------------

class User(Base):
    """
    Профіль власника системи.

    Завжди існує рівно один запис з id=1.
    Всі завдання та сповіщення прив'язані до цього профілю.

    Атрибути:
        response_rate — коефіцієнт реакції на сповіщення (0.0–1.0),
                        оновлюється автоматично адаптивним алгоритмом
        points        — бали гейміфікації: +3 вчасно, -1 прострочено
    """
    __tablename__ = "users"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(100), nullable=False)
    email         = Column(String(150), unique=True, nullable=False, index=True)
    phone         = Column(String(20), nullable=True)
    avatar        = Column(String(300), nullable=True)
    timezone      = Column(String(50), default='UTC', nullable=False)
    response_rate = Column(Float, default=1.0)
    points        = Column(Integer, default=0)
    created_at    = Column(DateTime, default=now_utc)

    tasks         = relationship("Task", back_populates="assignee")
    notifications = relationship("Notification", back_populates="user")

    def __repr__(self):
        return f"<User id={self.id} name='{self.name}'>"


# ---------------------------------------------------------------------------
# Друг у таблиці лідерів
# ---------------------------------------------------------------------------

class Friend(Base):
    """
    Запис у таблиці лідерів серед друзів.

    Бали вводяться вручну — дозволяє порівнювати власний прогрес
    з прогресом знайомих, що використовують систему або ведуть облік самостійно.

    Атрибути:
        name       — ім'я або псевдонім друга
        avatar_url — URL фото або emoji-рядок (наприклад "🐉")
        points     — кількість балів у лідерборді
    """
    __tablename__ = "friends"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(100), nullable=False)
    avatar_url = Column(String(300), nullable=True)
    email      = Column(String(200), nullable=True)
    points     = Column(Integer, default=0)
    created_at = Column(DateTime, default=now_utc)

    def __repr__(self):
        return f"<Friend id={self.id} name='{self.name}' points={self.points}>"


# ---------------------------------------------------------------------------
# Модель завдання
# ---------------------------------------------------------------------------

class Task(Base):
    """
    Завдання, яке потребує контролю виконання.

    assignee_id завжди вказує на профіль (users.id = 1).
    """
    __tablename__ = "tasks"

    id           = Column(Integer, primary_key=True, index=True)
    title        = Column(String(200), nullable=False)
    description  = Column(Text, default="")
    deadline     = Column(DateTime, nullable=False)
    priority     = Column(Enum(TaskPriority), default=TaskPriority.MEDIUM)
    status       = Column(Enum(TaskStatus), default=TaskStatus.PENDING)
    assignee_id  = Column(Integer, ForeignKey("users.id"), nullable=False)
    strategy     = Column(Enum(NotificationStrategy), default=NotificationStrategy.ESCALATING)
    created_at   = Column(DateTime, default=now_utc)
    updated_at   = Column(DateTime, default=now_utc, onupdate=now_utc)
    completed_at = Column(DateTime, nullable=True)

    assignee      = relationship("User", back_populates="tasks")
    notifications = relationship("Notification", back_populates="task",
                                 cascade="all, delete-orphan")
    rules         = relationship("NotificationRule", back_populates="task",
                                 cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Task id={self.id} title='{self.title}' status={self.status}>"


# ---------------------------------------------------------------------------
# Модель сповіщення
# ---------------------------------------------------------------------------

class Notification(Base):
    """
    Запис про відправлене сповіщення.

    Використовується для аудиту та обчислення response_rate профілю.
    """
    __tablename__ = "notifications"

    id      = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type    = Column(Enum(NotificationType), default=NotificationType.REMINDER)
    message = Column(Text, nullable=False)
    sent_at = Column(DateTime, default=now_utc)
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime, nullable=True)

    task = relationship("Task", back_populates="notifications")
    user = relationship("User", back_populates="notifications")

    def __repr__(self):
        return f"<Notification id={self.id} task_id={self.task_id} type={self.type}>"


# ---------------------------------------------------------------------------
# Модель правила сповіщень
# ---------------------------------------------------------------------------

class NotificationRule(Base):
    """
    Правило, за яким планувальник надсилає сповіщення.

    Кожне завдання може мати кілька правил з різними порогами:
        - за 48 год до дедлайну — нагадування
        - за 24 год           — наближення дедлайну
        - за 1 год            — ескалація
    """
    __tablename__ = "notification_rules"

    id                = Column(Integer, primary_key=True, index=True)
    task_id           = Column(Integer, ForeignKey("tasks.id"), nullable=False)
    hours_before      = Column(Float, nullable=False)
    notification_type = Column(Enum(NotificationType), default=NotificationType.REMINDER)
    is_active         = Column(Boolean, default=True)
    triggered_at      = Column(DateTime, nullable=True)
    channel           = Column(String(10), default='site')

    task = relationship("Task", back_populates="rules")

    def __repr__(self):
        return (
            f"<NotificationRule id={self.id} "
            f"task_id={self.task_id} "
            f"hours_before={self.hours_before}>"
        )
