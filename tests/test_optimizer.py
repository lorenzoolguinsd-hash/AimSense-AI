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
    opt = SensitivityOptimizer(
        base_cm_360=22.9,
        total_rounds=6,
        game_id="fortnite",
        y_axis_ratio=1.0,
        ads_multiplier_pct=49.0,
        scope_multiplier_pct=49.0,
    )
    seen_scenarios = []
    while not opt.is_complete:
        cand_cm, _ = opt.suggest_next_cm360()
        scen = opt.next_scenario()
        seen_scenarios.append(scen)
        opt.record_round(_synthetic_round(cand_cm, true_opt=28.0))

    assert "pure_track" in seen_scenarios
    assert "close_box" in seen_scenarios
    assert "scope_precision" in seen_scenarios
    res = opt.finalize(game_id="fortnite", dpi=800)
    assert 22.0 <= res.optimal_cm_360 <= 35.0
    assert 22.0 <= res.recommended_ads_pct <= 92.0
    assert 20.0 <= res.recommended_scope_pct <= 90.0
    assert any("Fortnite 4 valores" in line and "Objetivo (ADS)" in line for line in res.diagnosis_lines)


def test_export_calibration_report_txt(tmp_path):
    from aimsense.storage import UserProfile, export_calibration_report_txt

    opt = SensitivityOptimizer(base_cm_360=22.9, total_rounds=5, game_id="fortnite")
    while not opt.is_complete:
        cm, _ = opt.suggest_next_cm360()
        opt.record_round(_synthetic_round(cm, true_opt=28.0))
    res = opt.finalize(game_id="fortnite", dpi=800)

    prof = UserProfile(game_id="fortnite", dpi=800.0, cm_per_360=22.9)
    out = export_calibration_report_txt(res, prof, output_path=tmp_path / "reporte.txt")
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    assert "AIMSENSE AI - REPORTE DE CALIBRACION" in content
    assert "VALORES EXACTOS PARA FORTNITE" in content
    assert "DIAGNOSTICO BIOMECANICO DEL ASISTENTE IA" in content
    assert "PLAN DE MEJORA Y RECOMENDACIONES" in content
    assert "DETALLE RONDA POR RONDA" in content
    assert "CURVA BAYESIANA" in content


def test_multiday_summary_and_export_csv(tmp_path):
    from aimsense.storage import UserProfile, compute_multiday_summary, export_sessions_csv

    prof = UserProfile(
        game_id="fortnite",
        dpi=800.0,
        cm_per_360=22.9,
        sessions=[
            {
                "timestamp": "2026-12-10 14:00",
                "scenario_id": "pure_track",
                "game_id": "fortnite",
                "dpi": 800.0,
                "cm_per_360": 23.0,
                "score": 60.0,
                "accuracy_pct": 65.0,
                "avg_ttk_ms": 520.0,
                "overshoot_rate": 0.28,
                "undershoot_rate": 0.18,
            },
            {
                "timestamp": "2026-12-11 18:00",
                "scenario_id": "shoot_track",
                "game_id": "fortnite",
                "dpi": 800.0,
                "cm_per_360": 22.9,
                "score": 78.0,
                "accuracy_pct": 80.0,
                "avg_ttk_ms": 400.0,
                "overshoot_rate": 0.16,
                "undershoot_rate": 0.12,
            },
        ],
    )
    summary = compute_multiday_summary(prof)
    assert summary["total_sessions"] == 2
    assert summary["active_days"] == 2
    assert summary["best_score"] == 78.0
    assert summary["first_day_avg"] == 60.0
    assert summary["latest_day_avg"] == 78.0
    assert summary["delta_vs_day1"] == 18.0

    csv_path = export_sessions_csv(prof, output_path=tmp_path / "historial.csv")
    assert csv_path.exists()
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    assert "timestamp,game_id,dpi,cm_per_360,scenario_id,score" in csv_text
    assert "2026-12-10 14:00,fortnite,800.0,23.0,pure_track,60.0" in csv_text
    assert "2026-12-11 18:00,fortnite,800.0,22.9,shoot_track,78.0" in csv_text
