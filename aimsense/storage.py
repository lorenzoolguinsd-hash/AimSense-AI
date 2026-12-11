"""Local JSON persistence for user profile, crosshair, and session history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import csv
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from aimsense.games import GAMES, cm360_to_sens, compute_edpi, format_sens, get_game, sens_to_cm360
from aimsense.renderer3d import CrosshairConfig
from aimsense.telemetry import RoundMetrics

if TYPE_CHECKING:
    from aimsense.optimizer import CalibrationResult


def _resolve_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return base / "AimSenseLab"
    return Path.home() / ".local" / "share" / "AimSenseLab"


def _legacy_profile_candidates() -> List[Path]:
    cands: List[Path] = []
    if getattr(sys, "frozen", False):
        cands.append(Path(sys.executable).resolve().parent / "data" / "profile.json")
    cands.append(Path(__file__).resolve().parent.parent / "data" / "profile.json")
    return cands


DEFAULT_DATA_DIR = _resolve_data_dir()
PROFILE_PATH = DEFAULT_DATA_DIR / "profile.json"


@dataclass
class UserProfile:
    game_id: str = "valorant"
    dpi: float = 800.0
    cm_per_360: float = 41.0  # ~0.398 Valorant @ 800 DPI
    y_axis_ratio: float = 1.0  # Y/X ratio (1.0 = equal X and Y)
    ads_multiplier_pct: float = 49.0  # Targeting / ADS multiplier (%)
    scope_multiplier_pct: float = 49.0  # Scope multiplier (%)
    game_cm360_map: Dict[str, float] = field(default_factory=dict)
    calibration_rounds: int = 7
    crosshair_color: List[int] = field(default_factory=lambda: [0, 255, 170])
    crosshair_length: int = 7
    crosshair_gap: int = 3
    crosshair_thickness: int = 2
    crosshair_dot: bool = True
    fullscreen: bool = False
    resolution: str = "auto"  # "auto" | "1280x720" | "1366x768" | "1600x900" | "1920x1080" | "2560x1440"
    sound_enabled: bool = True
    sessions: List[Dict[str, Any]] = field(default_factory=list)
    calibrations: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def current_game_sens(self) -> float:
        return cm360_to_sens(self.cm_per_360, self.dpi, self.game_id)

    @property
    def current_y_sens(self) -> float:
        return self.current_game_sens * self.y_axis_ratio

    @property
    def effective_ads_cm360(self) -> float:
        mult = max(0.05, min(2.0, self.ads_multiplier_pct / 100.0))
        return self.cm_per_360 / mult

    @property
    def effective_scope_cm360(self) -> float:
        mult = max(0.05, min(2.0, self.scope_multiplier_pct / 100.0))
        return self.cm_per_360 / mult

    def set_from_game_sens(self, sens: float) -> None:
        self.cm_per_360 = round(sens_to_cm360(sens, self.dpi, self.game_id), 2)
        self.game_cm360_map[self.game_id] = self.cm_per_360

    def set_fortnite_four(
        self,
        x_pct: float,
        y_pct: float,
        targeting_pct: float,
        scope_pct: float,
    ) -> None:
        """Apply all 4 Fortnite mouse sensitivity sliders (X%, Y%, Objetivo%, Mira%)."""
        if x_pct <= 0 or y_pct <= 0 or targeting_pct <= 0 or scope_pct <= 0:
            raise ValueError("Los 4 porcentajes de sensibilidad deben ser mayores a 0.")
        self.cm_per_360 = round(sens_to_cm360(x_pct, self.dpi, "fortnite"), 2)
        self.game_cm360_map["fortnite"] = self.cm_per_360
        self.y_axis_ratio = round(max(0.2, min(3.0, y_pct / x_pct)), 4)
        self.ads_multiplier_pct = round(max(5.0, min(200.0, targeting_pct)), 1)
        self.scope_multiplier_pct = round(max(5.0, min(200.0, scope_pct)), 1)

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


def load_profile(path: Optional[Path] = None) -> UserProfile:
    target = PROFILE_PATH if path is None else path
    if not target.exists():
        # Migrate legacy profile from executable/repo ./data/profile.json if available
        if path is None:
            for legacy in _legacy_profile_candidates():
                if legacy.exists():
                    try:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(legacy.read_text(encoding="utf-8"), encoding="utf-8")
                        break
                    except Exception:
                        pass
        if not target.exists():
            return UserProfile()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        prof = UserProfile(
            game_id=data.get("game_id", "valorant"),
            dpi=float(data.get("dpi", 800.0)),
            cm_per_360=float(data.get("cm_per_360", 41.0)),
            y_axis_ratio=float(data.get("y_axis_ratio", 1.0)),
            ads_multiplier_pct=float(data.get("ads_multiplier_pct", 49.0)),
            scope_multiplier_pct=float(data.get("scope_multiplier_pct", 49.0)),
            game_cm360_map={k: float(v) for k, v in data.get("game_cm360_map", {}).items()},
            calibration_rounds=int(data.get("calibration_rounds", 7)),
            crosshair_color=list(data.get("crosshair_color", [0, 255, 170])),
            crosshair_length=int(data.get("crosshair_length", 7)),
            crosshair_gap=int(data.get("crosshair_gap", 3)),
            crosshair_thickness=int(data.get("crosshair_thickness", 2)),
            crosshair_dot=bool(data.get("crosshair_dot", True)),
            fullscreen=bool(data.get("fullscreen", False)),
            resolution=str(data.get("resolution", "auto")),
            sound_enabled=bool(data.get("sound_enabled", True)),
            sessions=list(data.get("sessions", [])),
            calibrations=list(data.get("calibrations", [])),
        )
        return prof
    except Exception:
        return UserProfile()


def save_profile(profile: UserProfile, path: Optional[Path] = None) -> None:
    target = PROFILE_PATH if path is None else path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(asdict(profile), indent=2, ensure_ascii=False), encoding="utf-8")


def append_training_session(
    profile: UserProfile, metrics: RoundMetrics, path: Optional[Path] = None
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
    path: Optional[Path] = None,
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


def export_calibration_report_txt(
    result: "CalibrationResult",
    profile: UserProfile,
    output_path: Optional[Path] = None,
) -> Path:
    """Export complete calibration results, round breakdown, and AI advice to a .txt file."""
    now = datetime.now()
    if output_path is None:
        downloads = Path.home() / "Downloads"
        target_dir = downloads if downloads.is_dir() else (DEFAULT_DATA_DIR / "reportes")
        target_dir.mkdir(parents=True, exist_ok=True)
        fname = f"AimSense_AI_{profile.game_id}_{now.strftime('%Y%m%d_%H%M%S')}.txt"
        output_path = target_dir / fname
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)

    gspec = get_game(profile.game_id)
    opt_sens = cm360_to_sens(result.optimal_cm_360, profile.dpi, profile.game_id)
    base_sens = cm360_to_sens(result.baseline_cm_360, profile.dpi, profile.game_id)

    lines: List[str] = [
        "======================================================================",
        "               AIMSENSE AI - REPORTE DE CALIBRACION                   ",
        "======================================================================",
        f"Fecha y hora        : {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Juego               : {gspec.name} (FOV {gspec.default_hfov} deg)",
        f"DPI del mouse       : {int(profile.dpi)} DPI",
        f"Sensibilidad base   : {format_sens(base_sens, profile.game_id)} ({result.baseline_cm_360:.1f} cm/360)",
        "",
        "--- SENSIBILIDAD OPTIMA RECOMENDADA POR IA ---------------------------",
        f"Distancia fisica    : {result.optimal_cm_360:.1f} cm/360",
        f"Sensibilidad {gspec.name:<15}: {format_sens(opt_sens, profile.game_id)} (eDPI: {compute_edpi(opt_sens, profile.dpi):.0f})",
        f"Confianza del modelo: {result.confidence_pct:.1f}%",
        f"Mejor score medido  : {result.best_observed_score:.1f}/100 ({result.best_observed_cm_360:.1f} cm/360)",
    ]

    if profile.game_id == "fortnite":
        rec_y = opt_sens * result.recommended_y_ratio
        lines.extend(
            [
                "",
                "--- VALORES EXACTOS PARA FORTNITE ------------------------------------",
                f"  * Sensibilidad del eje X    : {opt_sens:.1f}%",
                f"  * Sensibilidad del eje Y    : {rec_y:.1f}% (relacion Y/X = {result.recommended_y_ratio:.2f})",
                f"  * Sensibilidad de objetivo  : {result.recommended_ads_pct:.1f}% (ADS)",
                f"  * Sensibilidad de la mira   : {result.recommended_scope_pct:.1f}% (Scope)",
            ]
        )

    lines.extend(["", "--- EQUIVALENCIAS EN OTROS JUEGOS (MISMO cm/360) ---------------------"])
    for gid, g in GAMES.items():
        eq = cm360_to_sens(result.optimal_cm_360, profile.dpi, gid)
        lines.append(f"  - {g.name:<20}: {format_sens(eq, gid)}")

    lines.extend(["", "--- DIAGNOSTICO BIOMECANICO DEL ASISTENTE IA -----------------------"])
    for d in result.diagnosis_lines:
        lines.append(f"  * {d}")

    lines.extend(["", "--- PLAN DE MEJORA Y RECOMENDACIONES ---------------------------------"])
    for tip in result.training_tips:
        lines.append(f"  -> {tip}")

    lines.extend(
        [
            "",
            "--- DETALLE RONDA POR RONDA ------------------------------------------",
            "Ronda | Escenario       | Modo    | cm/360 | Score | Prec% | HS%  | TTK/Err | Overshoot | Undershoot | Ef.Trazo | Jitter",
            "------+-----------------+---------+--------+-------+-------+------+---------+-----------+------------+----------+-------",
        ]
    )
    for o in result.observations:
        lines.append(
            f"{o.round_index:>5} | {o.scenario_id:<15} | {o.aim_mode:<7} | {o.cm_per_360:>6.1f} | "
            f"{o.score:>5.1f} | {o.accuracy_pct:>5.1f} | {o.headshot_pct:>4.0f} | "
            f"{o.avg_ttk_ms:>6.0f}ms | {o.overshoot_rate*100:>8.0f}% | "
            f"{o.undershoot_rate*100:>9.0f}% | {o.path_efficiency*100:>7.0f}% | {o.jitter_index:>6.2f}"
        )

    lines.extend(
        [
            "",
            "--- CURVA BAYESIANA (RENDIMIENTO ESTIMADO VS cm/360) -----------------",
        ]
    )
    step = max(1, len(result.curve_cm) // 16)
    for i in range(0, len(result.curve_cm), step):
        cm_v = result.curve_cm[i]
        m_v = result.curve_mean[i]
        s_v = result.curve_std[i]
        bar = "#" * max(1, min(30, int(round(m_v / 3.3))))
        lines.append(f"  {cm_v:>5.1f} cm/360 : {m_v:>5.1f} +/- {s_v:>4.1f} | {bar}")

    lines.append("======================================================================")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def compute_multiday_summary(profile: UserProfile) -> Dict[str, Any]:
    """Compute multi-day progression KPIs across saved training/calibration sessions."""
    sessions = profile.sessions
    if not sessions:
        return {
            "total_sessions": 0,
            "active_days": 0,
            "best_score": 0.0,
            "first_day_avg": 0.0,
            "latest_day_avg": 0.0,
            "delta_vs_day1": 0.0,
            "avg_accuracy": 0.0,
            "avg_ttk_ms": 0.0,
            "avg_overshoot_pct": 0.0,
            "avg_undershoot_pct": 0.0,
        }

    by_day: Dict[str, List[float]] = {}
    for s in sessions:
        day = str(s.get("timestamp", ""))[:10] or "unknown"
        by_day.setdefault(day, []).append(float(s.get("score", 0.0)))

    ordered_days = sorted(by_day.keys())
    first_scores = by_day[ordered_days[0]]
    latest_scores = by_day[ordered_days[-1]]
    first_avg = sum(first_scores) / len(first_scores)
    latest_avg = sum(latest_scores) / len(latest_scores)

    n = len(sessions)
    return {
        "total_sessions": n,
        "active_days": len(ordered_days),
        "best_score": round(max(float(s.get("score", 0.0)) for s in sessions), 1),
        "first_day_avg": round(first_avg, 1),
        "latest_day_avg": round(latest_avg, 1),
        "delta_vs_day1": round(latest_avg - first_avg, 1),
        "avg_accuracy": round(sum(float(s.get("accuracy_pct", 0.0)) for s in sessions) / n, 1),
        "avg_ttk_ms": round(sum(float(s.get("avg_ttk_ms", 0.0)) for s in sessions) / n, 0),
        "avg_overshoot_pct": round(sum(float(s.get("overshoot_rate", 0.0)) for s in sessions) / n * 100.0, 0),
        "avg_undershoot_pct": round(sum(float(s.get("undershoot_rate", 0.0)) for s in sessions) / n * 100.0, 0),
    }


def export_sessions_csv(
    profile: UserProfile,
    output_path: Optional[Path] = None,
) -> Path:
    """Export all recorded sessions to a UTF-8-SIG CSV ready for Excel/Google Sheets."""
    now = datetime.now()
    if output_path is None:
        downloads = Path.home() / "Downloads"
        target_dir = downloads if downloads.is_dir() else (DEFAULT_DATA_DIR / "reportes")
        target_dir.mkdir(parents=True, exist_ok=True)
        output_path = target_dir / f"AimSense_Lab_Historial_{now.strftime('%Y%m%d_%H%M%S')}.csv"
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)

    fields = [
        "timestamp",
        "game_id",
        "dpi",
        "cm_per_360",
        "scenario_id",
        "score",
        "accuracy_pct",
        "headshot_pct",
        "avg_ttk_ms",
        "avg_reaction_ms",
        "overshoot_rate",
        "undershoot_rate",
        "path_efficiency",
        "jitter_index",
        "targets_hit",
    ]
    with output_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for s in profile.sessions:
            writer.writerow({k: s.get(k, "") for k in fields})
    return output_path
