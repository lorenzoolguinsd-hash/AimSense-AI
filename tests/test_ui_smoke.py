"""Headless smoke tests for 3D renderer, scenario director, and desktop UI tabs."""

import os
import pygame

from aimsense.app import AimSenseApp
from aimsense.optimizer import SensitivityOptimizer
from aimsense.renderer3d import CrosshairConfig, RangeRenderer3D
from aimsense.scenarios import ScenarioDirector
from tests.test_optimizer import _synthetic_round


def test_renderer_and_scenarios_smoke():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    try:
        surf = pygame.Surface((800, 600))
        font = pygame.font.SysFont("Segoe UI", 14)
        renderer = RangeRenderer3D(800, 600, hfov_deg=103.0)
        for sid in (
            "micro_flick",
            "wide_flick",
            "angle_hold",
            "strafe_peek",
            "pure_track",
            "shoot_track",
            "close_box",
            "scope_precision",
        ):
            director = ScenarioDirector(sid, seed=42)
            director.initialize(0.0)
            director.update(0.05, 0.05)
            primary = director.pick_primary_target(0.0, 0.0)
            renderer.render(
                surf,
                yaw_deg=0.0,
                pitch_deg=0.0,
                targets=director.targets,
                pillars=director.pillars,
                primary_target_id=primary.id if primary else None,
                crosshair=CrosshairConfig(),
                font=font,
                dynamic_spread_px=6.0,
            )
            # Raycast check should not error
            renderer.check_hit(0.0, 0.0, director.targets, director.pillars)
    finally:
        pygame.quit()


def test_app_tabs_render_smoke(tmp_path, monkeypatch):
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    monkeypatch.setattr("aimsense.storage.PROFILE_PATH", tmp_path / "profile.json")
    app = AimSenseApp()
    try:
        mpos = (0, 0)
        for tab in ("ai", "train", "converter", "analytics", "settings"):
            app.tab = tab
            app._draw_header(mpos)
            if tab == "ai":
                app._draw_ai_tab(mpos)
            elif tab == "train":
                app._draw_train_tab(mpos)
            elif tab == "converter":
                app._draw_converter_tab(mpos)
            elif tab == "analytics":
                app._draw_analytics_tab(mpos)
            elif tab == "settings":
                app._draw_settings_tab(mpos)

        # Also test AI result view with GP curve
        opt = SensitivityOptimizer(base_cm_360=35.0, total_rounds=5)
        while not opt.is_complete:
            cm, _ = opt.suggest_next_cm360()
            opt.record_round(_synthetic_round(cm, true_opt=41.0))
        app.last_calibration = opt.finalize("fortnite", 800)
        app._switch_active_game("fortnite")
        app.ai_dpi_in.text = "800"
        app.ai_x_in.text = "9.0"
        app.ai_y_in.text = "9.0"
        app.ai_ads_in.text = "49.0"
        app.ai_scope_in.text = "49.0"
        assert app._apply_inline_inputs(from_ai_tab=True)
        app.tab = "ai"
        app._draw_ai_tab(mpos)
        app.tab = "train"
        app._draw_train_tab(mpos)
        app.tab = "settings"
        app._draw_settings_tab(mpos)
        app.profile.sessions.extend([
            {
                "timestamp": "2026-12-10 15:00",
                "scenario_id": "micro_flick",
                "game_id": "fortnite",
                "dpi": 800.0,
                "cm_per_360": 24.0,
                "score": 68.0,
                "accuracy_pct": 72.0,
                "avg_ttk_ms": 480.0,
                "overshoot_rate": 0.25,
                "undershoot_rate": 0.15,
            },
            {
                "timestamp": "2026-12-11 16:00",
                "scenario_id": "shoot_track",
                "game_id": "fortnite",
                "dpi": 800.0,
                "cm_per_360": 24.0,
                "score": 81.5,
                "accuracy_pct": 84.0,
                "avg_ttk_ms": 410.0,
                "overshoot_rate": 0.14,
                "undershoot_rate": 0.12,
            },
        ])
        app.tab = "analytics"
        analytics_actions = app._draw_analytics_tab((1050, 90))
        assert any(tag == "export_csv" for tag, _ in analytics_actions)

        app.sound.play("shot_light")
        app.sound.play("headshot")
        app.sound.enabled = False
        app.profile.sound_enabled = False
        app.sound.play("hit")

        for res_id in ("1366x768", "1920x1080", "2560x1440", "1280x720"):
            app._set_resolution(res_id)
            app._draw_header(mpos)
            app._draw_ai_tab(mpos)
            app._draw_settings_tab(mpos)
        app._set_resolution("1366x768")
        app._toggle_fullscreen()
        assert app.profile.fullscreen is True
        assert app.profile.resolution == "1366x768"
    finally:
        pygame.quit()

    # Re-open app from same profile path and verify all settings persisted
    app2 = AimSenseApp()
    try:
        assert app2.profile.game_id == "fortnite"
        assert app2.profile.dpi == 800.0
        assert app2.profile.ads_multiplier_pct == 49.0
        assert app2.profile.scope_multiplier_pct == 49.0
        assert app2.profile.fullscreen is True
        assert app2.profile.resolution == "1366x768"
        assert app2.profile.sound_enabled is False
        assert app2.sound.enabled is False
        assert app2.screen.get_size() == (1366, 768)
    finally:
        pygame.quit()
