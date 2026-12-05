from pathlib import Path

import pytest

from app.rules import UnverifiedRule, load_rules
from app.context import DataError

RULES = Path(__file__).parents[2] / "data" / "rules.json"
UNVERIFIED = {"front_open_space", "parking", "eia", "large_building_other", "road_continuity",
              "access_width_to_building", "corner_chamfer", "two_road_rule", "water_setback", "wide_road_plane"}


def test_verified_rules_have_source_and_clause():
    book = load_rules(RULES)
    for r in book.all():
        if r.verified:
            assert r.value is not None and r.source_url.startswith("https://") and r.clause, r.id


def test_unverified_rules_are_exactly_these():
    assert {r.id for r in load_rules(RULES).all() if not r.verified} == UNVERIFIED


@pytest.mark.parametrize("rule_id,value", [("far_max", 7), ("osr_min_pct", 4.5), ("neighbour_low_m", 2),
                                           ("high_height_m", 23), ("access_row_big_m", 18), ("office_row_m", 16)])
def test_values(rule_id, value):
    assert load_rules(RULES).value(rule_id) == value


def test_unverified_value_raises():
    with pytest.raises(UnverifiedRule):
        load_rules(RULES).value("parking")


def test_missing_file_raises(tmp_path):
    with pytest.raises(DataError):
        load_rules(tmp_path / "none.json")
