"""AimSense AI Desktop Application (Pygame UI)."""

from __future__ import annotations

import ctypes
import os
from typing import Callable, List, Optional, Tuple
import pygame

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
)
from aimsense.renderer3d import RangeRenderer3D
from aimsense.scenarios import SCENARIOS
from aimsense.storage import (
    UserProfile,
    append_calibration_record,
    append_training_session,
    export_calibration_report_txt,
    load_profile,
    save_profile,
)
from aimsense.telemetry import RoundMetrics
from aimsense.trainer_session import run_fps_round
from aimsense.weapons import DIFFICULTIES, MECHANICS_MODES, WEAPONS


# Theme palette
BG = (14, 18, 26)
CARD = (22, 28, 40)
CARD_ALT = (28, 36, 52)
BORDER = (46, 58, 82)
TEXT = (238, 244, 255)
MUTED = (146, 162, 190)
ACCENT = (0, 230, 170)
ACCENT_DARK = (0, 145, 108)
WARN = (255, 190, 75)
DANGER = (255, 88, 118)
BLUE = (80, 175, 255)


class Button:
    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        bg: Tuple[int, int, int] = CARD_ALT,
        fg: Tuple[int, int, int] = TEXT,
        border: Tuple[int, int, int] = BORDER,
    ) -> None:
        self.rect = rect
        self.label = label
        self.bg = bg
        self.fg = fg
        self.border = border

    def draw(self, surf: pygame.Surface, font: pygame.font.Font, hover: bool = False) -> None:
        col = tuple(min(255, c + 16) for c in self.bg) if hover else self.bg
        pygame.draw.rect(surf, col, self.rect, border_radius=8)
        pygame.draw.rect(surf, ACCENT if hover else self.border, self.rect, 1, border_radius=8)
        lbl = font.render(self.label, True, self.fg)
        surf.blit(
            lbl,
            (
                self.rect.centerx - lbl.get_width() // 2,
                self.rect.centery - lbl.get_height() // 2,
            ),
        )

    def hit(self, pos: Tuple[int, int]) -> bool:
        return self.rect.collidepoint(pos)


class NumericInput:
    def __init__(self, rect: pygame.Rect, value: str, label: str = "") -> None:
        self.rect = rect
        self.text = value
        self.label = label
        self.active = False

    def draw(self, surf: pygame.Surface, font: pygame.font.Font, font_sm: pygame.font.Font) -> None:
        if self.label:
            lb = font_sm.render(self.label, True, MUTED)
            surf.blit(lb, (self.rect.x, self.rect.y - 20))
        pygame.draw.rect(surf, (18, 23, 33), self.rect, border_radius=6)
        b_col = ACCENT if self.active else BORDER
        pygame.draw.rect(surf, b_col, self.rect, 2 if self.active else 1, border_radius=6)
        txt = font.render(self.text + ("|" if self.active else ""), True, TEXT)
        surf.blit(txt, (self.rect.x + 10, self.rect.centery - txt.get_height() // 2))

    def handle_key(self, ev: pygame.event.Event) -> Optional[float]:
        if not self.active:
            return None
        if ev.key == pygame.K_RETURN or ev.key == pygame.K_KP_ENTER:
            self.active = False
            return self.parse()
        if ev.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif ev.unicode in "0123456789.,":
            ch = "." if ev.unicode == "," else ev.unicode
            if ch == "." and "." in self.text:
                return None
            if len(self.text) < 10:
                self.text += ch
        return None

    def parse(self) -> Optional[float]:
        try:
            v = float(self.text.replace(",", "."))
            return v if v > 0 else None
        except ValueError:
            return None


def draw_wrapped_text(
    surf: pygame.Surface,
    text: str,
    x: int,
    y: int,
    max_w: int,
    font: pygame.font.Font,
    color: Tuple[int, int, int] = TEXT,
    line_gap: int = 4,
) -> int:
    words = text.split(" ")
    line = ""
    cy = y
    for w in words:
        cand = f"{line} {w}".strip()
        if font.size(cand)[0] <= max_w:
            line = cand
        else:
            if line:
                surf.blit(font.render(line, True, color), (x, cy))
                cy += font.get_height() + line_gap
            line = w
    if line:
        surf.blit(font.render(line, True, color), (x, cy))
        cy += font.get_height() + line_gap
    return cy


class AimSenseApp:
    def __init__(self) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        os.environ.setdefault("SDL_MOUSE_RELATIVE_SPEED_SCALE", "1.0")

        pygame.init()
        pygame.display.set_caption("AimSense Lab — Calibración Bayesiana & Entrenamiento Progresivo")
        self.width, self.height = 1220, 760
        self.profile: UserProfile = load_profile()
        self.screen = pygame.display.set_mode((self.width, self.height))
        self._apply_display_mode(self.profile.fullscreen)
        self.clock = pygame.time.Clock()

        self.font_h1 = pygame.font.SysFont("Segoe UI", 26, bold=True)
        self.font_h2 = pygame.font.SysFont("Segoe UI", 19, bold=True)
        self.font_body = pygame.font.SysFont("Segoe UI", 15)
        self.font_sm = pygame.font.SysFont("Segoe UI", 13)
        self.font_mono = pygame.font.SysFont("Consolas", 15, bold=True)

        self.tab: str = "ai"  # ai | train | converter | analytics | settings
        self.status_msg: str = ""

        # Training state (matched to loaded game category)
        init_cat = get_game(self.profile.game_id).category
        init_scen = "pure_track" if init_cat == "tracking_br" else "micro_flick"
        self.selected_scenario: str = init_scen
        self.selected_difficulty: str = "medium"
        self.selected_weapon: str = SCENARIOS[init_scen].default_weapon
        self.selected_mechanics: str = DIFFICULTIES["medium"].default_mechanics
        self.train_duration_s: float = 45.0
        self.last_round_metrics: Optional[RoundMetrics] = None

        # Calibration state
        self.last_calibration: Optional[CalibrationResult] = None

        # Converter state
        self.conv_from_game: str = self.profile.game_id
        self.conv_to_game: str = "cs2" if self.profile.game_id != "cs2" else "valorant"
        self.conv_sens_in = NumericInput(
            pygame.Rect(70, 225, 180, 36),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sensibilidad origen",
        )
        self.conv_dpi_from_in = NumericInput(
            pygame.Rect(275, 225, 150, 36),
            str(int(self.profile.dpi)),
            "DPI origen",
        )
        self.conv_dpi_to_in = NumericInput(
            pygame.Rect(680, 225, 150, 36),
            str(int(self.profile.dpi)),
            "DPI destino",
        )

        # Settings & quick AI-tab inputs
        self.set_dpi_in = NumericInput(
            pygame.Rect(70, 210, 140, 36), str(int(self.profile.dpi)), "DPI del Mouse"
        )
        self.set_sens_in = NumericInput(
            pygame.Rect(225, 210, 160, 36),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            f"Eje X ({get_game(self.profile.game_id).name})",
        )
        self.set_y_in = NumericInput(
            pygame.Rect(400, 210, 160, 36),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Eje Y (%)",
        )
        self.set_ads_in = NumericInput(
            pygame.Rect(70, 276, 175, 36),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. de objetivo (%)",
        )
        self.set_scope_in = NumericInput(
            pygame.Rect(265, 276, 175, 36),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

        # Quick inputs on AI tab (for Fortnite's 4 sliders + DPI)
        self.ai_dpi_in = NumericInput(
            pygame.Rect(642, 272, 110, 34), str(int(self.profile.dpi)), "DPI"
        )
        self.ai_x_in = NumericInput(
            pygame.Rect(768, 272, 175, 34),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sens. eje X",
        )
        self.ai_y_in = NumericInput(
            pygame.Rect(960, 272, 175, 34),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Sens. eje Y (%)",
        )
        self.ai_ads_in = NumericInput(
            pygame.Rect(642, 336, 170, 34),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. objetivo (%)",
        )
        self.ai_scope_in = NumericInput(
            pygame.Rect(828, 336, 170, 34),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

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

    def _apply_display_mode(self, fullscreen: bool) -> None:
        """Switch cleanly between 1220x760 windowed and hardware-scaled fullscreen."""
        is_dummy = os.environ.get("SDL_VIDEODRIVER") == "dummy"
        if fullscreen and not is_dummy:
            try:
                self.screen = pygame.display.set_mode(
                    (self.width, self.height), pygame.FULLSCREEN | pygame.SCALED
                )
            except pygame.error:
                self.screen = pygame.display.set_mode((self.width, self.height), pygame.FULLSCREEN)
        else:
            flags = 0 if is_dummy else pygame.SCALED
            try:
                self.screen = pygame.display.set_mode((self.width, self.height), flags)
            except pygame.error:
                self.screen = pygame.display.set_mode((self.width, self.height))

    def _toggle_fullscreen(self) -> None:
        self.profile.fullscreen = not self.profile.fullscreen
        self._apply_display_mode(self.profile.fullscreen)
        save_profile(self.profile)
        self.status_msg = (
            "Modo Pantalla Completa activado (F11 para salir)"
            if self.profile.fullscreen
            else "Modo Ventana activado (F11 para pantalla completa)"
        )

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
        # Pick default scenario suited to this game's genre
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

    def _draw_header(self, mouse_pos: Tuple[int, int]) -> List[Tuple[str, Button]]:
        pygame.draw.rect(self.screen, (18, 23, 34), (0, 0, self.width, 64))
        pygame.draw.line(self.screen, BORDER, (0, 64), (self.width, 64), 1)

        brand = self.font_h1.render("AimSense", True, TEXT)
        ai_tag = self.font_h1.render("LAB", True, ACCENT)
        self.screen.blit(brand, (24, 15))
        self.screen.blit(ai_tag, (24 + brand.get_width() + 6, 15))

        tabs = [
            ("ai", "Calibración"),
            ("train", "Entrenamiento"),
            ("converter", "Conversor"),
            ("analytics", "Analíticas"),
            ("settings", "Ajustes"),
        ]
        buttons: List[Tuple[str, Button]] = []
        tx = 196
        for tid, label in tabs:
            active = self.tab == tid
            btn = Button(
                pygame.Rect(tx, 14, 118, 36),
                label,
                bg=ACCENT_DARK if active else CARD,
                fg=(255, 255, 255) if active else MUTED,
                border=ACCENT if active else BORDER,
            )
            btn.draw(self.screen, self.font_sm, hover=btn.hit(mouse_pos))
            buttons.append((tid, btn))
            tx += 124

        fs_btn = Button(
            pygame.Rect(tx + 4, 14, 72, 36),
            "Ventana" if self.profile.fullscreen else "Full F11",
            bg=CARD_ALT,
            fg=BLUE,
            border=BLUE if self.profile.fullscreen else BORDER,
        )
        fs_btn.draw(self.screen, self.font_sm, hover=fs_btn.hit(mouse_pos))
        buttons.append(("__fullscreen__", fs_btn))

        # Active sens badge on right
        gspec = get_game(self.profile.game_id)
        sens_str = format_sens(self.profile.current_game_sens, self.profile.game_id)
        badge_txt = f"{gspec.name}: {sens_str} | {int(self.profile.dpi)} DPI | {self.profile.cm_per_360:.1f} cm/360"
        b_surf = self.font_sm.render(badge_txt, True, ACCENT)
        bw = b_surf.get_width() + 22
        bx = self.width - bw - 18
        pygame.draw.rect(self.screen, CARD, (bx, 16, bw, 32), border_radius=16)
        pygame.draw.rect(self.screen, (28, 95, 78), (bx, 16, bw, 32), 1, border_radius=16)
        self.screen.blit(b_surf, (bx + 11, 23))
        return buttons

    def _draw_gp_curve(
        self, rect: pygame.Rect, res: CalibrationResult
    ) -> None:
        pygame.draw.rect(self.screen, (16, 20, 29), rect, border_radius=8)
        pygame.draw.rect(self.screen, BORDER, rect, 1, border_radius=8)

        pad_l, pad_r, pad_t, pad_b = 52, 24, 34, 38
        pw = rect.w - pad_l - pad_r
        ph = rect.h - pad_t - pad_b
        ox, oy = rect.x + pad_l, rect.y + pad_t

        title = self.font_h2.render("Curva Bayesiana: Rendimiento vs Sensibilidad (cm/360)", True, TEXT)
        self.screen.blit(title, (rect.x + 16, rect.y + 8))

        cms = res.curve_cm
        means = res.curve_mean
        stds = res.curve_std
        min_cm, max_cm = min(cms), max(cms)
        low_y = min(min(m - s for m, s in zip(means, stds)), min(o.score for o in res.observations)) - 4
        high_y = max(max(m + s for m, s in zip(means, stds)), max(o.score for o in res.observations)) + 4
        low_y = max(0.0, low_y)
        high_y = min(105.0, max(low_y + 15.0, high_y))

        def to_px(cm_val: float, score_val: float) -> Tuple[int, int]:
            fx = (cm_val - min_cm) / max(1e-5, max_cm - min_cm)
            fy = (score_val - low_y) / max(1e-5, high_y - low_y)
            return int(ox + fx * pw), int(oy + ph - fy * ph)

        # Grid lines
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            yv = low_y + frac * (high_y - low_y)
            _, py = to_px(min_cm, yv)
            pygame.draw.line(self.screen, (30, 38, 54), (ox, py), (ox + pw, py), 1)
            lbl = self.font_sm.render(f"{yv:.0f}", True, MUTED)
            self.screen.blit(lbl, (ox - lbl.get_width() - 8, py - 8))

        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            xv = min_cm + frac * (max_cm - min_cm)
            px, _ = to_px(xv, low_y)
            pygame.draw.line(self.screen, (30, 38, 54), (px, oy), (px, oy + ph), 1)
            lbl = self.font_sm.render(f"{xv:.0f} cm", True, MUTED)
            self.screen.blit(lbl, (px - lbl.get_width() // 2, oy + ph + 8))

        # Confidence band polygon
        upper_pts = [to_px(c, min(high_y, m + s)) for c, m, s in zip(cms, means, stds)]
        lower_pts = [to_px(c, max(low_y, m - s)) for c, m, s in reversed(list(zip(cms, means, stds)))]
        band_surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        if len(upper_pts) >= 2:
            pygame.draw.polygon(band_surf, (0, 230, 170, 40), upper_pts + lower_pts)
            self.screen.blit(band_surf, (0, 0))

        # Mean GP curve
        mean_pts = [to_px(c, m) for c, m in zip(cms, means)]
        if len(mean_pts) >= 2:
            pygame.draw.lines(self.screen, ACCENT, False, mean_pts, 3)

        # Baseline marker
        bx, _ = to_px(res.baseline_cm_360, low_y)
        pygame.draw.line(self.screen, WARN, (bx, oy), (bx, oy + ph), 1)
        self.screen.blit(self.font_sm.render("Base", True, WARN), (bx + 4, oy + 4))

        # Optimal marker
        ox_opt, oy_opt = to_px(res.optimal_cm_360, res.predicted_peak_score)
        pygame.draw.line(self.screen, (255, 255, 255), (ox_opt, oy), (ox_opt, oy + ph), 2)
        pygame.draw.circle(self.screen, (255, 255, 255), (ox_opt, oy_opt), 7)
        pygame.draw.circle(self.screen, ACCENT, (ox_opt, oy_opt), 5)

        # Observed round points
        for obs in res.observations:
            px, py = to_px(obs.cm_per_360, obs.score)
            pygame.draw.circle(self.screen, BLUE, (px, py), 5)
            pygame.draw.circle(self.screen, TEXT, (px, py), 5, 1)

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
            )
            if metrics is None:
                self.status_msg = "Calibración cancelada."
                return

            obs = opt.record_round(metrics)
            append_training_session(self.profile, metrics)

            if opt.is_complete:
                break

            # Show inter-round live telemetry card
            next_cm, next_reason = opt.suggest_next_cm360()
            next_sens = format_sens(cm360_to_sens(next_cm, self.profile.dpi, self.profile.game_id), self.profile.game_id)
            waiting = True
            while waiting:
                mpos = pygame.mouse.get_pos()
                cont_btn = Button(
                    pygame.Rect(self.width // 2 - 150, 560, 300, 44),
                    "Siguiente Ronda (ESPACIO)",
                    bg=ACCENT_DARK,
                    border=ACCENT,
                )
                abort_btn = Button(
                    pygame.Rect(self.width // 2 - 150, 616, 300, 36),
                    "Cancelar calibración (ESC)",
                    bg=CARD,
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
                        if cont_btn.hit(mpos):
                            waiting = False
                        elif abort_btn.hit(mpos):
                            self.status_msg = "Calibración cancelada."
                            return

                self.screen.fill(BG)
                card = pygame.Rect(self.width // 2 - 360, 100, 720, 430)
                pygame.draw.rect(self.screen, CARD, card, border_radius=12)
                pygame.draw.rect(self.screen, BORDER, card, 1, border_radius=12)

                h = self.font_h1.render(
                    f"Ronda {r_num}/{opt.total_rounds} completada — Score {obs.score:.1f}/100",
                    True,
                    ACCENT,
                )
                self.screen.blit(h, (card.x + 28, card.y + 24))

                stats = [
                    f"Sensibilidad probada: {obs.cm_per_360:.1f} cm/360  ({format_sens(cm360_to_sens(obs.cm_per_360, self.profile.dpi, self.profile.game_id), self.profile.game_id)} en {game_spec.name})",
                    f"Precisión: {obs.accuracy_pct:.1f}%   |   Headshots: {obs.headshot_pct:.1f}%",
                    f"Tiempo a objetivo (TTK): {obs.avg_ttk_ms:.0f} ms   |   Reacción: {obs.avg_reaction_ms:.0f} ms",
                    f"Overshoot: {obs.overshoot_rate*100:.0f}%   |   Undershoot: {obs.undershoot_rate*100:.0f}%",
                    f"Eficiencia de trazo: {obs.path_efficiency*100:.0f}%   |   Jitter: {obs.jitter_index:.2f} rev/obj",
                ]
                sy = card.y + 78
                for st in stats:
                    self.screen.blit(self.font_body.render(st, True, TEXT), (card.x + 28, sy))
                    sy += 34

                pygame.draw.line(self.screen, BORDER, (card.x + 24, sy + 8), (card.right - 24, sy + 8), 1)
                nxt_title = self.font_h2.render(
                    f"Siguiente ajuste IA -> {next_cm:.1f} cm/360 ({next_sens} en {game_spec.name})",
                    True,
                    WARN,
                )
                self.screen.blit(nxt_title, (card.x + 28, sy + 24))
                draw_wrapped_text(
                    self.screen, next_reason, card.x + 28, sy + 58, card.w - 56, self.font_body, MUTED
                )

                cont_btn.draw(self.screen, self.font_h2, cont_btn.hit(mpos))
                abort_btn.draw(self.screen, self.font_body, abort_btn.hit(mpos))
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
        self.status_msg = "¡Calibración IA completada!"

    def _draw_ai_tab(self, mpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        actions: List[Tuple[str, Callable[[], None]]] = []
        gspec = get_game(self.profile.game_id)

        if self.last_calibration is None:
            # Welcome / Start calibration view
            left_card = pygame.Rect(30, 90, 560, 620)
            right_card = pygame.Rect(615, 90, 575, 620)
            for c in (left_card, right_card):
                pygame.draw.rect(self.screen, CARD, c, border_radius=12)
                pygame.draw.rect(self.screen, BORDER, c, 1, border_radius=12)

            self.screen.blit(self.font_h1.render("Programa Progresivo & Calibración", True, TEXT), (55, 114))
            draw_wrapped_text(
                self.screen,
                "Motor Bayesiano local que ajusta tu sensibilidad por etapas mientras escalas en complejidad real de disparo.",
                55,
                156,
                510,
                self.font_body,
                MUTED,
            )

            steps_info = [
                ("Etapa 1 · Control Puro", "Tracking puro sin disparos: mide fluidez base y ajusta tu cm/360."),
                ("Etapa 2 · Cadencia Anti-Spam", "Tiros semi-auto con bloqueo de cadencia para confirmar flicks X/Y."),
                ("Etapa 3 · Control de Bloom", "Solo dispersión dinámica (first-shot accuracy + ráfagas) en ADS."),
                ("Etapa 4 · Control de Recoil", "Tracking + Disparo sobre objetivos con HP compensando retroceso."),
                ("Etapa 5 · Combate Pro (Recoil + Bloom)", "Dificultad alta con munición, recarga y mira lejana."),
            ]
            sy = 216
            for head, desc in steps_info:
                self.screen.blit(self.font_h2.render(head, True, ACCENT), (55, sy))
                sy = draw_wrapped_text(self.screen, desc, 55, sy + 24, 510, self.font_sm, TEXT) + 7

            prog_btn = Button(
                pygame.Rect(55, 574, 510, 50),
                f"Iniciar Programa Progresivo (5 Etapas · {gspec.name})",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            fast_btn = Button(
                pygame.Rect(55, 634, 510, 42),
                f"Calibración Rápida Bayesiana ({self.profile.calibration_rounds} rondas · Sin recoil)",
                bg=CARD_ALT,
                border=BLUE,
            )
            prog_btn.draw(self.screen, self.font_h2, prog_btn.hit(mpos))
            fast_btn.draw(self.screen, self.font_sm, fast_btn.hit(mpos))
            if prog_btn.hit(mpos):
                actions.append(("start_prog", lambda: self._run_ai_calibration_flow(progressive=True)))
            if fast_btn.hit(mpos):
                actions.append(("start_cal", lambda: self._run_ai_calibration_flow(progressive=False)))

            # Right card: Quick Game Switcher + Inline 4-value form + Recent Calibrations
            self.screen.blit(self.font_h2.render("Selecciona tu Juego", True, TEXT), (642, 110))
            gx, gy = 642, 140
            for gid, spec_g in GAMES.items():
                sel = self.profile.game_id == gid
                gb = Button(
                    pygame.Rect(gx, gy, 168, 32),
                    spec_g.name,
                    bg=ACCENT_DARK if sel else CARD_ALT,
                    border=ACCENT if sel else BORDER,
                )
                gb.draw(self.screen, self.font_sm, gb.hit(mpos))
                if gb.hit(mpos):
                    actions.append((f"qgame_{gid}", lambda g=gid: self._switch_active_game(g)))
                gx += 178
                if gx > 1050:
                    gx = 642
                    gy += 38

            pygame.draw.line(self.screen, BORDER, (640, 224), (1165, 224), 1)
            form_title = (
                "Tus 4 Datos de Fortnite (igual que en Ajustes del juego)"
                if self.profile.game_id == "fortnite"
                else f"Configuración Actual ({gspec.name} · {self.profile.cm_per_360:.1f} cm/360)"
            )
            self.screen.blit(self.font_sm.render(form_title, True, ACCENT), (642, 230))
            self.ai_dpi_in.draw(self.screen, self.font_mono, self.font_sm)
            self.ai_x_in.draw(self.screen, self.font_mono, self.font_sm)
            if self.profile.game_id == "fortnite":
                self.ai_y_in.draw(self.screen, self.font_mono, self.font_sm)
                self.ai_ads_in.draw(self.screen, self.font_mono, self.font_sm)
                self.ai_scope_in.draw(self.screen, self.font_mono, self.font_sm)
                save_q = Button(pygame.Rect(1012, 336, 152, 34), "Guardar datos", bg=CARD_ALT, border=ACCENT)
                cal_sep_y = 388
            else:
                save_q = Button(pygame.Rect(960, 272, 175, 34), "Guardar datos", bg=CARD_ALT, border=ACCENT)
                cal_sep_y = 328

            save_q.draw(self.screen, self.font_sm, save_q.hit(mpos))
            if save_q.hit(mpos):
                actions.append(("save_quick", lambda: self._apply_inline_inputs(from_ai_tab=True)))

            pygame.draw.line(self.screen, BORDER, (640, cal_sep_y), (1165, cal_sep_y), 1)
            self.screen.blit(self.font_h2.render("Últimas Calibraciones Guardadas", True, TEXT), (642, cal_sep_y + 12))
            if not self.profile.calibrations:
                self.screen.blit(
                    self.font_body.render("Aún no has completado una calibración IA.", True, MUTED),
                    (642, cal_sep_y + 50),
                )
            else:
                cy = cal_sep_y + 50
                for rec in reversed(self.profile.calibrations[-6:]):
                    gid_r = rec.get("game_id", "valorant")
                    rn = get_game(gid_r).name
                    s_txt = format_sens(float(rec.get("optimal_game_sens", 0.0)), gid_r)
                    txt = (
                        f"{rec['timestamp'][:16].replace('T', ' ')} · {rn}: "
                        f"{s_txt} ({rec['optimal_cm_360']:.1f} cm) "
                        f"[{rec['confidence_pct']:.0f}% conf]"
                    )
                    self.screen.blit(self.font_sm.render(txt, True, TEXT), (642, cy))
                    cy += 26
        else:
            res = self.last_calibration
            opt_sens = cm360_to_sens(res.optimal_cm_360, self.profile.dpi, self.profile.game_id)
            opt_sens_str = format_sens(opt_sens, self.profile.game_id)

            # Top result banner
            top_card = pygame.Rect(30, 84, 1160, 128)
            pygame.draw.rect(self.screen, CARD, top_card, border_radius=12)
            pygame.draw.rect(self.screen, ACCENT, top_card, 1, border_radius=12)

            self.screen.blit(
                self.font_sm.render("SENSIBILIDAD ÓPTIMA RECOMENDADA POR IA", True, ACCENT),
                (52, 98),
            )
            if self.profile.game_id == "fortnite":
                y_pct = opt_sens * res.recommended_y_ratio
                headline = (
                    f"X: {opt_sens:.1f}%  |  Y: {y_pct:.1f}%  |  "
                    f"Objetivo: {res.recommended_ads_pct:.1f}%  |  Mira: {res.recommended_scope_pct:.1f}%"
                )
            else:
                headline = f"{res.optimal_cm_360:.1f} cm/360   |   {gspec.name}: {opt_sens_str} @ {int(self.profile.dpi)} DPI"
            big_val = self.font_h1.render(headline, True, TEXT)
            self.screen.blit(big_val, (52, 122))
            sub_val = self.font_body.render(
                f"{res.optimal_cm_360:.1f} cm/360 · Confianza: {res.confidence_pct:.1f}% · Mejor score: {res.best_observed_score:.1f}/100 ({res.best_observed_cm_360:.1f} cm/360)",
                True,
                MUTED,
            )
            self.screen.blit(sub_val, (52, 166))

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
                pygame.Rect(890, 100, 280, 44),
                "Aplicar a mi Perfil",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            export_btn = Button(
                pygame.Rect(890, 154, 136, 40),
                "Descargar .TXT",
                bg=(28, 72, 120),
                border=BLUE,
            )
            re_btn = Button(
                pygame.Rect(1034, 154, 136, 40),
                "Recalibrar",
                bg=CARD_ALT,
            )
            apply_btn.draw(self.screen, self.font_h2, apply_btn.hit(mpos))
            export_btn.draw(self.screen, self.font_sm, export_btn.hit(mpos))
            re_btn.draw(self.screen, self.font_sm, re_btn.hit(mpos))
            if apply_btn.hit(mpos):
                actions.append(("apply_opt", apply_opt))
            if export_btn.hit(mpos):
                actions.append(("export_txt", export_txt))
            if re_btn.hit(mpos):
                actions.append(("recal", lambda: setattr(self, "last_calibration", None)))

            # Curve plot on left, diagnosis on right
            self._draw_gp_curve(pygame.Rect(30, 230, 650, 480), res)

            diag_card = pygame.Rect(700, 230, 490, 480)
            pygame.draw.rect(self.screen, CARD, diag_card, border_radius=12)
            pygame.draw.rect(self.screen, BORDER, diag_card, 1, border_radius=12)

            self.screen.blit(self.font_h2.render("Diagnóstico Biomecánico IA", True, TEXT), (722, 248))
            dy = 282
            for line in res.diagnosis_lines:
                dy = draw_wrapped_text(self.screen, "• " + line, 722, dy, 446, self.font_sm, TEXT) + 8

            pygame.draw.line(self.screen, BORDER, (722, dy + 4), (1168, dy + 4), 1)
            self.screen.blit(self.font_h2.render("Plan de Mejora Recomendado", True, WARN), (722, dy + 16))
            dy += 48
            for tip in res.training_tips:
                dy = draw_wrapped_text(self.screen, "-> " + tip, 722, dy, 446, self.font_sm, MUTED) + 6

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
        )
        if m is not None:
            self.last_round_metrics = m
            append_training_session(self.profile, m)
            self.status_msg = f"Ronda guardada: {m.composite_score:.1f}/100 ({m.accuracy_pct:.1f}% precisión)"

    def _draw_train_tab(self, mpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        actions: List[Tuple[str, Callable[[], None]]] = []
        gspec = get_game(self.profile.game_id)
        self.screen.blit(
            self.font_h1.render(f"Entrenamiento Libre — {gspec.name} (FOV {gspec.default_hfov}°)", True, TEXT),
            (32, 82),
        )

        # 8 Scenario cards in a 2-column x 4-row grid on left
        col_w, row_h = 276, 134
        for idx, (sid, spec) in enumerate(SCENARIOS.items()):
            col_i = idx % 2
            row_i = idx // 2
            cx = 32 + col_i * (col_w + 14)
            cy = 124 + row_i * (row_h + 10)
            sel = self.selected_scenario == sid
            is_rec = spec.recommended_for in ("all", gspec.category)
            rect = pygame.Rect(cx, cy, col_w, row_h)
            pygame.draw.rect(self.screen, CARD_ALT if sel else CARD, rect, border_radius=10)
            pygame.draw.rect(self.screen, ACCENT if sel else BORDER, rect, 2 if sel else 1, border_radius=10)

            self.screen.blit(self.font_h2.render(spec.name, True, ACCENT if sel else TEXT), (cx + 12, cy + 10))
            if is_rec:
                tag = self.font_sm.render("Rec.", True, ACCENT)
                self.screen.blit(tag, (cx + col_w - tag.get_width() - 10, cy + 13))
            self.screen.blit(self.font_sm.render(spec.subtitle, True, WARN), (cx + 12, cy + 34))
            draw_wrapped_text(self.screen, spec.description, cx + 12, cy + 56, col_w - 24, self.font_sm, MUTED, line_gap=2)

            if rect.collidepoint(mpos):
                actions.append((f"sel_{sid}", lambda s=sid: self._select_scenario(s)))

        # Right panel: Difficulty, Weapon, Mechanics, Duration + Last round telemetry
        r_card = pygame.Rect(620, 124, 570, 586)
        pygame.draw.rect(self.screen, CARD, r_card, border_radius=12)
        pygame.draw.rect(self.screen, BORDER, r_card, 1, border_radius=12)

        spec = SCENARIOS[self.selected_scenario]
        self.screen.blit(self.font_h2.render(f"Escenario: {spec.name}", True, TEXT), (642, 138))

        # Difficulty selector
        self.screen.blit(self.font_sm.render("Dificultad:", True, MUTED), (642, 174))
        dx = 740
        for did, dspec in DIFFICULTIES.items():
            active = self.selected_difficulty == did
            b = Button(
                pygame.Rect(dx, 168, 134, 30),
                dspec.name,
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                def pick_diff(d=did, dm=dspec.default_mechanics) -> None:
                    self.selected_difficulty = d
                    self.selected_mechanics = dm
                actions.append((f"diff_{did}", pick_diff))
            dx += 142

        # Weapon selector
        self.screen.blit(self.font_sm.render("Arma:", True, MUTED), (642, 214))
        wx = 740
        for wid in spec.allowed_weapons:
            wspec = WEAPONS[wid]
            active = self.selected_weapon == wid
            short_name = "Sin arma" if wid == "none" else wspec.name.split(" (")[0]
            b = Button(
                pygame.Rect(wx, 208, 134, 30),
                short_name,
                bg=(34, 88, 145) if active else CARD_ALT,
                border=BLUE if active else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"weap_{wid}", lambda w=wid: setattr(self, "selected_weapon", w)))
            wx += 142

        # Mechanics mode selector (Pure / Bloom only / Recoil only / Full)
        self.screen.blit(self.font_sm.render("Regla:", True, MUTED), (642, 254))
        mx = 740
        short_mech = {"pure": "Puro", "bloom": "Solo Bloom", "recoil": "Solo Recoil", "full": "Completo"}
        for mid in ("pure", "bloom", "recoil", "full"):
            active = self.selected_mechanics == mid
            b = Button(
                pygame.Rect(mx, 248, 102, 30),
                short_mech[mid],
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"mech_{mid}", lambda m=mid: setattr(self, "selected_mechanics", m)))
            mx += 108

        # Duration selector
        self.screen.blit(self.font_sm.render("Duración:", True, MUTED), (642, 294))
        tx = 740
        for dur in (30.0, 45.0, 60.0):
            active = abs(self.train_duration_s - dur) < 0.1
            b = Button(
                pygame.Rect(tx, 288, 74, 30),
                f"{int(dur)}s",
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"dur_{dur}", lambda d=dur: setattr(self, "train_duration_s", d)))
            tx += 84

        launch_btn = Button(
            pygame.Rect(642, 334, 524, 46),
            f"Jugar {spec.name} ({int(self.train_duration_s)}s)",
            bg=ACCENT_DARK,
            border=ACCENT,
        )
        launch_btn.draw(self.screen, self.font_h2, launch_btn.hit(mpos))
        if launch_btn.hit(mpos):
            actions.append(("launch_train", self._launch_training))

        pygame.draw.line(self.screen, BORDER, (642, 396), (1166, 396), 1)
        self.screen.blit(self.font_h2.render("Última Ronda Completada", True, TEXT), (642, 410))

        if self.last_round_metrics is None:
            draw_wrapped_text(
                self.screen,
                "Completa una ronda para ver tu desglose biomecánico completo: Score, TTK, Overshoot, Undershoot, Jitter, Eficiencia de Trazo y Anti-Spam.",
                642,
                448,
                520,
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
                    ("TTK Promedio / Reacción", f"{m.avg_ttk_ms:.0f} ms  /  {m.avg_reaction_ms:.0f} ms", TEXT),
                    ("Overshoot / Undershoot", f"{m.overshoot_rate*100:.0f}% ({m.avg_overshoot_deg:.1f}°)  /  {m.undershoot_rate*100:.0f}% ({m.avg_undershoot_deg:.1f}°)", WARN),
                    ("Eficiencia de Trazo", f"{m.avg_path_efficiency*100:.1f}%", BLUE),
                    ("Micro-Jitter", f"{m.jitter_index:.2f} rev/objetivo", TEXT),
                    ("Bajas / Disparos / Spam", f"{m.targets_hit} bajas · {m.shots_fired} tiros · {m.spam_attempts} spam", MUTED),
                ]
            ry = 446
            for k, v, col in rows:
                self.screen.blit(self.font_body.render(k, True, MUTED), (642, ry))
                vs = self.font_mono.render(v, True, col)
                self.screen.blit(vs, (1166 - vs.get_width(), ry))
                ry += 34

        return actions

    def _draw_converter_tab(self, mpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        actions: List[Tuple[str, Callable[[], None]]] = []
        self.screen.blit(self.font_h1.render("Conversor Universal de Sensibilidad", True, TEXT), (32, 86))
        self.screen.blit(
            self.font_body.render("Conversión física exacta preservando cm/360 y memoria muscular entre juegos y DPIs.", True, MUTED),
            (32, 120),
        )

        left = pygame.Rect(32, 155, 560, 520)
        right = pygame.Rect(625, 155, 560, 520)
        for c in (left, right):
            pygame.draw.rect(self.screen, CARD, c, border_radius=12)
            pygame.draw.rect(self.screen, BORDER, c, 1, border_radius=12)

        self.screen.blit(self.font_h2.render("Origen", True, ACCENT), (56, 174))
        self.conv_sens_in.draw(self.screen, self.font_mono, self.font_sm)
        self.conv_dpi_from_in.draw(self.screen, self.font_mono, self.font_sm)

        # Game selection grid for origin
        self.screen.blit(self.font_sm.render("Juego Origen:", True, MUTED), (56, 282))
        gx, gy = 56, 308
        for gid, gspec in GAMES.items():
            sel = self.conv_from_game == gid
            b = Button(
                pygame.Rect(gx, gy, 162, 38),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"cf_{gid}", lambda g=gid: setattr(self, "conv_from_game", g)))
            gx += 172
            if gx > 450:
                gx = 56
                gy += 48

        self.screen.blit(self.font_h2.render("Destino", True, BLUE), (648, 174))
        self.conv_dpi_to_in.draw(self.screen, self.font_mono, self.font_sm)
        self.screen.blit(self.font_sm.render("Juego Destino:", True, MUTED), (648, 282))
        gx, gy = 648, 308
        for gid, gspec in GAMES.items():
            sel = self.conv_to_game == gid
            b = Button(
                pygame.Rect(gx, gy, 162, 38),
                gspec.name,
                bg=(34, 88, 145) if sel else CARD_ALT,
                border=BLUE if sel else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"ct_{gid}", lambda g=gid: setattr(self, "conv_to_game", g)))
            gx += 172
            if gx > 1050:
                gx = 648
                gy += 48

        # Computed conversion output
        s_val = self.conv_sens_in.parse()
        d1 = self.conv_dpi_from_in.parse()
        d2 = self.conv_dpi_to_in.parse()

        res_box = pygame.Rect(648, 430, 514, 155)
        pygame.draw.rect(self.screen, (16, 20, 29), res_box, border_radius=10)
        pygame.draw.rect(self.screen, BORDER, res_box, 1, border_radius=10)

        if s_val and d1 and d2:
            cm = sens_to_cm360(s_val, d1, self.conv_from_game)
            out_s = convert_sens(s_val, d1, self.conv_from_game, d2, self.conv_to_game)
            out_str = format_sens(out_s, self.conv_to_game)
            edpi_from = compute_edpi(s_val, d1)
            edpi_to = compute_edpi(out_s, d2)

            self.screen.blit(
                self.font_sm.render(f"Resultado para {get_game(self.conv_to_game).name}:", True, MUTED),
                (670, 448),
            )
            self.screen.blit(self.font_h1.render(f"{out_str}", True, ACCENT), (670, 474))
            self.screen.blit(
                self.font_body.render(f"Distancia física: {cm:.2f} cm/360", True, TEXT),
                (670, 516),
            )
            self.screen.blit(
                self.font_sm.render(f"eDPI Origen: {edpi_from:.0f}   |   eDPI Destino: {edpi_to:.0f}", True, MUTED),
                (670, 546),
            )

            sync_btn = Button(
                pygame.Rect(648, 602, 514, 44),
                "Usar esta sensibilidad como mi perfil activo",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            sync_btn.draw(self.screen, self.font_body, sync_btn.hit(mpos))
            if sync_btn.hit(mpos):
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
            self.screen.blit(
                self.font_body.render("Ingresa valores numéricos válidos mayores a 0.", True, DANGER),
                (670, 490),
            )

        return actions

    def _draw_analytics_tab(self) -> None:
        self.screen.blit(self.font_h1.render("Analíticas y Progreso", True, TEXT), (32, 86))

        sessions = self.profile.sessions
        chart_rect = pygame.Rect(32, 134, 1156, 270)
        pygame.draw.rect(self.screen, CARD, chart_rect, border_radius=12)
        pygame.draw.rect(self.screen, BORDER, chart_rect, 1, border_radius=12)

        self.screen.blit(self.font_h2.render("Evolución de Score (últimas 25 sesiones)", True, TEXT), (54, 150))

        if len(sessions) < 2:
            self.screen.blit(
                self.font_body.render("Completa al menos 2 rondas de entrenamiento o calibración para ver tu gráfica de progreso.", True, MUTED),
                (54, 240),
            )
        else:
            recent = sessions[-25:]
            ox, oy, pw, ph = 90, 195, 1050, 175
            for v in (0, 25, 50, 75, 100):
                py = int(oy + ph - (v / 100.0) * ph)
                pygame.draw.line(self.screen, (32, 40, 56), (ox, py), (ox + pw, py), 1)
                lbl = self.font_sm.render(str(v), True, MUTED)
                self.screen.blit(lbl, (ox - lbl.get_width() - 8, py - 8))

            pts = []
            for idx, s in enumerate(recent):
                fx = idx / max(1, len(recent) - 1)
                fy = max(0.0, min(100.0, float(s.get("score", 0.0)))) / 100.0
                pts.append((int(ox + fx * pw), int(oy + ph - fy * ph)))
            pygame.draw.lines(self.screen, ACCENT, False, pts, 3)
            for p in pts:
                pygame.draw.circle(self.screen, BLUE, p, 4)

        # Recent sessions table
        tbl_rect = pygame.Rect(32, 424, 1156, 290)
        pygame.draw.rect(self.screen, CARD, tbl_rect, border_radius=12)
        pygame.draw.rect(self.screen, BORDER, tbl_rect, 1, border_radius=12)
        self.screen.blit(self.font_h2.render("Historial Reciente", True, TEXT), (54, 440))

        headers = ["Fecha", "Escenario", "cm/360", "Score", "Precisión", "HS%", "TTK", "Overshoot", "Undershoot"]
        xs = [54, 210, 390, 485, 570, 670, 755, 860, 990]
        for h_txt, x in zip(headers, xs):
            self.screen.blit(self.font_sm.render(h_txt, True, MUTED), (x, 476))
        pygame.draw.line(self.screen, BORDER, (54, 498), (1160, 498), 1)

        ry = 508
        for s in reversed(sessions[-7:]):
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
            for v, x in zip(vals, xs):
                col = ACCENT if v == vals[3] else TEXT
                self.screen.blit(self.font_sm.render(v, True, col), (x, ry))
            ry += 28

    def _draw_settings_tab(self, mpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        actions: List[Tuple[str, Callable[[], None]]] = []
        self.screen.blit(self.font_h1.render("Ajustes de Mouse, Juego y Mira", True, TEXT), (32, 86))

        left = pygame.Rect(32, 134, 560, 560)
        right = pygame.Rect(625, 134, 560, 560)
        for c in (left, right):
            pygame.draw.rect(self.screen, CARD, c, border_radius=12)
            pygame.draw.rect(self.screen, BORDER, c, 1, border_radius=12)

        self.screen.blit(self.font_h2.render("Mouse & Sensibilidad", True, ACCENT), (56, 156))
        self.set_dpi_in.draw(self.screen, self.font_mono, self.font_sm)
        self.set_sens_in.draw(self.screen, self.font_mono, self.font_sm)
        if self.profile.game_id == "fortnite":
            self.set_y_in.draw(self.screen, self.font_mono, self.font_sm)
            self.set_ads_in.draw(self.screen, self.font_mono, self.font_sm)
            self.set_scope_in.draw(self.screen, self.font_mono, self.font_sm)
            base_game_y = 334
        else:
            base_game_y = 272

        self.screen.blit(self.font_sm.render("Juego Base:", True, MUTED), (56, base_game_y))
        gx, gy = 56, base_game_y + 24
        for gid, gspec in GAMES.items():
            sel = self.profile.game_id == gid
            b = Button(
                pygame.Rect(gx, gy, 162, 36),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                actions.append((f"sg_{gid}", lambda g=gid: self._switch_active_game(g)))
            gx += 172
            if gx > 450:
                gx = 56
                gy += 44

        rc_label_y = gy + 10
        self.screen.blit(self.font_sm.render("Rondas del Asistente IA:", True, MUTED), (56, rc_label_y))
        rx = 56
        for rcount in (5, 7, 9):
            sel = self.profile.calibration_rounds == rcount
            b = Button(
                pygame.Rect(rx, rc_label_y + 26, 110, 34),
                f"{rcount} rondas",
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                def set_rc(rc=rcount) -> None:
                    self.profile.calibration_rounds = rc
                    save_profile(self.profile)
                actions.append((f"rc_{rcount}", set_rc))
            rx += 124

        save_btn = Button(
            pygame.Rect(56, 622, 510, 44),
            "Guardar DPI y Sensibilidad",
            bg=ACCENT_DARK,
            border=ACCENT,
        )
        save_btn.draw(self.screen, self.font_h2, save_btn.hit(mpos))
        if save_btn.hit(mpos):
            actions.append(("save_settings", lambda: self._apply_inline_inputs(from_ai_tab=False)))

        # Right card: Crosshair customization + preview
        self.screen.blit(self.font_h2.render("Personalización de Mira (Crosshair)", True, BLUE), (648, 156))
        preview_box = pygame.Rect(648, 196, 512, 170)
        pygame.draw.rect(self.screen, (16, 21, 30), preview_box, border_radius=10)
        pygame.draw.rect(self.screen, BORDER, preview_box, 1, border_radius=10)

        # Draw crosshair preview centered inside preview_box
        prev_r = RangeRenderer3D(preview_box.w, preview_box.h)
        prev_surf = pygame.Surface((preview_box.w, preview_box.h))
        prev_surf.fill((22, 28, 40))
        pygame.draw.circle(prev_surf, (255, 86, 108), (preview_box.w // 2, preview_box.h // 2), 11)
        prev_r.draw_crosshair(prev_surf, self.profile.to_crosshair())
        self.screen.blit(prev_surf, (preview_box.x, preview_box.y))

        colors = [
            ("Verde", [0, 255, 170]),
            ("Cian", [0, 235, 255]),
            ("Blanco", [245, 245, 245]),
            ("Amarillo", [255, 225, 65]),
            ("Magenta", [255, 70, 175]),
        ]
        cx = 648
        for cname, rgb in colors:
            sel = self.profile.crosshair_color == rgb
            b = Button(
                pygame.Rect(cx, 386, 94, 34),
                cname,
                bg=CARD_ALT,
                fg=tuple(rgb),  # type: ignore[arg-type]
                border=ACCENT if sel else BORDER,
            )
            b.draw(self.screen, self.font_sm, b.hit(mpos))
            if b.hit(mpos):
                def set_col(col=rgb) -> None:
                    self.profile.crosshair_color = list(col)
                    save_profile(self.profile)
                actions.append((f"col_{cname}", set_col))
            cx += 104

        # Crosshair numeric steppers
        steppers = [
            ("Largo", "crosshair_length", 2, 16, 444),
            ("Gap (hueco)", "crosshair_gap", 0, 12, 492),
            ("Grosor", "crosshair_thickness", 1, 5, 540),
        ]
        for label, attr, lo, hi, sy in steppers:
            val = getattr(self.profile, attr)
            self.screen.blit(self.font_body.render(f"{label}: {val}", True, TEXT), (648, sy + 6))
            minus_b = Button(pygame.Rect(830, sy, 42, 32), "-")
            plus_b = Button(pygame.Rect(884, sy, 42, 32), "+")
            minus_b.draw(self.screen, self.font_h2, minus_b.hit(mpos))
            plus_b.draw(self.screen, self.font_h2, plus_b.hit(mpos))
            if minus_b.hit(mpos):
                def dec(a=attr, mn=lo) -> None:
                    setattr(self.profile, a, max(mn, getattr(self.profile, a) - 1))
                    save_profile(self.profile)
                actions.append((f"dec_{attr}", dec))
            if plus_b.hit(mpos):
                def inc(a=attr, mx=hi) -> None:
                    setattr(self.profile, a, min(mx, getattr(self.profile, a) + 1))
                    save_profile(self.profile)
                actions.append((f"inc_{attr}", inc))

        dot_b = Button(
            pygame.Rect(648, 594, 278, 36),
            f"Punto central: {'ACTIVADO' if self.profile.crosshair_dot else 'DESACTIVADO'}",
            bg=ACCENT_DARK if self.profile.crosshair_dot else CARD_ALT,
        )
        dot_b.draw(self.screen, self.font_sm, dot_b.hit(mpos))
        if dot_b.hit(mpos):
            def toggle_dot() -> None:
                self.profile.crosshair_dot = not self.profile.crosshair_dot
                save_profile(self.profile)
            actions.append(("toggle_dot", toggle_dot))

        fs_b = Button(
            pygame.Rect(648, 642, 512, 36),
            f"Modo de Pantalla: {'PANTALLA COMPLETA (F11)' if self.profile.fullscreen else 'VENTANA 1220x760 (F11 para Pantalla Completa)'}",
            bg=(30, 74, 122) if self.profile.fullscreen else CARD_ALT,
            border=BLUE if self.profile.fullscreen else BORDER,
        )
        fs_b.draw(self.screen, self.font_sm, fs_b.hit(mpos))
        if fs_b.hit(mpos):
            actions.append(("toggle_fs", self._toggle_fullscreen))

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
            mpos = pygame.mouse.get_pos()
            self.screen.fill(BG)

            nav_buttons = self._draw_header(mpos)
            click_actions: List[Tuple[str, Callable[[], None]]] = []

            if self.tab == "ai":
                click_actions = self._draw_ai_tab(mpos)
            elif self.tab == "train":
                click_actions = self._draw_train_tab(mpos)
            elif self.tab == "converter":
                click_actions = self._draw_converter_tab(mpos)
            elif self.tab == "analytics":
                self._draw_analytics_tab()
            elif self.tab == "settings":
                click_actions = self._draw_settings_tab(mpos)

            if self.status_msg:
                st_lbl = self.font_sm.render(self.status_msg, True, ACCENT)
                self.screen.blit(st_lbl, (32, self.height - 28))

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
                    # Focus text inputs if visible on current tab
                    if self.tab == "converter":
                        active_inputs = [self.conv_sens_in, self.conv_dpi_from_in, self.conv_dpi_to_in]
                    elif self.tab == "settings":
                        active_inputs = [self.set_dpi_in, self.set_sens_in, self.set_y_in, self.set_ads_in, self.set_scope_in]
                    elif self.tab == "ai" and self.last_calibration is None:
                        active_inputs = [self.ai_dpi_in, self.ai_x_in, self.ai_y_in, self.ai_ads_in, self.ai_scope_in]
                    else:
                        active_inputs = []
                    for inp in inputs:
                        inp.active = (inp in active_inputs) and inp.rect.collidepoint(mpos)

                    for tid, btn in nav_buttons:
                        if btn.hit(mpos):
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
                            # Execute first matching action
                            click_actions[0][1]()

            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()


def main() -> None:
    app = AimSenseApp()
    app.run()
