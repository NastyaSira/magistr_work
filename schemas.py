# Pydantic схеми для валідації вхідних і вихідних даних API
# Відокремлені від моделей БД для чіткого розділення відповідальностей

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from models import TaskStatus, TaskPriority, NotificationType, NotificationStrategy, now_utc


# ---------------------------------------------------------------------------
# Профіль (єдиний користувач системи)
# ---------------------------------------------------------------------------

class ProfileUpdate(BaseModel):
    """Схема для оновлення профілю власника системи."""
    name:     Optional[str]      = Field(None, min_length=2, max_length=100)
    email:    Optional[EmailStr] = None
    phone:    Optional[str]      = Field(None, max_length=20)
    timezone: Optional[str]      = Field(None, max_length=50)
    points:   Optional[int]      = Field(None, ge=0)


class ProfileOut(BaseModel):
    """Схема відповіді з даними профілю."""
    id:            int
    name:          str
    email:         str
    phone:         Optional[str]
    avatar:        Optional[str]
    timezone:      str = 'UTC'
    response_rate: float
    points:        int
    created_at:    datetime

    model_config = {"from_attributes": True}


# Псевдонім для зворотної сумісності з роутерами notifications
UserOut = ProfileOut


# ---------------------------------------------------------------------------
# Друг / лідерборд
# ---------------------------------------------------------------------------

class FriendCreate(BaseModel):
    """Схема для додавання друга до лідерборду."""
    name:       str           = Field(..., min_length=2, max_length=100,
                                      description="Ім'я або псевдонім")
    avatar_url: Optional[str] = Field(None, max_length=300,
                                      description="URL фото або emoji-рядок")
    email:      Optional[EmailStr] = Field(None, description="Email для надсилання нагород")
    points:     int           = Field(0, ge=0, description="Початкова кількість балів")


class FriendUpdate(BaseModel):
    """Схема для оновлення даних друга."""
    name:       Optional[str]      = Field(None, min_length=2, max_length=100)
    avatar_url: Optional[str]      = Field(None, max_length=300)
    email:      Optional[EmailStr] = Field(None)
    points:     Optional[int]      = Field(None, ge=0)


class FriendOut(BaseModel):
    """Схема відповіді з даними друга."""
    id:         int
    name:       str
    avatar_url: Optional[str]
    email:      Optional[str]
    points:     int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Схеми завдання (Task)
# ---------------------------------------------------------------------------

class TaskCreate(BaseModel):
    """
    Схема для створення завдання.

    assignee_id не передається — система автоматично
    прив'язує завдання до профілю (users.id = 1).
    """
    title:       str = Field(..., min_length=3, max_length=200,
                             description="Назва завдання")
    description: str = Field("", description="Детальний опис завдання")
    deadline:    datetime = Field(..., description="Кінцевий термін (ISO 8601)")
    priority:    TaskPriority = Field(
        TaskPriority.MEDIUM,
        description="Пріоритет: low / medium / high / critical"
    )
    strategy:    NotificationStrategy = Field(
        NotificationStrategy.ESCALATING,
        description="Стратегія сповіщень: рівномірно / наростаючи / розумна"
    )
    channel:     str = Field(
        "site",
        description="Канал сповіщень: site / email / both"
    )

    @field_validator("deadline")
    @classmethod
    def deadline_must_be_future(cls, value: datetime) -> datetime:
        """Перевіряє, що дедлайн не у минулому."""
        if value <= now_utc():
            raise ValueError("Дедлайн повинен бути у майбутньому")
        return value


class TaskUpdate(BaseModel):
    """Схема для часткового оновлення завдання (PATCH /tasks/{id})."""
    title:       Optional[str]                  = Field(None, min_length=3, max_length=200)
    description: Optional[str]                  = None
    deadline:    Optional[datetime]              = None
    priority:    Optional[TaskPriority]          = None
    status:      Optional[TaskStatus]            = None
    strategy:    Optional[NotificationStrategy]  = None


class TaskOut(BaseModel):
    """Схема відповіді з повними даними завдання."""
    id:           int
    title:        str
    description:  str
    deadline:     datetime
    priority:     TaskPriority
    status:       TaskStatus
    assignee_id:  int
    strategy:     NotificationStrategy
    created_at:   datetime
    updated_at:   datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class TaskOutWithAssignee(TaskOut):
    """Розширена схема завдання — включає дані профілю-виконавця."""
    assignee: ProfileOut


# ---------------------------------------------------------------------------
# Схеми сповіщення (Notification)
# ---------------------------------------------------------------------------

class NotificationOut(BaseModel):
    """Схема відповіді з даними сповіщення."""
    id:      int
    task_id: int
    user_id: int
    type:    NotificationType
    message: str
    sent_at: datetime
    is_read: bool
    read_at: Optional[datetime]

    model_config = {"from_attributes": True}


class MarkReadIn(BaseModel):
    """Схема для позначення сповіщення як прочитаного."""
    notification_id: int = Field(..., gt=0)


# ---------------------------------------------------------------------------
# Схеми правила сповіщень (NotificationRule)
# ---------------------------------------------------------------------------

class NotificationRuleCreate(BaseModel):
    """Схема для створення правила сповіщень для завдання."""
    task_id:           int = Field(..., gt=0)
    hours_before:      float = Field(..., gt=0,
                                     description="За скільки годин до дедлайну")
    notification_type: NotificationType = Field(NotificationType.REMINDER)
    channel:           str = Field("site", description="Канал: site / email / both")


class NotificationRuleOut(BaseModel):
    """Схема відповіді з даними правила."""
    id:                int
    task_id:           int
    hours_before:      float
    notification_type: NotificationType
    is_active:         bool
    triggered_at:      Optional[datetime]
    channel:           str

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Загальні схеми
# ---------------------------------------------------------------------------

class MessageResponse(BaseModel):
    """Проста відповідь з текстовим повідомленням."""
    message: str


class StatsOut(BaseModel):
    """Зведена статистика системи для дашборду."""
    total_tasks:         int
    pending_tasks:       int
    in_progress_tasks:   int
    completed_tasks:     int
    overdue_tasks:       int
    total_notifications: int
    total_friends:       int
