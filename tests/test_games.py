"""Unit tests for game sensitivity conversion and cm/360 math."""

import math
import pytest

from aimsense.games import cm360_to_sens, convert_sens, deg_per_count, sens_to_cm360


def test_valorant_cs2_roundtrip():
    # Valorant 0.35 @ 800 DPI -> CS2 equivalent should preserve exact cm/360
    cm_val = sens_to_cm360(0.35, 800, "valorant")
    cs2_sens = convert_sens(0.35, 800, "valorant", 800, "cs2")
    cm_cs2 = sens_to_cm360(cs2_sens, 800, "cs2")
    assert math.isclose(cm_val, cm_cs2, rel_tol=1e-9)
    # Known Valorant -> CS2 multiplier is 0.07 / 0.022 = 3.1818...
    assert math.isclose(cs2_sens / 0.35, 0.07 / 0.022, rel_tol=1e-6)


def test_dpi_scaling_preserves_cm360():
    s1600 = convert_sens(0.4, 800, "valorant", 1600, "valorant")
    assert math.isclose(s1600, 0.2, rel_tol=1e-9)


def test_deg_per_count_360_turn():
    cm = 40.0
    dpi = 800.0
    dpc = deg_per_count(cm, dpi)
    counts_for_40cm = (40.0 / 2.54) * dpi
    assert math.isclose(counts_for_40cm * dpc, 360.0, rel_tol=1e-9)


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        sens_to_cm360(0.0, 800, "valorant")
    with pytest.raises(ValueError):
        cm360_to_sens(-10.0, 800, "cs2")


def test_fortnite_conversion_and_per_game_profile():
    from aimsense.storage import UserProfile

    cm_fn = sens_to_cm360(6.5, 800, "fortnite")
    assert math.isclose(cm_fn, 31.65, abs_tol=0.1)

    prof = UserProfile(game_id="valorant", dpi=800.0, cm_per_360=42.0)
    prof.switch_game("fortnite")
    assert prof.game_id == "fortnite"
    assert math.isclose(prof.cm_per_360, 28.0, abs_tol=1e-6)
    prof.set_from_game_sens(7.0)
    fn_cm = prof.cm_per_360
    prof.switch_game("valorant")
    assert math.isclose(prof.cm_per_360, 42.0, abs_tol=1e-6)
    prof.switch_game("fortnite")
    assert math.isclose(prof.cm_per_360, fn_cm, abs_tol=1e-6)

    # Test 4-slider Fortnite setup (matching Fortnite UI: X=9.0%, Y=7.2%, Objetivo=49.0%, Mira=49.0%)
    prof.set_fortnite_four(9.0, 7.2, 49.0, 49.0)
    assert math.isclose(prof.y_axis_ratio, 0.8, abs_tol=1e-4)
    assert math.isclose(prof.ads_multiplier_pct, 49.0, abs_tol=1e-4)
    assert math.isclose(prof.scope_multiplier_pct, 49.0, abs_tol=1e-4)
    assert math.isclose(prof.effective_ads_cm360, prof.cm_per_360 / 0.49, rel_tol=1e-4)
