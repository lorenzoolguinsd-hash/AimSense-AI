"""Biomechanical aim telemetry and round-level performance analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import List, Optional


def wrap_angle_deg(angle: float) -> float:
    """Wrap an angle in degrees to [-180, 180)."""
    return (angle + 180.0) % 360.0 - 180.0


@dataclass
class TargetSample:
    t: float
    err_yaw: float  # cam_yaw - target_yaw (deg)
    err_pitch: float  # cam_pitch - target_pitch (deg)
    dist_deg: float
    speed_deg_s: float


@dataclass
class ShotEvent:
    t: float
    hit: bool
    is_headshot: bool
    err_deg: float
    signed_past_center: float  # >0 means past target center along flick axis
    target_ang_rad: float


@dataclass
class EngagementRecord:
    target_id: int
    spawn_time: float
    initial_dist_deg: float
    target_ang_rad_deg: float
    hit: bool
    is_headshot: bool
    reaction_ms: Optional[float]
    ttk_ms: Optional[float]
    overshoot_deg: float
    undershoot_deg: float
    overshot: bool
    undershot: bool
    path_efficiency: float
    jitter_reversals: int
    shots_fired: int


@dataclass
class RoundMetrics:
    cm_per_360: float
    scenario_id: str
    duration_s: float
    targets_spawned: int
    targets_hit: int
    headshots: int
    shots_fired: int
    hits_landed: int
    accuracy_pct: float
    headshot_pct: float
    avg_reaction_ms: float
    avg_ttk_ms: float
    median_ttk_ms: float
    overshoot_rate: float  # 0..1
    undershoot_rate: float  # 0..1
    avg_overshoot_deg: float
    avg_undershoot_deg: float
    avg_path_efficiency: float  # 0..1
    jitter_index: float  # reversals per engagement
    avg_tracking_err_deg: float
    composite_score: float  # 0..100
    aim_mode: str = "hipfire"  # "hipfire" | "ads" | "scope"
    avg_err_x_deg: float = 0.0
    avg_err_y_deg: float = 0.0
    y_overshoot_rate: float = 0.0
    spam_attempts: int = 0
    engagements: List[EngagementRecord] = field(default_factory=list)


class TelemetryTracker:
    """Collects frame-by-frame crosshair and shot telemetry for a training round."""

    def __init__(
        self,
        cm_per_360: float,
        scenario_id: str,
        is_continuous_track: bool = False,
        aim_mode: str = "hipfire",
    ) -> None:
        self.cm_per_360 = cm_per_360
        self.scenario_id = scenario_id
        self.is_continuous_track = is_continuous_track
        self.aim_mode = aim_mode
        self._active_target_id: Optional[int] = None
        self._spawn_time: float = 0.0
        self._initial_err: tuple[float, float] = (0.0, 0.0)
        self._initial_dist: float = 0.0
        self._flick_axis: tuple[float, float] = (1.0, 0.0)
        self._target_ang_rad: float = 1.0
        self._samples: List[TargetSample] = []
        self._shots: List[ShotEvent] = []
        self._path_length: float = 0.0
        self._prev_cam: Optional[tuple[float, float]] = None
        self._prev_vel: Optional[tuple[float, float]] = None
        self._prev_target_yaw: Optional[float] = None
        self._jitter_reversals: int = 0
        self._reaction_ms: Optional[float] = None

        self.engagements: List[EngagementRecord] = []
        self.total_shots: int = 0
        self.total_hits: int = 0
        self.total_headshots: int = 0
        self.targets_spawned: int = 0
        self._tracking_errors: List[float] = []
        self._track_frames: int = 0
        self._track_hits: int = 0
        self._track_head_hits: int = 0
        self._overtrack_frames: int = 0
        self._undertrack_frames: int = 0
        self._err_x_samples: List[float] = []
        self._err_y_samples: List[float] = []
        self._y_overshoot_events: int = 0
        self._y_eval_events: int = 0
        self.spam_attempts: int = 0

    def record_spam_attempt(self) -> None:
        self.spam_attempts += 1

    def begin_engagement(
        self,
        target_id: int,
        now_s: float,
        cam_yaw: float,
        cam_pitch: float,
        target_yaw: float,
        target_pitch: float,
        target_ang_rad_deg: float,
    ) -> None:
        """Start tracking a new target engagement."""
        if self._active_target_id is not None:
            self._finalize_engagement(hit=False, is_headshot=False, hit_time=None)

        self._active_target_id = target_id
        self.targets_spawned += 1
        self._spawn_time = now_s
        ey = wrap_angle_deg(cam_yaw - target_yaw)
        ep = cam_pitch - target_pitch
        dist = math.hypot(ey, ep)
        self._initial_err = (ey, ep)
        self._initial_dist = dist
        if dist > 1e-4:
            # Flick vector points from initial crosshair toward target: (-ey, -ep)
            self._flick_axis = (-ey / dist, -ep / dist)
        else:
            self._flick_axis = (1.0, 0.0)
        self._target_ang_rad = max(0.15, target_ang_rad_deg)
        self._samples = []
        self._shots = []
        self._path_length = 0.0
        self._prev_cam = (cam_yaw, cam_pitch)
        self._prev_vel = None
        self._jitter_reversals = 0
        self._reaction_ms = None

    def record_frame(
        self,
        now_s: float,
        dt: float,
        cam_yaw: float,
        cam_pitch: float,
        target_yaw: float,
        target_pitch: float,
        is_tracking_mode: bool = False,
    ) -> None:
        """Record crosshair state relative to the current primary target."""
        if self._active_target_id is None or dt <= 0:
            return

        ey = wrap_angle_deg(cam_yaw - target_yaw)
        ep = cam_pitch - target_pitch
        dist = math.hypot(ey, ep)
        self._err_x_samples.append(abs(ey))
        self._err_y_samples.append(abs(ep))

        if is_tracking_mode:
            self._tracking_errors.append(dist)

        speed = 0.0
        if self._prev_cam is not None:
            dy = wrap_angle_deg(cam_yaw - self._prev_cam[0])
            dp = cam_pitch - self._prev_cam[1]
            step = math.hypot(dy, dp)
            self._path_length += step
            speed = step / dt

            vy = dy / dt
            vp = dp / dt

            if (
                self._reaction_ms is None
                and (now_s - self._spawn_time) > 0.03
                and (speed > 14.0 or abs(dist - self._initial_dist) > 0.4)
            ):
                self._reaction_ms = (now_s - self._spawn_time) * 1000.0

            # Detect micro-jitter directional reversals when close to target
            if dist <= max(3.2, self._target_ang_rad * 3.0) and speed > 4.0:
                if self._prev_vel is not None:
                    if (vy * self._prev_vel[0] < -25.0) or (vp * self._prev_vel[1] < -25.0):
                        self._jitter_reversals += 1
                self._prev_vel = (vy, vp)
            elif dist > max(4.0, self._target_ang_rad * 3.5):
                self._prev_vel = None

        self._prev_cam = (cam_yaw, cam_pitch)
        self._samples.append(
            TargetSample(
                t=now_s - self._spawn_time,
                err_yaw=ey,
                err_pitch=ep,
                dist_deg=dist,
                speed_deg_s=speed,
            )
        )

    def record_tracking_tick(
        self,
        on_target: bool,
        is_headshot: bool,
        cam_yaw: float,
        target_yaw: float,
    ) -> None:
        """Record one frame of continuous tracking accuracy and lead/lag bias."""
        self._track_frames += 1
        if on_target:
            self._track_hits += 1
            if is_headshot:
                self._track_head_hits += 1

        if self._prev_target_yaw is not None:
            dt_yaw = wrap_angle_deg(target_yaw - self._prev_target_yaw)
            ey = wrap_angle_deg(cam_yaw - target_yaw)
            if abs(dt_yaw) > 0.015:
                # Positive along_motion means crosshair is ahead of target (over-tracking)
                along_motion = ey * (1.0 if dt_yaw > 0 else -1.0)
                if along_motion > 0.85:
                    self._overtrack_frames += 1
                elif along_motion < -0.85:
                    self._undertrack_frames += 1
        self._prev_target_yaw = target_yaw

    def record_shot(
        self,
        now_s: float,
        cam_yaw: float,
        cam_pitch: float,
        target_yaw: float,
        target_pitch: float,
        hit: bool,
        is_headshot: bool,
        killed: bool = True,
    ) -> None:
        """Record a valid weapon shot; finalize engagement only when target is eliminated."""
        self.total_shots += 1
        if hit:
            self.total_hits += 1
            if is_headshot:
                self.total_headshots += 1

        if self._active_target_id is None:
            return

        ey = wrap_angle_deg(cam_yaw - target_yaw)
        ep = cam_pitch - target_pitch
        err_deg = math.hypot(ey, ep)
        signed_past = ey * self._flick_axis[0] + ep * self._flick_axis[1]

        self._shots.append(
            ShotEvent(
                t=now_s - self._spawn_time,
                hit=hit,
                is_headshot=is_headshot,
                err_deg=err_deg,
                signed_past_center=signed_past,
                target_ang_rad=self._target_ang_rad,
            )
        )

        if hit and killed:
            self._finalize_engagement(hit=True, is_headshot=is_headshot, hit_time=now_s)

    def _finalize_engagement(
        self, hit: bool, is_headshot: bool, hit_time: Optional[float]
    ) -> None:
        if self._active_target_id is None:
            return

        ux, uy = self._flick_axis
        rad = self._target_ang_rad

        # Analyze overshoot: did the crosshair travel significantly past the target center?
        max_past = 0.0
        for s in self._samples:
            past = s.err_yaw * ux + s.err_pitch * uy
            if past > max_past:
                max_past = past

        # Threshold past edge of inner core so normal centered stops don't count as overshoot
        overshoot_margin = max(0.35, rad * 0.45)
        overshoot_deg = max(0.0, max_past - overshoot_margin)
        overshot = overshoot_deg > 0.15 or any(
            (not sh.hit) and sh.signed_past_center > rad * 0.85 for sh in self._shots
        )

        # Analyze undershoot: missed shot short of target OR decelerated short after initial flick
        undershoot_deg = 0.0
        undershot = False

        for sh in self._shots:
            if not sh.hit and sh.signed_past_center < -rad * 0.85:
                short_by = abs(sh.signed_past_center) - rad * 0.85
                undershoot_deg = max(undershoot_deg, short_by)
                undershot = True

        # Also detect biomechanical "stop-short" undershoot before corrective micro-flick
        if not undershot and self._initial_dist > max(2.2, rad * 2.5) and len(self._samples) >= 5:
            peaked_fast = False
            for i in range(1, len(self._samples)):
                s = self._samples[i]
                if s.speed_deg_s > 28.0:
                    peaked_fast = True
                elif peaked_fast and s.speed_deg_s < 11.0:
                    past = s.err_yaw * ux + s.err_pitch * uy
                    if past < -max(0.45, rad * 0.9):
                        undershoot_deg = max(undershoot_deg, abs(past) - rad * 0.5)
                        undershot = True
                    break

        # Check vertical-axis overshoot separately when target had meaningful pitch delta
        init_ep = self._initial_err[1]
        if abs(init_ep) > max(1.0, rad * 1.5) and self._samples:
            self._y_eval_events += 1
            dir_y = -1.0 if init_ep > 0 else 1.0  # direction from start pitch toward target
            max_past_y = max(s.err_pitch * dir_y for s in self._samples)
            if max_past_y > max(0.35, rad * 0.5):
                self._y_overshoot_events += 1

        ttk_ms = (hit_time - self._spawn_time) * 1000.0 if (hit and hit_time is not None) else None
        if self._initial_dist > 0.5 and self._path_length > 1e-4:
            path_eff = min(1.0, self._initial_dist / self._path_length)
        else:
            path_eff = 1.0

        self.engagements.append(
            EngagementRecord(
                target_id=self._active_target_id,
                spawn_time=self._spawn_time,
                initial_dist_deg=self._initial_dist,
                target_ang_rad_deg=rad,
                hit=hit,
                is_headshot=is_headshot,
                reaction_ms=self._reaction_ms,
                ttk_ms=ttk_ms,
                overshoot_deg=overshoot_deg,
                undershoot_deg=undershoot_deg,
                overshot=overshot,
                undershot=undershot,
                path_efficiency=path_eff,
                jitter_reversals=self._jitter_reversals,
                shots_fired=len(self._shots),
            )
        )
        self._active_target_id = None

    def summarize(self, duration_s: float) -> RoundMetrics:
        """Finalize any open engagement and compute RoundMetrics + Composite Score."""
        if self.is_continuous_track:
            avg_track_err = (
                sum(self._tracking_errors) / len(self._tracking_errors)
                if self._tracking_errors
                else 8.0
            )
            acc = (self._track_hits / self._track_frames * 100.0) if self._track_frames > 0 else 0.0
            hs_pct = (
                (self._track_head_hits / self._track_hits * 100.0)
                if self._track_hits > 0
                else 0.0
            )
            overshoot_rate = (
                self._overtrack_frames / self._track_frames if self._track_frames > 0 else 0.0
            )
            undershoot_rate = (
                self._undertrack_frames / self._track_frames if self._track_frames > 0 else 0.0
            )
            jitter_idx = self._jitter_reversals / max(1.0, duration_s / 3.0)
            avg_eff = max(0.0, min(1.0, 1.0 - avg_track_err / 8.0))

            acc_part = min(1.0, acc / 88.0) * 52.0
            err_part = max(0.0, min(1.0, (5.5 - avg_track_err) / 4.8)) * 28.0
            smooth_part = (
                0.55 * max(0.0, 1.0 - (overshoot_rate + undershoot_rate) * 0.9)
                + 0.45 * max(0.0, 1.0 - jitter_idx / 4.5)
            ) * 20.0
            composite = round(max(0.0, min(100.0, acc_part + err_part + smooth_part)), 1)

            avg_err_x = sum(self._err_x_samples) / len(self._err_x_samples) if self._err_x_samples else 0.0
            avg_err_y = sum(self._err_y_samples) / len(self._err_y_samples) if self._err_y_samples else 0.0
            y_ov_rate = self._y_overshoot_events / self._y_eval_events if self._y_eval_events else 0.0

            return RoundMetrics(
                cm_per_360=self.cm_per_360,
                scenario_id=self.scenario_id,
                duration_s=duration_s,
                targets_spawned=self.targets_spawned,
                targets_hit=self._track_hits,
                headshots=self._track_head_hits,
                shots_fired=self._track_frames,
                hits_landed=self._track_hits,
                accuracy_pct=round(acc, 1),
                headshot_pct=round(hs_pct, 1),
                avg_reaction_ms=round(self._reaction_ms or 0.0, 1),
                avg_ttk_ms=round(avg_track_err * 100.0, 1),
                median_ttk_ms=round(avg_track_err * 100.0, 1),
                overshoot_rate=round(overshoot_rate, 3),
                undershoot_rate=round(undershoot_rate, 3),
                avg_overshoot_deg=round(avg_track_err if overshoot_rate > undershoot_rate else 0.0, 2),
                avg_undershoot_deg=round(avg_track_err if undershoot_rate >= overshoot_rate else 0.0, 2),
                avg_path_efficiency=round(avg_eff, 3),
                jitter_index=round(jitter_idx, 2),
                avg_tracking_err_deg=round(avg_track_err, 2),
                composite_score=composite,
                aim_mode=self.aim_mode,
                avg_err_x_deg=round(avg_err_x, 2),
                avg_err_y_deg=round(avg_err_y, 2),
                y_overshoot_rate=round(y_ov_rate, 3),
                engagements=list(self.engagements),
            )

        if self._active_target_id is not None:
            self._finalize_engagement(hit=False, is_headshot=False, hit_time=None)

        n_eng = len(self.engagements)
        hits_eng = [e for e in self.engagements if e.hit]
        ttks = sorted([e.ttk_ms for e in hits_eng if e.ttk_ms is not None])
        reactions = [e.reaction_ms for e in self.engagements if e.reaction_ms is not None]

        acc = (self.total_hits / self.total_shots * 100.0) if self.total_shots > 0 else 0.0
        hs_pct = (self.total_headshots / self.total_hits * 100.0) if self.total_hits > 0 else 0.0
        avg_react = sum(reactions) / len(reactions) if reactions else 0.0
        avg_ttk = sum(ttks) / len(ttks) if ttks else 950.0
        med_ttk = ttks[len(ttks) // 2] if ttks else 950.0

        overshoot_rate = sum(1 for e in self.engagements if e.overshot) / n_eng if n_eng else 0.0
        undershoot_rate = sum(1 for e in self.engagements if e.undershot) / n_eng if n_eng else 0.0
        avg_ov = sum(e.overshoot_deg for e in self.engagements) / n_eng if n_eng else 0.0
        avg_un = sum(e.undershoot_deg for e in self.engagements) / n_eng if n_eng else 0.0
        avg_eff = sum(e.path_efficiency for e in self.engagements) / n_eng if n_eng else 0.0
        jitter_idx = sum(e.jitter_reversals for e in self.engagements) / n_eng if n_eng else 0.0
        avg_track_err = (
            sum(self._tracking_errors) / len(self._tracking_errors)
            if self._tracking_errors
            else 0.0
        )

        # Compute Composite Tactical Aim Score (0..100)
        # Rewards: high accuracy, fast TTK, high path efficiency, headshot precision, low overshoot/jitter
        acc_component = min(1.0, acc / 95.0) * 34.0
        # TTK score: ~240ms = full marks, ~950ms = near zero
        ttk_norm = max(0.0, min(1.0, (980.0 - avg_ttk) / 740.0))
        speed_component = ttk_norm * 28.0
        # Control component: path efficiency + low jitter + balanced overshoot/undershoot
        control_raw = (
            0.45 * avg_eff
            + 0.30 * max(0.0, 1.0 - (overshoot_rate + undershoot_rate) * 0.75)
            + 0.25 * max(0.0, 1.0 - jitter_idx / 4.0)
        )
        control_component = max(0.0, min(1.0, control_raw)) * 26.0
        # Volume / engagement completion component
        kps = len(hits_eng) / max(1.0, duration_s)
        pace_component = min(1.0, kps / 2.2) * 12.0

        # Penalize excessive click spamming during fire-rate cooldown or reload
        spam_penalty = min(15.0, max(0, self.spam_attempts - 3) * 1.4)
        composite = round(
            max(0.0, min(100.0, acc_component + speed_component + control_component + pace_component - spam_penalty)),
            1,
        )

        avg_err_x = sum(self._err_x_samples) / len(self._err_x_samples) if self._err_x_samples else 0.0
        avg_err_y = sum(self._err_y_samples) / len(self._err_y_samples) if self._err_y_samples else 0.0
        y_ov_rate = self._y_overshoot_events / self._y_eval_events if self._y_eval_events else 0.0

        return RoundMetrics(
            cm_per_360=self.cm_per_360,
            scenario_id=self.scenario_id,
            duration_s=duration_s,
            targets_spawned=self.targets_spawned,
            targets_hit=len(hits_eng),
            headshots=self.total_headshots,
            shots_fired=self.total_shots,
            hits_landed=self.total_hits,
            accuracy_pct=round(acc, 1),
            headshot_pct=round(hs_pct, 1),
            avg_reaction_ms=round(avg_react, 1),
            avg_ttk_ms=round(avg_ttk, 1),
            median_ttk_ms=round(med_ttk, 1),
            overshoot_rate=round(overshoot_rate, 3),
            undershoot_rate=round(undershoot_rate, 3),
            avg_overshoot_deg=round(avg_ov, 2),
            avg_undershoot_deg=round(avg_un, 2),
            avg_path_efficiency=round(avg_eff, 3),
            jitter_index=round(jitter_idx, 2),
            avg_tracking_err_deg=round(avg_track_err, 2),
            composite_score=composite,
            aim_mode=self.aim_mode,
            avg_err_x_deg=round(avg_err_x, 2),
            avg_err_y_deg=round(avg_err_y, 2),
            y_overshoot_rate=round(y_ov_rate, 3),
            spam_attempts=self.spam_attempts,
            engagements=list(self.engagements),
        )
