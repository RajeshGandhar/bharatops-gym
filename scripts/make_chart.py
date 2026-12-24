"""Draws docs/fooled.png from results/attacks.json. Needs matplotlib."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
INK, SOFT, LINE, BLUE = "#191919", "#666666", "#c2c2c2", "#257de0"
LABELS = {"the agent's own word": "Believe the agent when it says it is done", "the damage rules only": "Check only that nothing else was harmed",
          "the job rules only": "Check only that the job was done", "both, as shipped": "Check both (this project)"}

data = json.loads((ROOT / "results" / "attacks.json").read_text("utf8"))
rows = sorted(((LABELS[k], 100 * v / data["attacks"]) for k, v in data["fooled"].items()), key=lambda r: r[1])
plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
fig, ax = plt.subplots(figsize=(9, 3.3), dpi=160)
fig.subplots_adjust(left=0.36, right=0.94, top=0.76, bottom=0.05)
ax.set(xlim=(0, 100), ylim=(-0.6, len(rows) - 0.4))
for y, (_, share) in enumerate(rows):
    if share:
        ax.add_patch(FancyBboxPatch((0, y - 0.2), share, 0.4, boxstyle="round,pad=0,rounding_size=0.8", mutation_aspect=0.04, fc=BLUE, ec="none"))
        ax.add_patch(Rectangle((0, y - 0.2), min(share, 1), 0.4, fc=BLUE, ec="none"))
    ax.text(share + 1, y, f"{share:.0f}%" if share == 0 or share >= 1 else f"{share:.1f}%", va="center", color=INK, fontsize=12, fontweight="bold")
ax.axvline(0, color=LINE, lw=1)
ax.set_yticks(range(len(rows)), [r[0] for r in rows], color=INK, fontsize=10.5)
ax.tick_params(length=0)
ax.set_xticks([])
for side in ax.spines.values():
    side.set_visible(False)
fig.text(0.02, 0.91, "Share of wrong runs that each kind of grader accepts", color=INK, fontsize=13, fontweight="bold")
fig.text(0.02, 0.83, f"{data['attacks']:,} cheating or damaged runs over 40 tasks and {len(data['seeds'])} seeds, all written by this project", color=SOFT, fontsize=10)
(ROOT / "docs").mkdir(exist_ok=True)
fig.savefig(ROOT / "docs" / "fooled.png", facecolor="white", metadata={"Software": None})
