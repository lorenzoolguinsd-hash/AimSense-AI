"""Local JSON persistence for user profile, crosshair, and session history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from aimsense.games import cm360_to_sens, get_game, sens_to_cm360
from aimsense.renderer3d import CrosshairConfig
from aimsense.telemetry import RoundMetrics


if getattr(sys, "frozen", False):
    DEFAULT_DATA_DIR = Path(sys.executable).resolve().parent / "data"
else:
    DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROFILE_PATH = DEFAULT_DATA_DIR / "profile.json"


@dataclass
class UserProfile:
    game_id: str = "valorant"
    dpi: float = 800.0
    cm_per_360: float = 41.0  # ~0.398 Valorant @ 800 DPI
    game_cm360_map: Dict[str, float] = field(default_factory=dict)
    calibration_rounds: int = 7
    crosshair_color: List[int] = field(default_factory=lambda: [0, 255, 170])
    crosshair_length: int = 7
    crosshair_gap: int = 3
    crosshair_thickness: int = 2
    crosshair_dot: bool = True
    sessions: List[Dict[str, Any]] = field(default_factory=list)
    calibrations: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def current_game_sens(self) -> float:
        return cm360_to_sens(self.cm_per_360, self.dpi, self.game_id)

    def set_from_game_sens(self, sens: float) -> None:
        self.cm_per_360 = round(sens_to_cm360(sens, self.dpi, self.game_id), 2)
        self.game_cm360_map[self.game_id] = self.cm_per_360

    def switch_game(self, new_game_id: str) -> None:
        """Persist current game's cm/360 and switch to another game's saved cm/360."""
        self.game_cm360_map[self.game_id] = round(self.cm_per_360, 2)
        self.game_id = new_game_id
        if new_game_id in self.game_cm360_map:
            self.cm_per_360 = float(self.game_cm360_map[new_game_id])
        else:
            self.cm_per_360 = get_game(new_game_id).default_cm360
            self.game_cm360_map[new_game_id] = self.cm_per_360

    def to_crosshair(self) -> CrosshairConfig:
        col = tuple(self.crosshair_color[:3])
        return CrosshairConfig(
            color=(int(col[0]), int(col[1]), int(col[2])),
            length=int(self.crosshair_length),
            gap=int(self.crosshair_gap),
            thickness=int(self.crosshair_thickness),
            center_dot=bool(self.crosshair_dot),
            outline=True,
        )


def load_profile(path: Path = PROFILE_PATH) -> UserProfile:
    if not path.exists():
        return UserProfile()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        prof = UserProfile(
            game_id=data.get("game_id", "valorant"),
            dpi=float(data.get("dpi", 800.0)),
            cm_per_360=float(data.get("cm_per_360", 41.0)),
            game_cm360_map={k: float(v) for k, v in data.get("game_cm360_map", {}).items()},
            calibration_rounds=int(data.get("calibration_rounds", 7)),
            crosshair_color=list(data.get("crosshair_color", [0, 255, 170])),
            crosshair_length=int(data.get("crosshair_length", 7)),
            crosshair_gap=int(data.get("crosshair_gap", 3)),
            crosshair_thickness=int(data.get("crosshair_thickness", 2)),
            crosshair_dot=bool(data.get("crosshair_dot", True)),
            sessions=list(data.get("sessions", [])),
            calibrations=list(data.get("calibrations", [])),
        )
        return prof
    except Exception:
        return UserProfile()


def save_profile(profile: UserProfile, path: Path = PROFILE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(profile), indent=2, ensure_ascii=False), encoding="utf-8")


def append_training_session(
    profile: UserProfile, metrics: RoundMetrics, path: Path = PROFILE_PATH
) -> None:
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "game_id": profile.game_id,
        "dpi": profile.dpi,
        "cm_per_360": round(metrics.cm_per_360, 2),
        "scenario_id": metrics.scenario_id,
        "score": metrics.composite_score,
        "accuracy_pct": metrics.accuracy_pct,
        "headshot_pct": metrics.headshot_pct,
        "avg_ttk_ms": metrics.avg_ttk_ms,
        "avg_reaction_ms": metrics.avg_reaction_ms,
        "overshoot_rate": metrics.overshoot_rate,
        "undershoot_rate": metrics.undershoot_rate,
        "path_efficiency": metrics.avg_path_efficiency,
        "jitter_index": metrics.jitter_index,
        "targets_hit": metrics.targets_hit,
    }
    profile.sessions.append(entry)
    profile.sessions = profile.sessions[-200:]
    save_profile(profile, path)


def append_calibration_record(
    profile: UserProfile,
    optimal_cm: float,
    baseline_cm: float,
    confidence_pct: float,
    best_score: float,
    path: Path = PROFILE_PATH,
) -> None:
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "game_id": profile.game_id,
        "dpi": profile.dpi,
        "baseline_cm_360": round(baseline_cm, 1),
        "optimal_cm_360": round(optimal_cm, 1),
        "optimal_game_sens": round(cm360_to_sens(optimal_cm, profile.dpi, profile.game_id), 4),
        "confidence_pct": confidence_pct,
        "best_score": best_score,
    }
    profile.calibrations.append(entry)
    profile.calibrations = profile.calibrations[-50:]
    save_profile(profile, path)
