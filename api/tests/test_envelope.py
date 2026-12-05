import math
import random

import pytest
from shapely.ops import unary_union

from app.envelope import edge_depths, floor_region, neighbour_setback_m, road_setback_m, slices
from app.geometry import Frontage, build_site
from conftest import rect_utm, utm_poly


@pytest.mark.parametrize("w,expected", [(5.0, 3.5), (6.0, 3.0), (9.99, 1.005), (10.0, 1.0), (20.0, 2.0), (20.01, 2.0)])
def test_road_setback_taller(rules, w, expected):
    assert road_setback_m(rules, w, True) == pytest.approx(expected)


@pytest.mark.parametrize("w,expected", [(5.0, 0.5), (8.0, 0.0)])
def test_road_setback_low(rules, w, expected):
    assert road_setback_m(rules, w, False) == pytest.approx(expected)


@pytest.mark.parametrize("regime,top,expected", [("ordinary", 9.0, 2), ("ordinary", 9.01, 3), ("high_large", 3.0, 6)])
def test_neighbour_setback(rules, regime, top, expected):
    assert neighbour_setback_m(rules, top, regime) == expected


@pytest.mark.parametrize("regime,width,top,area", [
    ("ordinary", 12, 3, 1684.8), ("ordinary", 12, 9, 1684.8), ("ordinary", 12, 12, 1557.2),
    ("ordinary", 6, 21, 1445.0), ("high_large", 12, 3, 1064.0)])
def test_floor_area(rules, site, regime, width, top, area):
    got = sum(p.area for p in floor_region(rules, site(40, 50, width), regime, top))
    assert got == pytest.approx(area, abs=1)


def test_corner_plot_uses_each_width_on_its_edge(rules):
    s = build_site(rect_utm(40, 50), [Frontage((0,), "a", 6.0), Frontage((1,), "b", 20.0)])
    assert sum(p.area for p in floor_region(rules, s, "ordinary", 21)) == pytest.approx(35 * 42.5, abs=1)


def test_ordinary_has_seven_floors(rules, site):
    assert [s.top_m for s in slices(rules, site(40, 50, 12), "ordinary", 3.0)][-1] == 21.0


def test_floor_exactly_at_23m_is_not_ordinary(rules, site):
    assert len(slices(rules, site(40, 50, 12), "ordinary", 2.875)) == 7


def test_high_slices_shrink_with_height(rules, site):
    s = slices(rules, site(40, 50, 10), "high_large", 3.0)
    areas = [sum(p.area for p in x.pieces) for x in s]
    assert len(s) > 20 and areas[0] > areas[-1] and all(a >= b - 0.01 for a, b in zip(areas, areas[1:]))


def test_wide_road_stops_at_floor_cap(rules, site):
    assert len(slices(rules, site(40, 50, 200), "high_large", 3.0)) == 100


def test_sliver_gives_nothing(rules, site):
    assert floor_region(rules, site(4, 50, 12), "ordinary", 3) == []
    assert slices(rules, site(4, 50, 12), "ordinary", 3.0) == []


def test_missing_width_is_an_error(rules):
    s = build_site(rect_utm(40, 50), [Frontage((0,), None, None)])
    with pytest.raises(ValueError):
        floor_region(rules, s, "ordinary", 3)


FLAG_LOT = [(0, 0), (5, 0), (5, 20), (40, 20), (40, 60), (0, 60)]  # 5 m pole on the road


def test_road_continues_past_the_plot_side(rules):
    """Height is measured square to the road, not to the end of the short side that touches it."""
    from conftest import Y0, utm_poly
    s = build_site(utm_poly(FLAG_LOT), [Frontage((0,), "r", 12.0)])
    region = floor_region(rules, s, "high_large", 80.0)  # needs 80/2 - 12 = 28 m behind the road
    assert min(p.bounds[1] for p in region) - Y0 == pytest.approx(28, abs=0.05)


def test_road_side_split_in_two_edges_extends_only_outwards(rules):
    s = build_site(rect_utm(40, 50), [Frontage((0,), "r", 12.0)])
    from conftest import utm_poly
    split = build_site(utm_poly([(0, 0), (20, 0), (40, 0), (40, 50), (0, 50)]), [Frontage((0, 1), "r", 12.0)])
    whole = sum(p.area for p in floor_region(rules, s, "ordinary", 21))
    assert sum(p.area for p in floor_region(rules, split, "ordinary", 21)) == pytest.approx(whole, abs=0.5)


def make_site_for(points, width, front):
    return build_site(utm_poly(points), [Frontage(front, "r", width)])


def jagged(n=60, seed=1):
    random.seed(seed)
    radii = [40 + random.random() * 25 for _ in range(n)]
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i, r in enumerate(radii)]


@pytest.mark.parametrize("regime", ["ordinary", "high_large"])
def test_floor_region_is_the_plot_minus_every_edge_strip(rules, regime):
    """Reference built the slow, obvious way: one strip per plot side, all joined."""
    site = make_site_for(jagged(), 30.0, front=tuple(range(6)))
    roads = set(site.frontage_edges())
    for top in (3.0, 12.0, 21.0) if regime == "ordinary" else (24.0, 75.0, 90.0):
        strips = [(site.road_line(i) if i in roads else e).buffer(d, quad_segs=64)
                  for i, (e, d) in enumerate(zip(site.edges, edge_depths(rules, site, regime, top)))]
        expected = site.plot.difference(unary_union(strips))
        got = unary_union(floor_region(rules, site, regime, top))
        assert got.symmetric_difference(expected).area < 1.5
    walk = {s.level: s for s in slices(rules, site, regime, 3.0)}
    for level in (1, max(walk) // 2, max(walk)):
        alone = unary_union(floor_region(rules, site, regime, 3.0 * level))
        assert unary_union(walk[level].pieces).symmetric_difference(alone).area < 0.01
