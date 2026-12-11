"""Unit tests for the local Bayesian + Biomechanical Sensitivity Optimizer."""

import math

from aimsense.optimizer import SensitivityOptimizer
from aimsense.telemetry import RoundMetrics


def _synthetic_round(cm: float, true_opt: float = 42.0) -> RoundMetrics:
    # Synthetic concave performance curve peaking at true_opt
    dist = math.log(cm / true_opt)
    score = max(15.0, min(98.0, 90.0 - 110.0 * (dist ** 2)))
    overshoot = max(0.05, min(0.75, 0.18 - 0.8 * dist)) if cm < true_opt else 0.10
    undershoot = max(0.05, min(0.75, 0.18 + 0.8 * dist)) if cm > true_opt else 0.10
    return RoundMetrics(
        cm_per_360=cm,
        scenario_id="micro_flick",
        duration_s=18.0,
        targets_spawned=20,
        targets_hit=18,
        headshots=14,
        shots_fired=21,
        hits_landed=18,
        accuracy_pct=min(96.0, 65.0 + score * 0.3),
        headshot_pct=78.0,
        avg_reaction_ms=210.0,
        avg_ttk_ms=420.0 - score * 1.2,
        median_ttk_ms=400.0,
        overshoot_rate=round(overshoot, 2),
        undershoot_rate=round(undershoot, 2),
        avg_overshoot_deg=1.1 if cm < true_opt else 0.2,
        avg_undershoot_deg=1.1 if cm > true_opt else 0.2,
        avg_path_efficiency=0.86,
        jitter_index=1.8 if cm < true_opt * 0.8 else 0.6,
        avg_tracking_err_deg=0.0,
        composite_score=round(score, 1),
    )


def test_optimizer_converges_near_true_optimum():
    opt = SensitivityOptimizer(base_cm_360=30.0, total_rounds=7)
    while not opt.is_complete:
        cand_cm, reason = opt.suggest_next_cm360()
        assert cand_cm >= opt.min_cm and cand_cm <= opt.max_cm
        assert len(reason) > 0
        opt.record_round(_synthetic_round(cand_cm, true_opt=42.0))

    res = opt.finalize(game_id="valorant", dpi=800)
    # Optimal cm/360 should converge close to true optimum 42.0 (within +/- 5 cm)
    assert 37.0 <= res.optimal_cm_360 <= 47.0
    assert 35.0 <= res.confidence_pct <= 97.0
    assert len(res.curve_cm) == 120
    assert len(res.diagnosis_lines) >= 2
    assert len(res.training_tips) >= 1


def test_fortnite_optimizer_uses_tracking_br_schedule_and_ads_advice():
    opt = SensitivityOptimizer(base_cm_360=24.0, total_rounds=6, game_id="fortnite")
    seen_scenarios = []
    while not opt.is_complete:
        cand_cm, _ = opt.suggest_next_cm360()
        scen = opt.next_scenario()
        seen_scenarios.append(scen)
        opt.record_round(_synthetic_round(cand_cm, true_opt=29.0))

    assert "smooth_track" in seen_scenarios
    assert "close_box" in seen_scenarios
    res = opt.finalize(game_id="fortnite", dpi=800)
    assert 24.0 <= res.optimal_cm_360 <= 35.0
    assert any("Fortnite X/Y" in line and "ADS" in line for line in res.diagnosis_lines)
