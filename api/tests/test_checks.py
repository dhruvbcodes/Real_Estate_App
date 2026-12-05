from pathlib import Path

import pytest

from app.checks import check_design, classify, fits
from app.geometry import FloorPlate, Frontage, build_site
from app.rules import RuleBook
from conftest import make_site, rect_utm, utm_poly


def block(x, y, w, d, floors, h=3.0):
    return [FloorPlate(n, n * h, rect_utm(w, d, x, y)) for n in range(1, floors + 1)]


def run(rules, plates, width=12.0, building_type="condo", w=40, d=50):
    return {c.id: c for c in check_design(rules, make_site(w, d, width), building_type, plates)}


def test_good_block_passes(rules):
    got = check_design(rules, make_site(40, 50, 12), "condo", block(3, 3, 34, 40, 7))
    assert fits(got), [(c.id, c.status) for c in got]
    by = {c.id: c for c in got}
    assert by["far"].actual == pytest.approx(9520) and by["far"].required == pytest.approx(14000, abs=1)
    assert by["parking"].status == "UNKNOWN" and by["eia"].status == "UNKNOWN"
    assert by["front_open_space"].status == "UNKNOWN"
    assert "road_access" not in by


def test_too_much_floor_area(rules):
    assert run(rules, block(3, 3, 34, 40, 11))["far"].status == "FAIL"


def test_floor_area_exactly_at_far_passes(rules):
    assert run(rules, block(3, 3, 34, 1400 / 34, 10))["far"].status == "PASS"


@pytest.mark.parametrize("gap,status", [(1.9, "FAIL"), (2.0, "PASS")])
def test_side_distance_low(rules, gap, status):
    assert run(rules, block(gap, 3, 20, 20, 3))["neighbour_setback"].status == status


@pytest.mark.parametrize("gap,status", [(2.5, "FAIL"), (3.0, "PASS")])
def test_side_distance_above_9m(rules, gap, status):
    got = run(rules, block(gap, 3, 20, 20, 4))["neighbour_setback"]
    assert got.status == status and got.required == 3


@pytest.mark.parametrize("area,status", [(1400, "PASS"), (1401, "FAIL")])
def test_open_land_limit(rules, area, status):
    assert run(rules, block(2, 5, 36, area / 36, 3))["open_space_land"].status == status


def test_height_plane(rules):
    got = run(rules, block(3, 2, 30, 30, 10), width=6.0)
    assert got["height_plane"].status == "FAIL" and got["height_plane"].required == pytest.approx(9.0)


@pytest.mark.parametrize("gap,floors,status", [(2.9, 3, "FAIL"), (3.0, 3, "PASS")])
def test_road_setback_narrow_road(rules, gap, floors, status):
    assert run(rules, block(3, gap, 20, 20, floors), width=6.0)["road_setback"].status == status


def test_low_home_gets_lighter_road_rule(rules):
    plates = block(3, 0.6, 12, 12, 2)  # 288 m2, 6 m tall, 8 m road: lighter rule needs 0 m
    assert run(rules, plates, width=8.0)["road_setback"].status == "PASS"
    assert run(rules, plates, width=8.0, building_type="office")["road_setback"].status == "FAIL"


@pytest.mark.parametrize("height,expected", [(22.99, "ordinary"), (23.0, "high_large")])
def test_classify_height(rules, height, expected):
    assert classify(rules, [FloorPlate(1, height, rect_utm(10, 10))]) == expected


@pytest.mark.parametrize("area,expected", [(9999, "ordinary"), (10000, "high_large")])
def test_classify_area(rules, area, expected):
    assert classify(rules, [FloorPlate(1, 3, rect_utm(100, area / 100))]) == expected


def test_high_rise_checks(rules):
    got = run(rules, block(6, 14, 28, 25, 9))
    assert got["road_access"].status == "PASS" and got["high_setback"].status == "PASS"
    assert got["far_high"].status == "PASS" and got["road_continuity"].status == "UNKNOWN"
    assert got["access_width_to_building"].status == "UNKNOWN"
    assert run(rules, block(6, 14, 28, 25, 9), width=9.0)["road_access"].status == "FAIL"
    assert run(rules, block(5, 14, 28, 25, 9))["high_setback"].status == "FAIL"


def test_fire_road_eats_planting_room(rules):
    got = run(rules, block(6, 6, 28, 38, 8))
    assert got["permeable"].status == "FAIL"


def test_office_large_on_narrow_road_is_unknown(rules):
    s = make_site(100, 100, 12)
    plates = [FloorPlate(n, n * 3.0, rect_utm(40, 40, 30, 30)) for n in range(1, 8)]  # 11200 m2
    assert {c.id: c for c in check_design(rules, s, "office", plates)}["office_road"].status == "UNKNOWN"
    assert {c.id: c for c in check_design(rules, make_site(100, 100, 16), "office", plates)}["office_road"].status == "PASS"


def test_unknown_width_gives_unknown_not_pass(rules):
    s = build_site(rect_utm(40, 50), [Frontage((0,), None, None)])
    got = {c.id: c for c in check_design(rules, s, "condo", block(3, 3, 34, 40, 7))}
    assert got["road_setback"].status == "UNKNOWN" and got["height_plane"].status == "UNKNOWN"


def test_leaving_the_plot_fails(rules):
    assert run(rules, block(10, 30, 20, 25, 2))["within_plot"].status == "FAIL"


def test_unverified_rule_gives_unknown(rules):
    from dataclasses import replace
    changed = RuleBook([replace(r, verified=False) if r.id == "far_max" else r for r in rules.all()], "x")
    got = {c.id: c for c in check_design(changed, make_site(40, 50, 12), "condo", block(3, 3, 34, 40, 7))}
    assert got["far"].status == "UNKNOWN"


def test_nothing_verified_is_not_a_fit(rules):
    from dataclasses import replace
    from app.checks import Check
    assert not fits([Check("x", "x", "UNKNOWN")]) and fits([Check("x", "x", "PASS")])


def test_checker_is_independent():
    src = (Path(__file__).parents[1] / "app" / "checks.py").read_text()
    for name in ("envelope", "designs", "regimes", "explain"):
        assert name not in src


def test_checker_measures_square_to_the_road_on_a_flag_lot(rules):
    s = build_site(utm_poly([(0, 0), (5, 0), (5, 20), (40, 20), (40, 60), (0, 60)]), [Frontage((0,), "r", 12.0)])
    plate = [FloorPlate(1, 80.0, rect_utm(14, 14, 20, 26))]
    got = {c.id: c for c in check_design(rules, s, "condo", plate)}["height_plane"]
    assert got.status == "FAIL" and got.required == pytest.approx(28) and got.actual == pytest.approx(26, abs=0.01)
