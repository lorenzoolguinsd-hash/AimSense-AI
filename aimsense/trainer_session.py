"""Interactive 3D FPS gameplay loop with weapon physics, recoil, bloom, ammo, and raw mouse input."""

from __future__ import annotations

import math
from typing import Optional
import pygame

from aimsense.audio import SoundEngine
from aimsense.games import cm360_to_sens, deg_per_count, format_sens, get_game
from aimsense.renderer3d import CrosshairConfig, RangeRenderer3D
from aimsense.scenarios import SCENARIOS, ScenarioDirector, target_angles_deg
from aimsense.telemetry import RoundMetrics, TelemetryTracker
from aimsense.weapons import DIFFICULTIES, MECHANICS_MODES, WeaponState


def _set_relative_mouse(enabled: bool) -> None:
    pygame.event.set_grab(enabled)
    pygame.mouse.set_visible(not enabled)
    if enabled:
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
    weapon_id: Optional[str] = None,
    difficulty_id: str = "medium",
    mechanics_id: Optional[str] = None,
    sound_engine: Optional[SoundEngine] = None,
) -> Optional[RoundMetrics]:
    """
    Run one interactive 3D FPS round with raw relative mouse movement and weapon physics.
    Returns RoundMetrics on completion, or None if the user aborted via ESC.
    """
    w, h = screen.get_size()
    alias = "pure_track" if scenario_id == "smooth_track" else scenario_id
    spec = SCENARIOS.get(alias, SCENARIOS["micro_flick"])
    game_spec = get_game(game_id)
    diff_spec = DIFFICULTIES.get(difficulty_id, DIFFICULTIES["medium"])

    chosen_weapon = weapon_id or spec.default_weapon
    if spec.is_continuous_track:
        chosen_weapon = "none"
    chosen_mech = mechanics_id or diff_spec.default_mechanics
    weapon = WeaponState(chosen_weapon, difficulty_id=diff_spec.id, mechanics_id=chosen_mech)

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
    director = ScenarioDirector(
        spec.id,
        target_scale=diff_spec.target_scale,
        speed_scale=diff_spec.speed_scale,
        target_hp=weapon.spec.target_hp if weapon.spec.fire_mode != "none" else 100.0,
    )
    tracker = TelemetryTracker(
        cm_per_360=cm_per_360,
        scenario_id=spec.id,
        is_continuous_track=spec.is_continuous_track,
        aim_mode=effective_mode,
    )

    sc = max(0.75, min(1.6, h / 720.0))
    font_lg = pygame.font.SysFont("Segoe UI", max(22, int(round(32 * sc))), bold=True)
    font_md = pygame.font.SysFont("Segoe UI", max(14, int(round(19 * sc))), bold=True)
    font_sm = pygame.font.SysFont("Segoe UI", max(12, int(round(14 * sc))))
    font_xs = pygame.font.SysFont("Consolas", max(11, int(round(13 * sc))))

    dpc = deg_per_count(cm_per_360, dpi)
    game_sens = format_sens(cm360_to_sens(cm_per_360, dpi, game_id), game_id)

    cam_yaw = 0.0
    cam_pitch = 0.0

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
            overlay.fill((11, 16, 24, 175))
            screen.blit(overlay, (0, 0))

            cw, ch_box = min(w - 40, int(round(680 * sc))), int(round(270 * sc))
            cx, cy_box = w // 2 - cw // 2, h // 2 - ch_box // 2
            pygame.draw.rect(screen, (23, 35, 51), (cx, cy_box, cw, ch_box), border_radius=12)
            pygame.draw.rect(screen, (41, 59, 80), (cx, cy_box, cw, ch_box), width=1, border_radius=12)
            pygame.draw.line(screen, (0, 200, 150), (cx + 16, cy_box + 1), (cx + cw - 16, cy_box + 1), 2)

            title = font_lg.render(round_banner or spec.name, True, (234, 241, 250))
            screen.blit(title, (w // 2 - title.get_width() // 2, cy_box + int(24 * sc)))

            sens_txt = font_md.render(
                f"{cm_per_360:.1f} cm/360   ·   {game_spec.name}: {game_sens} @ {int(dpi)} DPI",
                True,
                (0, 200, 150),
            )
            screen.blit(sens_txt, (w // 2 - sens_txt.get_width() // 2, cy_box + int(72 * sc)))

            mech_spec = MECHANICS_MODES.get(chosen_mech, MECHANICS_MODES["full"])
            sub_info = f"Dificultad: {diff_spec.name}   |   Arma: {weapon.spec.name}   |   Regla: {mech_spec.name}"
            sub_lbl = font_sm.render(sub_info, True, (56, 165, 255))
            screen.blit(sub_lbl, (w // 2 - sub_lbl.get_width() // 2, cy_box + int(106 * sc)))

            if rationale:
                rat = font_sm.render(rationale, True, (147, 164, 185))
                screen.blit(rat, (w // 2 - rat.get_width() // 2, cy_box + int(134 * sc)))

            rem = max(1, math.ceil(countdown_s - elapsed_cd))
            cd_txt = font_lg.render(f"Prepárate... {rem}", True, (244, 190, 85))
            screen.blit(cd_txt, (w // 2 - cd_txt.get_width() // 2, cy_box + int(174 * sc)))

            esc_txt = font_xs.render("ESC: Pausa / Salir   ·   R: Recargar", True, (147, 164, 185))
            screen.blit(esc_txt, (w // 2 - esc_txt.get_width() // 2, cy_box + int(228 * sc)))
            pygame.display.flip()

        now_s = 0.0
        director.initialize(now_s)
        primary = director.pick_primary_target(cam_yaw, cam_pitch)
        if primary is not None:
            ty, tp, trad = target_angles_deg(primary)
            tracker.begin_engagement(primary.id, now_s, cam_yaw, cam_pitch, ty, tp, trad)

        paused = False
        while now_s < duration_s:
            dt = min(0.05, clock.tick(240) / 1000.0)
            click_edge = False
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
                    elif (not paused) and ev.key == pygame.K_r:
                        was_rel = weapon.is_reloading
                        weapon.start_reload()
                        if sound_engine and weapon.is_reloading and not was_rel:
                            sound_engine.play("reload")
                elif (not paused) and ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    click_edge = True

            if paused:
                pygame.mouse.get_rel()
                overlay = pygame.Surface((w, h), pygame.SRCALPHA)
                overlay.fill((11, 16, 24, 185))
                screen.blit(overlay, (0, 0))
                pw_box, ph_box = int(round(440 * sc)), int(round(146 * sc))
                px_box, py_box = w // 2 - pw_box // 2, h // 2 - ph_box // 2
                pygame.draw.rect(screen, (23, 35, 51), (px_box, py_box, pw_box, ph_box), border_radius=12)
                pygame.draw.rect(screen, (41, 59, 80), (px_box, py_box, pw_box, ph_box), width=1, border_radius=12)
                pygame.draw.line(screen, (56, 165, 255), (px_box + 16, py_box + 1), (px_box + pw_box - 16, py_box + 1), 2)
                p_lbl = font_lg.render("PAUSA", True, (234, 241, 250))
                screen.blit(p_lbl, (w // 2 - p_lbl.get_width() // 2, py_box + int(28 * sc)))
                h1 = font_sm.render("ESC o R: Continuar   ·   Q: Salir al menú", True, (147, 164, 185))
                screen.blit(h1, (w // 2 - h1.get_width() // 2, py_box + int(86 * sc)))
                pygame.display.flip()
                continue

            now_s += dt
            pressed = pygame.mouse.get_pressed()
            lmb_held = bool(pressed[0])
            rmb_held = bool(pressed[2])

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

            # Weapon recovery + firing logic
            dp_rec, dy_rec = weapon.update(dt, lmb_held)
            cam_pitch = max(-85.0, min(85.0, cam_pitch + dp_rec))
            cam_yaw += dy_rec

            want_fire = (
                (weapon.spec.fire_mode == "auto" and lmb_held)
                or (weapon.spec.fire_mode == "semi" and click_edge)
            )
            if (not spec.is_continuous_track) and want_fire:
                prev_blocks = weapon.spam_blocks
                fired, sp_dyaw, sp_dpitch, kick_p, kick_y = weapon.try_fire(
                    is_ads=(active_mode in ("ads", "scope"))
                )
                if not fired and weapon.spam_blocks > prev_blocks and click_edge:
                    tracker.record_spam_attempt()
                    if sound_engine:
                        sound_engine.play("spam_block")
                if fired:
                    if sound_engine:
                        skey = "shot_heavy" if weapon.spec.id in ("shotgun", "sniper") else "shot_light"
                        sound_engine.play(skey)
                        if weapon.is_reloading:
                            sound_engine.play("reload")
                    hit_target, is_hs = renderer.check_hit(
                        cam_yaw,
                        cam_pitch,
                        director.targets,
                        director.pillars,
                        spread_dyaw_deg=sp_dyaw,
                        spread_dpitch_deg=sp_dpitch,
                    )
                    renderer.trigger_shot_fx(hit=hit_target is not None, is_headshot=is_hs)
                    if sound_engine and hit_target is not None:
                        sound_engine.play("headshot" if is_hs else "hit")
                    if hit_target is not None:
                        ty, tp, _ = target_angles_deg(hit_target)
                        if tracker._active_target_id != hit_target.id:
                            _, _, trad = target_angles_deg(hit_target)
                            tracker.begin_engagement(
                                hit_target.id, now_s, cam_yaw, cam_pitch, ty, tp, trad
                            )
                        dmg = weapon.spec.damage_head if is_hs else weapon.spec.damage_body
                        killed, _ = director.apply_damage(hit_target.id, dmg, now_s)
                        tracker.record_shot(
                            now_s,
                            cam_yaw,
                            cam_pitch,
                            ty,
                            tp,
                            hit=True,
                            is_headshot=is_hs,
                            killed=killed,
                        )
                        if killed:
                            next_p = director.pick_primary_target(cam_yaw, cam_pitch)
                            if next_p is not None:
                                ny, np_, nrad = target_angles_deg(next_p)
                                tracker.begin_engagement(
                                    next_p.id, now_s, cam_yaw, cam_pitch, ny, np_, nrad
                                )
                    else:
                        ref = director.pick_primary_target(cam_yaw, cam_pitch)
                        ry, rp = target_angles_deg(ref)[:2] if ref is not None else (cam_yaw, cam_pitch)
                        tracker.record_shot(
                            now_s,
                            cam_yaw,
                            cam_pitch,
                            ry,
                            rp,
                            hit=False,
                            is_headshot=False,
                            killed=False,
                        )

                    # Apply recoil kick after shot evaluation
                    cam_pitch = max(-85.0, min(85.0, cam_pitch + kick_p))
                    cam_yaw += kick_y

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

            bloom_deg = weapon.visual_bloom_deg(is_ads=(active_mode in ("ads", "scope")))
            spread_px = renderer.focal * math.tan(math.radians(bloom_deg))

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
                dynamic_spread_px=spread_px,
            )

            if active_mode == "scope":
                pygame.draw.circle(screen, (60, 88, 125), (w // 2, h // 2), min(w, h) // 3, 2)

            # Top tactical HUD bar
            hud_h = max(44, int(round(50 * sc)))
            hud_bg = pygame.Surface((w, hud_h), pygame.SRCALPHA)
            hud_bg.fill((11, 16, 24, 205))
            screen.blit(hud_bg, (0, 0))
            pygame.draw.line(screen, (41, 59, 80), (0, hud_h), (w, hud_h), 1)
            rem_s = max(0.0, duration_s - now_s)
            prog_w = int(round(w * (rem_s / max(0.1, duration_s))))
            pygame.draw.line(screen, (0, 200, 150), (0, hud_h - 1), (prog_w, hud_h - 1), 2)

            mode_tag = (
                f"MIRA {scope_multiplier_pct:.0f}%"
                if active_mode == "scope"
                else (f"ADS {ads_multiplier_pct:.0f}%" if active_mode == "ads" else "HIPFIRE")
            )
            if spec.is_continuous_track:
                acc = (
                    (tracker._track_hits / tracker._track_frames * 100.0)
                    if tracker._track_frames
                    else 100.0
                )
                right_str = f"[{mode_tag}]   En objetivo: {acc:.0f}%   |   {cm_per_360:.1f} cm/360 ({game_sens})"
            else:
                acc = (tracker.total_hits / tracker.total_shots * 100.0) if tracker.total_shots else 100.0
                kills = len([e for e in tracker.engagements if e.hit])
                right_str = f"[{mode_tag}]   Bajas: {kills}   Precisión: {acc:.0f}%   |   {cm_per_360:.1f} cm/360"
            left_hud = font_md.render(f"{round_banner or spec.name}", True, (234, 241, 250))
            time_hud = font_md.render(f"{rem_s:04.1f}s", True, (0, 200, 150))
            right_hud = font_sm.render(right_str, True, (147, 164, 185))
            screen.blit(left_hud, (18, (hud_h - left_hud.get_height()) // 2))
            screen.blit(time_hud, (18 + left_hud.get_width() + 18, (hud_h - time_hud.get_height()) // 2))
            screen.blit(right_hud, (w - right_hud.get_width() - 18, (hud_h - right_hud.get_height()) // 2))

            # Bottom-right Weapon / Ammo / Mechanics HUD panel
            wb_w = int(round(346 * sc))
            wb_h = int(round(68 * sc))
            wb_x = w - wb_w - 18
            wb_y = h - wb_h - 16
            w_box = pygame.Surface((wb_w, wb_h), pygame.SRCALPHA)
            w_box.fill((11, 16, 24, 210))
            screen.blit(w_box, (wb_x, wb_y))
            pygame.draw.rect(screen, (41, 59, 80), (wb_x, wb_y, wb_w, wb_h), 1, border_radius=8)
            accent_bar_col = (244, 190, 85) if weapon.is_reloading else (0, 200, 150)
            pygame.draw.line(screen, accent_bar_col, (wb_x + 1, wb_y + 8), (wb_x + 1, wb_y + wb_h - 8), 2)

            if spec.is_continuous_track:
                w_line1 = "TRACKING PURO — NO DISPARE"
                w_line2 = f"Dificultad: {diff_spec.name}"
                ammo_frac = 1.0
            elif weapon.is_reloading:
                w_line1 = f"{weapon.spec.name} — RECARGANDO ({weapon.reloading_left:.1f}s)"
                w_line2 = "Espera a completar la recarga..."
                ammo_frac = 0.0
            elif weapon.use_ammo:
                w_line1 = f"{weapon.spec.name}   |   {weapon.ammo}/{weapon.spec.mag_size}"
                w_line2 = f"{diff_spec.name} · {MECHANICS_MODES[chosen_mech].name} · [R] Recargar"
                ammo_frac = weapon.ammo / max(1, weapon.spec.mag_size)
            else:
                w_line1 = f"{weapon.spec.name}   |   Infinita"
                w_line2 = f"{diff_spec.name} · {MECHANICS_MODES[chosen_mech].name}"
                ammo_frac = 1.0

            l1_col = (244, 190, 85) if weapon.is_reloading else (234, 241, 250)
            screen.blit(font_sm.render(w_line1, True, l1_col), (wb_x + 14, wb_y + int(9 * sc)))
            screen.blit(font_xs.render(w_line2, True, (147, 164, 185)), (wb_x + 14, wb_y + int(31 * sc)))
            bar_y = wb_y + wb_h - int(11 * sc)
            bar_w = wb_w - 28
            pygame.draw.rect(screen, (23, 35, 51), (wb_x + 14, bar_y, bar_w, 4), border_radius=2)
            if ammo_frac > 0:
                pygame.draw.rect(screen, accent_bar_col, (wb_x + 14, bar_y, max(4, int(bar_w * ammo_frac)), 4), border_radius=2)

            pygame.display.flip()

        return tracker.summarize(duration_s=duration_s)
    finally:
        _set_relative_mouse(False)
