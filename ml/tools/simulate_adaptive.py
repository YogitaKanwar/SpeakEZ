"""Simulate strong, weak and improving SpeakEZ users and save diagnostic plots."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

from ml.models.adaptive import (  # noqa: E402
    SKILLS,
    next_drill,
    question_count_for_mode,
    update_user_state,
)

SESSIONS = 20
MODE = "full_30"


def _score(profile: str, session_index: int, skill: str, difficulty: int, answer_index: int) -> float:
    """Deterministic scores make the improvement trend reproducible."""
    offset = ((session_index * 3 + answer_index * 5 + len(skill)) % 5) - 2
    if profile == "strong":
        base = 92.0
        difficulty_cost = 3.0
    elif profile == "weak":
        base = 38.0
        difficulty_cost = 3.0
    else:
        base = min(100.0, 60.0 + 3.0 * session_index)
        difficulty_cost = 2.5
    return min(100.0, max(0.0, base - difficulty_cost * (difficulty - 2) + offset))


def simulate() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for profile in ("strong", "weak", "improving"):
        state: dict[str, object] = {
            "elo_ratings": {skill: 1000.0 for skill in SKILLS},
            "webcam_enabled": True,
            "relevance_available": True,
        }
        for session in range(SESSIONS):
            question_count = question_count_for_mode(MODE)
            session_difficulties: list[int] = []
            for answer_index in range(question_count):
                state["random_seed"] = f"{profile}-{session}-{answer_index}"
                decision = next_drill(state, MODE)
                skill = decision["next_skill"]
                difficulty = int(decision["difficulty"])
                session_difficulties.append(difficulty)
                actual = _score(profile, session, skill, difficulty, answer_index)
                state = update_user_state(
                    state, {skill: actual}, difficulty, webcam_enabled=True,
                )
            ratings = state["elo_ratings"]
            row: dict[str, object] = {
                "profile": profile,
                "session": session + 1,
                "difficulty_mean": sum(session_difficulties) / question_count,
                "difficulty_min": min(session_difficulties),
                "difficulty_max": max(session_difficulties),
            }
            row.update({f"elo_{skill}": ratings[skill] for skill in SKILLS})
            rows.append(row)
    return rows


def save_outputs(rows: list[dict[str, object]], output_dir: Path | None = None) -> tuple[Path, Path, Path]:
    out = output_dir or ROOT / "results"
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "adaptive_simulation.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    rating_path = out / "adaptive_ratings_over_time.png"
    fig, axes = plt.subplots(1, 3, figsize=(16, 5), sharey=True)
    for axis, profile in zip(axes, ("strong", "weak", "improving")):
        part = [row for row in rows if row["profile"] == profile]
        for skill in SKILLS:
            axis.plot([row["session"] for row in part], [row[f"elo_{skill}"] for row in part], label=skill)
        axis.set_title(f"{profile.title()} user")
        axis.set_xlabel("Session")
        axis.grid(alpha=0.25)
    axes[0].set_ylabel("Elo rating")
    axes[-1].legend(loc="best", fontsize=8)
    fig.suptitle("Adaptive skill ratings over 20 sessions")
    fig.tight_layout()
    fig.savefig(rating_path, dpi=150)
    plt.close(fig)

    difficulty_path = out / "adaptive_difficulty_over_time.png"
    fig, axes = plt.subplots(1, 3, figsize=(16, 4), sharey=True)
    for axis, profile in zip(axes, ("strong", "weak", "improving")):
        part = [row for row in rows if row["profile"] == profile]
        axis.plot([row["session"] for row in part], [row["difficulty_mean"] for row in part], marker="o")
        axis.set_title(f"{profile.title()} user")
        axis.set_xlabel("Session")
        axis.set_ylim(0.8, 5.2)
        axis.set_yticks(range(1, 6))
        axis.grid(alpha=0.25)
    axes[0].set_ylabel("Mean question difficulty (1–5)")
    fig.suptitle("Chosen difficulty over 20 sessions")
    fig.tight_layout()
    fig.savefig(difficulty_path, dpi=150)
    plt.close(fig)
    return csv_path, rating_path, difficulty_path


def main() -> None:
    rows = simulate()
    paths = save_outputs(rows)
    for profile in ("strong", "weak", "improving"):
        part = [row for row in rows if row["profile"] == profile]
        print(
            f"{profile}: difficulty {part[0]['difficulty_mean']:.2f} -> "
            f"{part[-1]['difficulty_mean']:.2f}; "
            f"fluency Elo {part[0]['elo_fluency']:.1f} -> {part[-1]['elo_fluency']:.1f}"
        )
    improving = [row for row in rows if row["profile"] == "improving"]
    print("improving difficulty by session:", ", ".join(
        f"{row['difficulty_mean']:.2f}" for row in improving
    ))
    weak = [row for row in rows if row["profile"] == "weak"]
    strong = [row for row in rows if row["profile"] == "strong"]
    print("difficulty bounds:",
          f"weak minimum={min(row['difficulty_min'] for row in weak)} (>= 1);",
          f"strong maximum={max(row['difficulty_max'] for row in strong)} (<= 5)")
    print("Saved:", *(str(path) for path in paths), sep="\n")


if __name__ == "__main__":
    main()
