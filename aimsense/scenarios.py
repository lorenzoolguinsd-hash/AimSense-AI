"""Multi-game FPS training scenarios with pure tracking, gunplay tracking, and difficulty scaling."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class ScenarioSpec:
    id: str
    name: str
    subtitle: str
    description: str
    default_duration_s: float
    calibration_duration_s: float
    max_active_targets: int
    is_tracking: bool
    has_cover_pillars: bool
    is_continuous_track: bool = False
    recommended_for: str = "all"  # "all" | "tactical" | "tracking_br"
    aim_style: str = "hipfire"  # "hipfire" | "ads" | "scope"
    default_weapon: str = "pistol"
    allowed_weapons: Tuple[str, ...] = ("pistol", "ar", "smg")


SCENARIOS: dict[str, ScenarioSpec] = {
    "micro_flick": ScenarioSpec(
        id="micro_flick",
        name="Micro-Flick (Sixshot)",
        subtitle="Microajustes y confirmación 1-tap",
        description="Objetivos pequeños a altura de cabeza. Entrena precisión al primer tiro sin spamear clic.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=4,
        is_tracking=False,
        has_cover_pillars=False,
        recommended_for="tactical",
        default_weapon="pistol",
        allowed_weapons=("pistol", "ar"),
    ),
    "wide_flick": ScenarioSpec(
        id="wide_flick",
        name="Wide Flick & Giros",
        subtitle="Flicks amplios y ráfagas",
        description="Objetivos alternados en ángulos amplios (±34°). Evalúa overshoot, undershoot y giros rápidos.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=3,
        is_tracking=False,
        has_cover_pillars=False,
        recommended_for="all",
        default_weapon="pistol",
        allowed_weapons=("pistol", "ar", "smg"),
    ),
    "angle_hold": ScenarioSpec(
        id="angle_hold",
        name="Angle Hold (Peeks)",
        subtitle="Reflejos desde cobertura",
        description="Un objetivo aparece asomándose desde pilares a altura de cabeza. Mide reacción y primer tiro.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=1,
        is_tracking=False,
        has_cover_pillars=True,
        recommended_for="tactical",
        default_weapon="pistol",
        allowed_weapons=("pistol", "ar", "sniper"),
    ),
    "strafe_peek": ScenarioSpec(
        id="strafe_peek",
        name="Strafe Peek & Click",
        subtitle="Contra-strafe y burst control",
        description="Objetivos con movimiento lateral impredecible. Entrena ráfagas cortas y confirmación en movimiento.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=1,
        is_tracking=True,
        has_cover_pillars=False,
        recommended_for="all",
        default_weapon="ar",
        allowed_weapons=("ar", "pistol", "smg"),
    ),
    "pure_track": ScenarioSpec(
        id="pure_track",
        name="Tracking Puro 3D",
        subtitle="Solo seguimiento (sin disparar)",
        description="Sigue con la mira las curvas 3D y planeos sin hacer clic. Mide fluidez y % puro en objetivo.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=1,
        is_tracking=True,
        has_cover_pillars=False,
        is_continuous_track=True,
        recommended_for="tracking_br",
        default_weapon="none",
        allowed_weapons=("none",),
    ),
    "shoot_track": ScenarioSpec(
        id="shoot_track",
        name="Tracking + Disparo",
        subtitle="AR / SMG con vida, recoil y bloom",
        description="Dispara en movimiento sobre un objetivo con HP controlando cadencia, recoil, dispersión y recarga.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=1,
        is_tracking=True,
        has_cover_pillars=False,
        is_continuous_track=False,
        recommended_for="tracking_br",
        aim_style="ads",
        default_weapon="ar",
        allowed_weapons=("ar", "smg", "pistol"),
    ),
    "close_box": ScenarioSpec(
        id="close_box",
        name="Box-Fight & Shotgun",
        subtitle="Corta distancia, saltos y eje Y",
        description="Objetivos cercanos (6–10m) que saltan y strafean. Entrena flicks verticales y cadencia de escopeta.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=2,
        is_tracking=True,
        has_cover_pillars=False,
        recommended_for="tracking_br",
        default_weapon="shotgun",
        allowed_weapons=("shotgun", "smg", "pistol"),
    ),
    "scope_precision": ScenarioSpec(
        id="scope_precision",
        name="Mira / Scope Lejana",
        subtitle="Francotirador / Mira lejana",
        description="Objetivos lejanos (28–38m) con zoom de mira. Entrena y calibra tu 'Sensibilidad de la mira (%)'.",
        default_duration_s=45.0,
        calibration_duration_s=18.0,
        max_active_targets=2,
        is_tracking=False,
        has_cover_pillars=False,
        recommended_for="tracking_br",
        aim_style="scope",
        default_weapon="sniper",
        allowed_weapons=("sniper", "ar"),
    ),
}


@dataclass
class Target3D:
    id: int
    x: float
    y: float  # center of head (eye level ~ 1.65m)
    z: float
    head_radius: float
    body_radius: float  # 0 if head-only sphere
    hp: float = 100.0
    max_hp: float = 100.0
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    strafe_min_x: float = -4.0
    strafe_max_x: float = 4.0
    strafe_timer: float = 0.0
    spawn_time: float = 0.0
    hit_flash: float = 0.0
    peek_start_x: float = 0.0
    peek_end_x: float = 0.0
    peek_progress: float = 1.0
    gravity: float = 0.0
    floor_y: float = 1.45
    glide_phase: float = 0.0
    glide_freq: float = 0.0


def target_angles_deg(
    target: Target3D, cam_pos: Tuple[float, float, float] = (0.0, 1.65, 0.0)
) -> Tuple[float, float, float]:
    """Return (yaw_deg, pitch_deg, angular_radius_deg) from camera to target head."""
    rx = target.x - cam_pos[0]
    ry = target.y - cam_pos[1]
    rz = target.z - cam_pos[2]
    horiz = math.hypot(rx, rz)
    dist = math.hypot(horiz, ry)
    yaw_deg = math.degrees(math.atan2(rx, rz))
    pitch_deg = math.degrees(math.atan2(ry, max(1e-5, horiz)))
    ang_rad = math.degrees(math.asin(min(1.0, target.head_radius / max(1e-4, dist))))
    return yaw_deg, pitch_deg, ang_rad


class ScenarioDirector:
    """Spawns and updates 3D targets with difficulty-based size/speed scaling and target HP."""

    def __init__(
        self,
        scenario_id: str,
        seed: Optional[int] = None,
        target_scale: float = 1.0,
        speed_scale: float = 1.0,
        target_hp: float = 100.0,
    ) -> None:
        alias = "pure_track" if scenario_id == "smooth_track" else scenario_id
        self.spec = SCENARIOS.get(alias, SCENARIOS["micro_flick"])
        self.rng = random.Random(seed)
        self.target_scale = target_scale
        self.speed_scale = speed_scale
        self.target_hp = target_hp
        self.targets: List[Target3D] = []
        self._next_id = 1
        self._last_side = 1
        self._pending_respawn_delay = 0.0
        self.pillars: List[Tuple[float, float, float, float]] = (
            [(-2.2, 14.0, 0.75, 2.7), (2.2, 14.0, 0.75, 2.7)]
            if self.spec.has_cover_pillars
            else []
        )

    def initialize(self, now_s: float) -> None:
        self.targets.clear()
        for _ in range(self.spec.max_active_targets):
            self.targets.append(self._spawn_one(now_s))

    def _spawn_one(self, now_s: float) -> Target3D:
        tid = self._next_id
        self._next_id += 1
        sid = self.spec.id
        ts = self.target_scale
        ss = self.speed_scale
        hp = self.target_hp

        if sid == "micro_flick":
            for _ in range(25):
                z = self.rng.uniform(14.0, 21.0)
                yaw_rad = math.radians(self.rng.uniform(-13.0, 13.0))
                pitch_rad = math.radians(self.rng.uniform(-5.5, 5.5))
                x = z * math.tan(yaw_rad)
                y = 1.65 + z * math.tan(pitch_rad)
                if all(math.hypot(x - t.x, y - t.y) > 0.72 for t in self.targets):
                    break
            return Target3D(
                id=tid, x=x, y=y, z=z, head_radius=0.14 * ts, body_radius=0.0, hp=hp, max_hp=hp, spawn_time=now_s
            )

        if sid == "wide_flick":
            self._last_side *= -1
            z = self.rng.uniform(11.5, 18.0)
            yaw_deg = self._last_side * self.rng.uniform(12.0, 34.0)
            if self.rng.random() < 0.22:
                yaw_deg = self.rng.uniform(-8.0, 8.0)
            pitch_deg = self.rng.uniform(-5.0, 8.0)
            x = z * math.tan(math.radians(yaw_deg))
            y = 1.65 + z * math.tan(math.radians(pitch_deg))
            return Target3D(
                id=tid, x=x, y=y, z=z, head_radius=0.19 * ts, body_radius=0.25 * ts, hp=hp, max_hp=hp, spawn_time=now_s
            )

        if sid == "angle_hold":
            side = self.rng.choice([-1, 1])
            pillar_x = -2.2 if side < 0 else 2.2
            dir_out = 1 if side < 0 else -1
            if self.rng.random() < 0.45:
                dir_out *= -1
            start_x = pillar_x + dir_out * 0.2
            end_x = pillar_x + dir_out * self.rng.uniform(1.15, 1.85)
            return Target3D(
                id=tid,
                x=start_x,
                y=1.65 + self.rng.uniform(-0.08, 0.12),
                z=14.6,
                head_radius=0.16 * ts,
                body_radius=0.23 * ts,
                hp=hp,
                max_hp=hp,
                peek_start_x=start_x,
                peek_end_x=end_x,
                peek_progress=0.0,
                spawn_time=now_s,
            )

        if sid in ("pure_track", "shoot_track"):
            return Target3D(
                id=tid,
                x=self.rng.uniform(-2.0, 2.0) if sid == "shoot_track" else 0.0,
                y=2.0,
                z=13.5,
                head_radius=0.23 * ts,
                body_radius=0.31 * ts,
                hp=hp,
                max_hp=hp,
                vx=self.rng.choice([-1, 1]) * 3.3 * ss,
                vy=0.55 * ss,
                strafe_min_x=-5.8,
                strafe_max_x=5.8,
                strafe_timer=self.rng.uniform(0.9, 1.8),
                glide_phase=self.rng.uniform(0.0, math.tau),
                glide_freq=1.50 * ss,
                spawn_time=now_s,
            )

        if sid == "close_box":
            z = self.rng.uniform(6.2, 10.2)
            yaw_deg = self.rng.uniform(-28.0, 28.0)
            x = z * math.tan(math.radians(yaw_deg))
            floor_y = self.rng.uniform(1.35, 1.65)
            return Target3D(
                id=tid,
                x=x,
                y=floor_y + self.rng.uniform(0.0, 0.8),
                z=z,
                head_radius=0.21 * ts,
                body_radius=0.29 * ts,
                hp=hp,
                max_hp=hp,
                vx=self.rng.choice([-1, 1]) * self.rng.uniform(2.8, 4.2) * ss,
                vy=self.rng.uniform(1.5, 4.2) * ss,
                gravity=11.0,
                floor_y=floor_y,
                strafe_min_x=-4.6,
                strafe_max_x=4.6,
                strafe_timer=self.rng.uniform(0.35, 0.85),
                spawn_time=now_s,
            )

        if sid == "scope_precision":
            for _ in range(20):
                z = self.rng.uniform(28.0, 38.0)
                yaw_rad = math.radians(self.rng.uniform(-9.0, 9.0))
                pitch_rad = math.radians(self.rng.uniform(-3.5, 4.0))
                x = z * math.tan(yaw_rad)
                y = 1.65 + z * math.tan(pitch_rad)
                if all(math.hypot(x - t.x, y - t.y) > 0.9 for t in self.targets):
                    break
            return Target3D(
                id=tid,
                x=x,
                y=y,
                z=z,
                head_radius=0.18 * ts,
                body_radius=0.25 * ts,
                hp=hp,
                max_hp=hp,
                vx=self.rng.choice([-1, 0, 1]) * self.rng.uniform(0.8, 1.8) * ss,
                strafe_min_x=-5.5,
                strafe_max_x=5.5,
                strafe_timer=self.rng.uniform(0.8, 1.5),
                spawn_time=now_s,
            )

        # strafe_peek
        z = self.rng.uniform(13.0, 17.5)
        x = self.rng.uniform(-2.8, 2.8)
        speed = self.rng.choice([-1, 1]) * self.rng.uniform(2.6, 4.0) * ss
        return Target3D(
            id=tid,
            x=x,
            y=1.65 + self.rng.uniform(-0.12, 0.12),
            z=z,
            head_radius=0.18 * ts,
            body_radius=0.24 * ts,
            hp=hp,
            max_hp=hp,
            vx=speed,
            strafe_min_x=-4.4,
            strafe_max_x=4.4,
            strafe_timer=self.rng.uniform(0.35, 0.95),
            spawn_time=now_s,
        )

    def update(self, dt: float, now_s: float) -> Optional[Target3D]:
        newly_spawned: Optional[Target3D] = None

        if self._pending_respawn_delay > 0.0:
            self._pending_respawn_delay -= dt
            if self._pending_respawn_delay <= 0.0 and len(self.targets) < self.spec.max_active_targets:
                t = self._spawn_one(now_s)
                self.targets.append(t)
                newly_spawned = t

        for t in self.targets:
            if t.hit_flash > 0.0:
                t.hit_flash = max(0.0, t.hit_flash - dt)
            if t.peek_progress < 1.0:
                t.peek_progress = min(1.0, t.peek_progress + dt * 4.5 * self.speed_scale)
                ease = 1.0 - (1.0 - t.peek_progress) ** 3
                t.x = t.peek_start_x + (t.peek_end_x - t.peek_start_x) * ease

            if t.glide_freq > 0.0:
                t.glide_phase += dt * t.glide_freq
                t.y = 2.05 + 0.95 * math.sin(t.glide_phase)
                t.z = 13.5 + 2.2 * math.cos(t.glide_phase * 0.7)

            if t.gravity > 0.0:
                t.vy -= t.gravity * dt
                t.y += t.vy * dt
                if t.y <= t.floor_y:
                    t.y = t.floor_y
                    t.vy = self.rng.uniform(3.4, 5.2) * self.speed_scale if self.rng.random() < 0.72 else 0.0

            if abs(t.vx) > 1e-4:
                t.x += t.vx * dt
                t.strafe_timer -= dt
                if t.x <= t.strafe_min_x:
                    t.x = t.strafe_min_x
                    t.vx = abs(t.vx)
                    t.strafe_timer = self.rng.uniform(0.55, 1.2)
                elif t.x >= t.strafe_max_x:
                    t.x = t.strafe_max_x
                    t.vx = -abs(t.vx)
                    t.strafe_timer = self.rng.uniform(0.55, 1.2)
                elif t.strafe_timer <= 0.0:
                    t.vx = -t.vx * self.rng.uniform(0.88, 1.12)
                    max_v = 5.2 * self.speed_scale
                    t.vx = max(-max_v, min(max_v, t.vx))
                    t.strafe_timer = self.rng.uniform(0.45, 1.15)

        return newly_spawned

    def apply_damage(
        self, target_id: int, damage: float, now_s: float
    ) -> Tuple[bool, Optional[Target3D]]:
        """Apply weapon damage to target; returns (killed, replacement_target_if_any)."""
        for t in self.targets:
            if t.id == target_id:
                t.hp = max(0.0, t.hp - damage)
                t.hit_flash = 0.09
                if t.hp <= 0.0:
                    rep = self.on_target_hit(target_id, now_s)
                    return True, rep
                return False, None
        return False, None

    def on_target_hit(self, target_id: int, now_s: float) -> Optional[Target3D]:
        if self.spec.is_continuous_track:
            return None
        self.targets = [t for t in self.targets if t.id != target_id]
        if self.spec.id == "angle_hold":
            self._pending_respawn_delay = self.rng.uniform(0.22, 0.45)
            return None
        t = self._spawn_one(now_s)
        self.targets.append(t)
        return t

    def pick_primary_target(self, cam_yaw: float, cam_pitch: float) -> Optional[Target3D]:
        if not self.targets:
            return None
        if len(self.targets) == 1:
            return self.targets[0]

        def ang_dist(t: Target3D) -> float:
            ty, tp, _ = target_angles_deg(t)
            dy = (cam_yaw - ty + 180.0) % 360.0 - 180.0
            dp = cam_pitch - tp
            return math.hypot(dy, dp)

        return min(self.targets, key=ang_dist)
