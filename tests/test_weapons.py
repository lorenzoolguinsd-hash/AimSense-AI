"""Unit tests for weapons, anti-spam cadence, bloom, recoil, ammo, and 5-stage progression."""

from aimsense.optimizer import build_progressive_stages, build_warmup_stages
from aimsense.scenarios import ScenarioDirector
from aimsense.weapons import WeaponState


def test_semi_auto_blocks_held_trigger_and_spam_cooldown():
    w = WeaponState("pistol", difficulty_id="medium", mechanics_id="pure", seed=1)
    # First shot succeeds
    fired1, *_ = w.try_fire()
    assert fired1 is True
    # Holding trigger without release cannot fire semi-auto again
    w.update(0.30, lmb_held=True)
    fired2, *_ = w.try_fire()
    assert fired2 is False
    # Releasing trigger and clicking inside cooldown blocks as spam
    w.update(0.01, lmb_held=False)
    w.fire_cooldown = 0.15
    fired3, *_ = w.try_fire()
    assert fired3 is False
    assert w.spam_blocks >= 1


def test_auto_weapon_first_shot_accuracy_bloom_and_reload():
    w = WeaponState("ar", difficulty_id="medium", mechanics_id="full", seed=2)
    # First shot has 0 bloom (first-shot accuracy)
    fired, dy, dp, kp, _ = w.try_fire(is_ads=False)
    assert fired is True
    assert dy == 0.0 and dp == 0.0
    assert kp > 0.0
    assert w.ammo == 24

    # Subsequent rapid shot accumulates bloom
    w.update(0.12, lmb_held=True)
    assert w.visual_bloom_deg(is_ads=False) > w.visual_bloom_deg(is_ads=True) > 0.0

    # Waiting beyond bloom_recovery_s resets burst
    w.update(0.40, lmb_held=False)
    assert w.shots_in_burst == 0

    # Empty magazine triggers reload and restores full ammo
    w.ammo = 1
    w.fire_cooldown = 0.0
    fired_last, *_ = w.try_fire()
    assert fired_last is True
    assert w.is_reloading is True
    w.update(2.0, lmb_held=False)
    assert w.is_reloading is False
    assert w.ammo == 25


def test_multi_hit_target_hp_and_progressive_stages():
    d = ScenarioDirector("shoot_track", seed=10, target_hp=120.0)
    d.initialize(0.0)
    tid = d.targets[0].id
    killed1, _ = d.apply_damage(tid, 34.0, 0.1)
    assert killed1 is False
    assert d.targets[0].hp == 86.0
    killed2, rep = d.apply_damage(tid, 90.0, 0.2)
    assert killed2 is True
    assert rep is not None

    stages_fn = build_progressive_stages("fortnite")
    assert len(stages_fn) == 5
    assert stages_fn[0].scenario_id == "pure_track"
    assert stages_fn[2].mechanics_id == "bloom"
    assert stages_fn[3].mechanics_id == "recoil"
    assert stages_fn[4].mechanics_id == "full"

    stages_val = build_progressive_stages("valorant")
    assert len(stages_val) == 5
    assert stages_val[0].scenario_id == "pure_track"
    assert stages_val[1].weapon_id == "pistol"

    warmup_fn = build_warmup_stages("fortnite")
    assert len(warmup_fn) == 4
    assert all(s.duration_s == 40.0 for s in warmup_fn)
    warmup_val = build_warmup_stages("valorant")
    assert len(warmup_val) == 4
    assert all(s.duration_s == 40.0 for s in warmup_val)
