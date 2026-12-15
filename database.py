# Модуль підключення до бази даних SQLite через SQLAlchemy
# Використовується у всіх модулях системи для отримання сесії БД

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

# Шлях до файлу бази даних SQLite (зберігається в корені проекту)
SQLITE_URL = "sqlite:///./tasks_control.db"

# Створення рушія бази даних
# connect_args={"check_same_thread": False} потрібен для SQLite,
# щоб дозволити роботу з одним з'єднанням з кількох потоків FastAPI
engine = create_engine(
    SQLITE_URL,
    connect_args={"check_same_thread": False},
)

# Фабрика сесій — кожен запит отримує свою ізольовану сесію
SessionLocal = sessionmaker(
    autocommit=False,  # транзакції підтверджуємо вручну
    autoflush=False,   # не змивати зміни автоматично
    bind=engine,
)


class Base(DeclarativeBase):
    """Базовий клас для всіх SQLAlchemy моделей проекту."""
    pass


def get_db():
    """
    Генератор сесії бази даних для ін'єкції залежностей у FastAPI.

    Yields:
        Session: активна сесія SQLAlchemy.

    Після завершення запиту сесія автоматично закривається,
    навіть якщо виникла помилка.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables():
    """
    Створює всі таблиці в базі даних, якщо вони ще не існують.
    Також виконує міграції для нових стовпців у існуючих таблицях.

    Викликається один раз при старті додатку.
    Імпорт моделей має бути виконаний до виклику цієї функції,
    щоб SQLAlchemy знав про всі таблиці.
    """
    from sqlalchemy import text

    # Імпорт моделей тут гарантує, що вони зареєстровані в Base.metadata
    import models  # noqa: F401
    Base.metadata.create_all(bind=engine)

    # Міграція: додаємо стовпець role якщо ще не існує
    with engine.connect() as conn:
        try:
            conn.execute(text(
                "ALTER TABLE users ADD COLUMN role VARCHAR DEFAULT 'executor'"
            ))
            conn.commit()
        except Exception:
            pass  # стовпець вже існує — ігноруємо
        # Заповнюємо існуючі рядки де role є NULL
        conn.execute(text("UPDATE users SET role = 'executor' WHERE role IS NULL"))
        conn.commit()

    # Міграція: поле points для користувачів (бали досягнень)
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN points INTEGER DEFAULT 0"))
            conn.commit()
        except Exception:
            pass
        conn.execute(text("UPDATE users SET points = 0 WHERE points IS NULL"))
        conn.commit()

    # Міграція: поле completed_at для завдань
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN completed_at DATETIME"))
            conn.commit()
        except Exception:
            pass

    # Міграція: поле channel для правил сповіщень
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE notification_rules ADD COLUMN channel VARCHAR DEFAULT 'site'"))
            conn.commit()
        except Exception:
            pass
        conn.execute(text("UPDATE notification_rules SET channel = 'site' WHERE channel IS NULL"))
        conn.commit()

    # Міграція: поле phone для профілю користувача
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN phone VARCHAR(20)"))
            conn.commit()
        except Exception:
            pass

    # Міграція: поле timezone для збереження часового поясу користувача
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN timezone VARCHAR(50) DEFAULT 'UTC'"))
            conn.commit()
        except Exception:
            pass
        conn.execute(text("UPDATE users SET timezone = 'UTC' WHERE timezone IS NULL"))
        conn.commit()

    # Міграція: таблиця повідомлень у зверненнях до підтримки
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS support_messages (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id   INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                is_admin    BOOLEAN NOT NULL DEFAULT 0,
                sender_name VARCHAR(100) NOT NULL,
                text        TEXT NOT NULL,
                created_at  DATETIME
            )
        """))
        conn.commit()
