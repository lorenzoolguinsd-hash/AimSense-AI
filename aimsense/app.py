"""AimSense Lab Desktop Application (Pygame UI with native-resolution responsive layout)."""

from __future__ import annotations

import ctypes
import os
from typing import Callable, List, Optional, Sequence, Tuple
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
from aimsense.weapons import DIFFICULTIES, MECHANICS_MODES, WEAPONS


LOGICAL_W = 1280
LOGICAL_H = 720

RESOLUTIONS: List[Tuple[str, str]] = [
    ("auto", "Auto (Nativa)"),
    ("1280x720", "1280x720"),
    ("1366x768", "1366x768"),
    ("1600x900", "1600x900"),
    ("1920x1080", "1920x1080"),
    ("2560x1440", "2560x1440"),
]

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


class UIViewport:
    """Maps a 1280x720 logical UI grid to crisp native window/fullscreen pixels."""

    def __init__(self, surface: pygame.Surface) -> None:
        self.surface = surface
        self.win_w = LOGICAL_W
        self.win_h = LOGICAL_H
        self.scale = 1.0
        self.ox = 0
        self.oy = 0
        self.configure(surface)

    def configure(self, surface: pygame.Surface) -> None:
        self.surface = surface
        self.win_w, self.win_h = surface.get_size()
        self.scale = min(self.win_w / float(LOGICAL_W), self.win_h / float(LOGICAL_H))
        used_w = int(round(LOGICAL_W * self.scale))
        used_h = int(round(LOGICAL_H * self.scale))
        self.ox = (self.win_w - used_w) // 2
        self.oy = (self.win_h - used_h) // 2

    def s(self, val: float) -> int:
        return max(1, int(round(val * self.scale)))

    def sx(self, x: float) -> int:
        return self.ox + int(round(x * self.scale))

    def sy(self, y: float) -> int:
        return self.oy + int(round(y * self.scale))

    def pt(self, x: float, y: float) -> Tuple[int, int]:
        return (self.sx(x), self.sy(y))

    def rect(self, x: float, y: float, w: float, h: float) -> pygame.Rect:
        return pygame.Rect(self.sx(x), self.sy(y), self.s(w), self.s(h))

    def r(self, r: pygame.Rect) -> pygame.Rect:
        return self.rect(r.x, r.y, r.w, r.h)

    def tw(self, surf: pygame.Surface) -> float:
        """Return width of a native-rendered text surface in logical units."""
        return surf.get_width() / max(1e-5, self.scale)

    def to_logical(self, pos: Tuple[int, int]) -> Tuple[int, int]:
        lx = int(round((pos[0] - self.ox) / max(1e-5, self.scale)))
        ly = int(round((pos[1] - self.oy) / max(1e-5, self.scale)))
        return (lx, ly)

    def draw_rect(
        self,
        color: Tuple[int, int, int],
        r: pygame.Rect | Tuple[float, float, float, float],
        width: int = 0,
        border_radius: int = 0,
    ) -> None:
        sr = self.r(r) if isinstance(r, pygame.Rect) else self.rect(*r)
        br = int(round(border_radius * self.scale)) if border_radius > 0 else 0
        w = max(1, int(round(width * self.scale))) if width > 0 else 0
        pygame.draw.rect(self.surface, color, sr, width=w, border_radius=br)

    def draw_line(
        self,
        color: Tuple[int, int, int],
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        width: int = 1,
    ) -> None:
        pygame.draw.line(
            self.surface,
            color,
            self.pt(p1[0], p1[1]),
            self.pt(p2[0], p2[1]),
            max(1, int(round(width * self.scale))),
        )

    def draw_circle(
        self,
        color: Tuple[int, int, int],
        center: Tuple[float, float],
        radius: float,
        width: int = 0,
    ) -> None:
        pygame.draw.circle(
            self.surface,
            color,
            self.pt(center[0], center[1]),
            max(1, int(round(radius * self.scale))),
            width,
        )

    def draw_lines(
        self,
        color: Tuple[int, int, int],
        closed: bool,
        points: Sequence[Tuple[float, float]],
        width: int = 1,
    ) -> None:
        pts = [self.pt(p[0], p[1]) for p in points]
        if len(pts) >= 2:
            pygame.draw.lines(
                self.surface,
                color,
                closed,
                pts,
                max(1, int(round(width * self.scale))),
            )

    def blit(self, surf: pygame.Surface, pos: Tuple[float, float]) -> None:
        self.surface.blit(surf, self.pt(pos[0], pos[1]))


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

    def draw(self, vp: UIViewport, font: pygame.font.Font, hover: bool = False) -> None:
        col = tuple(min(255, c + 16) for c in self.bg) if hover else self.bg
        sr = vp.r(self.rect)
        br = max(2, int(round(8 * vp.scale)))
        pygame.draw.rect(vp.surface, col, sr, border_radius=br)
        pygame.draw.rect(vp.surface, ACCENT if hover else self.border, sr, 1, border_radius=br)
        lbl = font.render(self.label, True, self.fg)
        vp.surface.blit(
            lbl,
            (
                sr.centerx - lbl.get_width() // 2,
                sr.centery - lbl.get_height() // 2,
            ),
        )

    def hit(self, logical_pos: Tuple[int, int]) -> bool:
        return self.rect.collidepoint(logical_pos)


class NumericInput:
    def __init__(self, rect: pygame.Rect, value: str, label: str = "") -> None:
        self.rect = rect
        self.text = value
        self.label = label
        self.active = False

    def draw(self, vp: UIViewport, font: pygame.font.Font, font_sm: pygame.font.Font) -> None:
        sr = vp.r(self.rect)
        if self.label:
            lb = font_sm.render(self.label, True, MUTED)
            vp.surface.blit(lb, (sr.x, sr.y - vp.s(20)))
        br = max(2, int(round(6 * vp.scale)))
        pygame.draw.rect(vp.surface, (18, 23, 33), sr, border_radius=br)
        b_col = ACCENT if self.active else BORDER
        pygame.draw.rect(vp.surface, b_col, sr, 2 if self.active else 1, border_radius=br)
        txt = font.render(self.text + ("|" if self.active else ""), True, TEXT)
        vp.surface.blit(txt, (sr.x + vp.s(10), sr.centery - txt.get_height() // 2))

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
    vp: UIViewport,
    text: str,
    x: float,
    y: float,
    max_w: float,
    font: pygame.font.Font,
    color: Tuple[int, int, int] = TEXT,
    line_gap: float = 4.0,
) -> float:
    words = text.split(" ")
    line = ""
    cy = y
    max_px = max_w * vp.scale
    line_h_logical = font.get_height() / max(1e-5, vp.scale)
    for w in words:
        cand = f"{line} {w}".strip()
        if font.size(cand)[0] <= max_px:
            line = cand
        else:
            if line:
                vp.blit(font.render(line, True, color), (x, cy))
                cy += line_h_logical + line_gap
            line = w
    if line:
        vp.blit(font.render(line, True, color), (x, cy))
        cy += line_h_logical + line_gap
    return cy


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
        self.width, self.height = LOGICAL_W, LOGICAL_H
        self.profile: UserProfile = load_profile()
        self.screen = pygame.display.set_mode((LOGICAL_W, LOGICAL_H))
        self.vp = UIViewport(self.screen)
        self._apply_display_mode(self.profile.fullscreen, self.profile.resolution)
        self.clock = pygame.time.Clock()
        self.sound = SoundEngine(enabled=self.profile.sound_enabled)

        self.tab: str = "ai"  # ai | train | converter | analytics | settings
        self.status_msg: str = ""

        init_cat = get_game(self.profile.game_id).category
        init_scen = "pure_track" if init_cat == "tracking_br" else "micro_flick"
        self.selected_scenario: str = init_scen
        self.selected_difficulty: str = "medium"
        self.selected_weapon: str = SCENARIOS[init_scen].default_weapon
        self.selected_mechanics: str = DIFFICULTIES["medium"].default_mechanics
        self.train_duration_s: float = 45.0
        self.last_round_metrics: Optional[RoundMetrics] = None
        self.last_calibration: Optional[CalibrationResult] = None

        # Converter state
        self.conv_from_game: str = self.profile.game_id
        self.conv_to_game: str = "cs2" if self.profile.game_id != "cs2" else "valorant"
        self.conv_sens_in = NumericInput(
            pygame.Rect(56, 212, 180, 36),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sensibilidad origen",
        )
        self.conv_dpi_from_in = NumericInput(
            pygame.Rect(262, 212, 150, 36),
            str(int(self.profile.dpi)),
            "DPI origen",
        )
        self.conv_dpi_to_in = NumericInput(
            pygame.Rect(668, 212, 150, 36),
            str(int(self.profile.dpi)),
            "DPI destino",
        )

        # Settings & quick AI-tab inputs
        self.set_dpi_in = NumericInput(
            pygame.Rect(56, 198, 140, 36), str(int(self.profile.dpi)), "DPI del Mouse"
        )
        self.set_sens_in = NumericInput(
            pygame.Rect(212, 198, 175, 36),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            f"Eje X ({get_game(self.profile.game_id).name})",
        )
        self.set_y_in = NumericInput(
            pygame.Rect(404, 198, 175, 36),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Eje Y (%)",
        )
        self.set_ads_in = NumericInput(
            pygame.Rect(56, 266, 185, 36),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. de objetivo (%)",
        )
        self.set_scope_in = NumericInput(
            pygame.Rect(262, 266, 185, 36),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

        self.ai_dpi_in = NumericInput(
            pygame.Rect(668, 254, 110, 34), str(int(self.profile.dpi)), "DPI"
        )
        self.ai_x_in = NumericInput(
            pygame.Rect(796, 254, 195, 34),
            format_sens_raw(self.profile.current_game_sens, self.profile.game_id),
            "Sens. eje X",
        )
        self.ai_y_in = NumericInput(
            pygame.Rect(1010, 254, 195, 34),
            format_sens_raw(self.profile.current_y_sens, self.profile.game_id),
            "Sens. eje Y (%)",
        )
        self.ai_ads_in = NumericInput(
            pygame.Rect(668, 318, 185, 34),
            f"{self.profile.ads_multiplier_pct:.1f}",
            "Sens. objetivo (%)",
        )
        self.ai_scope_in = NumericInput(
            pygame.Rect(872, 318, 185, 34),
            f"{self.profile.scope_multiplier_pct:.1f}",
            "Sens. de la mira (%)",
        )

    def _rebuild_fonts(self) -> None:
        sc = self.vp.scale
        self.font_h1 = pygame.font.SysFont("Segoe UI", max(16, int(round(26 * sc))), bold=True)
        self.font_h2 = pygame.font.SysFont("Segoe UI", max(14, int(round(19 * sc))), bold=True)
        self.font_body = pygame.font.SysFont("Segoe UI", max(12, int(round(15 * sc))))
        self.font_sm = pygame.font.SysFont("Segoe UI", max(11, int(round(13 * sc))))
        self.font_mono = pygame.font.SysFont("Consolas", max(12, int(round(15 * sc))), bold=True)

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
            # Fit inside desktop when windowed
            if tw > desk_w or th > desk_h:
                tw, th = min(tw, desk_w), min(th, desk_h)
            self.screen = pygame.display.set_mode((tw, th))

        self.vp.configure(self.screen)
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

    def _draw_header(self, lpos: Tuple[int, int]) -> List[Tuple[str, Button]]:
        vp = self.vp
        # Full-bleed header strip across entire native screen width
        hh = vp.sy(64)
        pygame.draw.rect(self.screen, (18, 23, 34), (0, 0, vp.win_w, hh))
        pygame.draw.line(self.screen, BORDER, (0, hh), (vp.win_w, hh), 1)

        brand = self.font_h1.render("AimSense", True, TEXT)
        ai_tag = self.font_h1.render("LAB", True, ACCENT)
        vp.blit(brand, (20, 14))
        vp.blit(ai_tag, (20 + vp.tw(brand) + 5, 14))

        tabs = [
            ("ai", "Calibración"),
            ("train", "Entrenamiento"),
            ("converter", "Conversor"),
            ("analytics", "Analíticas"),
            ("settings", "Ajustes"),
        ]
        buttons: List[Tuple[str, Button]] = []
        tx = 224
        for tid, label in tabs:
            active = self.tab == tid
            btn = Button(
                pygame.Rect(tx, 14, 114, 36),
                label,
                bg=ACCENT_DARK if active else CARD,
                fg=(255, 255, 255) if active else MUTED,
                border=ACCENT if active else BORDER,
            )
            btn.draw(vp, self.font_sm, hover=btn.hit(lpos))
            buttons.append((tid, btn))
            tx += 120

        fs_btn = Button(
            pygame.Rect(tx + 6, 14, 78, 36),
            "Ventana" if self.profile.fullscreen else "Full F11",
            bg=CARD_ALT,
            fg=BLUE,
            border=BLUE if self.profile.fullscreen else BORDER,
        )
        fs_btn.draw(vp, self.font_sm, hover=fs_btn.hit(lpos))
        buttons.append(("__fullscreen__", fs_btn))

        gspec = get_game(self.profile.game_id)
        sens_str = format_sens(self.profile.current_game_sens, self.profile.game_id)
        badge_txt = f"{gspec.name}: {sens_str} | {int(self.profile.dpi)} DPI | {self.profile.cm_per_360:.1f} cm/360"
        b_surf = self.font_sm.render(badge_txt, True, ACCENT)
        bw = vp.tw(b_surf) + 22
        bx = LOGICAL_W - bw - 18
        vp.draw_rect(CARD, (bx, 16, bw, 32), border_radius=16)
        vp.draw_rect((28, 95, 78), (bx, 16, bw, 32), width=1, border_radius=16)
        vp.blit(b_surf, (bx + 11, 23))
        return buttons

    def _draw_gp_curve(self, rect: pygame.Rect, res: CalibrationResult) -> None:
        vp = self.vp
        vp.draw_rect((16, 20, 29), rect, border_radius=8)
        vp.draw_rect(BORDER, rect, width=1, border_radius=8)

        pad_l, pad_r, pad_t, pad_b = 52, 24, 34, 38
        pw = rect.w - pad_l - pad_r
        ph = rect.h - pad_t - pad_b
        ox, oy = rect.x + pad_l, rect.y + pad_t

        title = self.font_h2.render("Curva Bayesiana: Rendimiento vs Sensibilidad (cm/360)", True, TEXT)
        vp.blit(title, (rect.x + 16, rect.y + 8))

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
            vp.draw_line((30, 38, 54), (ox, py), (ox + pw, py), 1)
            lbl = self.font_sm.render(f"{yv:.0f}", True, MUTED)
            vp.blit(lbl, (ox - vp.tw(lbl) - 8, py - 8))

        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            xv = min_cm + frac * (max_cm - min_cm)
            px, _ = to_logical_pt(xv, low_y)
            vp.draw_line((30, 38, 54), (px, oy), (px, oy + ph), 1)
            lbl = self.font_sm.render(f"{xv:.0f} cm", True, MUTED)
            vp.blit(lbl, (px - vp.tw(lbl) / 2.0, oy + ph + 8))

        upper_pts = [vp.pt(*to_logical_pt(c, min(high_y, m + s))) for c, m, s in zip(cms, means, stds)]
        lower_pts = [vp.pt(*to_logical_pt(c, max(low_y, m - s))) for c, m, s in reversed(list(zip(cms, means, stds)))]
        band_surf = pygame.Surface((vp.win_w, vp.win_h), pygame.SRCALPHA)
        if len(upper_pts) >= 2:
            pygame.draw.polygon(band_surf, (0, 230, 170, 40), upper_pts + lower_pts)
            self.screen.blit(band_surf, (0, 0))

        mean_pts = [to_logical_pt(c, m) for c, m in zip(cms, means)]
        vp.draw_lines(ACCENT, False, mean_pts, 3)

        bx, _ = to_logical_pt(res.baseline_cm_360, low_y)
        vp.draw_line(WARN, (bx, oy), (bx, oy + ph), 1)
        vp.blit(self.font_sm.render("Base", True, WARN), (bx + 4, oy + 4))

        ox_opt, oy_opt = to_logical_pt(res.optimal_cm_360, res.predicted_peak_score)
        vp.draw_line((255, 255, 255), (ox_opt, oy), (ox_opt, oy + ph), 2)
        vp.draw_circle((255, 255, 255), (ox_opt, oy_opt), 7)
        vp.draw_circle(ACCENT, (ox_opt, oy_opt), 5)

        for obs in res.observations:
            px, py = to_logical_pt(obs.cm_per_360, obs.score)
            vp.draw_circle(BLUE, (px, py), 5)
            vp.draw_circle(TEXT, (px, py), 5, 1)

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
                    pygame.Rect(LOGICAL_W // 2 - 150, 550, 300, 44),
                    "Siguiente Ronda (ESPACIO)",
                    bg=ACCENT_DARK,
                    border=ACCENT,
                )
                abort_btn = Button(
                    pygame.Rect(LOGICAL_W // 2 - 150, 606, 300, 36),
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
                        if cont_btn.hit(lpos):
                            waiting = False
                        elif abort_btn.hit(lpos):
                            self.status_msg = "Calibración cancelada."
                            return

                self.screen.fill(BG)
                cx, cy_c, cw, ch = LOGICAL_W // 2 - 360, 90, 720, 430
                self.vp.draw_rect(CARD, (cx, cy_c, cw, ch), border_radius=12)
                self.vp.draw_rect(BORDER, (cx, cy_c, cw, ch), width=1, border_radius=12)

                h = self.font_h1.render(
                    f"Ronda {r_num}/{opt.total_rounds} completada — Score {obs.score:.1f}/100",
                    True,
                    ACCENT,
                )
                self.vp.blit(h, (cx + 28, cy_c + 24))

                stats = [
                    f"Sensibilidad probada: {obs.cm_per_360:.1f} cm/360  ({format_sens(cm360_to_sens(obs.cm_per_360, self.profile.dpi, self.profile.game_id), self.profile.game_id)} en {game_spec.name})",
                    f"Precisión: {obs.accuracy_pct:.1f}%   |   Headshots: {obs.headshot_pct:.1f}%",
                    f"Tiempo a objetivo (TTK): {obs.avg_ttk_ms:.0f} ms   |   Reacción: {obs.avg_reaction_ms:.0f} ms",
                    f"Overshoot: {obs.overshoot_rate*100:.0f}%   |   Undershoot: {obs.undershoot_rate*100:.0f}%",
                    f"Eficiencia de trazo: {obs.path_efficiency*100:.0f}%   |   Jitter: {obs.jitter_index:.2f} rev/obj",
                ]
                sy = cy_c + 78
                for st in stats:
                    self.vp.blit(self.font_body.render(st, True, TEXT), (cx + 28, sy))
                    sy += 34

                self.vp.draw_line(BORDER, (cx + 24, sy + 8), (cx + cw - 24, sy + 8), 1)
                nxt_title = self.font_h2.render(
                    f"Siguiente ajuste -> {next_cm:.1f} cm/360 ({next_sens} en {game_spec.name})",
                    True,
                    WARN,
                )
                self.vp.blit(nxt_title, (cx + 28, sy + 24))
                draw_wrapped_text(
                    self.vp, next_reason, cx + 28, sy + 58, cw - 56, self.font_body, MUTED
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
            for c in ((30, 78, 595, 600), (645, 78, 605, 600)):
                vp.draw_rect(CARD, c, border_radius=12)
                vp.draw_rect(BORDER, c, width=1, border_radius=12)

            vp.blit(self.font_h1.render("Programa Progresivo & Calibración", True, TEXT), (55, 96))
            draw_wrapped_text(
                vp,
                "Motor Bayesiano local que ajusta tu sensibilidad por etapas mientras escalas en complejidad real de disparo.",
                55,
                136,
                545,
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
            sy = 194.0
            for head, desc in steps_info:
                vp.blit(self.font_h2.render(head, True, ACCENT), (55, sy))
                sy = draw_wrapped_text(vp, desc, 55, sy + 24, 545, self.font_sm, TEXT) + 6

            prog_btn = Button(
                pygame.Rect(55, 554, 545, 48),
                f"Iniciar Programa Progresivo (5 Etapas · {gspec.name})",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            fast_btn = Button(
                pygame.Rect(55, 612, 545, 42),
                f"Calibración Rápida Bayesiana ({self.profile.calibration_rounds} rondas · Sin recoil)",
                bg=CARD_ALT,
                border=BLUE,
            )
            prog_btn.draw(vp, self.font_h2, prog_btn.hit(lpos))
            fast_btn.draw(vp, self.font_sm, fast_btn.hit(lpos))
            if prog_btn.hit(lpos):
                actions.append(("start_prog", lambda: self._run_ai_calibration_flow(progressive=True)))
            if fast_btn.hit(lpos):
                actions.append(("start_cal", lambda: self._run_ai_calibration_flow(progressive=False)))

            vp.blit(self.font_h2.render("Selecciona tu Juego", True, TEXT), (668, 96))
            gx, gy = 668, 126
            for gid, spec_g in GAMES.items():
                sel = self.profile.game_id == gid
                gb = Button(
                    pygame.Rect(gx, gy, 178, 32),
                    spec_g.name,
                    bg=ACCENT_DARK if sel else CARD_ALT,
                    border=ACCENT if sel else BORDER,
                )
                gb.draw(vp, self.font_sm, gb.hit(lpos))
                if gb.hit(lpos):
                    actions.append((f"qgame_{gid}", lambda g=gid: self._switch_active_game(g)))
                gx += 188
                if gx > 1100:
                    gx = 668
                    gy += 38

            vp.draw_line(BORDER, (666, 208), (1226, 208), 1)
            form_title = (
                "Tus 4 Datos de Fortnite (igual que en Ajustes del juego)"
                if self.profile.game_id == "fortnite"
                else f"Configuración Actual ({gspec.name} · {self.profile.cm_per_360:.1f} cm/360)"
            )
            vp.blit(self.font_sm.render(form_title, True, ACCENT), (668, 214))
            self.ai_dpi_in.draw(vp, self.font_mono, self.font_sm)
            self.ai_x_in.draw(vp, self.font_mono, self.font_sm)
            if self.profile.game_id == "fortnite":
                self.ai_y_in.draw(vp, self.font_mono, self.font_sm)
                self.ai_ads_in.draw(vp, self.font_mono, self.font_sm)
                self.ai_scope_in.draw(vp, self.font_mono, self.font_sm)
                save_q = Button(pygame.Rect(1072, 318, 152, 34), "Guardar datos", bg=CARD_ALT, border=ACCENT)
                cal_sep_y = 368
            else:
                save_q = Button(pygame.Rect(1010, 254, 195, 34), "Guardar datos", bg=CARD_ALT, border=ACCENT)
                cal_sep_y = 308

            save_q.draw(vp, self.font_sm, save_q.hit(lpos))
            if save_q.hit(lpos):
                actions.append(("save_quick", lambda: self._apply_inline_inputs(from_ai_tab=True)))

            vp.draw_line(BORDER, (666, cal_sep_y), (1226, cal_sep_y), 1)
            vp.blit(self.font_h2.render("Últimas Calibraciones Guardadas", True, TEXT), (668, cal_sep_y + 10))
            if not self.profile.calibrations:
                vp.blit(
                    self.font_body.render("Aún no has completado una calibración.", True, MUTED),
                    (668, cal_sep_y + 46),
                )
            else:
                cy = cal_sep_y + 46
                for rec in reversed(self.profile.calibrations[-6:]):
                    gid_r = rec.get("game_id", "valorant")
                    rn = get_game(gid_r).name
                    s_txt = format_sens(float(rec.get("optimal_game_sens", 0.0)), gid_r)
                    txt = (
                        f"{rec['timestamp'][:16].replace('T', ' ')} · {rn}: "
                        f"{s_txt} ({rec['optimal_cm_360']:.1f} cm) "
                        f"[{rec['confidence_pct']:.0f}% conf]"
                    )
                    vp.blit(self.font_sm.render(txt, True, TEXT), (668, cy))
                    cy += 25
        else:
            res = self.last_calibration
            opt_sens = cm360_to_sens(res.optimal_cm_360, self.profile.dpi, self.profile.game_id)
            opt_sens_str = format_sens(opt_sens, self.profile.game_id)

            vp.draw_rect(CARD, (30, 76, 1220, 122), border_radius=12)
            vp.draw_rect(ACCENT, (30, 76, 1220, 122), width=1, border_radius=12)

            vp.blit(
                self.font_sm.render("SENSIBILIDAD ÓPTIMA RECOMENDADA", True, ACCENT),
                (52, 90),
            )
            if self.profile.game_id == "fortnite":
                y_pct = opt_sens * res.recommended_y_ratio
                headline = (
                    f"X: {opt_sens:.1f}%  |  Y: {y_pct:.1f}%  |  "
                    f"Objetivo: {res.recommended_ads_pct:.1f}%  |  Mira: {res.recommended_scope_pct:.1f}%"
                )
            else:
                headline = f"{res.optimal_cm_360:.1f} cm/360   |   {gspec.name}: {opt_sens_str} @ {int(self.profile.dpi)} DPI"
            vp.blit(self.font_h1.render(headline, True, TEXT), (52, 114))
            sub_val = self.font_body.render(
                f"{res.optimal_cm_360:.1f} cm/360 · Confianza: {res.confidence_pct:.1f}% · Mejor score: {res.best_observed_score:.1f}/100 ({res.best_observed_cm_360:.1f} cm/360)",
                True,
                MUTED,
            )
            vp.blit(sub_val, (52, 158))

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
                pygame.Rect(950, 92, 280, 42),
                "Aplicar a mi Perfil",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            export_btn = Button(
                pygame.Rect(950, 144, 136, 38),
                "Descargar .TXT",
                bg=(28, 72, 120),
                border=BLUE,
            )
            re_btn = Button(
                pygame.Rect(1094, 144, 136, 38),
                "Recalibrar",
                bg=CARD_ALT,
            )
            apply_btn.draw(vp, self.font_h2, apply_btn.hit(lpos))
            export_btn.draw(vp, self.font_sm, export_btn.hit(lpos))
            re_btn.draw(vp, self.font_sm, re_btn.hit(lpos))
            if apply_btn.hit(lpos):
                actions.append(("apply_opt", apply_opt))
            if export_btn.hit(lpos):
                actions.append(("export_txt", export_txt))
            if re_btn.hit(lpos):
                actions.append(("recal", lambda: setattr(self, "last_calibration", None)))

            self._draw_gp_curve(pygame.Rect(30, 212, 680, 466), res)

            vp.draw_rect(CARD, (730, 212, 520, 466), border_radius=12)
            vp.draw_rect(BORDER, (730, 212, 520, 466), width=1, border_radius=12)

            vp.blit(self.font_h2.render("Diagnóstico Biomecánico", True, TEXT), (752, 228))
            dy = 262.0
            for line in res.diagnosis_lines:
                dy = draw_wrapped_text(vp, "• " + line, 752, dy, 476, self.font_sm, TEXT) + 6

            vp.draw_line(BORDER, (752, dy + 4), (1228, dy + 4), 1)
            vp.blit(self.font_h2.render("Plan de Mejora Recomendado", True, WARN), (752, dy + 14))
            dy += 44
            for tip in res.training_tips:
                dy = draw_wrapped_text(vp, "-> " + tip, 752, dy, 476, self.font_sm, MUTED) + 5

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
        vp.blit(
            self.font_h1.render(f"Entrenamiento Libre — {gspec.name} (FOV {gspec.default_hfov}°)", True, TEXT),
            (30, 80),
        )

        col_w, row_h = 290, 130
        for idx, (sid, spec) in enumerate(SCENARIOS.items()):
            col_i = idx % 2
            row_i = idx // 2
            cx = 30 + col_i * (col_w + 14)
            cy = 118 + row_i * (row_h + 10)
            sel = self.selected_scenario == sid
            is_rec = spec.recommended_for in ("all", gspec.category)
            rect = pygame.Rect(cx, cy, col_w, row_h)
            vp.draw_rect(CARD_ALT if sel else CARD, rect, border_radius=10)
            vp.draw_rect(ACCENT if sel else BORDER, rect, width=2 if sel else 1, border_radius=10)

            vp.blit(self.font_h2.render(spec.name, True, ACCENT if sel else TEXT), (cx + 12, cy + 8))
            if is_rec:
                tag = self.font_sm.render("Rec.", True, ACCENT)
                vp.blit(tag, (cx + col_w - vp.tw(tag) - 10, cy + 12))
            vp.blit(self.font_sm.render(spec.subtitle, True, WARN), (cx + 12, cy + 32))
            draw_wrapped_text(vp, spec.description, cx + 12, cy + 54, col_w - 24, self.font_sm, MUTED, line_gap=2)

            if rect.collidepoint(lpos):
                actions.append((f"sel_{sid}", lambda s=sid: self._select_scenario(s)))

        vp.draw_rect(CARD, (645, 118, 605, 554), border_radius=12)
        vp.draw_rect(BORDER, (645, 118, 605, 554), width=1, border_radius=12)

        spec = SCENARIOS[self.selected_scenario]
        vp.blit(self.font_h2.render(f"Escenario: {spec.name}", True, TEXT), (668, 132))

        vp.blit(self.font_sm.render("Dificultad:", True, MUTED), (668, 168))
        dx = 766
        for did, dspec in DIFFICULTIES.items():
            active = self.selected_difficulty == did
            b = Button(
                pygame.Rect(dx, 162, 142, 30),
                dspec.name,
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                def pick_diff(d=did, dm=dspec.default_mechanics) -> None:
                    self.selected_difficulty = d
                    self.selected_mechanics = dm
                actions.append((f"diff_{did}", pick_diff))
            dx += 150

        vp.blit(self.font_sm.render("Arma:", True, MUTED), (668, 208))
        wx = 766
        for wid in spec.allowed_weapons:
            wspec = WEAPONS[wid]
            active = self.selected_weapon == wid
            short_name = "Sin arma" if wid == "none" else wspec.name.split(" (")[0]
            b = Button(
                pygame.Rect(wx, 202, 142, 30),
                short_name,
                bg=(34, 88, 145) if active else CARD_ALT,
                border=BLUE if active else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"weap_{wid}", lambda w=wid: setattr(self, "selected_weapon", w)))
            wx += 150

        vp.blit(self.font_sm.render("Regla:", True, MUTED), (668, 248))
        mx = 766
        short_mech = {"pure": "Puro", "bloom": "Solo Bloom", "recoil": "Solo Recoil", "full": "Completo"}
        for mid in ("pure", "bloom", "recoil", "full"):
            active = self.selected_mechanics == mid
            b = Button(
                pygame.Rect(mx, 242, 108, 30),
                short_mech[mid],
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"mech_{mid}", lambda m=mid: setattr(self, "selected_mechanics", m)))
            mx += 114

        vp.blit(self.font_sm.render("Duración:", True, MUTED), (668, 288))
        tx = 766
        for dur in (30.0, 45.0, 60.0):
            active = abs(self.train_duration_s - dur) < 0.1
            b = Button(
                pygame.Rect(tx, 282, 74, 30),
                f"{int(dur)}s",
                bg=ACCENT_DARK if active else CARD_ALT,
                border=ACCENT if active else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"dur_{dur}", lambda d=dur: setattr(self, "train_duration_s", d)))
            tx += 84

        launch_btn = Button(
            pygame.Rect(668, 326, 362, 44),
            f"Jugar {spec.name} ({int(self.train_duration_s)}s)",
            bg=ACCENT_DARK,
            border=ACCENT,
        )
        warmup_btn = Button(
            pygame.Rect(1040, 326, 186, 44),
            "Warmup Diario (3m)",
            bg=(28, 72, 120),
            border=BLUE,
        )
        launch_btn.draw(vp, self.font_h2, launch_btn.hit(lpos))
        warmup_btn.draw(vp, self.font_sm, warmup_btn.hit(lpos))
        if launch_btn.hit(lpos):
            actions.append(("launch_train", self._launch_training))
        if warmup_btn.hit(lpos):
            actions.append(("warmup", self._run_warmup_flow))

        vp.draw_line(BORDER, (668, 384), (1226, 384), 1)
        vp.blit(self.font_h2.render("Última Ronda Completada", True, TEXT), (668, 396))

        if self.last_round_metrics is None:
            draw_wrapped_text(
                vp,
                "Completa una ronda para ver tu desglose biomecánico completo: Score, TTK, Overshoot, Undershoot, Jitter, Eficiencia de Trazo y Anti-Spam.",
                668,
                434,
                554,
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
            ry = 432
            for k, v, col in rows:
                vp.blit(self.font_body.render(k, True, MUTED), (668, ry))
                vs = self.font_mono.render(v, True, col)
                vp.blit(vs, (1226 - vp.tw(vs), ry))
                ry += 32

        return actions

    def _draw_converter_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Conversor Universal de Sensibilidad", True, TEXT), (30, 80))
        vp.blit(
            self.font_body.render("Conversión física exacta preservando cm/360 y memoria muscular entre juegos y DPIs.", True, MUTED),
            (30, 112),
        )

        for c in ((30, 142, 595, 530), (645, 142, 605, 530)):
            vp.draw_rect(CARD, c, border_radius=12)
            vp.draw_rect(BORDER, c, width=1, border_radius=12)

        vp.blit(self.font_h2.render("Origen", True, ACCENT), (56, 160))
        self.conv_sens_in.draw(vp, self.font_mono, self.font_sm)
        self.conv_dpi_from_in.draw(vp, self.font_mono, self.font_sm)

        vp.blit(self.font_sm.render("Juego Origen:", True, MUTED), (56, 270))
        gx, gy = 56, 296
        for gid, gspec in GAMES.items():
            sel = self.conv_from_game == gid
            b = Button(
                pygame.Rect(gx, gy, 174, 38),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"cf_{gid}", lambda g=gid: setattr(self, "conv_from_game", g)))
            gx += 184
            if gx > 470:
                gx = 56
                gy += 48

        vp.blit(self.font_h2.render("Destino", True, BLUE), (668, 160))
        self.conv_dpi_to_in.draw(vp, self.font_mono, self.font_sm)
        vp.blit(self.font_sm.render("Juego Destino:", True, MUTED), (668, 270))
        gx, gy = 668, 296
        for gid, gspec in GAMES.items():
            sel = self.conv_to_game == gid
            b = Button(
                pygame.Rect(gx, gy, 174, 38),
                gspec.name,
                bg=(34, 88, 145) if sel else CARD_ALT,
                border=BLUE if sel else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"ct_{gid}", lambda g=gid: setattr(self, "conv_to_game", g)))
            gx += 184
            if gx > 1100:
                gx = 668
                gy += 48

        s_val = self.conv_sens_in.parse()
        d1 = self.conv_dpi_from_in.parse()
        d2 = self.conv_dpi_to_in.parse()

        vp.draw_rect((16, 20, 29), (668, 418, 558, 155), border_radius=10)
        vp.draw_rect(BORDER, (668, 418, 558, 155), width=1, border_radius=10)

        if s_val and d1 and d2:
            cm = sens_to_cm360(s_val, d1, self.conv_from_game)
            out_s = convert_sens(s_val, d1, self.conv_from_game, d2, self.conv_to_game)
            out_str = format_sens(out_s, self.conv_to_game)
            edpi_from = compute_edpi(s_val, d1)
            edpi_to = compute_edpi(out_s, d2)

            vp.blit(
                self.font_sm.render(f"Resultado para {get_game(self.conv_to_game).name}:", True, MUTED),
                (690, 436),
            )
            vp.blit(self.font_h1.render(f"{out_str}", True, ACCENT), (690, 462))
            vp.blit(
                self.font_body.render(f"Distancia física: {cm:.2f} cm/360", True, TEXT),
                (690, 504),
            )
            vp.blit(
                self.font_sm.render(f"eDPI Origen: {edpi_from:.0f}   |   eDPI Destino: {edpi_to:.0f}", True, MUTED),
                (690, 534),
            )

            sync_btn = Button(
                pygame.Rect(668, 594, 558, 44),
                "Usar esta sensibilidad como mi perfil activo",
                bg=ACCENT_DARK,
                border=ACCENT,
            )
            sync_btn.draw(vp, self.font_body, sync_btn.hit(lpos))
            if sync_btn.hit(lpos):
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
                (690, 480),
            )

        return actions

    def _draw_analytics_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Analíticas Multi-Día y Progreso", True, TEXT), (30, 78))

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
            bg=(28, 72, 120),
            border=BLUE,
        )
        csv_btn.draw(vp, self.font_sm, csv_btn.hit(lpos))
        if csv_btn.hit(lpos):
            actions.append(("export_csv", export_csv))

        summary = compute_multiday_summary(self.profile)
        delta = float(summary["delta_vs_day1"])
        delta_str = f"{delta:+.1f}" if summary["total_sessions"] > 0 else "0.0"
        delta_col = ACCENT if delta >= 0 else DANGER
        kpis = [
            ("Días Activos / Rondas", f"{summary['active_days']} días · {summary['total_sessions']} rondas", TEXT),
            ("Hoy vs Día 1 (Score)", f"{summary['latest_day_avg']:.1f} vs {summary['first_day_avg']:.1f} ({delta_str})", delta_col),
            ("Mejor / Precisión Media", f"{summary['best_score']:.1f} · {summary['avg_accuracy']:.1f}%", BLUE),
            ("Overshoot vs Undershoot", f"{summary['avg_overshoot_pct']:.0f}% ov · {summary['avg_undershoot_pct']:.0f}% un", WARN),
        ]
        kx = 30
        for k_lbl, k_val, k_col in kpis:
            vp.draw_rect(CARD, (kx, 120, 294, 64), border_radius=10)
            vp.draw_rect(BORDER, (kx, 120, 294, 64), width=1, border_radius=10)
            vp.blit(self.font_sm.render(k_lbl, True, MUTED), (kx + 14, 128))
            vp.blit(self.font_h2.render(k_val, True, k_col), (kx + 14, 150))
            kx += 309

        sessions = self.profile.sessions
        vp.draw_rect(CARD, (30, 196, 1220, 196), border_radius=12)
        vp.draw_rect(BORDER, (30, 196, 1220, 196), width=1, border_radius=12)

        vp.blit(self.font_h2.render("Evolución de Score (últimas 25 sesiones)", True, TEXT), (52, 206))

        if len(sessions) < 2:
            vp.blit(
                self.font_body.render("Completa al menos 2 rondas de entrenamiento o calibración para ver tu gráfica de progreso.", True, MUTED),
                (52, 284),
            )
        else:
            recent = sessions[-25:]
            ox, oy, pw, ph = 88, 240, 1120, 134
            for v in (0, 25, 50, 75, 100):
                py = oy + ph - (v / 100.0) * ph
                vp.draw_line((32, 40, 56), (ox, py), (ox + pw, py), 1)
                lbl = self.font_sm.render(str(v), True, MUTED)
                vp.blit(lbl, (ox - vp.tw(lbl) - 8, py - 8))

            pts = []
            for idx, s in enumerate(recent):
                fx = idx / max(1, len(recent) - 1)
                fy = max(0.0, min(100.0, float(s.get("score", 0.0)))) / 100.0
                pts.append((ox + fx * pw, oy + ph - fy * ph))
            vp.draw_lines(ACCENT, False, pts, 3)
            for p in pts:
                vp.draw_circle(BLUE, p, 4)

        vp.draw_rect(CARD, (30, 404, 1220, 274), border_radius=12)
        vp.draw_rect(BORDER, (30, 404, 1220, 274), width=1, border_radius=12)
        vp.blit(self.font_h2.render("Historial Reciente", True, TEXT), (52, 418))

        headers = ["Fecha", "Escenario", "cm/360", "Score", "Precisión", "HS%", "TTK", "Overshoot", "Undershoot"]
        xs = [52, 220, 415, 510, 600, 705, 795, 910, 1050]
        for h_txt, x in zip(headers, xs):
            vp.blit(self.font_sm.render(h_txt, True, MUTED), (x, 450))
        vp.draw_line(BORDER, (52, 472), (1228, 472), 1)

        ry = 482
        for s in reversed(sessions[-6:]):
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
                vp.blit(self.font_sm.render(v, True, col), (x, ry))
            ry += 30
        return actions

    def _draw_settings_tab(self, lpos: Tuple[int, int]) -> List[Tuple[str, Callable[[], None]]]:
        vp = self.vp
        actions: List[Tuple[str, Callable[[], None]]] = []
        vp.blit(self.font_h1.render("Ajustes de Mouse, Juego y Pantalla", True, TEXT), (30, 80))

        for c in ((30, 122, 595, 556), (645, 122, 605, 556)):
            vp.draw_rect(CARD, c, border_radius=12)
            vp.draw_rect(BORDER, c, width=1, border_radius=12)

        vp.blit(self.font_h2.render("Mouse & Sensibilidad", True, ACCENT), (56, 142))
        self.set_dpi_in.draw(vp, self.font_mono, self.font_sm)
        self.set_sens_in.draw(vp, self.font_mono, self.font_sm)
        if self.profile.game_id == "fortnite":
            self.set_y_in.draw(vp, self.font_mono, self.font_sm)
            self.set_ads_in.draw(vp, self.font_mono, self.font_sm)
            self.set_scope_in.draw(vp, self.font_mono, self.font_sm)
            base_game_y = 330
        else:
            base_game_y = 266

        vp.blit(self.font_sm.render("Juego Base:", True, MUTED), (56, base_game_y))
        gx, gy = 56, base_game_y + 22
        for gid, gspec in GAMES.items():
            sel = self.profile.game_id == gid
            b = Button(
                pygame.Rect(gx, gy, 174, 34),
                gspec.name,
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                actions.append((f"sg_{gid}", lambda g=gid: self._switch_active_game(g)))
            gx += 184
            if gx > 470:
                gx = 56
                gy += 42

        rc_label_y = gy + 8
        vp.blit(self.font_sm.render("Rondas de Calibración Rápida:", True, MUTED), (56, rc_label_y))
        rx = 56
        for rcount in (5, 7, 9):
            sel = self.profile.calibration_rounds == rcount
            b = Button(
                pygame.Rect(rx, rc_label_y + 24, 114, 32),
                f"{rcount} rondas",
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                def set_rc(rc=rcount) -> None:
                    self.profile.calibration_rounds = rc
                    save_profile(self.profile)
                actions.append((f"rc_{rcount}", set_rc))
            rx += 124

        save_btn = Button(
            pygame.Rect(56, 614, 545, 44),
            "Guardar DPI y Sensibilidad",
            bg=ACCENT_DARK,
            border=ACCENT,
        )
        save_btn.draw(vp, self.font_h2, save_btn.hit(lpos))
        if save_btn.hit(lpos):
            actions.append(("save_settings", lambda: self._apply_inline_inputs(from_ai_tab=False)))

        # Right card: Crosshair + Display/Resolution
        vp.blit(self.font_h2.render("Mira (Crosshair) & Pantalla", True, BLUE), (668, 142))
        pr_rect = vp.rect(668, 174, 558, 126)
        vp.draw_rect((16, 21, 30), (668, 174, 558, 126), border_radius=10)
        vp.draw_rect(BORDER, (668, 174, 558, 126), width=1, border_radius=10)

        prev_r = RangeRenderer3D(pr_rect.w, pr_rect.h)
        prev_surf = pygame.Surface((pr_rect.w, pr_rect.h))
        prev_surf.fill((22, 28, 40))
        pygame.draw.circle(
            prev_surf,
            (255, 86, 108),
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
                pygame.Rect(cx, 314, 102, 30),
                cname,
                bg=CARD_ALT,
                fg=tuple(rgb),  # type: ignore[arg-type]
                border=ACCENT if sel else BORDER,
            )
            b.draw(vp, self.font_sm, b.hit(lpos))
            if b.hit(lpos):
                def set_col(col=rgb) -> None:
                    self.profile.crosshair_color = list(col)
                    save_profile(self.profile)
                actions.append((f"col_{cname}", set_col))
            cx += 112

        steppers = [
            ("Largo", "crosshair_length", 2, 16, 360),
            ("Gap (hueco)", "crosshair_gap", 0, 12, 398),
            ("Grosor", "crosshair_thickness", 1, 5, 436),
        ]
        for label, attr, lo, hi, sy in steppers:
            val = getattr(self.profile, attr)
            vp.blit(self.font_body.render(f"{label}: {val}", True, TEXT), (668, sy + 5))
            minus_b = Button(pygame.Rect(850, sy, 42, 30), "-")
            plus_b = Button(pygame.Rect(904, sy, 42, 30), "+")
            minus_b.draw(vp, self.font_h2, minus_b.hit(lpos))
            plus_b.draw(vp, self.font_h2, plus_b.hit(lpos))
            if minus_b.hit(lpos):
                def dec(a=attr, mn=lo) -> None:
                    setattr(self.profile, a, max(mn, getattr(self.profile, a) - 1))
                    save_profile(self.profile)
                actions.append((f"dec_{attr}", dec))
            if plus_b.hit(lpos):
                def inc(a=attr, mx=hi) -> None:
                    setattr(self.profile, a, min(mx, getattr(self.profile, a) + 1))
                    save_profile(self.profile)
                actions.append((f"inc_{attr}", inc))

        dot_b = Button(
            pygame.Rect(972, 360, 122, 34),
            f"Punto: {'SI' if self.profile.crosshair_dot else 'NO'}",
            bg=ACCENT_DARK if self.profile.crosshair_dot else CARD_ALT,
        )
        snd_b = Button(
            pygame.Rect(1102, 360, 124, 34),
            f"Sonido: {'ON' if self.profile.sound_enabled else 'OFF'}",
            bg=ACCENT_DARK if self.profile.sound_enabled else CARD_ALT,
            border=ACCENT if self.profile.sound_enabled else BORDER,
        )
        dot_b.draw(vp, self.font_sm, dot_b.hit(lpos))
        snd_b.draw(vp, self.font_sm, snd_b.hit(lpos))
        if dot_b.hit(lpos):
            def toggle_dot() -> None:
                self.profile.crosshair_dot = not self.profile.crosshair_dot
                save_profile(self.profile)
            actions.append(("toggle_dot", toggle_dot))
        if snd_b.hit(lpos):
            def toggle_sound() -> None:
                self.profile.sound_enabled = not self.profile.sound_enabled
                self.sound.enabled = self.profile.sound_enabled
                save_profile(self.profile)
                if self.sound.enabled:
                    self.sound.play("hit")
            actions.append(("toggle_sound", toggle_sound))

        vp.draw_line(BORDER, (668, 482), (1226, 482), 1)
        cur_w, cur_h = self.screen.get_size()
        fs_b = Button(
            pygame.Rect(668, 496, 558, 36),
            f"Modo: {'PANTALLA COMPLETA' if self.profile.fullscreen else 'VENTANA'} ({cur_w}x{cur_h}) — Pulsa F11",
            bg=(30, 74, 122) if self.profile.fullscreen else CARD_ALT,
            border=BLUE if self.profile.fullscreen else BORDER,
        )
        fs_b.draw(vp, self.font_sm, fs_b.hit(lpos))
        if fs_b.hit(lpos):
            actions.append(("toggle_fs", self._toggle_fullscreen))

        vp.blit(self.font_sm.render("Resolución de pantalla:", True, MUTED), (668, 546))
        rx, ry = 668, 572
        for res_id, res_lbl in RESOLUTIONS:
            sel = self.profile.resolution == res_id
            rb = Button(
                pygame.Rect(rx, ry, 178, 34),
                res_lbl,
                bg=ACCENT_DARK if sel else CARD_ALT,
                border=ACCENT if sel else BORDER,
            )
            rb.draw(vp, self.font_sm, rb.hit(lpos))
            if rb.hit(lpos):
                actions.append((f"res_{res_id}", lambda r=res_id: self._set_resolution(r)))
            rx += 188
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
                st_lbl = self.font_sm.render(self.status_msg, True, ACCENT)
                self.vp.blit(st_lbl, (30, LOGICAL_H - 28))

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
