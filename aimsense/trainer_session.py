"""Interactive 3D FPS gameplay loop for training and AI sensitivity calibration."""

from __future__ import annotations

import math
from typing import Optional
import pygame

from aimsense.games import cm360_to_sens, deg_per_count, format_sens, get_game
from aimsense.renderer3d import CrosshairConfig, RangeRenderer3D
from aimsense.scenarios import SCENARIOS, ScenarioDirector, target_angles_deg
from aimsense.telemetry import RoundMetrics, TelemetryTracker


def _set_relative_mouse(enabled: bool) -> None:
    pygame.event.set_grab(enabled)
    pygame.mouse.set_visible(not enabled)
    if enabled:
        # Flush initial spike
        pygame.mouse.get_rel()


def run_fps_round(
    screen: pygame.Surface,
    clock: pygame.time.Clock,
    scenario_id: str,
    cm_per_360: float,
    dpi: float,
    game_id: str,
    duration_s: float,
    crosshair: CrosshairConfig,
    round_banner: str = "",
    rationale: str = "",
    y_axis_ratio: float = 1.0,
    ads_multiplier_pct: float = 100.0,
    scope_multiplier_pct: float = 100.0,
    aim_mode: str = "auto",
) -> Optional[RoundMetrics]:
    """
    Run one interactive 3D FPS round with raw relative mouse movement.
    Returns RoundMetrics on completion, or None if the user aborted via ESC.
    """
    w, h = screen.get_size()
    spec = SCENARIOS.get(scenario_id, SCENARIOS["micro_flick"])
    game_spec = get_game(game_id)
    effective_mode = spec.aim_style if aim_mode == "auto" else aim_mode
    base_hfov = game_spec.default_hfov
    if effective_mode == "scope":
        target_hfov = max(26.0, base_hfov * 0.45)
        sens_scale = max(0.05, scope_multiplier_pct / 100.0)
    elif effective_mode == "ads":
        target_hfov = max(42.0, base_hfov * 0.72)
        sens_scale = max(0.05, ads_multiplier_pct / 100.0)
    else:
        target_hfov = base_hfov
        sens_scale = 1.0

    renderer = RangeRenderer3D(w, h, hfov_deg=target_hfov)
    director = ScenarioDirector(scenario_id)
    tracker = TelemetryTracker(
        cm_per_360=cm_per_360,
        scenario_id=scenario_id,
        is_continuous_track=spec.is_continuous_track,
        aim_mode=effective_mode,
    )

    font_lg = pygame.font.SysFont("Segoe UI", 34, bold=True)
    font_md = pygame.font.SysFont("Segoe UI", 20, bold=True)
    font_sm = pygame.font.SysFont("Segoe UI", 16)
    font_xs = pygame.font.SysFont("Consolas", 14)

    dpc = deg_per_count(cm_per_360, dpi)
    game_sens = format_sens(cm360_to_sens(cm_per_360, dpi, game_id), game_id)

    cam_yaw = 0.0
    cam_pitch = 0.0

    # Brief 1.8s ready countdown so user gets grip on mouse
    countdown_s = 1.8
    elapsed_cd = 0.0
    _set_relative_mouse(True)

    try:
        while elapsed_cd < countdown_s:
            dt = min(0.05, clock.tick(240) / 1000.0)
            elapsed_cd += dt
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return None
                if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                    return None
            # Drain relative deltas during countdown
            pygame.mouse.get_rel()

            renderer.render(
                screen,
                cam_yaw,
                cam_pitch,
                [],
                director.pillars,
                None,
                crosshair,
                font_xs,
            )
            overlay = pygame.Surface((w, h), pygame.SRCALPHA)
            overlay.fill((10, 14, 22, 145))
            screen.blit(overlay, (0, 0))

            title = font_lg.render(round_banner or spec.name, True, (240, 246, 255))
            screen.blit(title, (w // 2 - title.get_width() // 2, h // 2 - 110))

            sens_txt = font_md.render(
                f"Sensibilidad activa: {cm_per_360:.1f} cm/360  |  {game_spec.name}: {game_sens} @ {int(dpi)} DPI",
                True,
                (0, 235, 175),
            )
            screen.blit(sens_txt, (w // 2 - sens_txt.get_width() // 2, h // 2 - 58))

            if rationale:
                rat = font_sm.render(rationale, True, (185, 200, 224))
                screen.blit(rat, (w // 2 - rat.get_width() // 2, h // 2 - 22))

            rem = max(1, math.ceil(countdown_s - elapsed_cd))
            cd_txt = font_lg.render(f"Prepárate... {rem}", True, (255, 210, 90))
            screen.blit(cd_txt, (w // 2 - cd_txt.get_width() // 2, h // 2 + 28))

            esc_txt = font_xs.render("Pulsa ESC para cancelar", True, (145, 160, 185))
            screen.blit(esc_txt, (w // 2 - esc_txt.get_width() // 2, h // 2 + 88))
            pygame.display.flip()

        # Start active round
        now_s = 0.0
        track_fx_cooldown = 0.0
        director.initialize(now_s)
        primary = director.pick_primary_target(cam_yaw, cam_pitch)
        if primary is not None:
            ty, tp, trad = target_angles_deg(primary)
            tracker.begin_engagement(primary.id, now_s, cam_yaw, cam_pitch, ty, tp, trad)

        paused = False
        while now_s < duration_s:
            dt = min(0.05, clock.tick(240) / 1000.0)
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return None
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        paused = not paused
                        _set_relative_mouse(not paused)
                    elif paused and ev.key == pygame.K_q:
                        return None
                    elif paused and ev.key == pygame.K_r:
                        paused = False
                        _set_relative_mouse(True)
                elif (not paused) and (not spec.is_continuous_track) and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    hit_target, is_hs = renderer.check_hit(
                        cam_yaw, cam_pitch, director.targets, director.pillars
                    )
                    renderer.trigger_shot_fx(hit=hit_target is not None, is_headshot=is_hs)
                    if hit_target is not None:
                        ty, tp, _ = target_angles_deg(hit_target)
                        # Ensure engagement matches hit target if user switched fast
                        if tracker._active_target_id != hit_target.id:
                            _, _, trad = target_angles_deg(hit_target)
                            tracker.begin_engagement(
                                hit_target.id, now_s, cam_yaw, cam_pitch, ty, tp, trad
                            )
                        tracker.record_shot(
                            now_s, cam_yaw, cam_pitch, ty, tp, hit=True, is_headshot=is_hs
                        )
                        director.on_target_hit(hit_target.id, now_s)
                        next_p = director.pick_primary_target(cam_yaw, cam_pitch)
                        if next_p is not None:
                            ny, np_, nrad = target_angles_deg(next_p)
                            tracker.begin_engagement(
                                next_p.id, now_s, cam_yaw, cam_pitch, ny, np_, nrad
                            )
                    else:
                        ref = director.pick_primary_target(cam_yaw, cam_pitch)
                        if ref is not None:
                            ry, rp, _ = target_angles_deg(ref)
                        else:
                            ry, rp = cam_yaw, cam_pitch
                        tracker.record_shot(
                            now_s, cam_yaw, cam_pitch, ry, rp, hit=False, is_headshot=False
                        )

            if paused:
                pygame.mouse.get_rel()
                overlay = pygame.Surface((w, h), pygame.SRCALPHA)
                overlay.fill((10, 14, 22, 175))
                screen.blit(overlay, (0, 0))
                p_lbl = font_lg.render("PAUSA", True, (240, 246, 255))
                screen.blit(p_lbl, (w // 2 - p_lbl.get_width() // 2, h // 2 - 60))
                h1 = font_sm.render("ESC o R: Continuar   |   Q: Salir al menú", True, (190, 205, 225))
                screen.blit(h1, (w // 2 - h1.get_width() // 2, h // 2))
                pygame.display.flip()
                continue

            now_s += dt
            # Allow holding Right Mouse Button to toggle ADS on hipfire scenarios
            rmb_held = bool(pygame.mouse.get_pressed()[2])
            if effective_mode == "hipfire" and rmb_held:
                active_mode = "ads"
                active_scale = max(0.05, ads_multiplier_pct / 100.0)
                desired_hfov = max(42.0, base_hfov * 0.72)
            else:
                active_mode = effective_mode
                active_scale = sens_scale
                desired_hfov = target_hfov
            if abs(renderer.hfov_deg - desired_hfov) > 0.25:
                renderer.resize(w, h, hfov_deg=desired_hfov)

            dx, dy = pygame.mouse.get_rel()
            cam_yaw += dx * dpc * active_scale
            cam_pitch = max(-85.0, min(85.0, cam_pitch - dy * dpc * active_scale * y_axis_ratio))

            spawned = director.update(dt, now_s)
            if spawned is not None and tracker._active_target_id is None:
                sy, sp, srad = target_angles_deg(spawned)
                tracker.begin_engagement(spawned.id, now_s, cam_yaw, cam_pitch, sy, sp, srad)

            primary = director.pick_primary_target(cam_yaw, cam_pitch)
            if primary is not None:
                if tracker._active_target_id is None:
                    ty, tp, trad = target_angles_deg(primary)
                    tracker.begin_engagement(primary.id, now_s, cam_yaw, cam_pitch, ty, tp, trad)
                ty, tp, _ = target_angles_deg(primary)
                tracker.record_frame(
                    now_s,
                    dt,
                    cam_yaw,
                    cam_pitch,
                    ty,
                    tp,
                    is_tracking_mode=spec.is_tracking,
                )
                if spec.is_continuous_track:
                    hit_t, is_hs = renderer.check_hit(
                        cam_yaw, cam_pitch, director.targets, director.pillars
                    )
                    tracker.record_tracking_tick(
                        on_target=(hit_t is not None),
                        is_headshot=is_hs,
                        cam_yaw=cam_yaw,
                        target_yaw=ty,
                    )
                    track_fx_cooldown = max(0.0, track_fx_cooldown - dt)
                    if pygame.mouse.get_pressed()[0] and track_fx_cooldown <= 0.0:
                        renderer.trigger_shot_fx(hit=(hit_t is not None), is_headshot=is_hs)
                        track_fx_cooldown = 0.085

            renderer.update_fx(dt)
            renderer.render(
                screen,
                cam_yaw,
                cam_pitch,
                director.targets,
                director.pillars,
                primary.id if primary else None,
                crosshair,
                font_xs,
            )

            if active_mode == "scope":
                pygame.draw.circle(screen, (60, 88, 125), (w // 2, h // 2), min(w, h) // 3, 2)

            # Top HUD bar
            hud_bg = pygame.Surface((w, 48), pygame.SRCALPHA)
            hud_bg.fill((12, 16, 24, 190))
            screen.blit(hud_bg, (0, 0))

            mode_tag = (
                f"MIRA {scope_multiplier_pct:.0f}%"
                if active_mode == "scope"
                else (f"ADS {ads_multiplier_pct:.0f}%" if active_mode == "ads" else "HIPFIRE")
            )
            rem_s = max(0.0, duration_s - now_s)
            if spec.is_continuous_track:
                acc = (
                    (tracker._track_hits / tracker._track_frames * 100.0)
                    if tracker._track_frames
                    else 100.0
                )
                right_str = f"[{mode_tag}]  En objetivo: {acc:.0f}%   |   {cm_per_360:.1f} cm/360 ({game_sens})"
            else:
                acc = (tracker.total_hits / tracker.total_shots * 100.0) if tracker.total_shots else 100.0
                right_str = f"[{mode_tag}]  Hits: {tracker.total_hits}   Precisión: {acc:.0f}%   |   {cm_per_360:.1f} cm/360 ({game_sens})"
            left_hud = font_md.render(
                f"{round_banner or spec.name}   |   {rem_s:04.1f}s", True, (240, 246, 255)
            )
            right_hud = font_sm.render(right_str, True, (0, 235, 175))
            screen.blit(left_hud, (18, 11))
            screen.blit(right_hud, (w - right_hud.get_width() - 18, 14))

            pygame.display.flip()

        return tracker.summarize(duration_s=duration_s)
    finally:
        _set_relative_mouse(False)
