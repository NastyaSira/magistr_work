# Скрипт наповнення бази даних тестовими даними
# Запускається один раз: python seed.py

import requests
from datetime import datetime, timedelta

BASE = "http://127.0.0.1:8000/api"


def post(path, body):
    """Надсилає POST-запит і повертає результат або виводить помилку."""
    r = requests.post(f"{BASE}{path}", json=body)
    if r.ok:
        return r.json()
    print(f"  ПОМИЛКА {path}: {r.text}")
    return None


def patch(path, body):
    """Надсилає PATCH-запит."""
    r = requests.patch(f"{BASE}{path}", json=body)
    if r.ok:
        return r.json()
    print(f"  ПОМИЛКА {path}: {r.text}")
    return None


# ── 1. Оновлюємо профіль ───────────────────────────────────────────
print("👤 Оновлюємо профіль...")
r = requests.patch(f"{BASE}/profile", json={"name": "Анастасія", "email": "anastasia@example.com"})
if r.ok:
    p = r.json()
    print(f"  ✅ Профіль: {p['name']} ({p['email']})")
else:
    print(f"  ⚠️  Профіль: {r.text}")

# ── 2. Додаємо друзів до лідерборду ──────────────────────────────
print("\n🏆 Додаємо друзів до лідерборду...")

friends_data = [
    {"name": "Олексій К.",  "avatar_url": "🦁", "points": 42},
    {"name": "Марія П.",    "avatar_url": "🦋", "points": 35},
    {"name": "Дмитро В.",   "avatar_url": "🐉", "points": 28},
    {"name": "Олена Б.",    "avatar_url": "🌸", "points": 15},
]

for f in friends_data:
    result = post("/friends", f)
    if result:
        print(f"  ✅ {result['name']} — {result['points']} пт ({result['avatar_url']})")

# ── 3. Створюємо завдання ──────────────────────────────────────────
print("\n📋 Створюємо завдання...")

now = datetime.utcnow()

tasks_data = [
    {
        "title":       "Написати огляд літератури",
        "description": "Підготувати розділ 1.1 магістерської роботи — аналіз існуючих рішень",
        "deadline":    (now + timedelta(days=14)).isoformat(),
        "priority":    "medium",
        "strategy":    "розумна",
    },
    {
        "title":       "Реалізувати модуль планувальника",
        "description": "Розробити APScheduler-інтеграцію з адаптивним алгоритмом",
        "deadline":    (now + timedelta(days=3)).isoformat(),
        "priority":    "high",
        "strategy":    "наростаючи",
    },
    {
        "title":       "Здати чорновик дипломної роботи",
        "description": "Передати чорновик науковому керівнику для перевірки",
        "deadline":    (now + timedelta(hours=20)).isoformat(),
        "priority":    "critical",
        "strategy":    "розумна",
    },
    {
        "title":       "Налаштувати CI/CD pipeline",
        "description": "GitHub Actions: автозапуск тестів при push у main",
        "deadline":    (now + timedelta(days=7)).isoformat(),
        "priority":    "medium",
        "strategy":    "рівномірно",
    },
    {
        "title":       "Провести тестування API",
        "description": "Написати тести для всіх ендпоінтів системи",
        "deadline":    (now + timedelta(days=2)).isoformat(),
        "priority":    "high",
        "strategy":    "наростаючи",
    },
    {
        "title":       "Оновити документацію API",
        "description": "Додати опис до всіх ендпоінтів у Swagger",
        "deadline":    (now + timedelta(hours=1)).isoformat(),
        "priority":    "low",
        "strategy":    "рівномірно",
    },
]

tasks = []
for t in tasks_data:
    result = post("/tasks", t)
    if result:
        tasks.append(result)
        print(f"  ✅ [{result['priority']:>8}] {result['title'][:45]} (id={result['id']})")

# ── 4. Змінюємо статуси деяких завдань ────────────────────────────
print("\n🔄 Оновлюємо статуси...")

if len(tasks) >= 5:
    r = patch(f"/tasks/{tasks[2]['id']}", {"status": "in_progress"})
    if r: print(f"  ✅ '{r['title'][:40]}' → in_progress")

    r = patch(f"/tasks/{tasks[4]['id']}", {"status": "in_progress"})
    if r: print(f"  ✅ '{r['title'][:40]}' → in_progress")

# ── 5. Перевірка статистики ────────────────────────────────────────
print("\n📊 Перевіряємо статистику...")
r = requests.get(f"{BASE}/stats")
s = r.json()
print(f"  Всього завдань:    {s['total_tasks']}")
print(f"  Очікують:          {s['pending_tasks']}")
print(f"  Виконуються:       {s['in_progress_tasks']}")
print(f"  Виконано:          {s['completed_tasks']}")
print(f"  Прострочено:       {s['overdue_tasks']}")
print(f"  Сповіщень:         {s['total_notifications']}")
print(f"  Друзів:            {s['total_friends']}")

# ── 6. Перевірка стану алгоритму ───────────────────────────────────
print("\n🤖 Стан адаптивного алгоритму для завдань:")
for task in tasks:
    r = requests.get(f"{BASE}/tasks/{task['id']}/algorithm-state")
    if r.ok:
        st = r.json()
        print(
            f"  [{task['id']}] {task['title'][:35]:<35} | "
            f"urgency={st['urgency_score']:>4} | "
            f"interval={st['recommended_interval_hours']:>6.2f}h | "
            f"→ {st['notification_type']}"
        )

print("\n✅ Тестові дані додано. Відкрийте http://127.0.0.1:8000")
