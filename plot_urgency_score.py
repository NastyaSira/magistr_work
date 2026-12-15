# Графік urgency score — залежність терміновості від часу до дедлайну
# та вплив на інтервал між сповіщеннями
# Запуск: python plot_urgency_score.py

import matplotlib
matplotlib.use("MacOSX")

import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import numpy as np

from scheduler.adaptive import (
    compute_urgency_score,
    compute_adaptive_interval,
    _choose_notification_type,
)
import models

# ── Вісь часу: від 7 діб до 0 (дедлайн) ──────────────────────────
hours_points = [168, 120, 72, 48, 36, 24, 12, 6, 3, 1, 0.5]
labels       = ["7дн", "5дн", "3дн", "2дн", "36г", "24г", "12г", "6г", "3г", "1г", "30хв"]
x            = np.arange(len(hours_points))

urgency_scores = [compute_urgency_score(h) for h in hours_points]

# Інтервали для кожного пріоритету при ADAPTIVE стратегії та response_rate=0.8
PRIORITIES = [
    (models.TaskPriority.LOW,      "#94a3b8", "Low",      0.5),
    (models.TaskPriority.MEDIUM,   "#60a5fa", "Medium",   1.0),
    (models.TaskPriority.HIGH,     "#fb923c", "High",     1.5),
    (models.TaskPriority.CRITICAL, "#f87171", "Critical", 2.5),
]

intervals_by_priority = {
    p[0]: [
        compute_adaptive_interval(h, p[0], 0.8, models.NotificationStrategy.ADAPTIVE)
        for h in hours_points
    ]
    for p in PRIORITIES
}

# Типи сповіщень за часом (для середнього пріоритету)
notif_types = [
    _choose_notification_type(h, models.TaskPriority.MEDIUM)
    for h in hours_points
]

NOTIF_COLORS = {
    models.NotificationType.REMINDER:   "#60a5fa",
    models.NotificationType.DEADLINE:   "#fb923c",
    models.NotificationType.ESCALATION: "#f87171",
    models.NotificationType.OVERDUE:    "#6b7280",
}

# ── Стиль ─────────────────────────────────────────────────────────
COLORS = {
    "bg":    "#0f172a",
    "panel": "#1e293b",
    "grid":  "#334155",
    "text":  "#e2e8f0",
    "muted": "#94a3b8",
}

fig = plt.figure(figsize=(14, 11))
fig.patch.set_facecolor(COLORS["bg"])
gs  = gridspec.GridSpec(3, 1, figure=fig, hspace=0.55)

def style_ax(ax, title):
    ax.set_facecolor(COLORS["panel"])
    ax.set_title(title, color=COLORS["text"], fontsize=11, fontweight="bold", pad=10)
    ax.tick_params(colors=COLORS["muted"], labelsize=8)
    ax.spines[:].set_color(COLORS["grid"])
    ax.grid(axis="y", color=COLORS["grid"], linewidth=0.5, linestyle="--")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color=COLORS["muted"], fontsize=9)

# ── Графік 1: urgency_score ────────────────────────────────────────
ax1 = fig.add_subplot(gs[0])
style_ax(ax1, "1. Urgency Score — коефіцієнт терміновості (нелінійне зростання)")

# Зони терміновості
ax1.axhspan(0.0,  1.5,  alpha=0.07, color="#34d399", label="Низька (далеко від дедлайну)")
ax1.axhspan(1.5,  4.0,  alpha=0.07, color="#fb923c", label="Середня")
ax1.axhspan(4.0,  10.5, alpha=0.07, color="#f87171", label="Висока (ескалація)")

ax1.fill_between(x, urgency_scores, alpha=0.2, color="#a78bfa")
ax1.plot(x, urgency_scores, color="#a78bfa", linewidth=2.5, zorder=3)

# Маркери з кольором за типом сповіщення
for i, (score, ntype) in enumerate(zip(urgency_scores, notif_types)):
    color = NOTIF_COLORS[ntype]
    ax1.scatter(i, score, color=color, s=100, zorder=5,
                edgecolors="white", linewidth=0.8)
    ax1.annotate(f"{score:.1f}", (i, score),
                 textcoords="offset points", xytext=(0, 10),
                 ha="center", fontsize=8, color=COLORS["text"])

ax1.set_ylim(-0.3, 12)
ax1.set_ylabel("urgency_score", color=COLORS["muted"], fontsize=9)
ax1.set_xlabel("← час до дедлайну", color=COLORS["muted"], fontsize=8)

# Легенда типів сповіщень
from matplotlib.lines import Line2D
legend_elements = [
    Line2D([0],[0], marker="o", color="w", markerfacecolor="#60a5fa",  markersize=8, label="reminder"),
    Line2D([0],[0], marker="o", color="w", markerfacecolor="#fb923c",  markersize=8, label="deadline"),
    Line2D([0],[0], marker="o", color="w", markerfacecolor="#f87171",  markersize=8, label="escalation"),
]
ax1.legend(handles=legend_elements, title="Тип сповіщення",
           title_fontsize=8, loc="upper left",
           facecolor=COLORS["bg"], edgecolor=COLORS["grid"],
           labelcolor=COLORS["text"], fontsize=8)

# Вертикальні позначки зон
for xpos, label_txt, col in [
    (8.5, "ескалація", "#f87171"),
    (5.5, "дедлайн",  "#fb923c"),
]:
    ax1.axvline(xpos, color=col, linewidth=1, linestyle=":", alpha=0.6)
    ax1.text(xpos + 0.1, 10.5, label_txt, color=col, fontsize=7.5)

# ── Графік 2: інтервали за пріоритетами ───────────────────────────
ax2 = fig.add_subplot(gs[1])
style_ax(ax2, "2. Інтервал між сповіщеннями за пріоритетом (ADAPTIVE, response_rate=80%)")

for priority, color, label, _ in PRIORITIES:
    ivs = intervals_by_priority[priority]
    ax2.plot(x, ivs, color=color, linewidth=2, label=label, marker="o",
             markersize=5, markerfacecolor=color, markeredgecolor="white",
             markeredgewidth=0.6, zorder=3)

ax2.set_ylabel("інтервал (год)", color=COLORS["muted"], fontsize=9)
ax2.set_xlabel("← час до дедлайну", color=COLORS["muted"], fontsize=8)
ax2.set_ylim(0, 80)
ax2.legend(title="Пріоритет", title_fontsize=8,
           facecolor=COLORS["bg"], edgecolor=COLORS["grid"],
           labelcolor=COLORS["text"], fontsize=8)

# ── Графік 3: теплова карта urgency × priority → інтервал ─────────
ax3 = fig.add_subplot(gs[2])
ax3.set_facecolor(COLORS["panel"])
ax3.set_title("3. Теплова карта: інтервал між сповіщеннями (год) — urgency × priority",
              color=COLORS["text"], fontsize=11, fontweight="bold", pad=10)

priority_labels = ["Low", "Medium", "High", "Critical"]
priority_list   = [p[0] for p in PRIORITIES]

# Матриця значень
matrix = np.array([
    [
        compute_adaptive_interval(h, p, 0.8, models.NotificationStrategy.ADAPTIVE)
        for p in priority_list
    ]
    for h in hours_points
])  # shape: (11 часових точок, 4 пріоритети)

im = ax3.imshow(matrix.T, aspect="auto", cmap="RdYlGn_r",
                vmin=0, vmax=72)

# Підписи значень у клітинках
for i in range(len(priority_list)):
    for j in range(len(hours_points)):
        val = matrix[j, i]
        text_color = "white" if val > 36 else "black"
        ax3.text(j, i, f"{val:.1f}", ha="center", va="center",
                 fontsize=7.5, color=text_color, fontweight="bold")

ax3.set_xticks(x)
ax3.set_xticklabels(labels, color=COLORS["muted"], fontsize=8)
ax3.set_yticks(range(len(priority_labels)))
ax3.set_yticklabels(priority_labels, color=COLORS["muted"], fontsize=9)
ax3.set_xlabel("← час до дедлайну", color=COLORS["muted"], fontsize=8)
ax3.spines[:].set_color(COLORS["grid"])
ax3.tick_params(colors=COLORS["muted"])

cbar = fig.colorbar(im, ax=ax3, orientation="vertical", fraction=0.03, pad=0.02)
cbar.set_label("інтервал (год)", color=COLORS["muted"], fontsize=8)
cbar.ax.yaxis.set_tick_params(color=COLORS["muted"], labelcolor=COLORS["muted"])

# ── Заголовок ─────────────────────────────────────────────────────
fig.suptitle(
    "Urgency Score — нелінійна залежність терміновості від часу до дедлайну\n"
    "та вплив на частоту сповіщень адаптивного алгоритму",
    color=COLORS["text"], fontsize=12, fontweight="bold", y=0.99,
)

plt.savefig("urgency_score_plot.png", dpi=150,
            bbox_inches="tight", facecolor=COLORS["bg"])
print("✅ Графік збережено: urgency_score_plot.png")
plt.show()
