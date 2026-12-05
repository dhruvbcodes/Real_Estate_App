import pytest

from app.envelope import slices
from app.explain import limits
from app.regimes import evaluate
from conftest import make_site


def limits_for(rules, regime, width=12.0, w=40, d=50):
    s = make_site(w, d, width)
    status = evaluate(rules, s, "condo", regime)
    return limits(rules, s, "condo", status, slices(rules, s, regime, 3.0))


def test_limits_hand_case(rules):
    l = limits_for(rules, "ordinary")
    assert l.far_m2 == pytest.approx(14000, abs=10)
    assert l.space_m2 == pytest.approx(11283.2, abs=10)
    assert l.open_space_m2 == pytest.approx(9800, abs=5)
    assert l.cap_m2 == 9999 and l.achievable_m2 == pytest.approx(9800, abs=5) and l.limit == "open_space"


def test_far_binds_when_tall_is_open(rules):
    l = limits_for(rules, "high_large")
    assert l.limit == "far" and l.achievable_m2 == pytest.approx(14000, abs=10)


def test_road_cap_binds_on_big_plot(rules):
    l = limits_for(rules, "high_large", 12.0, 100, 100)
    assert l.limit == "regime_cap" and l.achievable_m2 == pytest.approx(30000)


def test_setbacks_bind_on_thin_plot(rules):
    l = limits_for(rules, "ordinary", 12.0, 8, 60)
    assert l.limit == "setbacks_height" and l.achievable_m2 == pytest.approx(l.space_m2, abs=1)
