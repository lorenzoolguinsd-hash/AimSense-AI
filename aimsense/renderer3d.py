"""3D tactical shooting range renderer and exact ray-sphere hit detection."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Tuple

import pygame

from aimsense.scenarios import Target3D


@dataclass
class CrosshairConfig:
    color: Tuple[int, int, int] = (0, 255, 170)
    length: int = 7
    gap: int = 3
    thickness: int = 2
    center_dot: bool = True
    outline: bool = True


@dataclass
class FloatingFeedback:
    text: str
    color: Tuple[int, int, int]
    ttl: float
    max_ttl: float
    y_offset: float = 0.0


@dataclass
class TracerEffect:
    start_px: Tuple[float, float]
    end_px: Tuple[float, float]
    color: Tuple[int, int, int]
    ttl: float


class RangeRenderer3D:
    """Projects a tactical 3D FPS shooting range onto a Pygame surface."""

    CAM_POS = (0.0, 1.65, 0.0)

    def __init__(self, width: int, height: int, hfov_deg: float = 103.0) -> None:
        self.width = width
        self.height = height
        self.hfov_deg = hfov_deg
        self.focal = (width * 0.5) / math.tan(math.radians(hfov_deg * 0.5))
        self.feedbacks: List[FloatingFeedback] = []
        self.tracers: List[TracerEffect] = []
        self.hitmarker_ttl: float = 0.0
        self.hitmarker_headshot: bool = False

    def resize(self, width: int, height: int, hfov_deg: Optional[float] = None) -> None:
        self.width = width
        self.height = height
        if hfov_deg is not None:
            self.hfov_deg = hfov_deg
        self.focal = (width * 0.5) / math.tan(math.radians(self.hfov_deg * 0.5))

    @staticmethod
    def camera_forward(yaw_deg: float, pitch_deg: float) -> Tuple[float, float, float]:
        y = math.radians(yaw_deg)
        p = math.radians(pitch_deg)
        cp = math.cos(p)
        return (math.sin(y) * cp, math.sin(p), math.cos(y) * cp)

    def project_point(
        self,
        wx: float,
        wy: float,
        wz: float,
        yaw_deg: float,
        pitch_deg: float,
    ) -> Optional[Tuple[float, float, float]]:
        """Project world point (wx, wy, wz) -> (screen_x, screen_y, depth_z) or None if behind."""
        rx = wx - self.CAM_POS[0]
        ry = wy - self.CAM_POS[1]
        rz = wz - self.CAM_POS[2]

        yr = math.radians(yaw_deg)
        pr = math.radians(pitch_deg)
        cy, sy = math.cos(yr), math.sin(yr)
        cp, sp = math.cos(pr), math.sin(pr)

        x1 = rx * cy - rz * sy
        z1 = rx * sy + rz * cy

        y2 = ry * cp - z1 * sp
        z2 = ry * sp + z1 * cp

        if z2 <= 0.15:
            return None

        sx = self.width * 0.5 + self.focal * (x1 / z2)
        sy_px = self.height * 0.5 - self.focal * (y2 / z2)
        return (sx, sy_px, z2)

    @staticmethod
    def _ray_aabb_distance(
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        box_min: Tuple[float, float, float],
        box_max: Tuple[float, float, float],
    ) -> Optional[float]:
        tmin = 0.0
        tmax = 1e6
        for i in range(3):
            o = origin[i]
            d = direction[i]
            bmin = box_min[i]
            bmax = box_max[i]
            if abs(d) < 1e-8:
                if o < bmin or o > bmax:
                    return None
            else:
                inv = 1.0 / d
                t1 = (bmin - o) * inv
                t2 = (bmax - o) * inv
                if t1 > t2:
                    t1, t2 = t2, t1
                tmin = max(tmin, t1)
                tmax = min(tmax, t2)
                if tmin > tmax:
                    return None
        return tmin if tmin > 0.0 else None

    @staticmethod
    def _ray_sphere_distance(
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        center: Tuple[float, float, float],
        radius: float,
    ) -> Optional[float]:
        lx = center[0] - origin[0]
        ly = center[1] - origin[1]
        lz = center[2] - origin[2]
        tca = lx * direction[0] + ly * direction[1] + lz * direction[2]
        if tca <= 0.0:
            return None
        d2 = (lx * lx + ly * ly + lz * lz) - tca * tca
        r2 = radius * radius
        if d2 > r2:
            return None
        thc = math.sqrt(r2 - d2)
        return max(0.01, tca - thc)

    def check_hit(
        self,
        yaw_deg: float,
        pitch_deg: float,
        targets: List[Target3D],
        pillars: List[Tuple[float, float, float, float]],
        spread_dyaw_deg: float = 0.0,
        spread_dpitch_deg: float = 0.0,
    ) -> Tuple[Optional[Target3D], bool]:
        """Ray-cast from crosshair (plus dynamic bloom offset); returns (hit_target, is_headshot)."""
        origin = self.CAM_POS
        direction = self.camera_forward(yaw_deg + spread_dyaw_deg, pitch_deg + spread_dpitch_deg)

        # Find nearest pillar obstruction if any
        nearest_wall = 1e6
        for px, pz, hw, ph in pillars:
            d = self._ray_aabb_distance(
                origin,
                direction,
                (px - hw, 0.0, pz - 0.55),
                (px + hw, ph, pz + 0.55),
            )
            if d is not None and d < nearest_wall:
                nearest_wall = d

        best_target: Optional[Target3D] = None
        best_dist = nearest_wall
        best_hs = False

        for t in targets:
            # Check head sphere
            dh = self._ray_sphere_distance(origin, direction, (t.x, t.y, t.z), t.head_radius)
            if dh is not None and dh < best_dist:
                best_dist = dh
                best_target = t
                best_hs = True
            # Check torso sphere below head if body exists
            if t.body_radius > 0.0:
                torso_y = t.y - t.head_radius - t.body_radius * 0.95
                db = self._ray_sphere_distance(origin, direction, (t.x, torso_y, t.z), t.body_radius)
                if db is not None and db < best_dist:
                    best_dist = db
                    best_target = t
                    best_hs = False

        return best_target, best_hs

    def trigger_shot_fx(self, hit: bool, is_headshot: bool) -> None:
        cx, cy = self.width * 0.5, self.height * 0.5
        # Subtle bottom-right weapon tracer toward center
        self.tracers.append(
            TracerEffect(
                start_px=(self.width * 0.63, self.height * 0.88),
                end_px=(cx, cy),
                color=(255, 215, 90) if hit else (135, 165, 200),
                ttl=0.075,
            )
        )
        if hit:
            self.hitmarker_ttl = 0.14
            self.hitmarker_headshot = is_headshot
            self.feedbacks.append(
                FloatingFeedback(
                    text="HEADSHOT" if is_headshot else "HIT",
                    color=(255, 92, 118) if is_headshot else (90, 235, 175),
                    ttl=0.45,
                    max_ttl=0.45,
                )
            )

    def update_fx(self, dt: float) -> None:
        if self.hitmarker_ttl > 0.0:
            self.hitmarker_ttl = max(0.0, self.hitmarker_ttl - dt)
        self.tracers = [tr for tr in self.tracers if tr.ttl - dt > 0.0]
        for tr in self.tracers:
            tr.ttl -= dt
        new_fb: List[FloatingFeedback] = []
        for fb in self.feedbacks:
            fb.ttl -= dt
            if fb.ttl > 0.0:
                fb.y_offset -= 38.0 * dt
                new_fb.append(fb)
        self.feedbacks = new_fb

    def _draw_line_3d(
        self,
        surface: pygame.Surface,
        p1: Tuple[float, float, float],
        p2: Tuple[float, float, float],
        yaw_deg: float,
        pitch_deg: float,
        color: Tuple[int, int, int],
        width: int = 1,
    ) -> None:
        # Subdivide lines that cross near plane cleanly
        proj1 = self.project_point(p1[0], p1[1], p1[2], yaw_deg, pitch_deg)
        proj2 = self.project_point(p2[0], p2[1], p2[2], yaw_deg, pitch_deg)
        if proj1 is None or proj2 is None:
            return
        if (
            max(abs(proj1[0]), abs(proj2[0])) > self.width * 3.0
            or max(abs(proj1[1]), abs(proj2[1])) > self.height * 3.0
        ):
            return
        pygame.draw.line(surface, color, (proj1[0], proj1[1]), (proj2[0], proj2[1]), width)

    def _draw_pillar(
        self,
        surface: pygame.Surface,
        px: float,
        pz: float,
        hw: float,
        ph: float,
        yaw_deg: float,
        pitch_deg: float,
    ) -> None:
        z_front = pz - 0.55
        z_back = pz + 0.55
        corners = [
            (px - hw, 0.0, z_front),
            (px + hw, 0.0, z_front),
            (px + hw, ph, z_front),
            (px - hw, ph, z_front),
        ]
        proj = [self.project_point(c[0], c[1], c[2], yaw_deg, pitch_deg) for c in corners]
        if any(p is None for p in proj):
            return
        pts = [(p[0], p[1]) for p in proj if p is not None]
        pygame.draw.polygon(surface, (42, 50, 66), pts)
        pygame.draw.polygon(surface, (76, 90, 118), pts, 2)
        # Subtle head-height stripe on pillar for angle reference
        self._draw_line_3d(
            surface,
            (px - hw, 1.65, z_front - 0.01),
            (px + hw, 1.65, z_front - 0.01),
            yaw_deg,
            pitch_deg,
            (92, 130, 168),
            2,
        )
        # Draw side edge depth hint
        side_x = px + hw if px < 0 else px - hw
        side_corners = [
            (side_x, 0.0, z_front),
            (side_x, 0.0, z_back),
            (side_x, ph, z_back),
            (side_x, ph, z_front),
        ]
        sproj = [self.project_point(c[0], c[1], c[2], yaw_deg, pitch_deg) for c in side_corners]
        if all(p is not None for p in sproj):
            spts = [(p[0], p[1]) for p in sproj if p is not None]
            pygame.draw.polygon(surface, (30, 36, 48), spts)
            pygame.draw.polygon(surface, (62, 74, 98), spts, 1)

    def _draw_target(
        self,
        surface: pygame.Surface,
        t: Target3D,
        yaw_deg: float,
        pitch_deg: float,
        is_primary: bool,
    ) -> None:
        # Draw torso first if present
        if t.body_radius > 0.0:
            torso_y = t.y - t.head_radius - t.body_radius * 0.95
            bp = self.project_point(t.x, torso_y, t.z, yaw_deg, pitch_deg)
            if bp is not None:
                bx, by, bz = bp
                br = max(4, int(self.focal * t.body_radius / bz))
                pygame.draw.circle(surface, (38, 92, 128), (int(bx), int(by)), br)
                pygame.draw.circle(surface, (82, 170, 215), (int(bx), int(by)), br, 2)

        hp = self.project_point(t.x, t.y, t.z, yaw_deg, pitch_deg)
        if hp is None:
            return
        hx, hy, hz = hp
        hr = max(3, int(self.focal * t.head_radius / hz))

        # Depth-based brightness + hit flash
        depth_shade = max(0.7, min(1.0, 1.15 - hz / 45.0))
        if t.hit_flash > 0.0:
            base_col = (255, 235, 130)
            rim_col = (255, 255, 220)
        else:
            base_col = (
                int(255 * depth_shade),
                int(86 * depth_shade),
                int(108 * depth_shade),
            ) if is_primary else (
                int(64 * depth_shade),
                int(208 * depth_shade),
                int(228 * depth_shade),
            )
            rim_col = (255, 195, 205) if is_primary else (180, 245, 255)

        pygame.draw.circle(surface, base_col, (int(hx), int(hy)), hr)
        # Specular highlight
        if hr >= 5:
            spec_r = max(2, hr // 3)
            pygame.draw.circle(
                surface,
                (255, 240, 240),
                (int(hx - hr * 0.28), int(hy - hr * 0.28)),
                spec_r,
            )
        pygame.draw.circle(surface, rim_col, (int(hx), int(hy)), hr, max(1, min(2, hr // 5)))

        # Miniature HP bar above target for multi-hit weapons (AR / SMG)
        if t.max_hp > 100.0 or t.hp < t.max_hp:
            bw = max(34, hr * 2 + 10)
            bh = 5
            bx = int(hx - bw // 2)
            by = int(hy - hr - 12)
            ratio = max(0.0, min(1.0, t.hp / max(1.0, t.max_hp)))
            pygame.draw.rect(surface, (18, 22, 30), (bx - 1, by - 1, bw + 2, bh + 2))
            bar_col = (0, 235, 170) if ratio > 0.45 else (255, 185, 70)
            pygame.draw.rect(surface, bar_col, (bx, by, int(bw * ratio), bh))

    def draw_crosshair(
        self,
        surface: pygame.Surface,
        cfg: CrosshairConfig,
        dynamic_spread_px: float = 0.0,
    ) -> None:
        cx = self.width // 2
        cy = self.height // 2
        g = cfg.gap + int(round(dynamic_spread_px))
        ln = cfg.length
        th = cfg.thickness

        arms = [
            (cx - g - ln, cy - th // 2, ln, th),
            (cx + g + 1, cy - th // 2, ln, th),
            (cx - th // 2, cy - g - ln, th, ln),
            (cx - th // 2, cy + g + 1, th, ln),
        ]
        if cfg.outline:
            for x, y, w, h in arms:
                pygame.draw.rect(surface, (10, 12, 16), (x - 1, y - 1, w + 2, h + 2))
        for x, y, w, h in arms:
            pygame.draw.rect(surface, cfg.color, (x, y, w, h))

        if cfg.center_dot:
            dot_r = max(1, th // 2 + 1)
            if cfg.outline:
                pygame.draw.circle(surface, (10, 12, 16), (cx, cy), dot_r + 1)
            pygame.draw.circle(surface, cfg.color, (cx, cy), dot_r)

        # Hitmarker X
        if self.hitmarker_ttl > 0.0:
            col = (255, 72, 100) if self.hitmarker_headshot else (235, 245, 255)
            d1, d2 = 6, 13
            for sx in (-1, 1):
                for sy in (-1, 1):
                    pygame.draw.line(
                        surface,
                        col,
                        (cx + sx * d1, cy + sy * d1),
                        (cx + sx * d2, cy + sy * d2),
                        2,
                    )

    def render(
        self,
        surface: pygame.Surface,
        yaw_deg: float,
        pitch_deg: float,
        targets: List[Target3D],
        pillars: List[Tuple[float, float, float, float]],
        primary_target_id: Optional[int],
        crosshair: CrosshairConfig,
        font: pygame.font.Font,
        dynamic_spread_px: float = 0.0,
    ) -> None:
        """Render the 3D tactical shooting range, targets, tracers, and crosshair."""
        # Background sky/arena gradient
        surface.fill((16, 20, 29))
        horizon_proj = self.project_point(0.0, 1.65, 40.0, yaw_deg, pitch_deg)
        horizon_y = int(horizon_proj[1]) if horizon_proj else self.height // 2
        horizon_y = max(-self.height, min(self.height * 2, horizon_y))
        if horizon_y > 0:
            pygame.draw.rect(surface, (20, 26, 38), (0, 0, self.width, min(self.height, horizon_y)))
        if horizon_y < self.height:
            floor_top = max(0, horizon_y)
            pygame.draw.rect(
                surface, (14, 18, 26), (0, floor_top, self.width, self.height - floor_top)
            )

        # Floor grid lines (X from -14 to +14, Z from 3 to 28)
        for gx in range(-14, 15, 2):
            col = (34, 46, 66) if gx == 0 else (25, 33, 47)
            self._draw_line_3d(surface, (gx, 0.0, 3.0), (gx, 0.0, 28.0), yaw_deg, pitch_deg, col, 1)
        for gz in range(4, 29, 2):
            col = (40, 56, 80) if gz in (10, 16, 22) else (25, 33, 47)
            self._draw_line_3d(surface, (-14.0, 0.0, gz), (14.0, 0.0, gz), yaw_deg, pitch_deg, col, 1)

        # Back wall & subtle head-level alignment line at Z=25
        self._draw_line_3d(surface, (-14.0, 0.0, 25.0), (14.0, 0.0, 25.0), yaw_deg, pitch_deg, (48, 64, 92), 2)
        self._draw_line_3d(surface, (-14.0, 1.65, 25.0), (14.0, 1.65, 25.0), yaw_deg, pitch_deg, (45, 78, 96), 1)
        self._draw_line_3d(surface, (-14.0, 4.2, 25.0), (14.0, 4.2, 25.0), yaw_deg, pitch_deg, (36, 48, 68), 1)

        # Side boundary rails for spatial orientation
        for sx in (-12.0, 12.0):
            self._draw_line_3d(surface, (sx, 1.65, 3.0), (sx, 1.65, 25.0), yaw_deg, pitch_deg, (34, 48, 68), 1)
            for gz in (8.0, 14.0, 20.0, 25.0):
                self._draw_line_3d(surface, (sx, 0.0, gz), (sx, 4.2, gz), yaw_deg, pitch_deg, (32, 42, 60), 1)

        # Depth-sort pillars and targets far-to-near so occlusion is accurate
        draw_items: List[Tuple[float, str, object]] = []
        for pil in pillars:
            draw_items.append((pil[1] - 0.55, "pillar", pil))
        for t in targets:
            draw_items.append((t.z, "target", t))
        draw_items.sort(key=lambda item: item[0], reverse=True)

        for _, kind, obj in draw_items:
            if kind == "pillar":
                px, pz, hw, ph = obj  # type: ignore[misc]
                self._draw_pillar(surface, px, pz, hw, ph, yaw_deg, pitch_deg)
            else:
                t_obj: Target3D = obj  # type: ignore[assignment]
                self._draw_target(
                    surface,
                    t_obj,
                    yaw_deg,
                    pitch_deg,
                    is_primary=(t_obj.id == primary_target_id),
                )

        # Bullet tracers
        for tr in self.tracers:
            pygame.draw.line(surface, tr.color, tr.start_px, tr.end_px, 2)

        # Crosshair & hitmarker
        self.draw_crosshair(surface, crosshair, dynamic_spread_px=dynamic_spread_px)

        # Floating hit feedback
        cx, cy = self.width // 2, self.height // 2
        for fb in self.feedbacks:
            lbl = font.render(fb.text, True, fb.color)
            surface.blit(lbl, (cx - lbl.get_width() // 2, int(cy - 34 + fb.y_offset)))
