"""Weapon physics, recoil, dynamic bloom, ammo/reload, and difficulty presets."""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Tuple


@dataclass(frozen=True)
class DifficultySpec:
    id: str
    name: str
    description: str
    target_scale: float
    speed_scale: float
    recoil_scale: float
    bloom_scale: float
    enable_ammo: bool
    default_mechanics: str  # "pure" | "bloom" | "recoil" | "full"


DIFFICULTIES: dict[str, DifficultySpec] = {
    "easy": DifficultySpec(
        id="easy",
        name="Principiante",
        description="Objetivos cómodos, sin recoil ni bloom, munición infinita. Anti-spam activo.",
        target_scale=1.18,
        speed_scale=0.82,
        recoil_scale=0.0,
        bloom_scale=0.0,
        enable_ammo=False,
        default_mechanics="pure",
    ),
    "medium": DifficultySpec(
        id="medium",
        name="Intermedio",
        description="Tamaño estándar, cargador real con recarga [R], recoil y bloom moderados.",
        target_scale=1.0,
        speed_scale=1.0,
        recoil_scale=0.75,
        bloom_scale=0.75,
        enable_ammo=True,
        default_mechanics="full",
    ),
    "hard": DifficultySpec(
        id="hard",
        name="Difícil (Pro)",
        description="Objetivos chicos y rápidos, recoil y dispersión completos, recarga exigente.",
        target_scale=0.84,
        speed_scale=1.22,
        recoil_scale=1.05,
        bloom_scale=1.05,
        enable_ammo=True,
        default_mechanics="full",
    ),
}


@dataclass(frozen=True)
class MechanicsSpec:
    id: str
    name: str
    use_recoil: bool
    use_bloom: bool
    use_ammo: bool
    description: str


MECHANICS_MODES: dict[str, MechanicsSpec] = {
    "pure": MechanicsSpec(
        id="pure",
        name="Puro (Sin Recoil/Bloom)",
        use_recoil=False,
        use_bloom=False,
        use_ammo=False,
        description="Solo cadencia anti-spam y puntería pura de mano.",
    ),
    "bloom": MechanicsSpec(
        id="bloom",
        name="Solo Bloom (Ráfagas)",
        use_recoil=False,
        use_bloom=True,
        use_ammo=True,
        description="First-shot accuracy + dispersión creciente si spameas.",
    ),
    "recoil": MechanicsSpec(
        id="recoil",
        name="Solo Recoil (Spray)",
        use_recoil=True,
        use_bloom=False,
        use_ammo=True,
        description="Retroceso vertical/horizontal sin dispersión aleatoria.",
    ),
    "full": MechanicsSpec(
        id="full",
        name="Completo (Recoil+Bloom)",
        use_recoil=True,
        use_bloom=True,
        use_ammo=True,
        description="Simulación real completa: recoil, dispersión y munición.",
    ),
}


@dataclass(frozen=True)
class WeaponSpec:
    id: str
    name: str
    fire_mode: str  # "none" | "semi" | "auto"
    fire_interval_s: float  # minimum seconds between shots
    mag_size: int
    reload_time_s: float
    damage_body: float
    damage_head: float
    target_hp: float
    recoil_pitch_deg: float
    recoil_yaw_deg: float
    recoil_recovery_rate: float  # deg/s
    base_bloom_deg: float
    bloom_per_shot_deg: float
    max_bloom_deg: float
    bloom_recovery_s: float
    ads_bloom_mult: float


WEAPONS: dict[str, WeaponSpec] = {
    "none": WeaponSpec(
        id="none",
        name="Seguimiento Puro (Sin arma)",
        fire_mode="none",
        fire_interval_s=0.0,
        mag_size=0,
        reload_time_s=0.0,
        damage_body=0.0,
        damage_head=0.0,
        target_hp=100.0,
        recoil_pitch_deg=0.0,
        recoil_yaw_deg=0.0,
        recoil_recovery_rate=0.0,
        base_bloom_deg=0.0,
        bloom_per_shot_deg=0.0,
        max_bloom_deg=0.0,
        bloom_recovery_s=0.1,
        ads_bloom_mult=1.0,
    ),
    "pistol": WeaponSpec(
        id="pistol",
        name="Pistola Táctica (Semi)",
        fire_mode="semi",
        fire_interval_s=0.21,
        mag_size=12,
        reload_time_s=1.35,
        damage_body=55.0,
        damage_head=120.0,
        target_hp=100.0,
        recoil_pitch_deg=0.85,
        recoil_yaw_deg=0.18,
        recoil_recovery_rate=7.5,
        base_bloom_deg=0.0,  # 100% first-shot accuracy
        bloom_per_shot_deg=0.32,
        max_bloom_deg=1.6,
        bloom_recovery_s=0.28,
        ads_bloom_mult=0.45,
    ),
    "shotgun": WeaponSpec(
        id="shotgun",
        name="Escopeta Pump (Semi)",
        fire_mode="semi",
        fire_interval_s=0.78,
        mag_size=5,
        reload_time_s=1.7,
        damage_body=85.0,
        damage_head=150.0,
        target_hp=100.0,
        recoil_pitch_deg=2.2,
        recoil_yaw_deg=0.35,
        recoil_recovery_rate=6.5,
        base_bloom_deg=0.0,
        bloom_per_shot_deg=0.55,
        max_bloom_deg=1.8,
        bloom_recovery_s=0.65,
        ads_bloom_mult=0.60,
    ),
    "ar": WeaponSpec(
        id="ar",
        name="Fusil AR (Auto)",
        fire_mode="auto",
        fire_interval_s=0.115,
        mag_size=25,
        reload_time_s=1.65,
        damage_body=34.0,
        damage_head=58.0,
        target_hp=120.0,
        recoil_pitch_deg=0.62,
        recoil_yaw_deg=0.22,
        recoil_recovery_rate=6.8,
        base_bloom_deg=0.0,  # first shot exact
        bloom_per_shot_deg=0.24,
        max_bloom_deg=2.2,
        bloom_recovery_s=0.26,
        ads_bloom_mult=0.38,
    ),
    "smg": WeaponSpec(
        id="smg",
        name="Subfusil SMG (Auto)",
        fire_mode="auto",
        fire_interval_s=0.078,
        mag_size=32,
        reload_time_s=1.45,
        damage_body=22.0,
        damage_head=36.0,
        target_hp=120.0,
        recoil_pitch_deg=0.44,
        recoil_yaw_deg=0.26,
        recoil_recovery_rate=7.2,
        base_bloom_deg=0.08,
        bloom_per_shot_deg=0.18,
        max_bloom_deg=2.4,
        bloom_recovery_s=0.22,
        ads_bloom_mult=0.48,
    ),
    "sniper": WeaponSpec(
        id="sniper",
        name="Francotirador (Scope)",
        fire_mode="semi",
        fire_interval_s=1.05,
        mag_size=4,
        reload_time_s=1.95,
        damage_body=110.0,
        damage_head=250.0,
        target_hp=100.0,
        recoil_pitch_deg=2.6,
        recoil_yaw_deg=0.25,
        recoil_recovery_rate=5.0,
        base_bloom_deg=0.0,
        bloom_per_shot_deg=0.45,
        max_bloom_deg=1.4,
        bloom_recovery_s=0.85,
        ads_bloom_mult=0.25,
    ),
}


class WeaponState:
    """Mutable runtime state for ammo, cadence, recoil kick/recovery, and dynamic bloom."""

    def __init__(
        self,
        weapon_id: str,
        difficulty_id: str = "medium",
        mechanics_id: str = "full",
        seed: int | None = None,
    ) -> None:
        self.spec = WEAPONS.get(weapon_id, WEAPONS["pistol"])
        self.diff = DIFFICULTIES.get(difficulty_id, DIFFICULTIES["medium"])
        self.mech = MECHANICS_MODES.get(mechanics_id, MECHANICS_MODES["full"])
        self.rng = random.Random(seed)

        self.use_ammo = self.mech.use_ammo and self.diff.enable_ammo and self.spec.mag_size > 0
        self.use_recoil = self.mech.use_recoil and self.diff.recoil_scale > 0.0
        self.use_bloom = self.mech.use_bloom and self.diff.bloom_scale > 0.0

        self.ammo: int = self.spec.mag_size if self.use_ammo else 999
        self.reloading_left: float = 0.0
        self.fire_cooldown: float = 0.0
        self.time_since_shot: float = 10.0
        self.current_bloom_deg: float = 0.0
        self.recoil_pitch_accum: float = 0.0
        self.recoil_yaw_accum: float = 0.0
        self.shots_in_burst: int = 0
        self.semi_released: bool = True
        self.spam_blocks: int = 0

    @property
    def is_reloading(self) -> bool:
        return self.reloading_left > 0.0

    def start_reload(self) -> None:
        if not self.use_ammo or self.is_reloading:
            return
        if self.ammo < self.spec.mag_size:
            self.reloading_left = self.spec.reload_time_s
            self.shots_in_burst = 0

    def update(self, dt: float, lmb_held: bool) -> Tuple[float, float]:
        """
        Advance timers, bloom recovery, and recoil recovery.
        Returns (pitch_recovery_delta_deg, yaw_recovery_delta_deg) to smoothly settle camera.
        """
        if not lmb_held:
            self.semi_released = True

        self.fire_cooldown = max(0.0, self.fire_cooldown - dt)
        self.time_since_shot += dt

        if self.reloading_left > 0.0:
            self.reloading_left = max(0.0, self.reloading_left - dt)
            if self.reloading_left == 0.0:
                self.ammo = self.spec.mag_size

        # Reset burst & bloom after waiting recovery window (First-Shot Accuracy)
        if self.time_since_shot >= self.spec.bloom_recovery_s:
            self.shots_in_burst = 0
            self.current_bloom_deg = max(0.0, self.current_bloom_deg - dt * 12.0)

        # Gentle recoil recovery when player stops firing
        dp_rec = 0.0
        dy_rec = 0.0
        if self.time_since_shot > max(0.09, self.spec.fire_interval_s * 1.1):
            rate = self.spec.recoil_recovery_rate * dt
            if self.recoil_pitch_accum > 0.0:
                dp_rec = min(self.recoil_pitch_accum, rate)
                self.recoil_pitch_accum -= dp_rec
            if abs(self.recoil_yaw_accum) > 1e-4:
                step_y = min(abs(self.recoil_yaw_accum), rate * 0.5)
                dy_rec = step_y if self.recoil_yaw_accum > 0 else -step_y
                self.recoil_yaw_accum -= dy_rec

        return -dp_rec, -dy_rec

    def try_fire(self, is_ads: bool = False) -> Tuple[bool, float, float, float, float]:
        """
        Attempt to fire one shot (respecting fire_mode, fire_interval_s cooldown, and ammo).
        Returns (fired, spread_dyaw_deg, spread_dpitch_deg, kick_pitch_deg, kick_yaw_deg).
        """
        if self.spec.fire_mode == "none":
            return False, 0.0, 0.0, 0.0, 0.0

        if self.spec.fire_mode == "semi" and not self.semi_released:
            return False, 0.0, 0.0, 0.0, 0.0

        if self.is_reloading:
            self.spam_blocks += 1
            return False, 0.0, 0.0, 0.0, 0.0

        if self.fire_cooldown > 0.0:
            self.spam_blocks += 1
            return False, 0.0, 0.0, 0.0, 0.0

        if self.use_ammo and self.ammo <= 0:
            self.start_reload()
            return False, 0.0, 0.0, 0.0, 0.0

        # Valid shot fired
        if self.spec.fire_mode == "semi":
            self.semi_released = False

        self.fire_cooldown = self.spec.fire_interval_s
        self.time_since_shot = 0.0
        self.shots_in_burst += 1

        if self.use_ammo:
            self.ammo -= 1
            if self.ammo == 0:
                self.start_reload()

        # Compute spread from current bloom BEFORE incrementing bloom (first shot = base_bloom)
        spread_dyaw = 0.0
        spread_dpitch = 0.0
        if self.use_bloom:
            ads_m = self.spec.ads_bloom_mult if is_ads else 1.0
            eff_bloom = (
                (self.spec.base_bloom_deg + self.current_bloom_deg)
                * self.diff.bloom_scale
                * ads_m
            )
            if eff_bloom > 1e-4:
                spread_dyaw = self.rng.gauss(0.0, eff_bloom * 0.48)
                spread_dpitch = self.rng.gauss(0.0, eff_bloom * 0.48)
            self.current_bloom_deg = min(
                self.spec.max_bloom_deg,
                self.current_bloom_deg + self.spec.bloom_per_shot_deg,
            )

        # Compute recoil kick
        kick_pitch = 0.0
        kick_yaw = 0.0
        if self.use_recoil:
            scale = self.diff.recoil_scale * (0.72 if is_ads else 1.0)
            kick_pitch = self.spec.recoil_pitch_deg * scale
            # Slight alternating horizontal drift
            drift_sign = 1.0 if (self.shots_in_burst % 3 != 0) else -1.0
            kick_yaw = self.rng.uniform(0.3, 1.0) * self.spec.recoil_yaw_deg * scale * drift_sign
            self.recoil_pitch_accum += kick_pitch
            self.recoil_yaw_accum += kick_yaw

        return True, spread_dyaw, spread_dpitch, kick_pitch, kick_yaw

    def visual_bloom_deg(self, is_ads: bool = False) -> float:
        """Current effective bloom angle in degrees for dynamic crosshair expansion."""
        if not self.use_bloom:
            return 0.0
        ads_m = self.spec.ads_bloom_mult if is_ads else 1.0
        return (self.spec.base_bloom_deg + self.current_bloom_deg) * self.diff.bloom_scale * ads_m
