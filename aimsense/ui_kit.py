"""Shared Tactical Performance Lab UI design system, palette, and Pygame primitives."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Optional, Sequence, Tuple
import pygame


LOGICAL_W = 1280
LOGICAL_H = 720

# Tactical Performance Lab palette
BG = (11, 16, 24)           # #0B1018
BG_SEC = (17, 26, 39)       # #111A27
CARD = (23, 35, 51)         # #172333
CARD_ELEV = (28, 42, 59)    # #1C2A3B
CARD_ALT = CARD_ELEV
INPUT_BG = (13, 20, 30)     # #0D141E
GRID_LINE = (30, 44, 62)    # #1E2C3E
BORDER = (41, 59, 80)       # #293B50
BORDER_SUBTLE = (33, 48, 66)

ACCENT = (0, 200, 150)      # #00C896
MINT = (53, 230, 181)       # #35E6B5
ACCENT_DARK = (11, 78, 66)
BLUE = (56, 165, 255)       # #38A5FF
BLUE_DARK = (21, 56, 94)

TEXT = (234, 241, 250)      # #EAF1FA
MUTED = (147, 164, 185)     # #93A4B9
DISABLED = (89, 106, 128)   # #596A80
DANGER = (240, 93, 103)     # #F05D67
WARN = (244, 190, 85)       # #F4BE55


def resource_path(rel_path: str) -> Path:
    """Resolve bundled asset path both in source checkout and frozen PyInstaller .exe."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel_path
    return Path(__file__).resolve().parent.parent / rel_path


def load_brand_logo(name: str = "logo_header.png") -> Optional[pygame.Surface]:
    """Load a bundled PNG asset safely; returns None if absent."""
    p = resource_path(os.path.join("assets", name))
    if not p.is_file():
        return None
    try:
        return pygame.image.load(str(p)).convert_alpha()
    except Exception:
        return None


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

    def th(self, surf: pygame.Surface) -> float:
        """Return height of a native-rendered text surface in logical units."""
        return surf.get_height() / max(1e-5, self.scale)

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

    def draw_alpha_rect(
        self,
        color: Tuple[int, int, int, int],
        r: pygame.Rect | Tuple[float, float, float, float],
        border_radius: int = 0,
    ) -> None:
        sr = self.r(r) if isinstance(r, pygame.Rect) else self.rect(*r)
        if sr.w <= 0 or sr.h <= 0:
            return
        tmp = pygame.Surface((sr.w, sr.h), pygame.SRCALPHA)
        br = int(round(border_radius * self.scale)) if border_radius > 0 else 0
        pygame.draw.rect(tmp, color, (0, 0, sr.w, sr.h), border_radius=br)
        self.surface.blit(tmp, sr.topleft)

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
        w = max(1, int(round(width * self.scale))) if width > 0 else 0
        pygame.draw.circle(
            self.surface,
            color,
            self.pt(center[0], center[1]),
            max(1, int(round(radius * self.scale))),
            w,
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
    """Reusable Tactical Lab button supporting semantic states, swatches, and active markers."""

    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        bg: Tuple[int, int, int] = CARD_ELEV,
        fg: Tuple[int, int, int] = TEXT,
        border: Tuple[int, int, int] = BORDER,
        *,
        radius: int = 8,
        accent_bar: Optional[Tuple[int, int, int]] = None,
        dot_color: Optional[Tuple[int, int, int]] = None,
        disabled: bool = False,
    ) -> None:
        self.rect = rect
        self.label = label
        self.bg = bg
        self.fg = fg
        self.border = border
        self.radius = radius
        self.accent_bar = accent_bar
        self.dot_color = dot_color
        self.disabled = disabled

    def draw(
        self,
        vp: UIViewport,
        font: pygame.font.Font,
        hover: bool = False,
        pressed: bool = False,
    ) -> None:
        if self.disabled:
            col = BG_SEC
            bcol = BORDER_SUBTLE
            fg = DISABLED
        else:
            delta = -8 if pressed else (12 if hover else 0)
            col = tuple(max(0, min(255, c + delta)) for c in self.bg)  # type: ignore[assignment]
            bcol = ACCENT if (hover and self.border == BORDER) else self.border
            fg = self.fg

        sr = vp.r(self.rect)
        if pressed and not self.disabled:
            sr.y += max(1, vp.s(1))
        br = max(2, int(round(self.radius * vp.scale)))
        pygame.draw.rect(vp.surface, col, sr, border_radius=br)
        pygame.draw.rect(vp.surface, bcol, sr, 1, border_radius=br)

        if self.accent_bar and not self.disabled:
            bar_h = max(2, vp.s(2))
            pygame.draw.rect(
                vp.surface,
                self.accent_bar,
                (sr.x + vp.s(8), sr.bottom - bar_h - 1, max(4, sr.w - vp.s(16)), bar_h),
                border_radius=1,
            )

        lbl = font.render(self.label, True, fg)
        if self.dot_color is not None:
            dot_r = max(4, vp.s(5))
            gap = vp.s(8)
            total_w = dot_r * 2 + gap + lbl.get_width()
            sx = sr.centerx - total_w // 2
            pygame.draw.circle(vp.surface, self.dot_color, (sx + dot_r, sr.centery), dot_r)
            pygame.draw.circle(vp.surface, BORDER, (sx + dot_r, sr.centery), dot_r, 1)
            vp.surface.blit(lbl, (sx + dot_r * 2 + gap, sr.centery - lbl.get_height() // 2))
        else:
            vp.surface.blit(
                lbl,
                (sr.centerx - lbl.get_width() // 2, sr.centery - lbl.get_height() // 2),
            )

    def hit(self, logical_pos: Tuple[int, int]) -> bool:
        return (not self.disabled) and self.rect.collidepoint(logical_pos)


class NumericInput:
    """Clean recessed numeric text field with focus accent and unit label."""

    def __init__(self, rect: pygame.Rect, value: str, label: str = "") -> None:
        self.rect = rect
        self.text = value
        self.label = label
        self.active = False

    def draw(
        self,
        vp: UIViewport,
        font: pygame.font.Font,
        font_sm: pygame.font.Font,
        hover: bool = False,
    ) -> None:
        sr = vp.r(self.rect)
        if self.label:
            lb = font_sm.render(self.label, True, ACCENT if self.active else MUTED)
            vp.surface.blit(lb, (sr.x, sr.y - vp.s(18)))
        br = max(2, int(round(7 * vp.scale)))
        bg_c = CARD_ELEV if hover and not self.active else INPUT_BG
        pygame.draw.rect(vp.surface, bg_c, sr, border_radius=br)
        b_col = ACCENT if self.active else (BLUE if hover else BORDER)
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


def draw_card(
    vp: UIViewport,
    rect: pygame.Rect | Tuple[float, float, float, float],
    *,
    elevated: bool = False,
    border_col: Tuple[int, int, int] = BORDER,
    accent_top: Optional[Tuple[int, int, int]] = None,
    radius: int = 12,
    border_width: int = 1,
) -> None:
    r = pygame.Rect(rect) if not isinstance(rect, pygame.Rect) else rect
    fill = CARD_ELEV if elevated else CARD
    vp.draw_rect(fill, r, border_radius=radius)
    vp.draw_rect(border_col, r, width=border_width, border_radius=radius)
    if accent_top is not None:
        vp.draw_line(accent_top, (r.x + 14, r.y + 1), (r.right - 14, r.y + 1), width=2)


def draw_badge(
    vp: UIViewport,
    x: float,
    y: float,
    text: str,
    font: pygame.font.Font,
    fg: Tuple[int, int, int] = ACCENT,
    bg: Tuple[int, int, int] = ACCENT_DARK,
    border: Optional[Tuple[int, int, int]] = None,
    pad_x: float = 9.0,
    height: float = 22.0,
) -> float:
    """Draw a compact status pill and return its logical width."""
    lbl = font.render(text, True, fg)
    tw = vp.tw(lbl)
    w = tw + pad_x * 2
    vp.draw_rect(bg, (x, y, w, height), border_radius=int(height // 2))
    if border is not None:
        vp.draw_rect(border, (x, y, w, height), width=1, border_radius=int(height // 2))
    th = vp.th(lbl)
    vp.blit(lbl, (x + pad_x, y + (height - th) / 2.0))
    return w


def draw_section_header(
    vp: UIViewport,
    x: float,
    y: float,
    w: float,
    title: str,
    font: pygame.font.Font,
    color: Tuple[int, int, int] = TEXT,
    right_tag: Optional[str] = None,
    right_font: Optional[pygame.font.Font] = None,
    right_color: Tuple[int, int, int] = MUTED,
) -> float:
    lbl = font.render(title, True, color)
    vp.blit(lbl, (x, y))
    if right_tag and right_font:
        rl = right_font.render(right_tag, True, right_color)
        vp.blit(rl, (x + w - vp.tw(rl), y + 3))
    line_y = y + vp.th(lbl) + 6
    vp.draw_line(BORDER_SUBTLE, (x, line_y), (x + w, line_y), 1)
    return line_y + 8


def draw_progress_bar(
    vp: UIViewport,
    rect: Tuple[float, float, float, float],
    frac: float,
    *,
    fill_col: Tuple[int, int, int] = ACCENT,
    bg_col: Tuple[int, int, int] = INPUT_BG,
    border_col: Tuple[int, int, int] = BORDER,
    radius: int = 4,
) -> None:
    x, y, w, h = rect
    clamped = max(0.0, min(1.0, frac))
    vp.draw_rect(bg_col, (x, y, w, h), border_radius=radius)
    if clamped > 0.0:
        fw = max(h, w * clamped)
        vp.draw_rect(fill_col, (x, y, min(w, fw), h), border_radius=radius)
    if border_col:
        vp.draw_rect(border_col, (x, y, w, h), width=1, border_radius=radius)


def draw_tooltip(
    vp: UIViewport,
    text: str,
    anchor: Tuple[int, int],
    font: pygame.font.Font,
) -> None:
    lbl = font.render(text, True, TEXT)
    tw = vp.tw(lbl)
    th = vp.th(lbl)
    box_w = tw + 18
    box_h = th + 10
    bx = max(12.0, min(LOGICAL_W - box_w - 12.0, anchor[0] - box_w / 2.0))
    by = max(72.0, anchor[1] - box_h - 10.0)
    vp.draw_rect(BG_SEC, (bx, by, box_w, box_h), border_radius=6)
    vp.draw_rect(BLUE, (bx, by, box_w, box_h), width=1, border_radius=6)
    vp.blit(lbl, (bx + 9, by + 5))


def draw_scenario_icon(
    vp: UIViewport,
    scenario_id: str,
    cx: float,
    cy: float,
    size: float,
    color: Tuple[int, int, int],
) -> None:
    """Draw a minimal crisp tactical vector glyph for each 3D training scenario."""
    r = size * 0.44
    if scenario_id == "micro_flick":
        vp.draw_circle(color, (cx, cy), r, 1)
        vp.draw_circle(color, (cx, cy), 2.5, 0)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            vp.draw_line(color, (cx + dx * r * 0.65, cy + dy * r * 0.65), (cx + dx * r * 1.2, cy + dy * r * 1.2), 1)
    elif scenario_id == "wide_flick":
        vp.draw_line(color, (cx - r * 1.1, cy), (cx + r * 1.1, cy), 2)
        vp.draw_line(color, (cx + r * 0.5, cy - r * 0.55), (cx + r * 1.1, cy), 2)
        vp.draw_line(color, (cx + r * 0.5, cy + r * 0.55), (cx + r * 1.1, cy), 2)
        vp.draw_circle(color, (cx - r * 0.8, cy), 2.5, 0)
    elif scenario_id == "angle_hold":
        vp.draw_line(color, (cx - r, cy - r), (cx - r, cy + r), 2)
        vp.draw_line(color, (cx - r, cy + r), (cx + r, cy + r), 2)
        vp.draw_circle(color, (cx + r * 0.3, cy - r * 0.2), 3.0, 0)
    elif scenario_id == "strafe_peek":
        vp.draw_rect(color, (cx - r, cy - r * 0.8, r * 0.55, r * 1.6), width=1, border_radius=2)
        vp.draw_circle(color, (cx + r * 0.55, cy), 3.2, 0)
        vp.draw_line(color, (cx - r * 0.1, cy), (cx + r * 1.1, cy), 1)
    elif scenario_id == "pure_track":
        pts = [(cx - r, cy + 3), (cx - r * 0.35, cy - 4), (cx + r * 0.35, cy + 4), (cx + r, cy - 3)]
        vp.draw_lines(color, False, pts, 2)
        vp.draw_circle(color, (cx + r * 0.35, cy + 4), 2.8, 0)
    elif scenario_id == "shoot_track":
        vp.draw_circle(color, (cx, cy), r * 0.78, 1)
        vp.draw_line(color, (cx - r * 1.15, cy), (cx + r * 1.15, cy), 1)
        vp.draw_circle(color, (cx, cy), 2.5, 0)
    elif scenario_id == "close_box":
        vp.draw_rect(color, (cx - r * 0.85, cy - r * 0.85, r * 1.7, r * 1.7), width=1, border_radius=2)
        vp.draw_rect(color, (cx - r * 0.35, cy - r * 0.35, r * 0.9, r * 0.9), width=1, border_radius=1)
    else:  # scope_precision
        vp.draw_circle(color, (cx, cy), r, 1)
        vp.draw_line(color, (cx - r, cy), (cx + r, cy), 1)
        vp.draw_line(color, (cx, cy - r), (cx, cy + r), 1)
        vp.draw_circle(color, (cx, cy), 2.0, 0)


def draw_fallback_logo(vp: UIViewport, x: float, y: float, size: float) -> None:
    """Vector fallback mark matching AimSense Lab logo when asset PNG is unavailable."""
    cx, cy = x + size / 2.0, y + size / 2.0
    r = size * 0.38
    vp.draw_circle(ACCENT, (cx, cy), r, 2)
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        vp.draw_line(MINT, (cx + dx * r * 0.7, cy + dy * r * 0.7), (cx + dx * r * 1.25, cy + dy * r * 1.25), 2)
    pts = [vp.pt(cx, cy - r * 0.55), vp.pt(cx - r * 0.45, cy + r * 0.45), vp.pt(cx + r * 0.45, cy + r * 0.45)]
    pygame.draw.lines(vp.surface, TEXT, False, [pts[1], pts[0], pts[2]], max(2, vp.s(2)))
    vp.draw_circle(MINT, (cx, cy + r * 0.15), 2.0, 0)
