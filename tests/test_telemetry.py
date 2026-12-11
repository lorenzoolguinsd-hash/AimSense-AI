"""Unit tests for biomechanical aim telemetry (overshoot, undershoot, jitter, TTK)."""

import math

from aimsense.telemetry import TelemetryTracker


def test_detects_overshoot_when_flick_passes_target():
    tr = TelemetryTracker(cm_per_360=25.0, scenario_id="micro_flick")
    # Target at yaw=10, pitch=0; camera starts at yaw=0, pitch=0
    tr.begin_engagement(
        target_id=1,
        now_s=0.0,
        cam_yaw=0.0,
        cam_pitch=0.0,
        target_yaw=10.0,
        target_pitch=0.0,
        target_ang_rad_deg=0.6,
    )
    # Crosshair flicks past 10 deg to 13.5 deg, then corrects back to 10.0
    frames = [
        (0.10, 0.0),
        (0.15, 4.0),
        (0.20, 10.0),
        (0.24, 13.5),  # overshoot by 3.5 deg!
        (0.30, 11.2),
        (0.35, 10.0),
    ]
    prev_t = 0.0
    for t, yaw in frames:
        tr.record_frame(t, t - prev_t, yaw, 0.0, 10.0, 0.0)
        prev_t = t

    tr.record_shot(0.36, 10.0, 0.0, 10.0, 0.0, hit=True, is_headshot=True)
    m = tr.summarize(duration_s=1.0)
    assert m.targets_hit == 1
    assert m.overshoot_rate == 1.0
    assert m.avg_overshoot_deg > 2.5
    assert m.accuracy_pct == 100.0


def test_detects_undershoot_when_shot_clicks_short():
    tr = TelemetryTracker(cm_per_360=60.0, scenario_id="wide_flick")
    tr.begin_engagement(
        target_id=1,
        now_s=0.0,
        cam_yaw=0.0,
        cam_pitch=0.0,
        target_yaw=12.0,
        target_pitch=0.0,
        target_ang_rad_deg=0.6,
    )
    tr.record_frame(0.12, 0.12, 5.0, 0.0, 12.0, 0.0)
    tr.record_frame(0.22, 0.10, 9.5, 0.0, 12.0, 0.0)
    # Click short at 9.5 deg (2.5 deg short of 12.0)
    tr.record_shot(0.23, 9.5, 0.0, 12.0, 0.0, hit=False, is_headshot=False)
    tr.record_frame(0.34, 0.11, 12.0, 0.0, 12.0, 0.0)
    tr.record_shot(0.35, 12.0, 0.0, 12.0, 0.0, hit=True, is_headshot=True)

    m = tr.summarize(duration_s=1.0)
    assert m.undershoot_rate == 1.0
    assert m.avg_undershoot_deg > 1.0
    assert m.accuracy_pct == 50.0


def test_continuous_tracking_scores_accuracy_and_lag():
    tr = TelemetryTracker(cm_per_360=28.0, scenario_id="smooth_track", is_continuous_track=True)
    tr.begin_engagement(
        target_id=1,
        now_s=0.0,
        cam_yaw=0.0,
        cam_pitch=0.0,
        target_yaw=0.0,
        target_pitch=0.0,
        target_ang_rad_deg=1.0,
    )
    # Target moves right; crosshair tracks closely for 4 frames, lags behind for 2 frames
    steps = [
        (0.05, 0.5, 0.5, True),
        (0.10, 1.0, 1.0, True),
        (0.15, 1.5, 1.5, True),
        (0.20, 2.0, 2.0, True),
        (0.25, 1.0, 2.5, False),  # lagging behind (+1.5 deg)
        (0.30, 1.5, 3.0, False),  # lagging behind
    ]
    prev_t = 0.0
    for t, cy, ty, on_t in steps:
        tr.record_frame(t, t - prev_t, cy, 0.0, ty, 0.0, is_tracking_mode=True)
        tr.record_tracking_tick(on_target=on_t, is_headshot=on_t, cam_yaw=cy, target_yaw=ty)
        prev_t = t

    m = tr.summarize(duration_s=0.30)
    assert math.isclose(m.accuracy_pct, 66.7, abs_tol=0.2)
    assert m.undershoot_rate > m.overshoot_rate
    assert m.composite_score > 40.0
