"""Local Bayesian + Biomechanical AI Sensitivity Optimizer (100% offline, NumPy)."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import List, Optional, Tuple

import numpy as np

from aimsense.games import cm360_to_sens, format_sens, get_game
from aimsense.telemetry import RoundMetrics


def _norm_cdf(z: np.ndarray) -> np.ndarray:
    """Standard normal CDF using math.erf (no scipy dependency required)."""
    return 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))


def _norm_pdf(z: np.ndarray) -> np.ndarray:
    """Standard normal PDF."""
    return np.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


@dataclass
class RoundObservation:
    round_index: int
    cm_per_360: float
    scenario_id: str
    score: float
    accuracy_pct: float
    headshot_pct: float
    avg_ttk_ms: float
    avg_reaction_ms: float
    overshoot_rate: float
    undershoot_rate: float
    path_efficiency: float
    jitter_index: float
    aim_mode: str = "hipfire"
    avg_err_x_deg: float = 0.0
    avg_err_y_deg: float = 0.0
    y_overshoot_rate: float = 0.0


@dataclass
class CalibrationResult:
    optimal_cm_360: float
    baseline_cm_360: float
    confidence_pct: float
    best_observed_cm_360: float
    best_observed_score: float
    predicted_peak_score: float
    curve_cm: List[float]
    curve_mean: List[float]
    curve_std: List[float]
    observations: List[RoundObservation]
    diagnosis_lines: List[str]
    training_tips: List[str]
    recommended_y_ratio: float = 1.0
    recommended_ads_pct: float = 49.0
    recommended_scope_pct: float = 49.0


class SensitivityOptimizer:
    """Adaptive local optimizer combining 1D Gaussian Process BO with aim biomechanics."""

    def __init__(
        self,
        base_cm_360: float,
        total_rounds: int = 7,
        min_cm: Optional[float] = None,
        max_cm: Optional[float] = None,
        game_id: str = "valorant",
        y_axis_ratio: float = 1.0,
        ads_multiplier_pct: float = 49.0,
        scope_multiplier_pct: float = 49.0,
    ) -> None:
        self.game_id = game_id
        self.game_category = get_game(game_id).category
        self.base_cm_360 = float(np.clip(base_cm_360, 12.0, 95.0))
        self.y_axis_ratio = float(np.clip(y_axis_ratio, 0.25, 2.5))
        self.ads_multiplier_pct = float(np.clip(ads_multiplier_pct, 10.0, 150.0))
        self.scope_multiplier_pct = float(np.clip(scope_multiplier_pct, 10.0, 150.0))
        self.total_rounds = max(5, min(12, total_rounds))

        if self.game_category == "tracking_br":
            default_min = max(12.0, self.base_cm_360 * 0.48)
            default_max = min(72.0, self.base_cm_360 * 1.85)
        else:
            default_min = max(15.0, self.base_cm_360 * 0.52)
            default_max = min(92.0, self.base_cm_360 * 1.92)

        raw_min = min_cm if min_cm is not None else default_min
        raw_max = max_cm if max_cm is not None else default_max
        self.min_cm = round(float(raw_min), 1)
        self.max_cm = round(float(raw_max), 1)
        if self.max_cm - self.min_cm < 12.0:
            self.min_cm = round(max(12.0, self.base_cm_360 - 8.0), 1)
            self.max_cm = round(min(95.0, self.base_cm_360 + 14.0), 1)

        self.observations: List[RoundObservation] = []
        if self.game_category == "tracking_br":
            # Fast pure-hand rotation for BR/Tracking: Pure Tracking + Box-Fight + Wide + Scope
            self._scenario_schedule = [
                "close_box",
                "pure_track",
                "wide_flick",
                "scope_precision",
                "pure_track",
                "close_box",
                "strafe_peek",
                "pure_track",
                "scope_precision",
                "close_box",
                "wide_flick",
                "pure_track",
            ]
        else:
            # Rotation tailored for Tactical FPS (Valorant / CS2 / R6)
            self._scenario_schedule = [
                "micro_flick",
                "angle_hold",
                "micro_flick",
                "wide_flick",
                "strafe_peek",
                "micro_flick",
                "angle_hold",
                "strafe_peek",
                "wide_flick",
                "micro_flick",
                "angle_hold",
                "micro_flick",
            ]

    @property
    def current_round(self) -> int:
        return len(self.observations) + 1

    @property
    def is_complete(self) -> bool:
        return len(self.observations) >= self.total_rounds

    def next_scenario(self) -> str:
        idx = min(len(self.observations), len(self._scenario_schedule) - 1)
        return self._scenario_schedule[idx]

    def record_round(self, metrics: RoundMetrics) -> RoundObservation:
        obs = RoundObservation(
            round_index=len(self.observations) + 1,
            cm_per_360=metrics.cm_per_360,
            scenario_id=metrics.scenario_id,
            score=metrics.composite_score,
            accuracy_pct=metrics.accuracy_pct,
            headshot_pct=metrics.headshot_pct,
            avg_ttk_ms=metrics.avg_ttk_ms,
            avg_reaction_ms=metrics.avg_reaction_ms,
            overshoot_rate=metrics.overshoot_rate,
            undershoot_rate=metrics.undershoot_rate,
            path_efficiency=metrics.avg_path_efficiency,
            jitter_index=metrics.jitter_index,
            aim_mode=metrics.aim_mode,
            avg_err_x_deg=metrics.avg_err_x_deg,
            avg_err_y_deg=metrics.avg_err_y_deg,
            y_overshoot_rate=metrics.y_overshoot_rate,
        )
        self.observations.append(obs)
        return obs

    def _fit_gp(
        self, grid_x: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray, float, float]:
        """Fit a 1D RBF Gaussian Process over log(cm/360) -> composite_score."""
        xs = np.array([math.log(o.cm_per_360) for o in self.observations], dtype=np.float64)
        ys = np.array([o.score for o in self.observations], dtype=np.float64)

        y_mean = float(np.mean(ys))
        y_std = float(np.std(ys))
        if y_std < 2.5:
            y_std = 2.5
        y_norm = (ys - y_mean) / y_std

        # Length scale in log(cm/360): ~0.24 corresponds to roughly +/- 27% cm/360 smoothness
        length_scale = 0.24
        sigma_f2 = 1.0
        noise_var = 0.08

        diff_xx = xs[:, None] - xs[None, :]
        K = sigma_f2 * np.exp(-0.5 * (diff_xx / length_scale) ** 2)
        K += (noise_var + 1e-6) * np.eye(len(xs))

        diff_gx = grid_x[:, None] - xs[None, :]
        K_star = sigma_f2 * np.exp(-0.5 * (diff_gx / length_scale) ** 2)

        alpha = np.linalg.solve(K, y_norm)
        mu_norm = K_star @ alpha

        v = np.linalg.solve(K, K_star.T)
        var_norm = np.maximum(1e-5, sigma_f2 - np.sum(K_star.T * v, axis=0))
        std_norm = np.sqrt(var_norm)

        mu = mu_norm * y_std + y_mean
        std = std_norm * y_std
        return mu, std, y_mean, y_std

    def _biomechanical_bias(self) -> float:
        """
        Return directional bias in [-1, +1]:
        > 0 means player overshoots/jitters -> prefer SLOWER sens (higher cm/360).
        < 0 means player undershoots/is sluggish -> prefer FASTER sens (lower cm/360).
        """
        if not self.observations:
            return 0.0
        recent = self.observations[-3:]
        ov = sum(o.overshoot_rate for o in recent) / len(recent)
        un = sum(o.undershoot_rate for o in recent) / len(recent)
        jit = sum(o.jitter_index for o in recent) / len(recent)
        bias = (ov - un) * 1.4 + max(0.0, (jit - 1.2) * 0.22)
        return float(np.clip(bias, -1.0, 1.0))

    def suggest_next_cm360(self) -> Tuple[float, str]:
        """Suggest the next cm/360 sensitivity to test and a short Spanish rationale."""
        n = len(self.observations)
        if n == 0:
            return round(self.base_cm_360, 1), "Ronda 1: Evaluando tu sensibilidad base actual."

        if n == 1:
            o0 = self.observations[0]
            bias = o0.overshoot_rate - o0.undershoot_rate + max(0.0, (o0.jitter_index - 1.3) * 0.2)
            if bias >= 0.05:
                cand = min(self.max_cm, self.base_cm_360 * 1.28)
                reason = (
                    f"Detecté overshoot ({int(o0.overshoot_rate*100)}%) o jitter; "
                    "probando una sensibilidad más baja (más control)."
                )
            else:
                cand = max(self.min_cm, self.base_cm_360 * 0.78)
                reason = (
                    f"Detecté undershoot ({int(o0.undershoot_rate*100)}%) o margen de velocidad; "
                    "probando una sensibilidad más alta."
                )
            return round(cand, 1), reason

        if n == 2:
            c0 = self.observations[0].cm_per_360
            c1 = self.observations[1].cm_per_360
            # Test the opposite bracket from round 2
            if c1 > c0:
                cand = max(self.min_cm, self.base_cm_360 * 0.76)
                reason = "Explorando el extremo más rápido para acotar tu curva óptima."
            else:
                cand = min(self.max_cm, self.base_cm_360 * 1.30)
                reason = "Explorando el extremo más lento para acotar tu curva óptima."
            return round(cand, 1), reason

        # Fit Gaussian Process over log(cm/360)
        grid_x = np.linspace(math.log(self.min_cm), math.log(self.max_cm), 120)
        mu, std, _, _ = self._fit_gp(grid_x)

        # Final round: verification run at the predicted optimum
        if n == self.total_rounds - 1:
            best_idx = int(np.argmax(mu))
            cand_cm = float(math.exp(grid_x[best_idx]))
            return (
                round(cand_cm, 1),
                "Ronda final de verificación en el punto óptimo estimado por el modelo Bayesiano.",
            )

        # Expected Improvement (EI) acquisition with gentle biomechanical guidance
        best_y = max(o.score for o in self.observations)
        xi = 1.2  # exploration trade-off
        imp = mu - best_y - xi
        z = np.where(std > 1e-6, imp / std, 0.0)
        ei = np.where(std > 1e-6, imp * _norm_cdf(z) + std * _norm_pdf(z), 0.0)

        # Apply biomechanical prior multiplier around current best cm/360
        best_obs = max(self.observations, key=lambda o: o.score)
        bio_bias = self._biomechanical_bias()
        log_best = math.log(best_obs.cm_per_360)
        direction_weight = 1.0 + 0.18 * bio_bias * np.tanh((grid_x - log_best) / 0.18)
        ei_guided = ei * np.maximum(0.4, direction_weight)

        # Avoid re-testing almost identical cm/360 during exploration
        tested_x = np.array([math.log(o.cm_per_360) for o in self.observations])
        min_dist = np.min(np.abs(grid_x[:, None] - tested_x[None, :]), axis=1)
        ei_guided = np.where(min_dist > 0.04, ei_guided, ei_guided * 0.15)

        if float(np.max(ei_guided)) <= 1e-6:
            idx = int(np.argmax(mu + 0.4 * std))
        else:
            idx = int(np.argmax(ei_guided))

        cand_cm = float(math.exp(grid_x[idx]))
        if bio_bias > 0.15:
            hint = "priorizando estabilidad ante overshoot/jitter"
        elif bio_bias < -0.15:
            hint = "compensando undershoot para acelerar tus flicks"
        else:
            hint = "refinando el pico de la curva Bayesiana"
        return round(cand_cm, 1), f"Búsqueda Bayesiana (EI): {hint}."

    def finalize(self, game_id: str, dpi: float) -> CalibrationResult:
        """Compute optimal sensitivity, confidence, curve data, and AI coach diagnosis."""
        if not self.observations:
            raise ValueError("No hay rondas registradas para calcular la sensibilidad óptima.")

        grid_x = np.linspace(math.log(self.min_cm), math.log(self.max_cm), 120)
        mu, std, _, _ = self._fit_gp(grid_x)
        grid_cm = np.exp(grid_x)

        peak_idx = int(np.argmax(mu))
        gp_opt_cm = float(grid_cm[peak_idx])
        pred_peak_score = float(mu[peak_idx])

        best_obs = max(self.observations, key=lambda o: o.score)

        # Blend GP peak with best observed weighted by local neighborhood support
        # and apply a subtle biomechanical trim (max +/- 3%)
        top_sorted = sorted(self.observations, key=lambda o: o.score, reverse=True)[:2]
        avg_ov_top = sum(o.overshoot_rate for o in top_sorted) / len(top_sorted)
        avg_un_top = sum(o.undershoot_rate for o in top_sorted) / len(top_sorted)
        trim = np.clip((avg_ov_top - avg_un_top) * 0.06, -0.03, 0.03)

        optimal_cm = float(
            np.clip(
                (0.72 * gp_opt_cm + 0.28 * best_obs.cm_per_360) * (1.0 + trim),
                self.min_cm,
                self.max_cm,
            )
        )

        # Confidence calculation (0..99%)
        prior_std = max(3.5, float(np.std([o.score for o in self.observations])) + 2.0)
        local_std = float(std[peak_idx])
        uncertainty_reduction = max(0.0, min(1.0, 1.0 - local_std / (prior_std * 1.15)))
        coverage_factor = min(1.0, len(self.observations) / max(5.0, float(self.total_rounds)))
        confidence = round(float(np.clip((0.45 + 0.50 * uncertainty_reduction) * coverage_factor * 100.0, 35.0, 97.0)), 1)

        game_spec = get_game(game_id)
        opt_sens = cm360_to_sens(optimal_cm, dpi, game_id)
        base_sens = cm360_to_sens(self.base_cm_360, dpi, game_id)
        delta_pct = ((optimal_cm - self.base_cm_360) / self.base_cm_360) * 100.0

        # Build detailed Spanish diagnosis
        diagnosis: List[str] = []
        if abs(delta_pct) < 4.0:
            diagnosis.append(
                f"Tu sensibilidad actual ({format_sens(base_sens, game_id)} en {game_spec.name}) ya está muy cerca de tu zona óptima ({optimal_cm:.1f} cm/360)."
            )
        elif delta_pct > 0:
            diagnosis.append(
                f"Conviene BAJAR tu sensibilidad un {abs(delta_pct):.1f}% (de {self.base_cm_360:.1f} a {optimal_cm:.1f} cm/360 -> {format_sens(opt_sens, game_id)} en {game_spec.name} @ {int(dpi)} DPI)."
            )
        else:
            diagnosis.append(
                f"Conviene SUBIR tu sensibilidad un {abs(delta_pct):.1f}% (de {self.base_cm_360:.1f} a {optimal_cm:.1f} cm/360 -> {format_sens(opt_sens, game_id)} en {game_spec.name} @ {int(dpi)} DPI)."
            )

        # Compare fast vs slow rounds biomechanics
        faster = [o for o in self.observations if o.cm_per_360 < optimal_cm * 0.92]
        slower = [o for o in self.observations if o.cm_per_360 > optimal_cm * 1.08]
        if faster:
            ov_f = sum(o.overshoot_rate for o in faster) / len(faster) * 100.0
            jit_f = sum(o.jitter_index for o in faster) / len(faster)
            diagnosis.append(
                f"En sensibilidades más rápidas (<{optimal_cm*0.92:.1f} cm/360) tuviste {ov_f:.0f}% de overshoot y un jitter de {jit_f:.2f} rev/objetivo."
            )
        if slower:
            un_s = sum(o.undershoot_rate for o in slower) / len(slower) * 100.0
            ttk_s = sum(o.avg_ttk_ms for o in slower) / len(slower)
            diagnosis.append(
                f"En sensibilidades más lentas (>{optimal_cm*1.08:.1f} cm/360) apareció {un_s:.0f}% de undershoot con TTK promedio de {ttk_s:.0f} ms."
            )

        diagnosis.append(
            f"Tu mejor rendimiento medido fue {best_obs.score:.1f}/100 en {best_obs.cm_per_360:.1f} cm/360 "
            f"({best_obs.accuracy_pct:.1f}% precisión, {best_obs.path_efficiency*100:.0f}% control/eficiencia de trazo)."
        )

        # Player-personalized Y-axis, ADS (Targeting), and Scope optimization
        rec_y_ratio = self.y_axis_ratio
        vertical_obs = [o for o in self.observations if o.avg_err_y_deg > 0.05]
        if vertical_obs:
            avg_x_e = sum(o.avg_err_x_deg for o in vertical_obs) / len(vertical_obs)
            avg_y_e = sum(o.avg_err_y_deg for o in vertical_obs) / len(vertical_obs)
            avg_y_ov = sum(o.y_overshoot_rate for o in vertical_obs) / len(vertical_obs)
            if avg_y_ov > 0.34 and avg_y_e > avg_x_e * 1.15:
                rec_y_ratio = round(float(np.clip(self.y_axis_ratio * 0.90, 0.70, 1.15)), 3)
            elif self.y_axis_ratio < 0.96 and avg_y_e > avg_x_e * 1.18 and avg_y_ov < 0.16:
                rec_y_ratio = round(float(np.clip(self.y_axis_ratio * 1.08, 0.70, 1.0)), 3)

        # Compute personalized ADS (Targeting %) based on base ADS physical cm/360 & tracking bias
        base_ads_cm = self.base_cm_360 / max(0.1, self.ads_multiplier_pct / 100.0)
        ads_obs = [
            o
            for o in self.observations
            if o.scenario_id in ("pure_track", "shoot_track") or o.aim_mode == "ads"
        ]
        if ads_obs:
            tr_bias = sum(o.overshoot_rate - o.undershoot_rate for o in ads_obs) / len(ads_obs)
            # If player over-tracked -> increase ADS cm/360 (slower); if lagged -> decrease ADS cm/360 (faster)
            target_ads_cm = base_ads_cm * (1.0 + float(np.clip(tr_bias * 0.25, -0.15, 0.18)))
        else:
            target_ads_cm = base_ads_cm
        rec_ads_pct = round(float(np.clip((optimal_cm / max(8.0, target_ads_cm)) * 100.0, 22.0, 92.0)), 1)

        # Compute personalized Scope % based on base Scope physical cm/360 & scope_precision bias
        base_scope_cm = self.base_cm_360 / max(0.1, self.scope_multiplier_pct / 100.0)
        scope_obs = [o for o in self.observations if o.scenario_id == "scope_precision" or o.aim_mode == "scope"]
        if scope_obs:
            sc_bias = sum(o.overshoot_rate - o.undershoot_rate for o in scope_obs) / len(scope_obs)
            target_scope_cm = base_scope_cm * (1.0 + float(np.clip(sc_bias * 0.25, -0.15, 0.18)))
        else:
            target_scope_cm = base_scope_cm
        rec_scope_pct = round(float(np.clip((optimal_cm / max(8.0, target_scope_cm)) * 100.0, 20.0, 90.0)), 1)

        if game_id == "fortnite":
            rec_y_pct = opt_sens * rec_y_ratio
            y_note = (
                "igual a X (1:1)"
                if abs(rec_y_ratio - 1.0) < 0.02
                else f"{rec_y_pct:.1f}% (ajuste Y/X={rec_y_ratio:.2f})"
            )
            diagnosis.append(
                f"Fortnite 4 valores óptimos -> Eje X: {opt_sens:.1f}% | Eje Y: {rec_y_pct:.1f}% ({y_note}) | "
                f"Objetivo (ADS): {rec_ads_pct:.1f}% | Mira (Scope): {rec_scope_pct:.1f}%."
            )

        # Training tips based on game genre & weaknesses
        tips: List[str] = []
        avg_acc = sum(o.accuracy_pct for o in self.observations) / len(self.observations)
        avg_eff = sum(o.path_efficiency for o in self.observations) / len(self.observations)
        avg_hs = sum(o.headshot_pct for o in self.observations) / len(self.observations)

        if game_spec.category == "tracking_br":
            if avg_acc < 68.0:
                tips.append("Practica 'Tracking Puro 3D' (sin disparo) y luego 'Tracking + Disparo' con AR para dominar planeos y saltos.")
            if avg_eff < 0.78:
                tips.append("Entrena 'Box-Fight & Shotgun' y 'Wide Flick & Giros' para girar rápido y frenar limpio en la cabeza.")
            if not tips:
                tips.append("Gran balance entre tracking y flicks cercanos: prueba esta sensibilidad 5–7 días en Fortnite/BR sin modificarla.")
        else:
            if avg_acc < 78.0:
                tips.append("Prioriza confirmar el centro del objetivo antes de disparar en 'Micro-Flick (Sixshot)' para subir de 80% de precisión.")
            if avg_eff < 0.78:
                tips.append("Trabaja trazos rectos entre objetivos ('Wide Flick & Giros') relajando la muñeca para evitar curvas innecesarias.")
            if avg_hs < 60.0:
                tips.append("Mantén la mira a altura de cabeza en 'Angle Hold' y 'Strafe Peek' para maximizar headshots al primer disparo.")
            if not tips:
                tips.append("Excelente control biomecánico: mantén esta sensibilidad al menos 5-7 días sin cambiarla para consolidar memoria muscular.")

        return CalibrationResult(
            optimal_cm_360=round(optimal_cm, 1),
            baseline_cm_360=round(self.base_cm_360, 1),
            confidence_pct=confidence,
            best_observed_cm_360=round(best_obs.cm_per_360, 1),
            best_observed_score=round(best_obs.score, 1),
            predicted_peak_score=round(pred_peak_score, 1),
            curve_cm=[round(float(v), 2) for v in grid_cm],
            curve_mean=[round(float(v), 2) for v in mu],
            curve_std=[round(float(v), 2) for v in std],
            observations=list(self.observations),
            diagnosis_lines=diagnosis,
            training_tips=tips,
            recommended_y_ratio=rec_y_ratio,
            recommended_ads_pct=rec_ads_pct,
            recommended_scope_pct=rec_scope_pct,
        )


@dataclass(frozen=True)
class ProgressiveStageSpec:
    stage_num: int
    title: str
    scenario_id: str
    difficulty_id: str
    weapon_id: str
    mechanics_id: str
    aim_mode: str
    duration_s: float
    goal_note: str


def build_progressive_stages(game_id: str) -> List[ProgressiveStageSpec]:
    """Build the 5-stage progressive training & sensitivity adaptation program."""
    cat = get_game(game_id).category
    if cat == "tracking_br":
        return [
            ProgressiveStageSpec(
                stage_num=1,
                title="Etapa 1: Control Puro (Sin arma)",
                scenario_id="pure_track",
                difficulty_id="easy",
                weapon_id="none",
                mechanics_id="pure",
                aim_mode="ads",
                duration_s=18.0,
                goal_note="Tracking puro sin disparos para medir fluidez base y lag/over-track.",
            ),
            ProgressiveStageSpec(
                stage_num=2,
                title="Etapa 2: Cadencia & Anti-Spam",
                scenario_id="close_box",
                difficulty_id="easy",
                weapon_id="shotgun",
                mechanics_id="pure",
                aim_mode="hipfire",
                duration_s=20.0,
                goal_note="Escopeta semi-auto con cadencia limitada: confirma cada flick X/Y sin spamear.",
            ),
            ProgressiveStageSpec(
                stage_num=3,
                title="Etapa 3: Control de Bloom (Ráfagas)",
                scenario_id="strafe_peek",
                difficulty_id="medium",
                weapon_id="ar",
                mechanics_id="bloom",
                aim_mode="ads",
                duration_s=20.0,
                goal_note="Solo Bloom dinámico: espera el reset (first-shot) o haz ráfagas cortas con ADS.",
            ),
            ProgressiveStageSpec(
                stage_num=4,
                title="Etapa 4: Control de Recoil (Spray)",
                scenario_id="shoot_track",
                difficulty_id="medium",
                weapon_id="ar",
                mechanics_id="recoil",
                aim_mode="ads",
                duration_s=22.0,
                goal_note="Solo Recoil sobre objetivo con HP: compensa verticalmente mientras sigues el movimiento.",
            ),
            ProgressiveStageSpec(
                stage_num=5,
                title="Etapa 5: Combate Real (Recoil + Bloom + Mira)",
                scenario_id="scope_precision",
                difficulty_id="hard",
                weapon_id="sniper",
                mechanics_id="full",
                aim_mode="scope",
                duration_s=22.0,
                goal_note="Nivel Pro completo con munición, recoil y bloom en mira lejana.",
            ),
        ]

    # Tactical FPS (Valorant / CS2 / R6)
    return [
        ProgressiveStageSpec(
            stage_num=1,
            title="Etapa 1: Control Puro (Sin arma)",
            scenario_id="pure_track",
            difficulty_id="easy",
            weapon_id="none",
            mechanics_id="pure",
            aim_mode="hipfire",
            duration_s=18.0,
            goal_note="Tracking puro sin clics para detectar jitter y velocidad natural de muñeca.",
        ),
        ProgressiveStageSpec(
            stage_num=2,
            title="Etapa 2: Precisión 1-Tap (Anti-Spam)",
            scenario_id="micro_flick",
            difficulty_id="easy",
            weapon_id="pistol",
            mechanics_id="pure",
            aim_mode="hipfire",
            duration_s=20.0,
            goal_note="Pistola semi-auto con cadencia real: microajustes limpios a altura de cabeza.",
        ),
        ProgressiveStageSpec(
            stage_num=3,
            title="Etapa 3: Control de Bloom (Reset)",
            scenario_id="wide_flick",
            difficulty_id="medium",
            weapon_id="ar",
            mechanics_id="bloom",
            aim_mode="hipfire",
            duration_s=20.0,
            goal_note="Solo Bloom: controla ráfagas cortas y resets al transferir entre ángulos amplios.",
        ),
        ProgressiveStageSpec(
            stage_num=4,
            title="Etapa 4: Control de Recoil (Tracking+Disparo)",
            scenario_id="shoot_track",
            difficulty_id="medium",
            weapon_id="ar",
            mechanics_id="recoil",
            aim_mode="hipfire",
            duration_s=22.0,
            goal_note="Solo Recoil sobre objetivo con HP: controla el spray en movimiento.",
        ),
        ProgressiveStageSpec(
            stage_num=5,
            title="Etapa 5: Competitivo Completo (Recoil + Bloom)",
            scenario_id="angle_hold",
            difficulty_id="hard",
            weapon_id="ar",
            mechanics_id="full",
            aim_mode="hipfire",
            duration_s=22.0,
            goal_note="Nivel Pro completo con recarga, recoil y dispersión en peeks desde cobertura.",
        ),
    ]


def build_warmup_stages(game_id: str) -> List[ProgressiveStageSpec]:
    """Build a focused ~3-minute Daily Warmup routine (4 rounds x 40s) at active sensitivity."""
    cat = get_game(game_id).category
    if cat == "tracking_br":
        return [
            ProgressiveStageSpec(
                stage_num=1,
                title="Warmup 1/4: Tracking Puro 3D",
                scenario_id="pure_track",
                difficulty_id="easy",
                weapon_id="none",
                mechanics_id="pure",
                aim_mode="ads",
                duration_s=40.0,
                goal_note="Suelta la muñeca y el brazo siguiendo planeos y curvas sin disparar.",
            ),
            ProgressiveStageSpec(
                stage_num=2,
                title="Warmup 2/4: Box-Fight & Shotgun",
                scenario_id="close_box",
                difficulty_id="medium",
                weapon_id="shotgun",
                mechanics_id="pure",
                aim_mode="hipfire",
                duration_s=40.0,
                goal_note="Flicks cercanos con saltos verticales y eje Y.",
            ),
            ProgressiveStageSpec(
                stage_num=3,
                title="Warmup 3/4: Control de Bloom (AR)",
                scenario_id="strafe_peek",
                difficulty_id="medium",
                weapon_id="ar",
                mechanics_id="bloom",
                aim_mode="ads",
                duration_s=40.0,
                goal_note="Ráfagas cortas y first-shot accuracy en ADS.",
            ),
            ProgressiveStageSpec(
                stage_num=4,
                title="Warmup 4/4: Tracking + Disparo Completo",
                scenario_id="shoot_track",
                difficulty_id="medium",
                weapon_id="ar",
                mechanics_id="full",
                aim_mode="ads",
                duration_s=40.0,
                goal_note="Recoil + bloom + recarga antes de entrar a partida.",
            ),
        ]

    return [
        ProgressiveStageSpec(
            stage_num=1,
            title="Warmup 1/4: Tracking Puro 3D",
            scenario_id="pure_track",
            difficulty_id="easy",
            weapon_id="none",
            mechanics_id="pure",
            aim_mode="hipfire",
            duration_s=40.0,
            goal_note="Activa muñeca y antebrazo con seguimiento limpio sin clics.",
        ),
        ProgressiveStageSpec(
            stage_num=2,
            title="Warmup 2/4: Micro-Flick (Sixshot)",
            scenario_id="micro_flick",
            difficulty_id="medium",
            weapon_id="pistol",
            mechanics_id="pure",
            aim_mode="hipfire",
            duration_s=40.0,
            goal_note="Confirmación 1-tap precisa a altura de cabeza.",
        ),
        ProgressiveStageSpec(
            stage_num=3,
            title="Warmup 3/4: Wide Flick (Bloom)",
            scenario_id="wide_flick",
            difficulty_id="medium",
            weapon_id="ar",
            mechanics_id="bloom",
            aim_mode="hipfire",
            duration_s=40.0,
            goal_note="Transferencias amplias con reset limpio de dispersión.",
        ),
        ProgressiveStageSpec(
            stage_num=4,
            title="Warmup 4/4: Angle Hold (Pro)",
            scenario_id="angle_hold",
            difficulty_id="hard",
            weapon_id="ar",
            mechanics_id="full",
            aim_mode="hipfire",
            duration_s=40.0,
            goal_note="Peeks desde cobertura con recoil y bloom reales.",
        ),
    ]
