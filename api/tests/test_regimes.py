import pytest

from app.geometry import Frontage, build_site
from app.regimes import evaluate
from conftest import rect_utm


def test_ordinary_cap(rules, site):
    s = evaluate(rules, site(40, 50, 6), "condo", "ordinary")
    assert s.allowed and s.gfa_cap_m2 == 9999 and s.unknowns == []


@pytest.mark.parametrize("width,allowed,cap", [(9.99, False, None), (10, True, 14000), (18, True, 14000)])
def test_high_gate(rules, site, width, allowed, cap):
    s = evaluate(rules, site(40, 50, width), "condo", "high_large")
    assert s.allowed is allowed
    assert s.gfa_cap_m2 == (None if cap is None else pytest.approx(cap, abs=1))
    if allowed:
        assert s.unknowns == ["road_continuity", "access_width_to_building"]
    else:
        assert s.reasons


@pytest.mark.parametrize("width,cap", [(17.9, 30000), (18, 70000)])
def test_cap_30000_below_18m(rules, site, width, cap):
    assert evaluate(rules, site(100, 100, width), "condo", "high_large").gfa_cap_m2 == pytest.approx(cap, abs=1)


@pytest.mark.parametrize("side,allowed", [(11.9, False), (12.0, True)])
def test_frontage_length_gate(rules, site, side, allowed):
    assert evaluate(rules, site(side, 50, 20), "condo", "high_large").allowed is allowed


def test_split_frontage_on_one_road_is_summed(rules):
    from conftest import utm_poly
    s = build_site(utm_poly([(0, 0), (7, 0), (14, 0), (14, 50), (0, 50)]), [Frontage((0, 1), "r", 12.0)])
    assert evaluate(rules, s, "condo", "high_large").allowed


@pytest.mark.parametrize("width,cap", [(15.9, 10000), (16, 30000)])
def test_office_needs_16m_for_large_floor_area(rules, site, width, cap):
    assert evaluate(rules, site(100, 100, width), "office", "high_large").gfa_cap_m2 == pytest.approx(cap, abs=1)
