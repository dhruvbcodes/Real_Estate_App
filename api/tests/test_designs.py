import math
import random

import pytest
from shapely.geometry import Polygon

from app.checks import classify, fits
from app.designs import FAMILIES, Attempt, Design, Seen, second_ordinary, shrink_until
from app.envelope import slices
from app.geometry import Frontage, build_site
from app.regimes import evaluate
from conftest import make_site, rect_utm
from shapes import SHAPES, site_for

REGIME = {"low_block": "ordinary", "tower": "high_large", "podium_tower": "high_large"}


def run(rules, family, site, building_type="condo"):
    regime = REGIME[family]
    status = evaluate(rules, site, building_type, regime)
    cut = slices(rules, site, regime, 3.0) if status.allowed else []
    return FAMILIES[family](rules, site, building_type, status, cut)


def dump(d):
    return (d.floors, [p.geom.wkb_hex for p in d.plates])


def test_low_block_hand_case(rules):
    d = run(rules, "low_block", make_site(40, 50, 12))
    assert isinstance(d, Design) and d.floors == 7
    assert d.footprint_m2 == pytest.approx(1400, abs=2)
    assert d.gfa_m2 == pytest.approx(9800, abs=10)
    assert d.open_space_m2 == pytest.approx(600, abs=2)
    assert fits(d.checks)


def test_tower_beats_low_block(rules):
    t = run(rules, "tower", make_site(40, 50, 12))
    assert t.height_m >= 23 and 9800 < t.gfa_m2 <= 14000 and fits(t.checks)
    assert t.footprint_m2 <= 1200


def test_podium_tower_has_two_plate_sizes(rules):
    d = run(rules, "podium_tower", make_site(60, 70, 20))
    assert isinstance(d, Design) and fits(d.checks)
    assert d.plates[0].geom.area >= 1.2 * d.plates[-1].geom.area
    assert d.plates[0].geom.buffer(0.001).covers(d.plates[-1].geom)


@pytest.mark.parametrize("family", ["tower", "podium_tower"])
def test_tall_forms_closed_on_narrow_road(rules, family):
    got = run(rules, family, make_site(40, 50, 9.99))
    assert isinstance(got, Attempt) and "10 m" in got.reason


def test_second_ordinary_is_different_and_fits(rules):
    s = make_site(40, 50, 9)
    status = evaluate(rules, s, "condo", "ordinary")
    cut = slices(rules, s, "ordinary", 3.0)
    first = FAMILIES["low_block"](rules, s, "condo", status, cut)
    second = second_ordinary(rules, s, "condo", status, cut, first)
    assert isinstance(second, Design) and fits(second.checks)
    assert second.footprint_m2 <= 0.9 * first.footprint_m2


def test_dumbbell_uses_one_piece(rules):
    s = build_site(SHAPES["dumbbell"], [Frontage((0,), "r", 12.0), Frontage((4,), "r", 12.0)])
    d = run(rules, "low_block", s)
    assert isinstance(d, Design)
    assert all(p.geom.geom_type == "Polygon" for p in d.plates)
    assert d.footprint_m2 < 30 * 30


@pytest.mark.parametrize("family", list(REGIME))
def test_tiny_plot_never_invents(rules, family):
    assert isinstance(run(rules, family, make_site(5, 5, 12)), Attempt)


def test_repeatable(rules):
    assert dump(run(rules, "tower", make_site(40, 50, 12))) == dump(run(rules, "tower", make_site(40, 50, 12)))


@pytest.mark.parametrize("building_type", ["condo", "office"])
@pytest.mark.parametrize("width", [5.0, 9.99, 10.0, 18.0, 30.0])
@pytest.mark.parametrize("name", list(SHAPES))
def test_every_design_fits(rules, name, width, building_type):
    site = site_for(name, width)
    for family in REGIME:
        got = run(rules, family, site, building_type)
        if isinstance(got, Design):
            assert fits(got.checks), [(c.id, c.status) for c in got.checks]
            assert classify(rules, got.plates) == got.regime
            assert all(site.plot.buffer(0.02).covers(p.geom) for p in got.plates)
        else:
            assert got.reason


def test_podium_tower_does_not_climb_to_find_its_shape(rules):
    site = make_site(50, 60, 40)
    slim, podium = run(rules, "tower", site), run(rules, "podium_tower", site)
    assert isinstance(podium, Design) and fits(podium.checks)
    assert podium.gfa_m2 >= 0.97 * slim.gfa_m2
    assert podium.floors <= slim.floors + 6
    assert podium.plates[0].geom.area >= 1.2 * podium.plates[-1].geom.area


def test_reusing_offsets_between_searches_gives_the_same_floors():
    """Floors that share an outline search it again and again; remembering offsets must change nothing."""
    outline = Polygon([((30 + 12 * random.Random(i).random()) * math.cos(2 * math.pi * i / 40),
                        (30 + 12 * random.Random(i).random()) * math.sin(2 * math.pi * i / 40)) for i in range(40)])
    seen = Seen()
    for target in (1500.0, 900.0, 410.0, 900.0, 130.0, 50.0, 10_000.0):
        plain = shrink_until(outline, lambda p, t=target: p.area <= t)
        reused = shrink_until(outline, lambda p, t=target: p.area <= t, seen)
        assert (plain is None) == (reused is None), target
        if plain is not None:
            assert plain.equals_exact(reused, 0.0), target
