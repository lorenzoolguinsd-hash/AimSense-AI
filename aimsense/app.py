"""AimSense Lab Desktop Application (Tactical Performance Lab UI on Pygame-CE)."""

from __future__ import annotations

import ctypes
import os
from typing import Callable, List, Optional, Tuple
import pygame

from aimsense.audio import SoundEngine
from aimsense.games import (
    GAMES,
    cm360_to_sens,
    compute_edpi,
    convert_sens,
    format_sens,
    format_sens_raw,
    get_game,
    sens_to_cm360,
)
from aimsense.optimizer import (
    CalibrationResult,
    SensitivityOptimizer,
    build_progressive_stages,
    build_warmup_stages,
)
from aimsense.renderer3d import RangeRenderer3D
from aimsense.scenarios import SCENARIOS
from aimsense.storage import (
    UserProfile,
    append_calibration_record,
    append_training_session,
    compute_multiday_summary,
    export_calibration_report_txt,
    export_sessions_csv,
    load_profile,
    save_profile,
)
from aimsense.telemetry import RoundMetrics
from aimsense.trainer_session import run_fps_round
from aimsense.ui_kit import (
    ACCENT,
    ACCENT_DARK,
    BG,
    BG_SEC,
    BLUE,
    BLUE_DARK,
    BORDER,
    BORDER_SUBTLE,
    CARD,
    CARD_ALT,
    CARD_ELEV,
    DANGER,
    DISABLED,
    GRID_LINE,
    INPUT_BG,
    LOGICAL_H,
    LOGICAL_W,
    MINT,
    MUTED,
    TEXT,
    WARN,
    Button,
    NumericInput,
    UIViewport,
    draw_badge,
    draw_card,
    draw_fallback_logo,
    draw_progress_bar,
    draw_scenario_icon,
    draw_section_header,
    draw_tooltip,
    draw_wrapped_text,
    load_brand_logo,
)
from aimsense.weapons import DIFFICULTIES, MECHANICS_MODES, WEAPONS


RESOLUTIONS: List[Tuple[str, str]] = [
    ("auto", "Auto (Nativa)"),
    ("1280x720", "1280x720"),
    ("1366x768", "1366x768"),
    ("1600x900", "1600x900"),
    ("1920x1080", "1920x1080"),
    ("2560x1440", "2560x1440"),
]


class AimSenseApp:
    def __init__(self) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        os.environ.setdefault("SDL_MOUSE_RELATIVE_SPEED_SCALE", "1.0")
        os.environ.setdefault("SDL_HINT_RENDER_SCALE_QUALITY", "2")

        pygame.init()
        pygame.display.set_caption("AimSense Lab — Calibración Bayesiana & Entrenamiento Progresivo")
        icon_surf = load_brand_logo("logo_badge_64.png")
        if icon_surf is not None:
            try:
                pygame.display.set_icon(icon_surf)
            except Exception:
                pass
        self._logo_raw: Optional[pygame.Surface] = load_brand_logo("logo_header.png")
        self._logo_scaled: Optional[pygame.Surface] = None
        self._logo_scaled_px: int = 0

        self.width, self.height = LOGICAL_W, LOGICAL_H
        self.profile: UserProfile = load_profile()
        self.screen = pygame.display.set_mode((LOGICAL_W, LOGICAL_H))
        self.vp = UIViewport(self.screen)
        self._apply_display_mode(self.profile.fullscreen, self.profile.resolution)
        self.clock = pygame.time.Clock()
        self.sound = SoundEngine(enabled=self.profile.sound_enabled)

        self.tab: str = "ai"  # ai | train | converter | analytics | settings
        self.status_msg: str = ""
        self._lmb_down: bool = False
        self._pending_tooltip: Optional[Tuple[str, Tuple[int, int]]] = None

        init_cat = get_game(self.profile.game_id).category
        init_scen = "pure_track" if init_cat == "tracking_br" else "micro_flick"
        self.selected_scenario: str = init_scen
        self.selected_difficulty: str = "medium"
        self.selected_weapon: str = SCENARIOS[init_scen].default_weapon
        self.selected_mechanics: str = DIFFICULTIES["medium"].default_mechanics
        self.train_duration_s: float = 45.0
        self.last_round_metrics: Optional[RoundMetrics] = None
        self.last_calibration: Optional[CalibrationResult] = None

        # Converter inputs
        self.conv_from_game: str = self.profile.game_id
        self.conv_to_game: str = "cs2" if self.profile.game_id != "cs2" else "valorant"
        self.conv_sens_in = NumericInput(
            pygame.Rect(54, 210, 240, 38),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sensibilidad origen",
        )
        self.conv_dpi_from_in = NumericInput(
            pygame.Rect(314, 210, 266, 38),
            str(int(self.profile.dpi)),
            "DPI origen",
        )
        self.conv_dpi_to_in = NumericInput(
            pygame.Rect(699, 210, 240, 38),
            str(int(self.profile.dpi)),
            "DPI destino",
        )

        # Settings inputs
        self.set_dpi_in = NumericInput(
            pygame.Rect(54, 186, 136, 36), str(int(self.profile.dpi)), "DPI del Mouse"
        )
        self.set_sens_in = NumericInput(
            pygame.Rect(206, 186, 186, 36),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            f"Eje X ({get_game(self.profile.game_id).name})",
        )
        self.set_y_in = NumericInput(
            pygame.Rect(408, 186, 192, 36),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Eje Y (%)",
        )
        self.set_ads_in = NumericInput(
            pygame.Rect(54, 250, 265, 36),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. de objetivo (%)",
        )
        self.set_scope_in = NumericInput(
            pygame.Rect(335, 250, 265, 36),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

        # AI calibration inline inputs
        self.ai_dpi_in = NumericInput(
            pygame.Rect(680, 256, 114, 34), str(int(self.profile.dpi)), "DPI"
        )
        self.ai_x_in = NumericInput(
            pygame.Rect(810, 256, 194, 34),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sens. eje X",
        )
        self.ai_y_in = NumericInput(
            pygame.Rect(1020, 256, 194, 34),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Sens. eje Y (%)",
        )
        self.ai_ads_in = NumericInput(
            pygame.Rect(680, 320, 174, 34),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. objetivo (%)",
        )
        self.ai_scope_in = NumericInput(
            pygame.Rect(870, 320, 174, 34),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

    def _rebuild_fonts(self) -> None:
        sc = self.vp.scale
        self.font_hero = pygame.font.SysFont("Segoe UI", max(18, int(round(28 * sc))), bold=True)
        self.font_h1 = pygame.font.SysFont("Segoe UI", max(16, int(round(24 * sc))), bold=True)
        self.font_h2 = pygame.font.SysFont("Segoe UI", max(14, int(round(18 * sc))), bold=True)
        self.font_card = pygame.font.SysFont("Segoe UI", max(13, int(round(15 * sc))), bold=True)
        self.font_body = pygame.font.SysFont("Segoe UI", max(11, int(round(14 * sc))))
        self.font_sm = pygame.font.SysFont("Segoe UI", max(10, int(round(12 * sc))))
        self.font_xs = pygame.font.SysFont("Segoe UI", max(9, int(round(11 * sc))))
        self.font_mono = pygame.font.SysFont("Consolas", max(11, int(round(14 * sc))), bold=True)
        self.font_mono_lg = pygame.font.SysFont("Consolas", max(16, int(round(24 * sc))), bold=True)

    @staticmethod
    def _desktop_size() -> Tuple[int, int]:
        try:
            sizes = pygame.display.get_desktop_sizes()
            if sizes:
                return int(sizes[0][0]), int(sizes[0][1])
        except Exception:
            pass
        return (LOGICAL_W, LOGICAL_H)

    @staticmethod
    def _parse_res(res_id: str) -> Optional[Tuple[int, int]]:
        if res_id == "auto" or "x" not in res_id:
            return None
        try:
            parts = res_id.lower().split("x")
            w, h = int(parts[0]), int(parts[1])
            return (max(800, w), max(600, h))
        except Exception:
            return None

    def _apply_display_mode(self, fullscreen: bool, resolution_id: Optional[str] = None) -> None:
        """Configure native window or fullscreen at any common desktop resolution."""
        is_dummy = os.environ.get("SDL_VIDEODRIVER") == "dummy"
        res_str = resolution_id or self.profile.resolution
        desk_w, desk_h = self._desktop_size()
        parsed = self._parse_res(res_str)

        if is_dummy:
            tw, th = parsed if parsed else (LOGICAL_W, LOGICAL_H)
            self.screen = pygame.display.set_mode((tw, th))
        elif fullscreen:
            tw, th = parsed if parsed else (desk_w, desk_h)
            if (tw, th) == (desk_w, desk_h):
                self.screen = pygame.display.set_mode((tw, th), pygame.FULLSCREEN)
            else:
                try:
                    self.screen = pygame.display.set_mode((tw, th), pygame.FULLSCREEN | pygame.SCALED)
                except pygame.error:
                    self.screen = pygame.display.set_mode((tw, th), pygame.FULLSCREEN)
        else:
            if parsed:
                tw, th = parsed
            else:
                tw = LOGICAL_W if desk_w >= LOGICAL_W else desk_w
                th = LOGICAL_H if desk_h >= LOGICAL_H else desk_h
            if tw > desk_w or th > desk_h:
                tw, th = min(tw, desk_w), min(th, desk_h)
            self.screen = pygame.display.set_mode((tw, th))

        self.vp.configure(self.screen)
        self._logo_scaled = None
        self._rebuild_fonts()

    def _toggle_fullscreen(self) -> None:
        self.profile.fullscreen = not self.profile.fullscreen
        self._apply_display_mode(self.profile.fullscreen, self.profile.resolution)
        save_profile(self.profile)
        w, h = self.screen.get_size()
        self.status_msg = (
            f"Pantalla Completa ({w}x{h}) activada — F11 para salir"
            if self.profile.fullscreen
            else f"Modo Ventana ({w}x{h}) — F11 para Pantalla Completa"
        )

    def _set_resolution(self, res_id: str) -> None:
        self.profile.resolution = res_id
        self._apply_display_mode(self.profile.fullscreen, res_id)
        save_profile(self.profile)
        w, h = self.screen.get_size()
        self.status_msg = f"Resolución aplicada: {w}x{h}"

    def _sync_inputs_from_profile(self) -> None:
        gname = get_game(self.profile.game_id).name
        x_raw = format_sens_raw(self.profile.current_game_sens, self.profile.game_id)
        y_raw = format_sens_raw(self.profile.current_y_sens, self.profile.game_id)
        self.set_dpi_in.text = str(int(self.profile.dpi))
        self.set_sens_in.text = x_raw
        self.set_sens_in.label = f"Eje X ({gname})" if self.profile.game_id == "fortnite" else f"Sensibilidad ({gname})"
        self.set_y_in.text = y_raw
        self.set_ads_in.text = f"{self.profile.ads_multiplier_pct:.1f}"
        self.set_scope_in.text = f"{self.profile.scope_multiplier_pct:.1f}"

        self.ai_dpi_in.text = str(int(self.profile.dpi))
        self.ai_x_in.text = x_raw
        self.ai_x_in.label = "Eje X (%)" if self.profile.game_id == "fortnite" else f"Sensibilidad ({gname})"
        self.ai_y_in.text = y_raw
        self.ai_ads_in.text = f"{self.profile.ads_multiplier_pct:.1f}"
        self.ai_scope_in.text = f"{self.profile.scope_multiplier_pct:.1f}"

    def _apply_inline_inputs(self, from_ai_tab: bool, quiet: bool = False) -> bool:
        """Validate and save DPI + sensitivity (plus Fortnite Y/ADS/Scope if applicable)."""
        dpi_inp = self.ai_dpi_in if from_ai_tab else self.set_dpi_in
        x_inp = self.ai_x_in if from_ai_tab else self.set_sens_in
        y_inp = self.ai_y_in if from_ai_tab else self.set_y_in
        ads_inp = self.ai_ads_in if from_ai_tab else self.set_ads_in
        scope_inp = self.ai_scope_in if from_ai_tab else self.set_scope_in

        d = dpi_inp.parse()
        sx = x_inp.parse()
        if not d or not sx:
            if not quiet:
                self.status_msg = "Revisa que DPI y sensibilidad X sean números válidos."
            return False
        self.profile.dpi = d
        if self.profile.game_id == "fortnite":
            sy = y_inp.parse()
            ads = ads_inp.parse()
            scp = scope_inp.parse()
            if not sy or not ads or not scp:
                if not quiet:
                    self.status_msg = "Revisa los 4 valores de Fortnite (X, Y, Objetivo, Mira)."
                return False
            self.profile.set_fortnite_four(sx, sy, ads, scp)
        else:
            self.profile.set_from_game_sens(sx)
        save_profile(self.profile)
        self._sync_inputs_from_profile()
        if not quiet:
            self.status_msg = f"Perfil guardado: {int(d)} DPI | {self.profile.cm_per_360:.1f} cm/360"
        return True

    def _switch_active_game(self, new_game_id: str) -> None:
        self.profile.switch_game(new_game_id)
        save_profile(self.profile)
        self._sync_inputs_from_profile()
        cat = get_game(new_game_id).category
        if cat == "tracking_br" and self.selected_scenario in ("micro_flick", "angle_hold"):
            self._select_scenario("pure_track")
        elif cat == "tactical" and self.selected_scenario in ("pure_track", "shoot_track", "close_box"):
            self._select_scenario("micro_flick")
        self.status_msg = f"Juego activo: {get_game(new_game_id).name} ({self.profile.cm_per_360:.1f} cm/360)"

    def _select_scenario(self, scenario_id: str) -> None:
        self.selected_scenario = scenario_id
        spec = SCENARIOS.get(scenario_id, SCENARIOS["micro_flick"])
        if self.selected_weapon not in spec.allowed_weapons:
            self.selected_weapon = spec.default_weapon
        if spec.is_continuous_track:
            self.selected_weapon = "none"

    def _draw_logo(self, x: float, y: float, size: float) -> None:
        vp = self.vp
        px = vp.s(size)
        if self._logo_raw is not None:
            if self._logo_scaled is None or self._logo_scaled_px != px:
                self._logo_scaled = pygame.transform.smoothscale(self._logo_raw, (px, px))
                self._logo_scaled_px = px
            vp.blit(self._logo_scaled, (x, y))
        else:
            draw_fallback_logo(vp, x, y, size)

    def _draw_header(self, lpos: Tuple[int, int]) -> List[Tuple[str, Button]]:
        vp = self.vp
        hh = vp.sy(64)
        pygame.draw.rect(self.screen, BG_SEC, (0, 0, vp.win_w, hh))
        pygame.draw.line(self.screen, BORDER, (0, hh), (vp.win_w, hh), 1)

        # Brand mark + title
        self._draw_logo(22, 13, 38)
        brand = self.font_h2.render("AimSense", True, TEXT)
        ai_tag = self.font_h2.render("LAB", True, ACCENT)
        vp.blit(brand, (68, 13))
        vp.blit(ai_tag, (68 + vp.tw(brand) + 5, 13))
        sub_lbl = self.font_xs.render("TACTICAL PERFORMANCE LAB", True, MUTED)
        vp.blit(sub_lbl, (68, 36))

        # Five main navigation tabs with bottom indicator bar on active tab
        tabs = [
            ("ai", "Calibración"),
            ("train", "Entrenamiento"),
            ("converter", "Conversor"),
            ("analytics", "Analíticas"),
            ("settings", "Ajustes"),
        ]
        buttons: List[Tuple[str, Button]] = []
        tx = 258
        for tid, label in tabs:
            active = self.tab == tid
            btn = Button(
                pygame.Rect(tx, 14, 112, 36),
                label,
                bg=CARD if active else BG_SEC,
                fg=TEXT if active else MUTED,
                border=BORDER if active else BORDER_SUBTLE,
                radius=7,
                accent_bar=ACCENT if active else None,
            )
            hovered = btn.hit(lpos)
            btn.draw(vp, self.font_sm, hover=hovered, pressed=hovered and self._lmb_down)
            buttons.append((tid, btn))
            tx += 118

        # Compact fullscreen toggle
        fs_btn = Button(
            pygame.Rect(tx + 8, 15, 76, 34),
            "Ventana" if self.profile.fullscreen else "Full F11",
            bg=BLUE_DARK if self.profile.fullscreen else CARD,
            fg=BLUE if self.profile.fullscreen else MUTED,
            border=BLUE if self.profile.fullscreen else BORDER,
            radius=7,
        )
        fs_hov = fs_btn.hit(lpos)
        fs_btn.draw(vp, self.font_xs, hover=fs_hov, pressed=fs_hov and self._lmb_down)
        buttons.append(("__fullscreen__", fs_btn))

        # Telemetry status pill (game, sens, DPI, cm/360)
        gspec = get_game(self.profile.game_id)
        sens_str = format_sens(self.profile.current_game_sens, self.profile.game_id)
        badge_txt = f"{gspec.name} · {sens_str} · {int(self.profile.dpi)} DPI · {self.profile.cm_per_360:.1f} cm"
        b_surf = self.font_xs.render(badge_txt, True, TEXT)
        bw = vp.tw(b_surf) + 34
        bx = LOGICAL_W - bw - 20
        vp.draw_rect(CARD, (bx, 16, bw, 32), border_radius=16)
        vp.draw_rect(BORDER, (bx, 16, bw, 32), width=1, border_radius=16)
        vp.draw_circle(ACCENT, (bx + 14, 32), 4.0)
        vp.blit(b_surf, (bx + 24, 24))
        return buttons

    def _draw_gp_curve(
        self,
        rect: pygame.Rect,
        res: CalibrationResult,
        lpos: Tuple[int, int] = (-1, -1),
    ) -> None:
        vp = self.vp
        draw_card(vp, rect, accent_top=BLUE)

        pad_l, pad_r, pad_t, pad_b = 54, 24, 46, 42
        pw = rect.w - pad_l - pad_r
        ph = rect.h - pad_t - pad_b
        ox, oy = rect.x + pad_l, rect.y + pad_t

        title = self.font_card.render("Curva Bayesiana · Rendimiento Esperado vs cm/360", True, TEXT)
        vp.blit(title, (rect.x + 18, rect.y + 13))
        draw_badge(vp, rect.right - 122, rect.y + 10, "GP MODEL", self.font_xs, fg=BLUE, bg=BLUE_DARK, border=BLUE)

        # Recessed plot canvas
        vp.draw_rect(BG, (ox, oy, pw, ph), border_radius=6)
        vp.draw_rect(BORDER_SUBTLE, (ox, oy, pw, ph), width=1, border_radius=6)

        cms = res.curve_cm
        means = res.curve_mean
        stds = res.curve_std
        min_cm, max_cm = min(cms), max(cms)
        low_y = min(min(m - s for m, s in zip(means, stds)), min(o.score for o in res.observations)) - 4
        high_y = max(max(m + s for m, s in zip(means, stds)), max(o.score for o in res.observations)) + 4
        low_y = max(0.0, low_y)
        high_y = min(105.0, max(low_y + 15.0, high_y))

        def to_logical_pt(cm_val: float, score_val: float) -> Tuple[float, float]:
            fx = (cm_val - min_cm) / max(1e-5, max_cm - min_cm)
            fy = (score_val - low_y) / max(1e-5, high_y - low_y)
            return ox + fx * pw, oy + ph - fy * ph

        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            yv = low_y + frac * (high_y - low_y)
            _, py = to_logical_pt(min_cm, yv)
            vp.draw_line(GRID_LINE, (ox, py), (ox + pw, py), 1)
            lbl = self.font_xs.render(f"{yv:.0f}", True, MUTED)
            vp.blit(lbl, (ox - vp.tw(lbl) - 8, py - 7))

        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            xv = min_cm + frac * (max_cm - min_cm)
            px, _ = to_logical_pt(xv, low_y)
            vp.draw_line(GRID_LINE, (px, oy), (px, oy + ph), 1)
            lbl = self.font_xs.render(f"{xv:.0f} cm", True, MUTED)
            vp.blit(lbl, (px - vp.tw(lbl) / 2.0, oy + ph + 9))

        upper_pts = [vp.pt(*to_logical_pt(c, min(high_y, m + s))) for c, m, s in zip(cms, means, stds)]
        lower_pts = [vp.pt(*to_logical_pt(c, max(low_y, m - s))) for c, m, s in reversed(list(zip(cms, means, stds)))]
        band_surf = pygame.Surface((vp.win_w, vp.win_h), pygame.SRCALPHA)
        if len(upper_pts) >= 2:
            pygame.draw.polygon(band_surf, (0, 200, 150, 38), upper_pts + lower_pts)
            self.screen.blit(band_surf, (0, 0))

        mean_pts = [to_logical_pt(c, m) for c, m in zip(cms, means)]
        vp.draw_lines(ACCENT, False, mean_pts, 3)

        bx, _ = to_logical_pt(res.baseline_cm_360, low_y)
        vp.draw_line(WARN, (bx, oy), (bx, oy + ph), 1)
        vp.blit(self.font_xs.render("Base", True, WARN), (bx + 5, oy + 6))

        ox_opt, oy_opt = to_logical_pt(res.optimal_cm_360, res.predicted_peak_score)
        vp.draw_line(TEXT, (ox_opt, oy), (ox_opt, oy + ph), 2)
        vp.draw_circle(TEXT, (ox_opt, oy_opt), 7)
        vp.draw_circle(ACCENT, (ox_opt, oy_opt), 5)
        opt_lbl = self.font_xs.render(f"Óptimo {res.optimal_cm_360:.1f} cm", True, MINT)
        opt_tx = min(ox + pw - vp.tw(opt_lbl) - 6, ox_opt + 8)
        vp.blit(opt_lbl, (opt_tx, oy + 6))

        for idx, obs in enumerate(res.observations, start=1):
            px, py = to_logical_pt(obs.cm_per_360, obs.score)
            hov = (lpos[0] - px) ** 2 + (lpos[1] - py) ** 2 <= 90
            vp.draw_circle(MINT if hov else BLUE, (px, py), 6 if hov else 4.5)
            vp.draw_circle(TEXT, (px, py), 6 if hov else 4.5, 1)
            if hov:
                self._pending_tooltip = (
                    f"Ronda {idx}: {obs.cm_per_360:.1f} cm/360 · Score {obs.score:.1f}",
                    (int(px), int(py)),
                )

    def _run_ai_calibration_flow(self, progressive: bool = False) -> None:
        """Execute either the 5-stage Progressive Program or Fast Pure-Hand Bayesian Calibration."""
        self._apply_inline_inputs(from_ai_tab=True)
        stages = build_progressive_stages(self.profile.game_id) if progressive else []
        total_rounds = len(stages) if progressive else self.profile.calibration_rounds
        opt = SensitivityOptimizer(
            base_cm_360=self.profile.cm_per_360,
            total_rounds=total_rounds,
            game_id=self.profile.game_id,
            y_axis_ratio=self.profile.y_axis_ratio,
            ads_multiplier_pct=self.profile.ads_multiplier_pct,
            scope_multiplier_pct=self.profile.scope_multiplier_pct,
        )
        game_spec = get_game(self.profile.game_id)
        crosshair = self.profile.to_crosshair()

        while not opt.is_complete:
            cand_cm, rationale = opt.suggest_next_cm360()
            r_num = opt.current_round
            if progressive:
                st = stages[r_num - 1]
                scen_id = st.scenario_id
                scen = SCENARIOS[scen_id]
                banner = st.title
                round_rationale = f"{st.goal_note} | {rationale}"
                diff_id = st.difficulty_id
                weap_id = st.weapon_id
                mech_id = st.mechanics_id
                round_aim_mode = st.aim_mode
                dur_s = st.duration_s
            else:
                scen_id = opt.next_scenario()
                scen = SCENARIOS[scen_id]
                banner = f"Calibración Rápida — Ronda {r_num}/{opt.total_rounds}: {scen.name}"
                round_rationale = rationale
                diff_id = "easy"
                weap_id = scen.default_weapon
                mech_id = "pure"
                round_aim_mode = (
                    "ads"
                    if (game_spec.category == "tracking_br" and scen_id == "pure_track")
                    else "auto"
                )
                dur_s = scen.calibration_duration_s

            metrics = run_fps_round(
                self.screen,
                self.clock,
                scenario_id=scen_id,
                cm_per_360=cand_cm,
                dpi=self.profile.dpi,
                game_id=self.profile.game_id,
                duration_s=dur_s,
                crosshair=crosshair,
                round_banner=banner,
                rationale=round_rationale,
                y_axis_ratio=self.profile.y_axis_ratio,
                ads_multiplier_pct=self.profile.ads_multiplier_pct,
                scope_multiplier_pct=self.profile.scope_multiplier_pct,
                aim_mode=round_aim_mode,
                weapon_id=weap_id,
                difficulty_id=diff_id,
                mechanics_id=mech_id,
                sound_engine=self.sound,
            )
            if metrics is None:
                self.status_msg = "Calibración cancelada."
                return

            obs = opt.record_round(metrics)
            append_training_session(self.profile, metrics)

            if opt.is_complete:
                break

            next_cm, next_reason = opt.suggest_next_cm360()
            next_sens = format_sens(cm360_to_sens(next_cm, self.profile.dpi, self.profile.game_id), self.profile.game_id)
            waiting = True
            while waiting:
                lpos = self.vp.to_logical(pygame.mouse.get_pos())
                cont_btn = Button(
                    pygame.Rect(LOGICAL_W // 2 - 160, 560, 320, 46),
                    "Siguiente Ronda (ESPACIO)",
                    bg=ACCENT_DARK,
                    border=ACCENT,
                    accent_bar=MINT,
                )
                abort_btn = Button(
                    pygame.Rect(LOGICAL_W // 2 - 160, 616, 320, 36),
                    "Cancelar calibración (ESC)",
                    bg=CARD,
                    fg=MUTED,
                )
                for ev in pygame.event.get():
                    if ev.type == pygame.QUIT:
                        pygame.quit()
                        raise SystemExit
                    if ev.type == pygame.KEYDOWN:
                        if ev.key in (pygame.K_SPACE, pygame.K_RETURN):
                            waiting = False
                        elif ev.key == pygame.K_ESCAPE:
                            self.status_msg = "Calibración cancelada."
                            return
                    if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                        if cont_btn.hit(lpos):
                            waiting = False
                        elif abort_btn.hit(lpos):
                            self.status_msg = "Calibración cancelada."
                            return

                self.screen.fill(BG)
                cx, cy_c, cw, ch = LOGICAL_W // 2 - 380, 74, 760, 462
                draw_card(self.vp, (cx, cy_c, cw, ch), elevated=False, accent_top=ACCENT)

                draw_badge(
                    self.vp,
                    cx + 28,
                    cy_c + 22,
                    f"ETAPA {r_num} / {opt.total_rounds}",
                    self.font_xs,
                    fg=ACCENT,
                    bg=ACCENT_DARK,
                    border=ACCENT,
                )
                h = self.font_h1.render(f"Ronda completada — Score {obs.score:.1f}/100", True, TEXT)
                self.vp.blit(h, (cx + 150, cy_c + 18))
                draw_progress_bar(
                    self.vp,
                    (cx + 28, cy_c + 56, cw - 56, 7),
                    r_num / max(1, opt.total_rounds),
                    fill_col=ACCENT,
                )

                tested_sens = format_sens(
                    cm360_to_sens(obs.cm_per_360, self.profile.dpi, self.profile.game_id),
                    self.profile.game_id,
                )
                metrics_grid = [
                    ("Sensibilidad probada", f"{obs.cm_per_360:.1f} cm/360 ({tested_sens})", ACCENT),
                    ("Precisión / Headshots", f"{obs.accuracy_pct:.1f}%   ·   {obs.headshot_pct:.1f}% HS", TEXT),
                    ("TTK / Reacción", f"{obs.avg_ttk_ms:.0f} ms   ·   {obs.avg_reaction_ms:.0f} ms", BLUE),
                    ("Overshoot / Undershoot", f"{obs.overshoot_rate*100:.0f}% ov   ·   {obs.undershoot_rate*100:.0f}% un", WARN),
                    ("Eficiencia / Jitter", f"{obs.path_efficiency*100:.0f}%   ·   {obs.jitter_index:.2f} rev/obj", TEXT),
                ]
                sy = cy_c + 80
                for mk, mv, mc in metrics_grid:
                    self.vp.draw_rect(BG_SEC, (cx + 28, sy, cw - 56, 36), border_radius=7)
                    self.vp.blit(self.font_sm.render(mk, True, MUTED), (cx + 42, sy + 10))
                    val_s = self.font_mono.render(mv, True, mc)
                    self.vp.blit(val_s, (cx + cw - 42 - self.vp.tw(val_s), sy + 9))
                    sy += 44

                self.vp.draw_rect(BG, (cx + 28, sy + 8, cw - 56, 118), border_radius=8)
                self.vp.draw_rect(BORDER_SUBTLE, (cx + 28, sy + 8, cw - 56, 118), width=1, border_radius=8)
                nxt_title = self.font_card.render(
                    f"Siguiente ajuste Bayesiano -> {next_cm:.1f} cm/360 ({next_sens} en {game_spec.name})",
                    True,
                    WARN,
                )
                self.vp.blit(nxt_title, (cx + 44, sy + 20))
                draw_wrapped_text(
                    self.vp, next_reason, cx + 44, sy + 48, cw - 88, self.font_sm, MUTED
                )

                cont_btn.draw(self.vp, self.font_h2, cont_btn.hit(lpos))
                abort_btn.draw(self.vp, self.font_body, abort_btn.hit(lpos))
                pygame.display.flip()
                self.clock.tick(60)

        res = opt.finalize(self.profile.game_id, self.profile.dpi)
        self.last_calibration = res
        append_calibration_record(
            self.profile,
            optimal_cm=res.optimal_cm_360,
            baseline_cm=res.baseline_cm_360,
            confidence_pct=res.confidence_pct,
            best_score=res.best_observed_score,
        )
        self.status_msg = "¡Calibración completada!"

    def _draw_ai_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        gspec = get_game(self.profile.game_id)

        if self.last_calibration is None:
            draw_card(vp, (30, 78, 595, 602), accent_top=ACCENT)
            draw_card(vp, (645, 78, 605, 602))

            # Left card: Connected 5-stage progressive calibration pipeline
            draw_badge(vp, 466, 94, "BAYESIANO GP", self.font_xs, fg=ACCENT, bg=ACCENT_DARK, border=ACCENT)
            vp.blit(self.font_h1.render("Programa Progresivo", True, TEXT), (52, 92))
            draw_wrapped_text(
                vp,
                "Ajuste adaptativo por etapas: mide tu biomecánica escalando de tracking puro a combate real.",
                52,
                126,
                550,
                self.font_sm,
                MUTED,
            )

            stages_ui = [
                ("1", "Control Puro", "Tracking sin disparo para aislar fluidez y cm/360 base.", "BÁSICO", ACCENT, ACCENT_DARK),
                ("2", "Cadencia Anti-Spam", "Tiros semi-auto con bloqueo real para confirmar flicks X/Y.", "SEMI", BLUE, BLUE_DARK),
                ("3", "Control de Bloom", "Dispersión dinámica y first-shot accuracy en ADS.", "BLOOM", BLUE, BLUE_DARK),
                ("4", "Control de Recoil", "Tracking + disparo compensando retroceso sobre objetivos con HP.", "RECOIL", WARN, (62, 48, 22)),
                ("5", "Combate Pro Completo", "Recoil + bloom + munición, recarga [R] y mira lejana.", "PRO", DANGER, (66, 26, 34)),
            ]
            spine_x = 68
            vp.draw_line(BORDER, (spine_x, 198), (spine_x, 502), 2)

            sy = 172.0
            for num, head, desc, tag, t_col, t_bg in stages_ui:
                vp.draw_rect(CARD_ELEV, (92, sy, 512, 62), border_radius=8)
                vp.draw_rect(BORDER_SUBTLE, (92, sy, 512, 62), width=1, border_radius=8)
                node_cy = sy + 31
                vp.draw_circle(BG, (spine_x, node_cy), 14)
                vp.draw_circle(t_col, (spine_x, node_cy), 13, 2)
                n_lbl = self.font_xs.render(num, True, TEXT)
                vp.blit(n_lbl, (spine_x - vp.tw(n_lbl) / 2.0, node_cy - vp.th(n_lbl) / 2.0))

                vp.blit(self.font_card.render(head, True, TEXT), (106, sy + 8))
                draw_badge(vp, 514, sy + 8, tag, self.font_xs, fg=t_col, bg=t_bg, border=t_col, height=20)
                vp.blit(self.font_sm.render(desc, True, MUTED), (106, sy + 34))
                sy += 70

            prog_btn = Button(
                pygame.Rect(52, 548, 552, 50),
                f"Iniciar Programa Progresivo (5 Etapas · {gspec.name})",
                bg=ACCENT_DARK,
                border=ACCENT,
                accent_bar=MINT,
            )
            fast_btn = Button(
                pygame.Rect(52, 608, 552, 42),
                f"Calibración Rápida Bayesiana ({self.profile.calibration_rounds} rondas · Sin recoil)",
                bg=CARD_ELEV,
                fg=BLUE,
                border=BLUE,
            )
            p_hov, f_hov = prog_btn.hit(lpos), fast_btn.hit(lpos)
            prog_btn.draw(vp, self.font_card, hover=p_hov, pressed=p_hov and self._lmb_down)
            fast_btn.draw(vp, self.font_sm, hover=f_hov, pressed=f_hov and self._lmb_down)
            if p_hov:
                actions.append(("start_prog", lambda: self._run_ai_calibration_flow(progressive=True)))
            if f_hov:
                actions.append(("start_cal", lambda: self._run_ai_calibration_flow(progressive=False)))

            # Right card: Active game selector + inline configuration + compact calibration log
            draw_section_header(
                vp, 668, 94, 558, "Juego y Parámetros Base", self.font_h2, TEXT,
                right_tag=f"ACTIVO: {gspec.name.upper()}", right_font=self.font_xs, right_color=ACCENT,
            )
            gx, gy = 668, 134
            for gid, spec_g in GAMES.items():
                sel = self.profile.game_id == gid
                gb = Button(
                    pygame.Rect(gx, gy, 180, 32),
                    spec_g.name,
                    bg=ACCENT_DARK if sel else CARD_ELEV,
                    fg=TEXT if sel else MUTED,
                    border=ACCENT if sel else BORDER,
                    radius=7,
                    accent_bar=MINT if sel else None,
                )
                gh = gb.hit(lpos)
                gb.draw(vp, self.font_sm, hover=gh, pressed=gh and self._lmb_down)
                if gh:
                    actions.append((f"qgame_{gid}", lambda g=gid: self._switch_active_game(g)))
                gx += 189
                if gx > 1100:
                    gx = 668
                    gy += 38

            is_fn = self.profile.game_id == "fortnite"
            form_h = 156 if is_fn else 94
            vp.draw_rect(BG_SEC, (668, 212, 558, form_h), border_radius=10)
            vp.draw_rect(BORDER_SUBTLE, (668, 212, 558, form_h), width=1, border_radius=10)
            form_title = (
                "Tus 4 Datos de Fortnite (idénticos al menú del juego)"
                if is_fn
                else f"Sensibilidad actual en {gspec.name} ({self.profile.cm_per_360:.1f} cm/360)"
            )
            vp.blit(self.font_sm.render(form_title, True, ACCENT), (680, 218))

            self.ai_dpi_in.draw(vp, self.font_mono, self.font_xs, hover=self.ai_dpi_in.rect.collidepoint(lpos))
            self.ai_x_in.draw(vp, self.font_mono, self.font_xs, hover=self.ai_x_in.rect.collidepoint(lpos))
            if is_fn:
                self.ai_y_in.draw(vp, self.font_mono, self.font_xs, hover=self.ai_y_in.rect.collidepoint(lpos))
                self.ai_ads_in.draw(vp, self.font_mono, self.font_xs, hover=self.ai_ads_in.rect.collidepoint(lpos))
                self.ai_scope_in.draw(vp, self.font_mono, self.font_xs, hover=self.ai_scope_in.rect.collidepoint(lpos))
                save_q = Button(pygame.Rect(1060, 320, 154, 34), "Guardar datos", bg=ACCENT_DARK, border=ACCENT)
                cal_sep_y = 384
            else:
                save_q = Button(pygame.Rect(1020, 256, 194, 34), "Guardar datos", bg=ACCENT_DARK, border=ACCENT)
                cal_sep_y = 322

            sq_hov = save_q.hit(lpos)
            save_q.draw(vp, self.font_sm, hover=sq_hov, pressed=sq_hov and self._lmb_down)
            if sq_hov:
                actions.append(("save_quick", lambda: self._apply_inline_inputs(from_ai_tab=True)))

            draw_section_header(
                vp, 668, cal_sep_y, 558, "Últimas Calibraciones", self.font_h2, TEXT,
                right_tag=f"{len(self.profile.calibrations)} guardadas", right_font=self.font_xs,
            )
            if not self.profile.calibrations:
                vp.draw_rect(BG_SEC, (668, cal_sep_y + 42, 558, 72), border_radius=8)
                vp.blit(
                    self.font_body.render("Aún no completaste una calibración en este perfil.", True, MUTED),
                    (686, cal_sep_y + 68),
                )
            else:
                cy = cal_sep_y + 40
                for idx_c, rec in enumerate(reversed(self.profile.calibrations[-6:])):
                    gid_r = rec.get("game_id", "valorant")
                    rn = get_game(gid_r).name
                    s_txt = format_sens(float(rec.get("optimal_game_sens", 0.0)), gid_r)
                    row_bg = BG_SEC if idx_c % 2 == 0 else CARD_ELEV
                    vp.draw_rect(row_bg, (668, cy, 558, 34), border_radius=6)
                    ts_txt = rec["timestamp"][:16].replace("T", " ")
                    vp.blit(self.font_xs.render(ts_txt, True, MUTED), (680, cy + 10))
                    vp.blit(self.font_sm.render(rn, True, TEXT), (804, cy + 9))
                    vp.blit(self.font_mono.render(f"{s_txt} ({rec['optimal_cm_360']:.1f} cm)", True, ACCENT), (945, cy + 8))
                    conf_v = float(rec.get("confidence_pct", 0.0))
                    draw_badge(vp, 1144, cy + 6, f"{conf_v:.0f}%", self.font_xs, fg=BLUE, bg=BLUE_DARK, height=22)
                    cy += 38
        else:
            res = self.last_calibration
            opt_sens = cm360_to_sens(res.optimal_cm_360, self.profile.dpi, self.profile.game_id)
            opt_sens_str = format_sens(opt_sens, self.profile.game_id)

            # Elevated hero result card
            draw_card(vp, (30, 76, 1220, 124), elevated=True, border_col=ACCENT, accent_top=ACCENT)
            draw_badge(
                vp, 52, 90, "CALIBRACIÓN ÓPTIMA", self.font_xs, fg=ACCENT, bg=ACCENT_DARK, border=ACCENT, height=22
            )
            draw_badge(
                vp,
                214,
                90,
                f"CONFIANZA {res.confidence_pct:.0f}%",
                self.font_xs,
                fg=BLUE,
                bg=BLUE_DARK,
                border=BLUE,
                height=22,
            )

            if self.profile.game_id == "fortnite":
                y_pct = opt_sens * res.recommended_y_ratio
                headline = (
                    f"X {opt_sens:.1f}%   |   Y {y_pct:.1f}%   |   "
                    f"Obj {res.recommended_ads_pct:.1f}%   |   Mira {res.recommended_scope_pct:.1f}%"
                )
            else:
                headline = f"{res.optimal_cm_360:.1f} cm/360   ·   {gspec.name}: {opt_sens_str}"
            vp.blit(self.font_hero.render(headline, True, TEXT), (52, 120))
            sub_val = self.font_sm.render(
                f"Base física: {res.optimal_cm_360:.1f} cm/360 @ {int(self.profile.dpi)} DPI   ·   "
                f"Mejor score observado: {res.best_observed_score:.1f}/100 ({res.best_observed_cm_360:.1f} cm/360)",
                True,
                MUTED,
            )
            vp.blit(sub_val, (52, 162))

            def apply_opt() -> None:
                self.profile.cm_per_360 = res.optimal_cm_360
                self.profile.game_cm360_map[self.profile.game_id] = res.optimal_cm_360
                if self.profile.game_id == "fortnite":
                    self.profile.y_axis_ratio = res.recommended_y_ratio
                    self.profile.ads_multiplier_pct = res.recommended_ads_pct
                    self.profile.scope_multiplier_pct = res.recommended_scope_pct
                save_profile(self.profile)
                self._sync_inputs_from_profile()
                self.status_msg = f"Sensibilidad aplicada: {opt_sens_str} ({res.optimal_cm_360:.1f} cm/360)"

            def export_txt() -> None:
                out_path = export_calibration_report_txt(res, self.profile)
                self.status_msg = f"Reporte descargado: {out_path}"
                if os.name == "nt" and os.environ.get("SDL_VIDEODRIVER") != "dummy":
                    try:
                        os.startfile(str(out_path))  # type: ignore[attr-defined]
                    except Exception:
                        pass

            apply_btn = Button(
                pygame.Rect(946, 92, 284, 42),
                "Aplicar a mi Perfil",
                bg=ACCENT_DARK,
                border=ACCENT,
                accent_bar=MINT,
            )
            export_btn = Button(
                pygame.Rect(946, 144, 138, 38),
                "Descargar .TXT",
                bg=BLUE_DARK,
                fg=BLUE,
                border=BLUE,
            )
            re_btn = Button(
                pygame.Rect(1092, 144, 138, 38),
                "Recalibrar",
                bg=CARD,
                fg=MUTED,
            )
            ab_h, eb_h, rb_h = apply_btn.hit(lpos), export_btn.hit(lpos), re_btn.hit(lpos)
            apply_btn.draw(vp, self.font_card, hover=ab_h, pressed=ab_h and self._lmb_down)
            export_btn.draw(vp, self.font_sm, hover=eb_h, pressed=eb_h and self._lmb_down)
            re_btn.draw(vp, self.font_sm, hover=rb_h, pressed=rb_h and self._lmb_down)
            if ab_h:
                actions.append(("apply_opt", apply_opt))
            if eb_h:
                actions.append(("export_txt", export_txt))
            if rb_h:
                actions.append(("recal", lambda: setattr(self, "last_calibration", None)))

            self._draw_gp_curve(pygame.Rect(30, 214, 680, 464), res, lpos=lpos)

            draw_card(vp, (730, 214, 520, 464))
            draw_section_header(vp, 752, 228, 476, "Diagnóstico Biomecánico", self.font_h2, TEXT)

            # Visual overshoot vs undershoot bar derived from calibration rounds
            obs_list = res.observations or []
            avg_ov = sum(o.overshoot_rate for o in obs_list) / max(1, len(obs_list))
            avg_un = sum(o.undershoot_rate for o in obs_list) / max(1, len(obs_list))
            vp.draw_rect(BG_SEC, (752, 268, 476, 48), border_radius=8)
            vp.blit(self.font_xs.render(f"OVERSHOOT {avg_ov*100:.0f}%", True, DANGER), (764, 274))
            un_lbl = self.font_xs.render(f"UNDERSHOOT {avg_un*100:.0f}%", True, WARN)
            vp.blit(un_lbl, (1216 - vp.tw(un_lbl), 274))
            total_err = max(0.01, avg_ov + avg_un)
            split_w = 452 * (avg_ov / total_err)
            vp.draw_rect(WARN, (764, 296, 452, 8), border_radius=4)
            if avg_ov > 0.0:
                vp.draw_rect(DANGER, (764, 296, max(6.0, split_w), 8), border_radius=4)

            dy = 328.0
            for line in res.diagnosis_lines:
                dy = draw_wrapped_text(vp, "• " + line, 752, dy, 476, self.font_sm, TEXT) + 4

            dy = draw_section_header(vp, 752, dy + 6, 476, "Plan de Mejora Recomendado", self.font_h2, WARN)
            for tip in res.training_tips:
                dy = draw_wrapped_text(vp, "-> " + tip, 752, dy, 476, self.font_sm, MUTED) + 4

        return actions

    def _launch_training(self) -> None:
        m = run_fps_round(
            self.screen,
            self.clock,
            scenario_id=self.selected_scenario,
            cm_per_360=self.profile.cm_per_360,
            dpi=self.profile.dpi,
            game_id=self.profile.game_id,
            duration_s=self.train_duration_s,
            crosshair=self.profile.to_crosshair(),
            y_axis_ratio=self.profile.y_axis_ratio,
            ads_multiplier_pct=self.profile.ads_multiplier_pct,
            scope_multiplier_pct=self.profile.scope_multiplier_pct,
            weapon_id=self.selected_weapon,
            difficulty_id=self.selected_difficulty,
            mechanics_id=self.selected_mechanics,
            sound_engine=self.sound,
        )
        if m is not None:
            self.last_round_metrics = m
            append_training_session(self.profile, m)
            self.status_msg = f"Ronda guardada: {m.composite_score:.1f}/100 ({m.accuracy_pct:.1f}% precisión)"

    def _run_warmup_flow(self) -> None:
        """Run the 4-round ~3 minute Daily Warmup routine at the user's active sensitivity."""
        stages = build_warmup_stages(self.profile.game_id)
        crosshair = self.profile.to_crosshair()
        results: List[RoundMetrics] = []
        for st in stages:
            m = run_fps_round(
                self.screen,
                self.clock,
                scenario_id=st.scenario_id,
                cm_per_360=self.profile.cm_per_360,
                dpi=self.profile.dpi,
                game_id=self.profile.game_id,
                duration_s=st.duration_s,
                crosshair=crosshair,
                round_banner=st.title,
                rationale=st.goal_note,
                y_axis_ratio=self.profile.y_axis_ratio,
                ads_multiplier_pct=self.profile.ads_multiplier_pct,
                scope_multiplier_pct=self.profile.scope_multiplier_pct,
                aim_mode=st.aim_mode,
                weapon_id=st.weapon_id,
                difficulty_id=st.difficulty_id,
                mechanics_id=st.mechanics_id,
                sound_engine=self.sound,
            )
            if m is None:
                self.status_msg = "Calentamiento cancelado."
                return
            results.append(m)
            append_training_session(self.profile, m)

        self.last_round_metrics = results[-1]
        avg_sc = sum(r.composite_score for r in results) / len(results)
        avg_ac = sum(r.accuracy_pct for r in results) / len(results)
        self.status_msg = f"¡Warmup diario completado! Score medio: {avg_sc:.1f}/100 | Precisión: {avg_ac:.1f}%"

    def _draw_train_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        gspec = get_game(self.profile.game_id)

        vp.blit(self.font_h1.render("Campo de Entrenamiento 3D", True, TEXT), (30, 76))
        draw_badge(
            vp,
            364,
            82,
            f"{gspec.name.upper()} · FOV {gspec.default_hfov:.0f}°",
            self.font_xs,
            fg=BLUE,
            bg=BLUE_DARK,
            border=BLUE,
        )

        # Left 2x4 scenario cards grid with custom vector glyphs
        col_w, row_h = 294, 132
        for idx, (sid, spec) in enumerate(SCENARIOS.items()):
            col_i = idx % 2
            row_i = idx // 2
            cx = 30 + col_i * (col_w + 12)
            cy = 118 + row_i * (row_h + 10)
            sel = self.selected_scenario == sid
            is_rec = spec.recommended_for in ("all", gspec.category)
            rect = pygame.Rect(cx, cy, col_w, row_h)
            hovered = rect.collidepoint(lpos)

            draw_card(
                vp,
                rect,
                elevated=sel or hovered,
                border_col=ACCENT if sel else (BLUE if hovered else BORDER),
                accent_top=ACCENT if sel else None,
                radius=10,
                border_width=2 if sel else 1,
            )

            # Mini glyph box
            vp.draw_rect(BG_SEC, (cx + 12, cy + 12, 30, 30), border_radius=7)
            draw_scenario_icon(vp, sid, cx + 27, cy + 27, 20, ACCENT if sel else BLUE)

            vp.blit(self.font_card.render(spec.name, True, ACCENT if sel else TEXT), (cx + 50, cy + 10))
            vp.blit(self.font_xs.render(spec.subtitle, True, WARN), (cx + 50, cy + 30))
            if is_rec:
                draw_badge(vp, cx + col_w - 50, cy + 11, "Rec.", self.font_xs, fg=ACCENT, bg=ACCENT_DARK, height=19, pad_x=7)
            draw_wrapped_text(vp, spec.description, cx + 12, cy + 52, col_w - 24, self.font_sm, MUTED, line_gap=2)

            if hovered:
                actions.append((f"sel_{sid}", lambda s=sid: self._select_scenario(s)))

        # Right panel: Warmup Hero Banner + Free Config + Telemetry Summary
        draw_card(vp, (648, 118, 602, 558))

        # Highlighted Daily Warmup CTA card
        draw_card(vp, (668, 134, 562, 74), elevated=True, border_col=ACCENT, accent_top=ACCENT, radius=10)
        vp.blit(self.font_card.render("Rutina Diaria Guiada · Warmup 3m", True, MINT), (684, 146))
        vp.blit(
            self.font_sm.render("4 rondas rápidas de 40s sin modificar tu sensibilidad.", True, MUTED),
            (684, 172),
        )
        warmup_btn = Button(
            pygame.Rect(1038, 149, 178, 44),
            "Warmup Diario (3m)",
            bg=ACCENT_DARK,
            border=ACCENT,
            accent_bar=MINT,
        )
        wb_h = warmup_btn.hit(lpos)
        warmup_btn.draw(vp, self.font_sm, hover=wb_h, pressed=wb_h and self._lmb_down)
        if wb_h:
            actions.append(("warmup", self._run_warmup_flow))

        spec = SCENARIOS[self.selected_scenario]
        draw_section_header(
            vp, 668, 222, 562, f"Entrenamiento Libre · {spec.name}", self.font_h2, TEXT,
            right_tag="CONFIGURACIÓN", right_font=self.font_xs, right_color=BLUE,
        )

        vp.blit(self.font_sm.render("Dificultad", True, MUTED), (668, 266))
        dx = 766
        for did, dspec in DIFFICULTIES.items():
            active = self.selected_difficulty == did
            b = Button(
                pygame.Rect(dx, 260, 148, 30),
                dspec.name,
                bg=ACCENT_DARK if active else CARD_ELEV,
                fg=TEXT if active else MUTED,
                border=ACCENT if active else BORDER,
                radius=7,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                def pick_diff(d=did, dm=dspec.default_mechanics) -> None:
                    self.selected_difficulty = d
                    self.selected_mechanics = dm
                actions.append((f"diff_{did}", pick_diff))
            dx += 156

        vp.blit(self.font_sm.render("Arma", True, MUTED), (668, 304))
        wx = 766
        for wid in spec.allowed_weapons:
            wspec = WEAPONS[wid]
            active = self.selected_weapon == wid
            short_name = "Sin arma" if wid == "none" else wspec.name.split(" (")[0]
            b = Button(
                pygame.Rect(wx, 298, 148, 30),
                short_name,
                bg=BLUE_DARK if active else CARD_ELEV,
                fg=TEXT if active else MUTED,
                border=BLUE if active else BORDER,
                radius=7,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"weap_{wid}", lambda w=wid: setattr(self, "selected_weapon", w)))
            wx += 156

        vp.blit(self.font_sm.render("Mecánica", True, MUTED), (668, 342))
        mx = 766
        short_mech = {"pure": "Puro", "bloom": "Solo Bloom", "recoil": "Solo Recoil", "full": "Completo"}
        for mid in ("pure", "bloom", "recoil", "full"):
            active = self.selected_mechanics == mid
            b = Button(
                pygame.Rect(mx, 336, 110, 30),
                short_mech[mid],
                bg=ACCENT_DARK if active else CARD_ELEV,
                fg=TEXT if active else MUTED,
                border=ACCENT if active else BORDER,
                radius=7,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"mech_{mid}", lambda m=mid: setattr(self, "selected_mechanics", m)))
            mx += 116

        vp.blit(self.font_sm.render("Duración", True, MUTED), (668, 380))
        tx = 766
        for dur in (30.0, 45.0, 60.0):
            active = abs(self.train_duration_s - dur) < 0.1
            b = Button(
                pygame.Rect(tx, 374, 72, 30),
                f"{int(dur)}s",
                bg=ACCENT_DARK if active else CARD_ELEV,
                fg=TEXT if active else MUTED,
                border=ACCENT if active else BORDER,
                radius=7,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"dur_{dur}", lambda d=dur: setattr(self, "train_duration_s", d)))
            tx += 80

        launch_btn = Button(
            pygame.Rect(1018, 372, 212, 36),
            f"Jugar {int(self.train_duration_s)}s  ->",
            bg=BLUE_DARK,
            fg=TEXT,
            border=BLUE,
            accent_bar=BLUE,
        )
        lb_h = launch_btn.hit(lpos)
        launch_btn.draw(vp, self.font_card, hover=lb_h, pressed=lb_h and self._lmb_down)
        if lb_h:
            actions.append(("launch_train", self._launch_training))

        draw_section_header(vp, 668, 424, 562, "Telemetría de Última Ronda", self.font_h2, TEXT)

        if self.last_round_metrics is None:
            vp.draw_rect(BG_SEC, (668, 466, 562, 188), border_radius=8)
            draw_wrapped_text(
                vp,
                "Completa una ronda o un Warmup Diario para ver el análisis biomecánico: Score, TTK, Overshoot vs Undershoot, Eficiencia de Trazo, Micro-Jitter y bloqueos anti-spam.",
                688,
                512,
                522,
                self.font_body,
                MUTED,
            )
        else:
            m = self.last_round_metrics
            is_cont = SCENARIOS.get(m.scenario_id, SCENARIOS["micro_flick"]).is_continuous_track
            if is_cont:
                rows = [
                    ("Score Compuesto", f"{m.composite_score:.1f} / 100", ACCENT),
                    ("Tiempo en Objetivo", f"{m.accuracy_pct:.1f}%  ({m.headshot_pct:.0f}% HS)", TEXT),
                    ("Error Angular Promedio", f"{m.avg_tracking_err_deg:.2f}°", BLUE),
                    ("Over-track / Lag", f"{m.overshoot_rate*100:.0f}%  /  {m.undershoot_rate*100:.0f}%", WARN),
                    ("Estabilidad (Jitter)", f"{m.jitter_index:.2f} rev / 3s", TEXT),
                ]
            else:
                rows = [
                    ("Score Compuesto", f"{m.composite_score:.1f} / 100", ACCENT),
                    ("Precisión / Headshots", f"{m.accuracy_pct:.1f}%  /  {m.headshot_pct:.1f}% HS", TEXT),
                    ("TTK / Reacción", f"{m.avg_ttk_ms:.0f} ms  /  {m.avg_reaction_ms:.0f} ms", BLUE),
                    ("Overshoot / Undershoot", f"{m.overshoot_rate*100:.0f}% ({m.avg_overshoot_deg:.1f}°)  /  {m.undershoot_rate*100:.0f}% ({m.avg_undershoot_deg:.1f}°)", WARN),
                    ("Eficiencia de Trazo", f"{m.avg_path_efficiency*100:.1f}%", BLUE),
                    ("Micro-Jitter", f"{m.jitter_index:.2f} rev/obj", TEXT),
                    ("Bajas · Tiros · Spam", f"{m.targets_hit} bajas · {m.shots_fired} tiros · {m.spam_attempts} spam", MUTED),
                ]
            ry = 464
            for idx_r, (k, v, col) in enumerate(rows):
                vp.draw_rect(BG_SEC if idx_r % 2 == 0 else CARD_ELEV, (668, ry, 562, 26), border_radius=5)
                vp.blit(self.font_sm.render(k, True, MUTED), (680, ry + 5))
                vs = self.font_mono.render(v, True, col)
                vp.blit(vs, (1218 - vp.tw(vs), ry + 4))
                ry += 28

        return actions

    def _draw_converter_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Conversor Universal de Sensibilidad", True, TEXT), (30, 76))
        vp.blit(
            self.font_sm.render("Conversión física exacta preservando cm/360 y memoria muscular entre juegos y DPIs.", True, MUTED),
            (30, 108),
        )

        draw_card(vp, (30, 136, 575, 540), accent_top=ACCENT)
        draw_card(vp, (675, 136, 575, 540), accent_top=BLUE)

        # Center directional instrument badge
        vp.draw_rect(CARD_ELEV, (614, 344, 52, 42), border_radius=21)
        vp.draw_rect(ACCENT, (614, 344, 52, 42), width=1, border_radius=21)
        arr = self.font_h2.render("->", True, MINT)
        vp.blit(arr, (640 - vp.tw(arr) / 2.0, 353))

        draw_section_header(vp, 54, 152, 526, "Origen", self.font_h2, ACCENT, right_tag="INPUT", right_font=self.font_xs)
        self.conv_sens_in.draw(vp, self.font_mono, self.font_xs, hover=self.conv_sens_in.rect.collidepoint(lpos))
        self.conv_dpi_from_in.draw(vp, self.font_mono, self.font_xs, hover=self.conv_dpi_from_in.rect.collidepoint(lpos))

        vp.blit(self.font_sm.render("Juego de Origen", True, MUTED), (54, 266))
        gx, gy = 54, 290
        for gid, gspec in GAMES.items():
            sel = self.conv_from_game == gid
            b = Button(
                pygame.Rect(gx, gy, 170, 38),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ELEV,
                fg=TEXT if sel else MUTED,
                border=ACCENT if sel else BORDER,
                accent_bar=MINT if sel else None,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"cf_{gid}", lambda g=gid: setattr(self, "conv_from_game", g)))
            gx += 178
            if gx > 450:
                gx = 54
                gy += 48

        s_val = self.conv_sens_in.parse()
        d1 = self.conv_dpi_from_in.parse()
        d2 = self.conv_dpi_to_in.parse()

        # Origin quick physical summary box
        vp.draw_rect(BG_SEC, (54, 412, 526, 172), border_radius=10)
        vp.draw_rect(BORDER_SUBTLE, (54, 412, 526, 172), width=1, border_radius=10)
        if s_val and d1:
            cm_in = sens_to_cm360(s_val, d1, self.conv_from_game)
            edpi_in = compute_edpi(s_val, d1)
            vp.blit(self.font_xs.render("PERFIL FÍSICO DE ENTRADA", True, MUTED), (74, 428))
            vp.blit(self.font_mono_lg.render(f"{cm_in:.2f} cm/360", True, TEXT), (74, 456))
            vp.blit(self.font_body.render(f"eDPI Origen: {edpi_in:.0f}", True, ACCENT), (74, 502))
            vp.blit(self.font_xs.render(f"Juego: {get_game(self.conv_from_game).name} @ {int(d1)} DPI", True, MUTED), (74, 534))
        else:
            vp.blit(self.font_body.render("Ingresa sensibilidad y DPI válidos.", True, DANGER), (74, 486))

        draw_section_header(vp, 699, 152, 526, "Destino Equivalente", self.font_h2, BLUE, right_tag="OUTPUT", right_font=self.font_xs)
        self.conv_dpi_to_in.draw(vp, self.font_mono, self.font_xs, hover=self.conv_dpi_to_in.rect.collidepoint(lpos))

        vp.blit(self.font_sm.render("Juego de Destino", True, MUTED), (699, 266))
        gx, gy = 699, 290
        for gid, gspec in GAMES.items():
            sel = self.conv_to_game == gid
            b = Button(
                pygame.Rect(gx, gy, 170, 38),
                gspec.name,
                bg=BLUE_DARK if sel else CARD_ELEV,
                fg=TEXT if sel else MUTED,
                border=BLUE if sel else BORDER,
                accent_bar=BLUE if sel else None,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"ct_{gid}", lambda g=gid: setattr(self, "conv_to_game", g)))
            gx += 178
            if gx > 1100:
                gx = 699
                gy += 48

        draw_card(vp, (699, 412, 526, 172), elevated=True, border_col=ACCENT if (s_val and d1 and d2) else BORDER, radius=10)
        if s_val and d1 and d2:
            cm = sens_to_cm360(s_val, d1, self.conv_from_game)
            out_s = convert_sens(s_val, d1, self.conv_from_game, d2, self.conv_to_game)
            out_str = format_sens(out_s, self.conv_to_game)
            edpi_from = compute_edpi(s_val, d1)
            edpi_to = compute_edpi(out_s, d2)

            vp.blit(
                self.font_xs.render(f"RESULTADO EXACTO PARA {get_game(self.conv_to_game).name.upper()}", True, ACCENT),
                (720, 428),
            )
            vp.blit(self.font_mono_lg.render(f"{out_str}", True, MINT), (720, 454))
            draw_badge(vp, 720, 496, f"{cm:.2f} cm/360", self.font_sm, fg=TEXT, bg=BG_SEC, border=BORDER, height=26)
            draw_badge(vp, 864, 496, f"eDPI Destino: {edpi_to:.0f}", self.font_sm, fg=BLUE, bg=BLUE_DARK, border=BLUE, height=26)
            vp.blit(self.font_xs.render(f"eDPI Origen: {edpi_from:.0f}   ·   DPI Destino: {int(d2)}", True, MUTED), (720, 536))

            sync_btn = Button(
                pygame.Rect(699, 602, 526, 46),
                "Usar esta sensibilidad como mi perfil activo",
                bg=ACCENT_DARK,
                border=ACCENT,
                accent_bar=MINT,
            )
            sb_h = sync_btn.hit(lpos)
            sync_btn.draw(vp, self.font_card, hover=sb_h, pressed=sb_h and self._lmb_down)
            if sb_h:
                def apply_conv() -> None:
                    self.profile.game_id = self.conv_to_game
                    self.profile.dpi = d2
                    self.profile.cm_per_360 = round(cm, 2)
                    self.profile.game_cm360_map[self.conv_to_game] = self.profile.cm_per_360
                    save_profile(self.profile)
                    self._sync_inputs_from_profile()
                    self.status_msg = f"Perfil actualizado a {get_game(self.conv_to_game).name}: {out_str}"
                actions.append(("sync_conv", apply_conv))
        else:
            vp.blit(
                self.font_body.render("Ingresa valores numéricos válidos mayores a 0.", True, DANGER),
                (720, 486),
            )

        return actions

    def _draw_analytics_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Panel de Telemetría Multi-Día", True, TEXT), (30, 76))
        draw_badge(vp, 396, 82, "DATOS LOCALES", self.font_xs, fg=BLUE, bg=BLUE_DARK, border=BLUE)

        def export_csv() -> None:
            out_path = export_sessions_csv(self.profile)
            self.status_msg = f"Historial exportado: {out_path}"
            if os.name == "nt" and os.environ.get("SDL_VIDEODRIVER") != "dummy":
                try:
                    os.startfile(str(out_path))  # type: ignore[attr-defined]
                except Exception:
                    pass

        csv_btn = Button(
            pygame.Rect(1010, 76, 240, 36),
            "Exportar Historial (.CSV)",
            bg=BLUE_DARK,
            fg=BLUE,
            border=BLUE,
            accent_bar=BLUE,
        )
        cb_h = csv_btn.hit(lpos)
        csv_btn.draw(vp, self.font_sm, hover=cb_h, pressed=cb_h and self._lmb_down)
        if cb_h:
            actions.append(("export_csv", export_csv))

        summary = compute_multiday_summary(self.profile)
        delta = float(summary["delta_vs_day1"])
        delta_str = f"{delta:+.1f}" if summary["total_sessions"] > 0 else "0.0"
        delta_col = ACCENT if delta >= 0 else DANGER

        # 4 Telemetry KPI cards
        kx = 30
        kpi_w = 294
        # KPI 1
        draw_card(vp, (kx, 122, kpi_w, 74), accent_top=TEXT, radius=10)
        vp.blit(self.font_xs.render("DÍAS ACTIVOS / RONDAS", True, MUTED), (kx + 16, 132))
        vp.blit(self.font_h2.render(f"{summary['active_days']} días · {summary['total_sessions']} rondas", True, TEXT), (kx + 16, 156))

        # KPI 2
        kx += 309
        draw_card(vp, (kx, 122, kpi_w, 74), accent_top=delta_col, radius=10)
        vp.blit(self.font_xs.render("HOY VS DÍA 1 (SCORE)", True, MUTED), (kx + 16, 132))
        vp.blit(self.font_mono.render(f"{summary['latest_day_avg']:.1f} vs {summary['first_day_avg']:.1f}", True, TEXT), (kx + 16, 158))
        draw_badge(vp, kx + 206, 154, delta_str, self.font_xs, fg=delta_col, bg=BG_SEC, border=delta_col, height=22)

        # KPI 3
        kx += 309
        draw_card(vp, (kx, 122, kpi_w, 74), accent_top=BLUE, radius=10)
        vp.blit(self.font_xs.render("MEJOR / PRECISIÓN MEDIA", True, MUTED), (kx + 16, 132))
        vp.blit(self.font_mono.render(f"{summary['best_score']:.1f} pts · {summary['avg_accuracy']:.1f}%", True, BLUE), (kx + 16, 158))

        # KPI 4 (Overshoot vs Undershoot with dual bar)
        kx += 309
        draw_card(vp, (kx, 122, kpi_w, 74), accent_top=WARN, radius=10)
        vp.blit(self.font_xs.render("OVERSHOOT VS UNDERSHOOT", True, MUTED), (kx + 16, 132))
        ov_p = float(summary["avg_overshoot_pct"])
        un_p = float(summary["avg_undershoot_pct"])
        vp.blit(self.font_mono.render(f"{ov_p:.0f}% ov · {un_p:.0f}% un", True, WARN), (kx + 16, 152))
        vp.draw_rect(BG_SEC, (kx + 16, 178, 260, 6), border_radius=3)
        tot_ou = max(1.0, ov_p + un_p)
        if ov_p + un_p > 0:
            vp.draw_rect(WARN, (kx + 16, 178, 260, 6), border_radius=3)
            if ov_p > 0:
                vp.draw_rect(DANGER, (kx + 16, 178, max(6.0, 260 * (ov_p / tot_ou)), 6), border_radius=3)

        # Telemetry Evolution Chart
        sessions = self.profile.sessions
        draw_card(vp, (30, 208, 1220, 198))
        draw_section_header(
            vp, 52, 218, 1176, "Evolución de Score (últimas 25 sesiones)", self.font_h2, TEXT,
            right_tag="HOVER SOBRE PUNTOS PARA VER DETALLE", right_font=self.font_xs,
        )

        if len(sessions) < 2:
            vp.draw_rect(BG, (52, 260, 1176, 126), border_radius=8)
            vp.blit(
                self.font_body.render("Completa al menos 2 rondas de entrenamiento o calibración para graficar tu evolución.", True, MUTED),
                (72, 312),
            )
        else:
            recent = sessions[-25:]
            ox, oy, pw, ph = 86, 260, 1134, 126
            vp.draw_rect(BG, (ox, oy, pw, ph), border_radius=6)
            vp.draw_rect(BORDER_SUBTLE, (ox, oy, pw, ph), width=1, border_radius=6)
            for v in (0, 25, 50, 75, 100):
                py = oy + ph - (v / 100.0) * ph
                vp.draw_line(GRID_LINE, (ox, py), (ox + pw, py), 1)
                lbl = self.font_xs.render(str(v), True, MUTED)
                vp.blit(lbl, (ox - vp.tw(lbl) - 8, py - 7))

            pts: List[Tuple[float, float]] = []
            for idx, s in enumerate(recent):
                fx = idx / max(1, len(recent) - 1)
                fy = max(0.0, min(100.0, float(s.get("score", 0.0)))) / 100.0
                pts.append((ox + fx * pw, oy + ph - fy * ph))

            # Subtle translucent area fill under trajectory
            area_surf = pygame.Surface((vp.win_w, vp.win_h), pygame.SRCALPHA)
            poly_pts = [vp.pt(ox, oy + ph)] + [vp.pt(*p) for p in pts] + [vp.pt(ox + pw, oy + ph)]
            if len(poly_pts) >= 3:
                pygame.draw.polygon(area_surf, (0, 200, 150, 32), poly_pts)
                self.screen.blit(area_surf, (0, 0))

            vp.draw_lines(ACCENT, False, pts, 3)
            for idx, (p, s) in enumerate(zip(pts, recent)):
                hov = (lpos[0] - p[0]) ** 2 + (lpos[1] - p[1]) ** 2 <= 100
                vp.draw_circle(MINT if hov else BLUE, p, 6 if hov else 4)
                vp.draw_circle(TEXT, p, 6 if hov else 4, 1)
                if hov:
                    sn = SCENARIOS.get(s.get("scenario_id", ""), SCENARIOS["micro_flick"]).name
                    self._pending_tooltip = (
                        f"{s.get('timestamp', '')[:16].replace('T', ' ')} · {sn}: {s.get('score', 0):.1f}/100 ({s.get('accuracy_pct', 0):.0f}%)",
                        (int(p[0]), int(p[1])),
                    )

        # Recent Sessions Zebra Table
        draw_card(vp, (30, 418, 1220, 260))
        vp.blit(self.font_h2.render("Historial Reciente", True, TEXT), (52, 430))

        vp.draw_rect(CARD_ELEV, (50, 460, 1180, 26), border_radius=5)
        headers = ["Fecha", "Escenario", "cm/360", "Score", "Precisión", "HS%", "TTK", "Overshoot", "Undershoot"]
        xs = [62, 230, 425, 520, 610, 715, 805, 920, 1060]
        for h_txt, x in zip(headers, xs):
            vp.blit(self.font_xs.render(h_txt.upper(), True, MUTED), (x, 466))

        ry = 492
        for idx_s, s in enumerate(reversed(sessions[-6:])):
            vp.draw_rect(BG_SEC if idx_s % 2 == 0 else CARD, (50, ry, 1180, 28), border_radius=5)
            scen_name = SCENARIOS.get(s.get("scenario_id", ""), SCENARIOS["micro_flick"]).name
            vals = [
                s.get("timestamp", "")[:16].replace("T", " "),
                scen_name,
                f"{s.get('cm_per_360', 0):.1f}",
                f"{s.get('score', 0):.1f}",
                f"{s.get('accuracy_pct', 0):.1f}%",
                f"{s.get('headshot_pct', 0):.0f}%",
                f"{s.get('avg_ttk_ms', 0):.0f}ms",
                f"{s.get('overshoot_rate', 0)*100:.0f}%",
                f"{s.get('undershoot_rate', 0)*100:.0f}%",
            ]
            for c_idx, (v, x) in enumerate(zip(vals, xs)):
                if c_idx == 3:
                    col = ACCENT
                    fnt = self.font_mono
                elif c_idx in (2, 4, 5, 6, 7, 8):
                    col = MUTED if c_idx in (7, 8) else TEXT
                    fnt = self.font_mono
                else:
                    col = MUTED if c_idx == 0 else TEXT
                    fnt = self.font_sm
                vp.blit(fnt.render(v, True, col), (x, ry + 6))
            ry += 30
        return actions

    def _draw_settings_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Ajustes de Laboratorio y Pantalla", True, TEXT), (30, 76))

        draw_card(vp, (30, 118, 595, 560), accent_top=ACCENT)
        draw_card(vp, (645, 118, 605, 560), accent_top=BLUE)

        # Left card: Sensitivity & Game profile
        draw_section_header(vp, 54, 134, 546, "Sensibilidad y Perfil Activo", self.font_h2, ACCENT)
        self.set_dpi_in.draw(vp, self.font_mono, self.font_xs, hover=self.set_dpi_in.rect.collidepoint(lpos))
        self.set_sens_in.draw(vp, self.font_mono, self.font_xs, hover=self.set_sens_in.rect.collidepoint(lpos))
        if self.profile.game_id == "fortnite":
            self.set_y_in.draw(vp, self.font_mono, self.font_xs, hover=self.set_y_in.rect.collidepoint(lpos))
            self.set_ads_in.draw(vp, self.font_mono, self.font_xs, hover=self.set_ads_in.rect.collidepoint(lpos))
            self.set_scope_in.draw(vp, self.font_mono, self.font_xs, hover=self.set_scope_in.rect.collidepoint(lpos))
            base_game_y = 304
        else:
            base_game_y = 240

        vp.blit(self.font_sm.render("Juego Base", True, MUTED), (54, base_game_y))
        gx, gy = 54, base_game_y + 24
        for gid, gspec in GAMES.items():
            sel = self.profile.game_id == gid
            b = Button(
                pygame.Rect(gx, gy, 174, 34),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ELEV,
                fg=TEXT if sel else MUTED,
                border=ACCENT if sel else BORDER,
                accent_bar=MINT if sel else None,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                actions.append((f"sg_{gid}", lambda g=gid: self._switch_active_game(g)))
            gx += 186
            if gx > 470:
                gx = 54
                gy += 42

        rc_label_y = gy + 12
        vp.blit(self.font_sm.render("Rondas de Calibración Rápida", True, MUTED), (54, rc_label_y))
        rx = 54
        for rcount in (5, 7, 9):
            sel = self.profile.calibration_rounds == rcount
            b = Button(
                pygame.Rect(rx, rc_label_y + 24, 118, 34),
                f"{rcount} rondas",
                bg=ACCENT_DARK if sel else CARD_ELEV,
                fg=TEXT if sel else MUTED,
                border=ACCENT if sel else BORDER,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_sm, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                def set_rc(rc=rcount) -> None:
                    self.profile.calibration_rounds = rc
                    save_profile(self.profile)
                actions.append((f"rc_{rcount}", set_rc))
            rx += 128

        save_btn = Button(
            pygame.Rect(54, 616, 546, 44),
            "Guardar DPI y Sensibilidad",
            bg=ACCENT_DARK,
            border=ACCENT,
            accent_bar=MINT,
        )
        sb_h = save_btn.hit(lpos)
        save_btn.draw(vp, self.font_card, hover=sb_h, pressed=sb_h and self._lmb_down)
        if sb_h:
            actions.append(("save_settings", lambda: self._apply_inline_inputs(from_ai_tab=False)))

        # Right card: Crosshair preview + Audio + Display
        draw_section_header(vp, 668, 134, 558, "Mira Personalizada (Crosshair)", self.font_h2, BLUE)
        pr_rect = vp.rect(668, 174, 558, 122)
        vp.draw_rect(BG, (668, 174, 558, 122), border_radius=10)
        vp.draw_rect(BORDER, (668, 174, 558, 122), width=1, border_radius=10)

        prev_r = RangeRenderer3D(pr_rect.w, pr_rect.h)
        prev_surf = pygame.Surface((pr_rect.w, pr_rect.h))
        prev_surf.fill(BG)
        # Subtle range grid lines inside crosshair preview
        pygame.draw.line(prev_surf, GRID_LINE, (0, pr_rect.h // 2), (pr_rect.w, pr_rect.h // 2), 1)
        pygame.draw.line(prev_surf, GRID_LINE, (pr_rect.w // 2, 0), (pr_rect.w // 2, pr_rect.h), 1)
        pygame.draw.circle(
            prev_surf,
            (225, 76, 96),
            (pr_rect.w // 2, pr_rect.h // 2),
            max(4, vp.s(11)),
        )
        prev_r.draw_crosshair(prev_surf, self.profile.to_crosshair())
        self.screen.blit(prev_surf, (pr_rect.x, pr_rect.y))

        colors = [
            ("Verde", [0, 255, 170]),
            ("Cian", [0, 235, 255]),
            ("Blanco", [245, 245, 245]),
            ("Amarillo", [255, 225, 65]),
            ("Magenta", [255, 70, 175]),
        ]
        cx = 668
        for cname, rgb in colors:
            sel = self.profile.crosshair_color == rgb
            b = Button(
                pygame.Rect(cx, 308, 104, 30),
                cname,
                bg=CARD_ELEV if sel else BG_SEC,
                fg=TEXT if sel else MUTED,
                border=ACCENT if sel else BORDER,
                dot_color=tuple(rgb),  # type: ignore[arg-type]
                radius=7,
            )
            bh = b.hit(lpos)
            b.draw(vp, self.font_xs, hover=bh, pressed=bh and self._lmb_down)
            if bh:
                def set_col(col=rgb) -> None:
                    self.profile.crosshair_color = list(col)
                    save_profile(self.profile)
                actions.append((f"col_{cname}", set_col))
            cx += 113

        steppers = [
            ("Largo", "crosshair_length", 2, 16, 352),
            ("Gap", "crosshair_gap", 0, 12, 388),
            ("Grosor", "crosshair_thickness", 1, 5, 424),
        ]
        for label, attr, lo, hi, sy in steppers:
            val = getattr(self.profile, attr)
            vp.blit(self.font_sm.render(label, True, MUTED), (668, sy + 7))
            vp.blit(self.font_mono.render(str(val), True, TEXT), (758, sy + 7))
            minus_b = Button(pygame.Rect(822, sy, 42, 28), "-", bg=CARD_ELEV)
            plus_b = Button(pygame.Rect(874, sy, 42, 28), "+", bg=CARD_ELEV)
            mh, ph = minus_b.hit(lpos), plus_b.hit(lpos)
            minus_b.draw(vp, self.font_h2, hover=mh, pressed=mh and self._lmb_down)
            plus_b.draw(vp, self.font_h2, hover=ph, pressed=ph and self._lmb_down)
            if mh:
                def dec(a=attr, mn=lo) -> None:
                    setattr(self.profile, a, max(mn, getattr(self.profile, a) - 1))
                    save_profile(self.profile)
                actions.append((f"dec_{attr}", dec))
            if ph:
                def inc(a=attr, mx=hi) -> None:
                    setattr(self.profile, a, min(mx, getattr(self.profile, a) + 1))
                    save_profile(self.profile)
                actions.append((f"inc_{attr}", inc))

        dot_b = Button(
            pygame.Rect(944, 352, 134, 36),
            f"Punto: {'SI' if self.profile.crosshair_dot else 'NO'}",
            bg=ACCENT_DARK if self.profile.crosshair_dot else CARD_ELEV,
            fg=TEXT if self.profile.crosshair_dot else MUTED,
            border=ACCENT if self.profile.crosshair_dot else BORDER,
        )
        snd_b = Button(
            pygame.Rect(1088, 352, 138, 36),
            f"Sonido: {'ON' if self.profile.sound_enabled else 'OFF'}",
            bg=ACCENT_DARK if self.profile.sound_enabled else CARD_ELEV,
            fg=TEXT if self.profile.sound_enabled else MUTED,
            border=ACCENT if self.profile.sound_enabled else BORDER,
        )
        dh, sh = dot_b.hit(lpos), snd_b.hit(lpos)
        dot_b.draw(vp, self.font_sm, hover=dh, pressed=dh and self._lmb_down)
        snd_b.draw(vp, self.font_sm, hover=sh, pressed=sh and self._lmb_down)
        if dh:
            def toggle_dot() -> None:
                self.profile.crosshair_dot = not self.profile.crosshair_dot
                save_profile(self.profile)
            actions.append(("toggle_dot", toggle_dot))
        if sh:
            def toggle_sound() -> None:
                self.profile.sound_enabled = not self.profile.sound_enabled
                self.sound.enabled = self.profile.sound_enabled
                save_profile(self.profile)
                if self.sound.enabled:
                    self.sound.play("hit")
            actions.append(("toggle_sound", toggle_sound))

        vp.blit(
            self.font_xs.render("Audio táctico procedural (disparo, hit, headshot, recarga)", True, MUTED),
            (944, 400),
        )

        # Display & Resolution Section
        draw_section_header(vp, 668, 464, 558, "Pantalla y Resolución", self.font_h2, TEXT)
        cur_w, cur_h = self.screen.get_size()
        fs_b = Button(
            pygame.Rect(668, 502, 558, 36),
            f"Modo: {'PANTALLA COMPLETA' if self.profile.fullscreen else 'VENTANA'} ({cur_w}x{cur_h}) — Pulsa F11",
            bg=BLUE_DARK if self.profile.fullscreen else CARD_ELEV,
            fg=BLUE if self.profile.fullscreen else TEXT,
            border=BLUE if self.profile.fullscreen else BORDER,
        )
        fh = fs_b.hit(lpos)
        fs_b.draw(vp, self.font_sm, hover=fh, pressed=fh and self._lmb_down)
        if fh:
            actions.append(("toggle_fs", self._toggle_fullscreen))

        vp.blit(self.font_xs.render("Resolución de pantalla (16:9 / 16:10)", True, MUTED), (668, 548))
        rx, ry = 668, 570
        for res_id, res_lbl in RESOLUTIONS:
            sel = self.profile.resolution == res_id
            rb = Button(
                pygame.Rect(rx, ry, 178, 34),
                res_lbl,
                bg=ACCENT_DARK if sel else CARD_ELEV,
                fg=TEXT if sel else MUTED,
                border=ACCENT if sel else BORDER,
                accent_bar=MINT if sel else None,
            )
            rh = rb.hit(lpos)
            rb.draw(vp, self.font_sm, hover=rh, pressed=rh and self._lmb_down)
            if rh:
                actions.append((f"res_{res_id}", lambda r=res_id: self._set_resolution(r)))
            rx += 189
            if rx > 1100:
                rx = 668
                ry += 42

        return actions

    def run(self) -> None:
        running = True
        inputs: List[NumericInput] = [
            self.conv_sens_in,
            self.conv_dpi_from_in,
            self.conv_dpi_to_in,
            self.set_dpi_in,
            self.set_sens_in,
            self.set_y_in,
            self.set_ads_in,
            self.set_scope_in,
            self.ai_dpi_in,
            self.ai_x_in,
            self.ai_y_in,
            self.ai_ads_in,
            self.ai_scope_in,
        ]
        while running:
            lpos = self.vp.to_logical(pygame.mouse.get_pos())
            self._lmb_down = bool(pygame.mouse.get_pressed()[0])
            self._pending_tooltip = None
            self.screen.fill(BG)

            nav_buttons = self._draw_header(lpos)
            click_actions: List[Tuple[str, Callable[[], None]]] = []

            if self.tab == "ai":
                click_actions = self._draw_ai_tab(lpos)
            elif self.tab == "train":
                click_actions = self._draw_train_tab(lpos)
            elif self.tab == "converter":
                click_actions = self._draw_converter_tab(lpos)
            elif self.tab == "analytics":
                click_actions = self._draw_analytics_tab(lpos)
            elif self.tab == "settings":
                click_actions = self._draw_settings_tab(lpos)

            if self.status_msg:
                st_lbl = self.font_xs.render(self.status_msg, True, MINT)
                stw = self.vp.tw(st_lbl) + 28
                self.vp.draw_rect(ACCENT_DARK, (30, LOGICAL_H - 32, min(1220.0, stw), 24), border_radius=12)
                self.vp.draw_rect(ACCENT, (30, LOGICAL_H - 32, min(1220.0, stw), 24), width=1, border_radius=12)
                self.vp.draw_circle(MINT, (44, LOGICAL_H - 20), 3.5)
                self.vp.blit(st_lbl, (54, LOGICAL_H - 27))

            if self._pending_tooltip is not None:
                tt_txt, tt_pt = self._pending_tooltip
                draw_tooltip(self.vp, tt_txt, tt_pt, self.font_xs)

            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    if self.tab == "ai" and self.last_calibration is None:
                        self._apply_inline_inputs(from_ai_tab=True, quiet=True)
                    elif self.tab == "settings":
                        self._apply_inline_inputs(from_ai_tab=False, quiet=True)
                    save_profile(self.profile)
                    running = False
                elif ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_F11 or (
                        ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and (ev.mod & pygame.KMOD_ALT)
                    ):
                        self._toggle_fullscreen()
                        continue
                    entered = False
                    for inp in inputs:
                        if inp.handle_key(ev) is not None:
                            entered = True
                    if entered and self.tab in ("ai", "settings"):
                        self._apply_inline_inputs(from_ai_tab=(self.tab == "ai"), quiet=False)
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    ev_lpos = self.vp.to_logical(ev.pos)
                    if self.tab == "converter":
                        active_inputs = [self.conv_sens_in, self.conv_dpi_from_in, self.conv_dpi_to_in]
                    elif self.tab == "settings":
                        active_inputs = [self.set_dpi_in, self.set_sens_in, self.set_y_in, self.set_ads_in, self.set_scope_in]
                    elif self.tab == "ai" and self.last_calibration is None:
                        active_inputs = [self.ai_dpi_in, self.ai_x_in, self.ai_y_in, self.ai_ads_in, self.ai_scope_in]
                    else:
                        active_inputs = []
                    for inp in inputs:
                        inp.active = (inp in active_inputs) and inp.rect.collidepoint(ev_lpos)

                    for tid, btn in nav_buttons:
                        if btn.hit(ev_lpos):
                            if tid == "__fullscreen__":
                                self._toggle_fullscreen()
                                break
                            if self.tab == "ai" and self.last_calibration is None:
                                self._apply_inline_inputs(from_ai_tab=True, quiet=True)
                            elif self.tab == "settings":
                                self._apply_inline_inputs(from_ai_tab=False, quiet=True)
                            self.tab = tid
                            self.status_msg = ""
                            break
                    else:
                        if click_actions:
                            click_actions[0][1]()

            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()


def main() -> None:
    app = AimSenseApp()
    app.run()
