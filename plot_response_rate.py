# Графік зміни response_rate та впливу на адаптивний алгоритм
# Запуск: python plot_response_rate.py

import matplotlib
matplotlib.use("MacOSX")  # для macOS без display

import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import numpy as np

from scheduler.adaptive import (
    compute_responsiveness_factor,
    compute_adaptive_interval,
    compute_urgency_score,
)
import models

# ── Параметри симуляції ────────────────────────────────────────────
# Моделюємо 10 сповіщень, де користувач поступово перестає реагувати,
# а потім знову починає

EVENTS = [
    # (подія, прочитано?, response_rate після перерахунку)
    ("Сповіщення 1",  True,  1.00),
    ("Сповіщення 2",  True,  1.00),
    ("Сповіщення 3",  True,  1.00),
    ("Сповіщення 4",  False, 0.75),  # перший пропуск
    ("Сповіщення 5",  False, 0.60),
    ("Сповіщення 6",  False, 0.50),
    ("Сповіщення 7",  False, 0.40),
    ("Сповіщення 8",  False, 0.20),  # мінімум реакції
    ("Сповіщення 9",  True,  0.33),  # починає реагувати
    ("Сповіщення 10", True,  0.50),  # відновлення
]

labels       = [e[0] for e in EVENTS]
read_flags   = [e[1] for e in EVENTS]
rates        = [e[2] for e in EVENTS]
x            = np.arange(len(EVENTS))

# Обчислюємо похідні значення для кожного кроку
hours_left   = 20.0  # фіксований час до дедлайну для наочності
priority     = models.TaskPriority.CRITICAL
strategy     = models.NotificationStrategy.ADAPTIVE

responsiveness = [compute_responsiveness_factor(r) for r in rates]
intervals      = [
    compute_adaptive_interval(hours_left, priority, r, strategy)
    for r in rates
]

# ── Побудова графіків ──────────────────────────────────────────────
fig = plt.figure(figsize=(14, 10))
fig.patch.set_facecolor("#0f172a")

gs = gridspec.GridSpec(3, 1, figure=fig, hspace=0.55)

COLORS = {
    "bg":       "#0f172a",
    "panel":    "#1e293b",
    "grid":     "#334155",
    "text":     "#e2e8f0",
    "muted":    "#94a3b8",
    "blue":     "#60a5fa",
    "green":    "#34d399",
    "orange":   "#fb923c",
    "red":      "#f87171",
    "purple":   "#a78bfa",
    "read":     "#34d399",
    "unread":   "#f87171",
}

def style_ax(ax, title):
    """Застосовує єдиний темний стиль до осі."""
    ax.set_facecolor(COLORS["panel"])
    ax.set_title(title, color=COLORS["text"], fontsize=11, fontweight="bold", pad=10)
    ax.tick_params(colors=COLORS["muted"], labelsize=8)
    ax.spines[:].set_color(COLORS["grid"])
    ax.grid(axis="y", color=COLORS["grid"], linewidth=0.5, linestyle="--")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=30, ha="right", color=COLORS["muted"], fontsize=8)

# ── Графік 1: response_rate ────────────────────────────────────────
ax1 = fig.add_subplot(gs[0])
style_ax(ax1, "1. Response Rate — коефіцієнт реакції користувача")

ax1.fill_between(x, rates, alpha=0.15, color=COLORS["blue"])
ax1.plot(x, rates, color=COLORS["blue"], linewidth=2.5, zorder=3)

# Маркери: зелений = прочитав, червоний = ігнорував
for i, (rate, read) in enumerate(zip(rates, read_flags)):
    color = COLORS["read"] if read else COLORS["unread"]
    ax1.scatter(i, rate, color=color, s=90, zorder=5, edgecolors="white", linewidth=0.8)

# Підписи значень
for i, rate in enumerate(rates):
    ax1.annotate(f"{rate:.2f}", (i, rate),
                 textcoords="offset points", xytext=(0, 10),
                 ha="center", fontsize=7.5, color=COLORS["text"])

# Зони
ax1.axhspan(0.7, 1.0,  alpha=0.06, color=COLORS["green"],  label="Висока реакція (≥70%)")
ax1.axhspan(0.3, 0.7,  alpha=0.06, color=COLORS["orange"], label="Середня реакція")
ax1.axhspan(0.0, 0.3,  alpha=0.06, color=COLORS["red"],    label="Низька реакція (<30%)")

ax1.set_ylim(0, 1.15)
ax1.set_ylabel("response_rate", color=COLORS["muted"], fontsize=9)
ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))

# Легенда подій
from matplotlib.lines import Line2D
legend_elements = [
    Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["read"],
           markersize=8, label="Прочитано"),
    Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["unread"],
           markersize=8, label="Не прочитано"),
]
ax1.legend(handles=legend_elements, loc="upper right",
           facecolor=COLORS["bg"], edgecolor=COLORS["grid"],
           labelcolor=COLORS["text"], fontsize=8)

# ── Графік 2: responsiveness_factor ───────────────────────────────
ax2 = fig.add_subplot(gs[1])
style_ax(ax2, "2. Responsiveness Factor — реакція алгоритму на поведінку")

bars = ax2.bar(x, responsiveness, color=[
    COLORS["green"] if r <= 1.0 else COLORS["red"]
    for r in responsiveness
], alpha=0.85, width=0.6, zorder=3)

ax2.axhline(1.0, color=COLORS["orange"], linewidth=1.5,
            linestyle="--", label="Норма (factor=1.0)", zorder=4)

for bar, val in zip(bars, responsiveness):
    ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.03,
             f"{val:.2f}", ha="center", va="bottom",
             fontsize=7.5, color=COLORS["text"])

ax2.set_ylim(0, 2.4)
ax2.set_ylabel("responsiveness_factor", color=COLORS["muted"], fontsize=9)
ax2.legend(facecolor=COLORS["bg"], edgecolor=COLORS["grid"],
           labelcolor=COLORS["text"], fontsize=8)

# ── Графік 3: інтервал між сповіщеннями ──────────────────────────
ax3 = fig.add_subplot(gs[2])
style_ax(ax3, "3. Рекомендований інтервал між сповіщеннями (год)")

ax3.fill_between(x, intervals, alpha=0.15, color=COLORS["purple"])
ax3.plot(x, intervals, color=COLORS["purple"], linewidth=2.5, marker="D",
         markersize=6, markerfacecolor=COLORS["purple"],
         markeredgecolor="white", markeredgewidth=0.8, zorder=3)

for i, iv in enumerate(intervals):
    ax3.annotate(f"{iv:.1f}г", (i, iv),
                 textcoords="offset points", xytext=(0, 8),
                 ha="center", fontsize=7.5, color=COLORS["text"])

ax3.set_ylabel("інтервал (год)", color=COLORS["muted"], fontsize=9)
ax3.set_ylim(0, max(intervals) * 1.3)

# Стрілка: де алгоритм зменшив інтервал
ax3.annotate("алгоритм\nескалує ↓",
             xy=(7, intervals[7]), xytext=(5.5, intervals[7] + 1.5),
             arrowprops=dict(arrowstyle="->", color=COLORS["red"], lw=1.5),
             color=COLORS["red"], fontsize=8, fontweight="bold")

ax3.annotate("відновлення ↑",
             xy=(9, intervals[9]), xytext=(7.8, intervals[9] + 1.5),
             arrowprops=dict(arrowstyle="->", color=COLORS["green"], lw=1.5),
             color=COLORS["green"], fontsize=8, fontweight="bold")

# ── Загальний заголовок ────────────────────────────────────────────
fig.suptitle(
    "Адаптивний алгоритм сповіщень — вплив response_rate на частоту сповіщень\n"
    f"(пріоритет: CRITICAL | стратегія: ADAPTIVE | год до дедлайну: {hours_left})",
    color=COLORS["text"], fontsize=12, fontweight="bold", y=0.98,
)

plt.savefig("response_rate_plot.png", dpi=150, bbox_inches="tight",
            facecolor=COLORS["bg"])
print("✅ Графік збережено: response_rate_plot.png")
plt.show()
